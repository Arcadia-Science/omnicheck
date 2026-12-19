"""Prepare review inputs and estimates, then run checks under a shared budget."""

import hashlib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .codecheck import check as codecheck
from .codecheck.check import assemble_context, associated_pub, run_code_check
from .codecheck.repo import Repo, manifest, prepare_repo, unpack_upload
from .config import Keys, custom_prompts_dir, home, load_with_includes, model_fields, slug, unique_path
from .delivery import attempt_summary, write_json
from .llm import CHARS_PER_TOKEN, PROVIDER_NAMES, Budget, BudgetExceeded, Usage, call_model, ledger_total, output_and_searches
from .omnireport import build_bundle, build_document
from .paper import Document, load_paper
from .review import Outcome, check_name, failed, fill_prompt, finish, missing_sections, split_meta
from .sources import (PROTOCOLS_IO_TOKEN_MISSING, Link, classify_links, fetch_protocol, fetch_zenodo, hide_token, link_label,
                      load_upload, unknown_message)

INPUT_NAMES = {"protocol": "protocol", "zenodo": "dataset", "code": "code"}
INPUT_PLURALS = {"protocol": "protocols", "zenodo": "datasets", "code": "code inputs"}
TOO_LONG = {
    "pub": "Use a shorter version of the paper.",
    "protocol": "Upload a shorter protocol file.",
    "zenodo": "Upload fewer files, or a README and a small sample of each kind of file.",
    "code": "Upload a ZIP of only the code you want reviewed.",
}
TYPICAL_REVIEW_CHARS = 40_000  # per review in the typical consolidation estimate


@dataclass
class Request:
    paper: Path | None = None
    # Use (kind, target) for links entered under a specific check.
    links: list[str | tuple[str, str]] = field(default_factory=list)
    files: list[tuple[str, Path]] = field(default_factory=list)  # (kind, uploaded file)
    details: dict[str, str] = field(default_factory=dict)  # reviewer tag -> additional details
    only: list[str] = field(default_factory=list)  # empty selects all reviewers
    extra_files: list[Path] = field(default_factory=list)  # figures uploaded separately
    paper_alone: bool = False  # prevent reading neighboring files in the shared papers folder
    out_dir: Path = field(default_factory=lambda: home() / "output" / "reviews")
    consolidate: bool = True


@dataclass
class Job:
    cfg: dict
    outcome: Outcome
    doc: Document | None = None
    system: str | None = None
    repo: Repo | None = None
    context: str | None = None  # repository and paper text
    estimate: float = 0.0  # full output and search allowances
    typical: float = 0.0  # typical output and half the searches
    requests: int = 1
    index: int = 0  # event ID assigned by execute()
    file_stem: str = ""
    notes: list[str] = field(default_factory=list)  # coverage notes for the estimate
    uploaded: bool = False


@dataclass
class Plan:
    request: Request
    config: dict
    paper: Document | None
    jobs: list[Job]
    not_run: list[str]  # checks without inputs
    problems: list[str]  # blocking errors
    title: str = ""  # defaults to the first linked title without a paper
    documents: int = 0  # paper plus distinct linked materials
    consolidator_estimate: float = 0.0
    consolidator_typical: float = 0.0
    consolidating: bool = False
    consolidator_system: str = ""  # freeze the prompt at preparation time
    consolidator_hash: str | None = None

    @property
    def total_estimate(self) -> float:
        return sum(j.estimate for j in self.jobs) + self.consolidator_estimate

    @property
    def total_typical(self) -> float:
        return sum(j.typical for j in self.jobs) + self.consolidator_typical

    @property
    def total_requests(self) -> int:
        return sum(j.requests for j in self.jobs if not j.outcome.error) + (1 if self.consolidating else 0)

    @property
    def unpriced(self) -> bool:
        steps = [_step_for(j.cfg, self.config) for j in self.jobs if not j.outcome.error]
        steps += [self.config["consolidator"]] if self.consolidating else []
        return any(s["model"] not in self.config["prices"] for s in steps)

    def _estimate(self, model: str, amount: float) -> float | None:
        """Return None for unpriced models."""
        return round(amount, 2) if model in self.config["prices"] else None

    def to_dict(self) -> dict:
        """Summarize planned checks, estimated costs, and blocking errors for the UI."""
        limits = self.config["limits"]
        checks = []
        for i, j in enumerate(self.jobs):
            step = _step_for(j.cfg, self.config)
            checks.append({"id": i, "tag": j.cfg["tag"], "label": check_name(j.cfg, bool(j.outcome.link)), "name": j.outcome.name,
                           "document": j.outcome.doc_title if j.outcome.link else None,
                           "provider": step["provider"], "model": step["model"], "requests": j.requests,
                           "search": bool(step.get("web_search")), "input": j.cfg["input"], "uploaded": j.uploaded,
                           "visuals": bool(j.doc and any(p["type"] != "text" for p in j.doc.parts)),
                           "estimate": self._estimate(step["model"], j.estimate),
                           "typical": self._estimate(step["model"], j.typical), "error": j.outcome.error,
                           "notes": j.notes or (j.doc.notes if j.doc and j.outcome.link else [])})
        c = self.config["consolidator"]
        return {
            "title": self.title,
            "paper": {"chars": len(self.paper.plain_text), "figures": self.paper.image_count, "notes": self.paper.notes}
            if self.paper else None,
            "checks": checks,
            "consolidator": {"id": "consolidator", "label": c["label"], "provider": c["provider"], "model": c["model"],
                             "search": bool(c.get("web_search")),
                             "visuals": bool(self.paper and c.get("include_images", True) and
                                             any(p["type"] != "text" for p in self.paper.parts)),
                             "estimate": self._estimate(c["model"], self.consolidator_estimate),
                             "typical": self._estimate(c["model"], self.consolidator_typical)} if self.consolidating else None,
            "not_run": self.not_run, "problems": self.problems,
            "total": None if self.unpriced else round(self.total_estimate, 2),
            "total_typical": None if self.unpriced else round(self.total_typical, 2), "requests": self.total_requests,
            "limit": limits["max_cost_usd"], "max_requests": limits["max_model_calls"],
        }

    def cleanup(self) -> None:
        for j in self.jobs:
            if j.repo:
                j.repo.cleanup()


NOTHING_TO_COMBINE = "it needs two or more materials to compare, such as the paper and a protocol"


def review_status(record: dict) -> str:
    status = record.get("status")
    if status != "done":
        return status
    reviews = record.get("reviews") or []
    omni = record.get("consolidator") or {}
    if not any(r.get("ok") for r in reviews):
        return "failed"
    if any(not r.get("ok") or r.get("incomplete") for r in reviews) or omni.get("error") or omni.get("incomplete"):
        return "partial"
    return "done"


def worth_combining(reviews: int, documents: int) -> bool:
    """Cross-check distinct materials. Multiple reviews of one paper count as one material."""
    return reviews >= 1 and documents >= 2


def _reviewer_key(s: str) -> str:
    return re.sub(r"\s+review$", "", s.strip().lower())


def _step_for(cfg: dict, config: dict) -> dict:
    return config["code_check"] if cfg["input"] == "code" else cfg


def prepare(request: Request, config: dict, keys: Keys, log=print, cancel: threading.Event | None = None) -> Plan:
    """Fetch inputs and estimate costs without calling a model.
    Cancellation stops further fetches and cleans up clones."""
    limits = config["limits"]
    problems: list[str] = []
    budget = Budget(limits, config["prices"])
    jobs: list[Job] = []

    def check_stop() -> None:
        if cancel is not None and cancel.is_set():
            for job in jobs:
                if job.repo:
                    job.repo.cleanup()
            raise RuntimeError("Stopped before the inputs were ready.")

    paper = None
    if request.paper:
        log(f"Loading {request.paper.name}")
        paper = load_paper(request.paper, request.extra_files, limits, alone=request.paper_alone)

    links: list[Link] = []
    for item in request.links:
        kind, text = item if isinstance(item, tuple) else (None, item)
        found, unknown = classify_links([text], kind)
        links += [link for link in found if (link.kind, link.target) not in {(x.kind, x.target) for x in links}]
        problems += [unknown_message(u, kind) for u in unknown]
    links += [Link(kind, str(path), upload=True) for kind, path in request.files]
    by_kind: dict[str, list[Link]] = {}
    for link in links:
        by_kind.setdefault(link.kind, []).append(link)
    wanted = {_reviewer_key(x) for x in request.only}
    reviewers = config["reviewers"]
    known = {n for r in reviewers for n in (r["tag"], _reviewer_key(r["label"]))}
    for name in sorted(wanted - known):
        problems.append(f"Unknown reviewer {name!r}. Choose from: {', '.join(r['tag'] for r in reviewers)}")
    for tag in sorted(set(request.details) - {r["tag"] for r in reviewers} - {"consolidator"}):
        problems.append(f"Additional details for unknown reviewer {tag!r}. Choose from: "
                        f"{', '.join(r['tag'] for r in reviewers)}, consolidator")

    not_run: list[str] = []
    missing_protocols_token = False
    for cfg in reviewers:
        if wanted and not ({cfg["tag"], _reviewer_key(cfg["label"])} & wanted):
            continue
        if cfg["input"] == "pub":
            if not paper:
                not_run.append(f"{cfg['tag']}: not run (no paper)")
                continue
            doc = paper if cfg.get("include_images", True) else paper.without_images()
            jobs.append(Job(cfg, Outcome(cfg, "pub", paper.title), doc=doc))
            continue
        targets = by_kind.get(cfg["input"], [])
        if not targets:
            not_run.append(f"{cfg['tag']}: not run (no {INPUT_NAMES[cfg['input']]} added)")
            continue
        seen_assets: set[tuple[str, ...]] = set()  # deduplicate within each reviewer
        asset_count = 0
        for link in targets:
            check_stop()
            target = link.target
            local = link.upload or not target.startswith(("https://", "http://"))
            shown = Path(target).name if local else link_label(target)
            outcome = Outcome(cfg, cfg["input"], shown, link=shown)
            job = Job(cfg, outcome, uploaded=link.upload)
            try:
                path = Path(target)
                if link.upload:
                    log(f"Reading {shown}")
                    if cfg["input"] == "code":
                        job.repo = unpack_upload(path, log)
                    else:
                        job.doc = load_upload(cfg["input"], path, limits, log)
                elif cfg["input"] == "protocol":
                    if not keys.protocols_io:
                        missing_protocols_token = True
                        raise ValueError("there's no protocols.io access token under Settings → API keys")
                    log(f"Fetching protocol {shown}")
                    job.doc = fetch_protocol(target, keys.protocols_io, limits, log, images=cfg.get("include_images", True))
                elif cfg["input"] == "zenodo":
                    log(f"Fetching Zenodo record {shown}")
                    job.doc = fetch_zenodo(target, log, keys.zenodo)
                elif cfg["input"] == "code":
                    log(f"Preparing repository {shown}")
                    job.repo = prepare_repo(target, keys.github, log)
                outcome.identity = job.repo.identity if job.repo else job.doc.identity
                identity = outcome.identity or (cfg["input"], target)
                if identity in seen_assets:
                    log(f"  Skipping duplicate {cfg['label']} input: {shown}")
                    if job.repo:
                        job.repo.cleanup()
                    continue
                if job.repo:
                    job.context, job.notes = assemble_context(job.repo)
                    # Both passes and the estimate share the saved text payload.
                    if paper:
                        job.context += associated_pub(paper.plain_text)
                    outcome.doc_title = f"{job.repo.name} ({job.repo.branch.strip('()')})"
                    outcome.source_text = manifest(job.repo)
                    prompts = load_with_includes("system.md") + load_with_includes("triage.md")
                    outcome.prompt_hash = hashlib.sha256(prompts.encode()).hexdigest()[:14]
                if job.doc:
                    if not cfg.get("include_images", True):
                        job.doc = job.doc.without_images()
                    outcome.doc_title = job.doc.title
                    outcome.source_text = job.doc.plain_text
                seen_assets.add(identity)
            except Exception as exc:
                failed(outcome, f"couldn't load {shown}: {hide_token(str(exc))}", not_loaded=True)
            jobs.append(job)
            asset_count += 1
            if asset_count > limits["max_links_per_type"]:
                problems.append(f"You can add up to {limits['max_links_per_type']} {INPUT_PLURALS[cfg['input']]} per run. "
                                "Remove some, and review them in another run.")
                break
    if missing_protocols_token:
        problems.append(PROTOCOLS_IO_TOKEN_MISSING + ", then check again. Or remove the protocols.io link and upload the "
                        "protocol as a PDF or Word file instead.")

    check_stop()
    for job in jobs:
        if job.outcome.error:
            job.requests = 0
            continue
        step = _step_for(job.cfg, config)
        try:
            if job.cfg["input"] == "code":
                details = request.details.get(job.cfg["tag"], "")
                chars = len(job.context) + len(details) + codecheck.SYSTEM_PROMPT_CHARS
                job.requests, job.estimate = codecheck.estimate(budget, step, job.context, details)
                job.typical = codecheck.estimate(budget, step, job.context, details, typical=True)[1]
            else:
                template = load_with_includes(job.cfg["prompt"])
                job.system, job.outcome.prompt_hash = fill_prompt(template, request.details.get(job.cfg["tag"], ""))
                job.estimate, chars = budget.estimate_step(step, job.system, job.doc.parts)
                job.typical = budget.estimate_step(step, job.system, job.doc.parts, typical=True)[0]
            if chars > limits["max_input_chars"]:
                problems.append(f"{job.outcome.name}: its input is {chars:,} characters, over the app's limit of "
                                f"{limits['max_input_chars']:,}. {TOO_LONG.get(job.cfg['input'], '')}".strip())
        except (BudgetExceeded, ValueError, OSError) as exc:
            problems.append(f"{job.outcome.name}: {exc}")

    runnable = [j for j in jobs if not j.outcome.error]
    linked = [j for j in runnable if j.outcome.link]
    if paper:
        title = paper.title
    elif linked:
        title = linked[0].outcome.doc_title
    else:
        title = "Linked documents"
    plan = Plan(request, config, paper, jobs, not_run, problems, title, int(bool(paper)) + len(linked))
    plan.consolidating = request.consolidate and worth_combining(len(runnable), plan.documents)
    if plan.consolidating:
        c = config["consolidator"]
        try:
            plan.consolidator_system, plan.consolidator_hash = fill_prompt(
                load_with_includes(c["prompt"]), request.details.get("consolidator", ""))
            known = len(paper.plain_text if paper else "") + sum(len(j.outcome.source_text or "") for j in runnable)
            if known > limits["max_input_chars"]:
                problems.append(f"{c['label']}: the paper and linked materials alone are {known:,} characters, over the "
                                f"app's limit of {limits['max_input_chars']:,}. Link fewer materials or turn off the inconsistency check.")
            base_chars = known + len(plan.consolidator_system)
            longest = sum(output_and_searches(_step_for(j.cfg, config))[0] for j in runnable) * CHARS_PER_TOKEN
            figures = paper.parts if paper and c.get("include_images", True) else []
            images = sum(p["type"] == "image" for p in figures)
            pages = sum(p["pages"] for p in figures if p["type"] == "document")
            plan.consolidator_estimate = budget.estimate(c["model"], base_chars + longest, images, *output_and_searches(c), pages)
            plan.consolidator_typical = budget.estimate(c["model"], base_chars + TYPICAL_REVIEW_CHARS * len(runnable), images,
                                                        *output_and_searches(c, typical=True), pages)
        except (BudgetExceeded, ValueError, OSError) as exc:
            problems.append(f"{c['label']}: {exc}")

    steps = [_step_for(j.cfg, config) for j in runnable]
    if plan.consolidating:
        steps.append(config["consolidator"])
    for provider in sorted({s["provider"] for s in steps}):
        if not getattr(keys, provider, None):
            problems.append(f"No {PROVIDER_NAMES.get(provider, provider)} API key. Add it under Settings → API keys.")
    if not runnable:
        problems.append("None of the checks can run. See why above." if jobs else
                        "Nothing to run. Add your paper, or a protocol, dataset, or code, and choose a check.")
    if plan.total_estimate > limits["max_cost_usd"]:
        problems.append(f"The high estimate (${plan.total_estimate:.2f}) is over the ${limits['max_cost_usd']:.2f} stop threshold. "
                        "Run fewer checks, choose lower-cost models, or raise “Stop when estimated costs exceed” under Models.")
    if plan.total_requests > limits["max_model_calls"]:
        problems.append(f"{plan.total_requests} requests are planned, over the limit of {limits['max_model_calls']}. Run fewer "
                        "checks, or raise “Most requests per run” under Models → Customize models.")
    return plan


# Execution


class _Progress:
    """Report step starts and send a heartbeat for active steps every minute."""

    def __init__(self, log, every: float = 60, on_event=None):
        self.log, self.every, self.emit = log, every, on_event or (lambda event: None)
        self.running: dict[str, float] = {}
        self.lock = threading.Lock()
        self.done = threading.Event()
        threading.Thread(target=self._beat, daemon=True).start()

    @contextmanager
    def step(self, name: str, step_id):
        with self.lock:
            self.running[name] = time.monotonic()
        self.log(f"→ Started: {name}")
        self.emit({"type": "started", "id": step_id})
        try:
            yield
        finally:
            with self.lock:
                self.running.pop(name, None)

    def _beat(self) -> None:
        while not self.done.wait(self.every):
            with self.lock:
                items = list(self.running.items())
            if items:
                now = time.monotonic()
                self.log("  …still working: " + "; ".join(f"{name} ({(now - start) / 60:.0f} min)" for name, start in items))

    def close(self) -> None:
        self.done.set()


def _run_job(job: Job, plan: Plan, keys: Keys, budget: Budget, log, progress: _Progress) -> Outcome:
    if job.outcome.error:
        return job.outcome
    with progress.step(job.outcome.name, job.index):
        try:
            return _review(job, plan, keys, budget, log)
        except Exception as exc:
            return failed(job.outcome, f"{type(exc).__name__}: {exc}")


def _review(job: Job, plan: Plan, keys: Keys, budget: Budget, log) -> Outcome:
    out = job.outcome
    limits = plan.config["limits"]
    if job.cfg["input"] == "code":
        check = run_code_check(job.repo, job.context, plan.config["code_check"],
                               additional_details=plan.request.details.get(job.cfg["tag"], ""), coverage=job.notes,
                               keys=keys, budget=budget, limits=limits, log=log)
        out.usage = check.usage
        out.model = ", ".join(dict.fromkeys(check.models)) or None
        out.meta = {"draft": check.draft, "triage_skipped": check.triage_skipped}  # saved separately as first-pass.md
        if check.error:
            return failed(out, check.error)
        out.body = check.section["markdown"]
        out.counts = check.section["counts"]
        out.console = check.section["console"]
        out.meta["summary"] = check.section["summary"]
        out.markdown = check.markdown
        out.incomplete = check.incomplete
        return out
    result = call_model(job.cfg, job.system, job.doc.parts, keys=keys, budget=budget, limits=limits,
                        label=out.name, log=log)
    out.usage = result.usage
    out.model = result.model
    if result.error:
        return failed(out, result.error)
    return finish(out, result.text, result.incomplete_reason, job.system)


def execute(plan: Plan, keys: Keys, log=print, cancelled: threading.Event | None = None, on_event=None) -> Path:
    """Run checks, publish progress events, and return the output directory."""
    emit = on_event or (lambda event: None)
    config, request = plan.config, plan.request
    limits = config["limits"]
    budget = Budget(limits, config["prices"], cancelled)
    budget.on_event = on_event
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    run_dir = unique_path(request.out_dir / f"{stamp}_{slug(plan.title)}")
    (run_dir / "reviews").mkdir(parents=True)
    (run_dir / "inputs").mkdir(exist_ok=True)
    budget.output_dir = run_dir
    emit({"type": "folder", "run_dir": str(run_dir)})

    # Represent figures by their labels in saved text.
    if plan.paper:
        (run_dir / "inputs" / "paper.txt").write_text(plan.paper.plain_text, encoding="utf-8")
    used_names: set[str] = set()

    def unique(name: str) -> str:
        base, n = name, 2
        while name in used_names:
            name, n = f"{base}-{n}", n + 1
        used_names.add(name)
        return name

    for i, job in enumerate(plan.jobs):
        job.index = i
        job.file_stem = unique(job.cfg["tag"] if not job.outcome.link else f"{job.cfg['tag']}-{slug(job.outcome.doc_title, 40)}")
        # Consolidation uses the repository manifest. Code review uses the full payload.
        read = job.context or job.outcome.source_text
        if read:
            (run_dir / "inputs" / f"{job.file_stem}.txt").write_text(read, encoding="utf-8")

    log(f"\nRunning {sum(1 for j in plan.jobs if not j.outcome.error)} reviews ({limits['parallel']} at a time). "
        "Each one often takes several minutes; you'll see an update every minute.\n"
        f"Output: {run_dir}\n")
    progress = _Progress(log, on_event=emit)
    reviews = [j.outcome for j in plan.jobs]
    state = {"status": "running", "error": None, "consolidator": None}

    # Checkpoint each result so completed reviews survive a crash.
    def write_record() -> None:
        ledger = list(budget.ledger)
        record = {
            "status": state["status"],  # running, done, partial, stopped, or failed
            "error": state["error"],
            "paper": str(request.paper) if request.paper else None,
            "title": plan.title,
            "links": [link_label(x[1] if isinstance(x, tuple) else x) for x in request.links],
            "files": [path.name for _, path in request.files],
            "reviews": [{
                "reviewer": r.cfg["tag"], "label": check_name(r.cfg, bool(r.link)), "document": r.doc_title,
                "link": hide_token(r.link) if r.link else None,
                "state": r.state,
                "ok": r.ok, "error": r.error,
                "incomplete": r.incomplete, "counts": r.counts, "summary": r.console,
                **model_fields(_step_for(r.cfg, config)["model"], r.model), "prompt_hash": r.prompt_hash,
                "file": r.file.relative_to(run_dir).as_posix() if r.file else None, "usage": asdict(r.usage),
                **({"triage_skipped": r.meta["triage_skipped"]} if (r.meta or {}).get("triage_skipped") else {}),
            } for r in reviews],
            "not_run": plan.not_run,
            "consolidator": state["consolidator"],
            **({"summary": state["summary"]} if state.get("summary") else {}),
            "requests": ledger,
            "total": asdict(ledger_total(ledger)),
            "limits": limits,
            "prices": {m: config["prices"][m] for m in sorted({row["model"] for row in ledger}) if m in config["prices"]},
            "custom_prompts": sorted(p.name for p in custom_prompts_dir().glob("*") if p.is_file()),
        }
        state["status"] = record["status"] = review_status(record)
        write_json(run_dir / "run.json", record)

    def save(job: Job, out: Outcome) -> None:
        name = job.file_stem
        out.file = run_dir / "reviews" / f"{name}.md"
        out.file.write_text(out.markdown, encoding="utf-8")
        if job.repo and out.meta and out.meta.get("draft"):
            (run_dir / "reviews" / f"{name}.first-pass.md").write_text(out.meta["draft"], encoding="utf-8")
        write_record()
        status = "✗" if out.error else "⚠️" if out.incomplete else "✓"
        cost = f" (estimated cost ${out.usage.cost:.2f})" if out.usage.requests else ""
        log(f"{status} {out.name}{cost}\n" + "\n".join(f"    {line}" for line in out.console.split("\n")) + "\n")
        emit({"type": "finished", "id": job.index, "ok": out.ok, "incomplete": out.incomplete,
              "summary": out.console, "cost": out.usage.cost, "file": out.file.relative_to(run_dir).as_posix(),
              "spent": budget.spent})

    write_record()
    try:
        _run_reviews(plan, keys, budget, log, progress, save)
        finished = sum(r.ok for r in reviews)
        if plan.consolidating and worth_combining(finished, plan.documents) and not budget.stopped:
            state["consolidator"] = _consolidate(plan, keys, budget, log, progress, emit, run_dir, reviews)
        elif plan.consolidating:
            state["skipped"] = "the run was stopped" if budget.cancelled.is_set() else (budget.halted or "no review finished")
            log(f"No inconsistency check: {state['skipped']}.")
            emit({"type": "skipped", "id": "consolidator", "reason": state["skipped"]})
        state["status"] = "stopped" if budget.cancelled.is_set() else "done"
    except KeyboardInterrupt:
        state["status"] = "stopped"
        raise
    except BaseException as exc:
        state["status"], state["error"] = "failed", hide_token(f"{type(exc).__name__}: {exc}")
        raise
    finally:
        progress.close()
        if not (run_dir / "omnireport.md").exists():
            why = state.get("skipped") or {"stopped": "the run was stopped", "failed": "the run failed"}.get(state["status"])
            state["summary"] = _gather(plan, reviews, run_dir, why if plan.consolidating else None, log)
        write_record()

    total = ledger_total(budget.ledger)
    log(f"Done. {total.requests} requests, ${total.cost:.2f} (estimated from token counts).\n"
        f"Results: {run_dir}")
    emit({"type": "done", "run_dir": str(run_dir), "status": state["status"],
          "spent": total.cost, "stopped": budget.cancelled.is_set()})
    return run_dir


def _run_reviews(plan: Plan, keys: Keys, budget: Budget, log, progress: _Progress, save) -> None:
    pool = ThreadPoolExecutor(max_workers=max(1, int(plan.config["limits"]["parallel"])))
    # Start two-pass code checks first while preserving report order.
    first = sorted(plan.jobs, key=lambda j: j.cfg["input"] != "code")
    futures = {pool.submit(_run_job, job, plan, keys, budget, log, progress): job for job in first}
    failure = None
    try:
        for future in as_completed(futures):
            try:
                save(futures[future], future.result())
            except Exception as exc:  # save in-flight work after a failure
                budget.halt(f"a review couldn't be saved ({type(exc).__name__}: {exc})")
                failure = failure or exc
        if failure:
            raise failure
    except KeyboardInterrupt:
        budget.cancelled.set()
        log("\nStopping: no new requests will start. Waiting for the ones already running…")
        pool.shutdown(wait=True, cancel_futures=True)
        for future, job in futures.items():
            if future.done() and not future.cancelled() and not job.outcome.file:
                save(job, future.result())
            elif future.cancelled():
                failed(job.outcome, "not run: the run was stopped")
    finally:
        pool.shutdown(wait=True)
        plan.cleanup()


def bundle_parts(bundle: str, paper: Document | None, step: dict) -> list[dict]:
    """Replace the plain manuscript text with the original PDF or illustrated text when enabled."""
    if paper and paper.plain_text and step.get("include_images", True) and any(p["type"] != "text" for p in paper.parts):
        before, found, after = bundle.partition(paper.plain_text)
        if found:
            return [{"type": "text", "text": before}, *paper.parts, {"type": "text", "text": after}]
    return [{"type": "text", "text": bundle}]


def _consolidate(plan: Plan, keys: Keys, budget: Budget, log, progress: _Progress, emit, run_dir: Path,
                 reviews: list[Outcome]) -> dict:
    """Save the combined report, including completed reviews if consolidation fails."""
    c = plan.config["consolidator"]
    bundle, failure = None, None
    try:
        if not plan.consolidator_system:
            raise ValueError("the consolidator prompt wasn't prepared")
        bundle = build_bundle(plan.title, plan.paper.plain_text if plan.paper else None, reviews, plan.not_run)
        (run_dir / "inputs" / "consolidator.txt").write_text(bundle, encoding="utf-8")  # figures represented by labels
        _save_retry(run_dir, plan, c, reviews)
    except Exception as exc:
        failure = hide_token(f"{type(exc).__name__}: {exc}")
    return _omnireport(c, plan.consolidator_system, plan.consolidator_hash, plan.title, bundle, plan.paper, reviews,
                       keys, budget, plan.config["limits"], log, progress, emit, run_dir, failure)


def _omnireport(c: dict, system: str, prompt_hash: str | None, title: str, bundle: str | None, paper: Document | None,
                reviews: list[Outcome], keys: Keys, budget: Budget, limits: dict, log, progress: _Progress, emit,
                run_dir: Path, failure: str | None = None) -> dict:
    """Run the inconsistency check and save its report and metadata."""
    result = None
    try:
        if failure:
            raise RuntimeError(failure)
        with progress.step(c["label"], "consolidator"):
            result = call_model(c, system, bundle_parts(bundle, paper, c), keys=keys,
                                budget=budget, limits=limits, label=c["label"], log=log)
        text, meta = (None, None) if result.error else split_meta(result.text)
        error, incomplete = result.error or (None if text else "nothing but the meta block in its response"), result.incomplete_reason
        note = f"the {c['label'].lower()} failed ({error})" if error else None
        if text and incomplete:
            note = f"The inconsistency check may be incomplete ({incomplete})."
        elif text and (missing := missing_sections(text, system)):
            incomplete = f"missing sections: {', '.join(missing)}"
    except Exception as exc:
        text, meta = None, None
        error, incomplete = failure or hide_token(f"{type(exc).__name__}: {exc}"), None
        note = f"the {c['label'].lower()} couldn't run ({error})"
    markdown, console = build_document(title, reviews, text, meta, note)
    (run_dir / "omnireport.md").write_text(markdown, encoding="utf-8")
    usage = result.usage if result else Usage()
    complete = not error and not incomplete
    log(f"{'✓' if complete else '⚠️'} {c['label']} (estimated cost ${usage.cost:.2f})\n"
        + "\n".join(f"    {line}" for line in console.split("\n")) + "\n")
    emit({"type": "finished", "id": "consolidator", "ok": complete, "summary": console,
          "cost": usage.cost, "file": "omnireport.md", "spent": budget.spent})
    return {**model_fields(c["model"], result.model if result else None), "prompt_hash": prompt_hash,
            "error": error, "incomplete": incomplete, "usage": asdict(usage), "summary": console}


def _gather(plan: Plan, reviews: list[Outcome], run_dir: Path, why: str | None, log) -> str | None:
    """Assemble finished reviews without cross-checking and return the run summary."""
    if not any(r.file for r in reviews):
        return None
    try:
        markdown, console = build_document(plan.title, reviews, None, None, why, cross_checked=False)
        (run_dir / "omnireport.md").write_text(markdown, encoding="utf-8")
        return console
    except Exception as exc:
        log(f"⚠️ Couldn't write the OmniReport: {type(exc).__name__}: {exc}")
        return None


# Retrying an inconsistency check

RETRY_FILE = "omnireport-retry.json"  # retry metadata stored alongside consolidator.txt


def attachment_hashes(paper: Document) -> list[str]:
    return [hashlib.sha256(p["data"].encode("ascii")).hexdigest() for p in paper.parts if "data" in p]


def _save_retry(run_dir: Path, plan: Plan, step: dict, reviews: list[Outcome]) -> None:
    """Save inputs before consolidation so retries can reuse completed reviews."""
    request, paper = plan.request, plan.paper
    data = {
        "input_version": 2, "title": plan.title, "step": step, "system": plan.consolidator_system, "prompt_hash": plan.consolidator_hash,
        "paper": {"path": str(request.paper), "figures": [str(f) for f in request.extra_files], "alone": request.paper_alone,
                  "attachment_hashes": attachment_hashes(paper),
                  "had_figures": any(p["type"] != "text" for p in paper.parts)} if request.paper and paper else None,
        "reviews": [{"cfg": {k: r.cfg[k] for k in ("tag", "label", "item_label", "summary_style") if k in r.cfg},
                     "input_type": r.input_type, "doc_title": r.doc_title, "link": hide_token(r.link) if r.link else None,
                     "body": r.body, "meta": r.meta, "counts": r.counts, "error": r.error, "incomplete": r.incomplete,
                     "not_loaded": r.not_loaded}
                    for r in reviews],
    }
    (run_dir / "inputs" / RETRY_FILE).write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")


MAX_RETRIES = 3  # each retry gets a separate budget


def can_retry(run_dir: Path, record: dict, *, interrupted: bool = False) -> bool:
    """Check for retryable failure, saved input, and remaining attempts."""
    c = record.get("consolidator") or {}
    inputs = run_dir / "inputs"
    if record.get("status") == "running":
        # Only the app can confirm the worker has gone away. Preserve any finished report.
        eligible = interrupted and not (run_dir / "omnireport.md").exists()
    else:
        eligible = bool(c.get("error") or c.get("incomplete"))
    return (
        eligible
        and len(record.get("earlier_consolidators") or []) < MAX_RETRIES
        and (inputs / RETRY_FILE).is_file()
        and (inputs / "consolidator.txt").is_file()
    )


@dataclass
class Retry:
    run_dir: Path
    record: dict
    data: dict
    bundle: str
    paper: Document | None
    budget: Budget
    estimate: float
    typical: float
    note: str | None  # figures that couldn't be loaded again

    def to_dict(self) -> dict:
        step = self.data["step"]
        # The retry allowance is separate from the amount already spent.
        return {"label": step["label"], "provider": step["provider"], "model": step["model"],
                "estimate": self.estimate, "typical": self.typical, "limit": self.budget.max_cost,
                "allowance": self.budget.max_cost, "spent": (self.record.get("total") or {}).get("cost", 0),
                "uncertain": bool(self.record.get("uncertain")), "note": self.note}


def prepare_retry(run_dir: Path, prices: dict, cancelled: threading.Event | None = None, *, interrupted: bool = False) -> Retry:
    """Estimate a retry using saved inputs, model, and limits."""
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    if len(record.get("earlier_consolidators") or []) >= MAX_RETRIES:
        raise ValueError(f"This run's inconsistency check was already retried {MAX_RETRIES} times. Start a new review instead.")
    if not can_retry(run_dir, record, interrupted=interrupted):
        raise ValueError("This run's OmniReport can't be retried.")
    if record.get("status") == "running":
        record.update(status="partial", uncertain=True, consolidator={"error": "interrupted during the inconsistency check"})
        total = record.setdefault("total", {})
        total["cost"] = max(total.get("cost", 0), attempt_summary(run_dir)["spent"])
    data = json.loads((run_dir / "inputs" / RETRY_FILE).read_text(encoding="utf-8"))
    bundle = (run_dir / "inputs" / "consolidator.txt").read_text(encoding="utf-8")
    if "input_version" not in data:
        # Unversioned inputs may contain private links or unscreened repository content.
        linked = {r["input_type"] for r in data["reviews"]}
        if ("code" in linked or hide_token(bundle) != bundle or
                ("protocol" in linked and re.search(r"!\[\]\(https?://[^\s)]+\?[^\s)]+", bundle))):
            raise ValueError("This older run used inputs that may contain private material. Prepare a new review to preview what will be sent.")
    step, limits = data["step"], record["limits"]
    paper, note = None, None
    saved = data.get("paper")
    if saved and saved.get("had_figures") and step.get("include_images", True):
        try:
            paper = load_paper(saved["path"], [Path(f) for f in saved["figures"]], limits, alone=saved["alone"])
        except Exception:  # the saved bundle still contains the text
            paper = None
        if not paper or attachment_hashes(paper) != saved.get("attachment_hashes") or len(bundle_parts(bundle, paper, step)) == 1:
            paper = None
            note = "The paper's figures couldn't be loaded as they were, so the retry sends its text only."
    budget = Budget(limits, prices, cancelled)
    parts = bundle_parts(bundle, paper, step)
    estimate = budget.estimate_step(step, data["system"], parts)[0]
    typical = budget.estimate_step(step, data["system"], parts, typical=True)[0]
    return Retry(run_dir, record, data, bundle, paper, budget, estimate, typical, note)


def retry_omnireport(retry: Retry, keys: Keys, log=print, on_event=None) -> dict:
    """Retry in place and archive the failed report under a unique name."""
    run_dir, record, data, budget = retry.run_dir, retry.record, retry.data, retry.budget
    budget.on_event = on_event
    step = data["step"]
    if not getattr(keys, step["provider"], None):
        name = PROVIDER_NAMES.get(step["provider"], step["provider"])
        raise ValueError(f"No {name} API key. Add it in Settings, then retry.")
    emit = on_event or (lambda event: None)
    budget.output_dir = run_dir
    reviews = [Outcome(**r) for r in data["reviews"]]
    if retry.estimate > budget.max_cost:
        raise ValueError("The retry estimate exceeds the stop threshold.")
    old = run_dir / "omnireport.md"
    if old.is_file():
        old.replace(unique_path(run_dir / "omnireport-failed.md"))
    progress = _Progress(log, on_event=emit)
    try:
        result = _omnireport(step, data["system"], data.get("prompt_hash"), data["title"], retry.bundle, retry.paper,
                             reviews, keys, budget, record["limits"], log, progress, emit, run_dir)
    finally:
        progress.close()
    record["earlier_consolidators"] = [*record.get("earlier_consolidators", []), record["consolidator"]]
    record["consolidator"] = result
    if record.get("status") in ("done", "partial"):
        record["status"] = review_status({**record, "status": "done"})
    record["requests"] = [*record.get("requests", []), *budget.ledger]
    total = Usage(**record.get("total", {}))
    total.add(ledger_total(budget.ledger))
    record["total"] = asdict(total)
    write_json(run_dir / "run.json", record)
    emit({"type": "done", "run_dir": str(run_dir), "spent": total.cost})
    return result
