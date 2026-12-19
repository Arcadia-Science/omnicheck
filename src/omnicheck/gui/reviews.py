"""Review estimates, execution, retries, and saved reports."""

import shutil
import threading
import time
import uuid
from pathlib import Path

from ..config import PACKAGE_DIR, Keys, apply_settings, folder_date, read_record
from ..delivery import attempt_summary
from ..pipeline import Plan, Request, can_retry, execute, prepare, prepare_retry, retry_omnireport, review_status
from ..review import numbered
from .papers import Papers, Uploads, child_path
from .rendering import TASK_ITEM
from .settings import LIMIT_FIELDS, Settings
from .tasks import Task, TaskRunner

EXAMPLE = (PACKAGE_DIR / "example").resolve()


class Reviews:
    def __init__(self, folder: Path, settings: Settings, papers: Papers, uploads: Uploads, tasks: TaskRunner):
        self.folder = folder
        self.settings = settings
        self.papers = papers
        self.uploads = uploads
        self.tasks = tasks
        self.reviewing = False
        self.plans: dict[str, Plan] = {}
        self.review_lock = threading.RLock()  # serialize review edits and retries
        self.retrying: set[str] = set()  # read-only during a retry

    def clear_plans(self) -> None:
        for plan in self.plans.values():
            plan.cleanup()
        self.plans.clear()

    def build(self, form: dict) -> tuple[Request, dict, Keys]:
        paper = self.papers.path(form["paper"]) if form.get("paper") else None
        checks = form.get("checks") or []
        if not checks:
            raise ValueError("Pick at least one check.")
        config = self.settings.load()
        apply_settings(config, form["settings"])
        for key, value in (form.get("limits") or {}).items():
            if key not in LIMIT_FIELDS:
                continue
            label, minimum = LIMIT_FIELDS[key]
            if value is None or float(value) < minimum:
                raise ValueError(f"{label} must be at least {minimum}.")
            config["limits"][key] = float(value) if key == "max_cost_usd" else int(float(value))
        tags = [r["tag"] for r in config["reviewers"]]
        links, files = self.uploads.resolve_assets(form.get("assets") or {})
        request = Request(
            paper=paper,
            links=links,
            files=files,
            details={k: v.strip() for k, v in (form.get("notes") or {}).items() if v and v.strip()},
            only=[] if set(checks) >= set(tags) else checks,
            extra_files=self.papers.figure_paths(paper.name) if paper else [],
            paper_alone=True,
            out_dir=self.folder,
            consolidate=form.get("omnireport", True) is not False,
        )
        return request, config, self.settings.env.merged(**(form.get("keys") or {}))

    def estimate(self, form: dict) -> Task:
        def work(task: Task):
            self.clear_plans()  # only the latest plan can run
            request, config, keys = self.build(form)
            plan = prepare(request, config, keys, task.log, cancel=task.cancel)
            if task.cancel.is_set():
                plan.cleanup()
                raise ValueError("Stopped before the inputs were ready.")
            plan_id = uuid.uuid4().hex
            self.plans[plan_id] = plan
            task.emit({"type": "plan", "plan_id": plan_id, "plan": plan.to_dict()})

        return self.tasks.start(work)

    def preview_input(self, plan_id: str, selection: str) -> dict:
        plan = self.plans.get(plan_id)
        if not plan:
            raise ValueError("This estimate expired. Check inputs again.")
        if selection == "consolidator" and plan.consolidating:
            sources = [plan.paper.plain_text] if plan.paper else []
            sources.extend(dict.fromkeys(j.outcome.source_text for j in plan.jobs if j.outcome.link and j.outcome.source_text))
            sources.append("[Individual reviews will be added after the checks finish.]")
            return {"text": "\n\n".join(sources)}
        index = int(selection)
        if not 0 <= index < len(plan.jobs):
            raise ValueError("Select a check in this estimate.")
        job = plan.jobs[index]
        if job.outcome.error:
            raise ValueError("This input could not be loaded.")
        if job.context is not None:
            return {"text": job.context}
        parts = job.doc.parts
        text = "\n".join(part["text"] if part["type"] == "text" else
                         f"[PDF attachment: {part['pages']} pages]" if part["type"] == "document" else "[Figure attachment]"
                         for part in parts)
        return {"text": text}

    def run(self, plan_id: str, keys_override: dict) -> Task:
        if plan_id not in self.plans:
            raise ValueError("That estimate is out of date. Estimate again.")
        if self.plans[plan_id].problems:
            raise ValueError("Fix the problems in the plan first, then check again.")

        def work(task: Task):
            plan = self.plans[plan_id]
            # Reloading tabs replay events from the start.
            task.emit({"type": "run", "plan": plan.to_dict(), "started": time.time() * 1000})
            self.reviewing = True
            try:
                execute(plan, self.settings.env.merged(**(keys_override or {})), task.log, cancelled=task.cancel, on_event=task.emit)
            finally:
                self.reviewing = False
                self.plans.pop(plan_id, None)
                plan.cleanup()

        return self.tasks.start(work)

    def retry_estimate(self, name: str) -> dict:
        """Estimate a retry without making a model call."""
        if name == self._live_run():
            raise ValueError("This run is still going. Wait for it to finish.")
        return prepare_retry(self.run_dir(name), self.settings.load()["prices"], interrupted=True).to_dict()

    def retry(self, name: str, accepted: dict, keys_override: dict | None = None) -> Task:
        run_dir = self.run_dir(name, write=True)
        if name == self._live_run():
            raise ValueError("This run is still going. Wait for it to finish.")

        def work(task: Task):
            with self.review_lock:  # wait for pending edits before locking the report
                self.retrying.add(name)
            try:
                retry = prepare_retry(run_dir, self.settings.load()["prices"], task.cancel, interrupted=True)
                if retry.to_dict() != accepted:
                    raise ValueError("The retry inputs, cost, or previous spending changed. Check the estimate again.")
                retry_omnireport(retry, self.settings.env.merged(**(keys_override or {})), task.log, task.emit)
            finally:
                with self.review_lock:
                    self.retrying.discard(name)

        return self.tasks.start(work)

    # Past runs

    def _live_run(self) -> str | None:
        """Find the active review by its run record."""
        if not self.reviewing:
            return None
        return next((d.name for d in sorted(self.folder.iterdir(), reverse=True)
                     if read_record(d / "run.json").get("status") == "running"), None)

    @staticmethod
    def _progress(data: dict, folder: Path, live: str | None) -> dict:
        """A hard stop can leave paid attempts out of the last review checkpoint."""
        status = review_status(data)
        spent = (data.get("total") or {}).get("cost", 0)
        if status == "running" and folder.name != live:
            attempts = attempt_summary(folder)
            return {"status": "interrupted", "spent": max(spent, attempts["spent"]) or None,
                    "uncertain": True, "attempts": attempts["requests"]}
        return {"status": status, "spent": spent, "uncertain": bool(data.get("uncertain"))}

    def runs(self) -> list[dict]:
        out = []
        live = self._live_run()
        folders = sorted(self.folder.iterdir(), reverse=True) if self.folder.is_dir() else []
        for d in [*folders, EXAMPLE]:
            data = read_record(d / "run.json")
            if not data:
                continue
            reviews = data.get("reviews") or []
            finished = [r for r in reviews if r.get("ok")]
            out.append({
                "name": d.name, "title": data.get("title") or d.name,
                "date": folder_date(d.name),
                **self._progress(data, d, live),
                "reviews": len(finished), "failed": sum(1 for r in reviews if not r.get("ok")),
                "partial": sum(1 for r in reviews if r.get("ok") and r.get("incomplete")),
                "omnireport": (d / "omnireport.md").is_file(),
                "summary": (data.get("consolidator") or {}).get("summary") or data.get("summary") or "",
                # A single check without consolidation uses its own name.
                "check": reviews[0].get("label") if len(reviews) == 1 and not data.get("consolidator") else None,
                "example": d == EXAMPLE,
            })
        return out

    def run_files(self, name: str) -> dict:
        """Return report metadata and the files available in the reader."""
        root = self.run_dir(name)
        data = read_record(root / "run.json")
        report = None
        if (root / "omnireport.md").is_file():
            consolidator = data.get("consolidator") or {}
            report = {"path": "omnireport.md", "ok": not (consolidator.get("error") or consolidator.get("incomplete")),
                      "summary": (consolidator.get("summary") or "").split("\n")[0]}
        reviews = data.get("reviews") or []
        names = numbered([r["label"] for r in reviews])
        live = self._live_run()
        return {"report": report, "reviews": sum(1 for r in reviews if r.get("ok")),
                "unfinished": [name for r, name in zip(reviews, names, strict=True) if not r.get("file")],
                "retry": name != live and root != EXAMPLE and can_retry(root, data, interrupted=True),
                "title": data.get("title") or name, **self._progress(data, root, live),
                "error": data.get("error"), "example": root == EXAMPLE,
                "check": reviews[0].get("label") if len(reviews) == 1 and not data.get("consolidator") else None}

    def save_file(self, name: str, rel: str, text: str, expect: str | None = None) -> None:
        """Save if the file still matches expect. Keep the first copy in originals/."""
        with self.review_lock:
            self.run_dir(name, write=True)
            path = self.run_file(name, rel)
            if path.suffix != ".md":
                raise ValueError("Only reviews can be edited.")
            if name in self.retrying and path.parent == self.run_dir(name) and path.name.startswith("omnireport"):
                raise ValueError("The OmniReport is being written again. Wait for it to finish, then edit it.")
            if expect is not None and path.read_text(encoding="utf-8") != expect:
                raise ValueError("This file changed since you opened it, so your edits weren't saved. "
                                 "Copy them, open the file again, then make them again.")
            backup = self.run_dir(name) / "originals" / path.relative_to(self.run_dir(name))
            if not backup.exists():
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, backup)
            path.write_text(text.replace("\r\n", "\n"), encoding="utf-8")

    def toggle_task(self, name: str, rel: str, line: int, done: bool, expect: str) -> str:
        """Toggle a checkbox only if the line still matches expect."""
        with self.review_lock:
            lines = self.run_file(name, rel).read_text(encoding="utf-8").split("\n")
            task = TASK_ITEM.match(lines[line]) if 0 <= line < len(lines) and lines[line] == expect else None
            if not task:
                raise ValueError("This review changed since it was opened. Open it again, then tick the box.")
            lines[line] = f"{task.group(1)}[{'x' if done else ' '}] {lines[line][task.end():]}"
            self.save_file(name, rel, "\n".join(lines))
            return lines[line]

    def run_dir(self, name: str, write: bool = False) -> Path:
        """Resolve a run folder and reject writes to the bundled example."""
        if name == EXAMPLE.name and (EXAMPLE / "run.json").is_file():
            if write:
                raise ValueError("The example can't be changed.")
            return EXAMPLE
        path = child_path(self.folder, name)
        if not path or not path.is_dir():
            raise FileNotFoundError(name)
        return path

    def run_file(self, name: str, rel: str) -> Path:
        root = self.run_dir(name)
        path = (root / rel).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise FileNotFoundError(rel)
        return path
