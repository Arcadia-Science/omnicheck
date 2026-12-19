"""Coordinate the local web app, drafts, manuscript tools, and transcription."""

import secrets
import shutil
import threading
from datetime import datetime
from pathlib import Path

from .. import draft as drafting
from .. import tools, transcribe, updates
from ..config import EFFORTS, PROVIDERS, Keys, home, settings_rows, step_row
from ..llm import PROVIDER_NAMES, BudgetExceeded
from .desktop import shortcut_path
from .papers import UPLOAD_LIMITS, Papers, Uploads, child_path
from .reviews import Reviews
from .settings import LIMIT_FIELDS, Settings
from .tasks import Task, TaskRunner

MAX_OPEN_DRAFTS = 3  # includes slide data


def _need_key(keys: Keys, provider: str) -> None:
    if not getattr(keys, provider):
        raise ValueError(f"Add your {PROVIDER_NAMES.get(provider, provider)} API key under Settings.")


class App:
    def __init__(self, config_path: str | None, out_root: Path):
        self.token = secrets.token_urlsafe(24)
        self.out_root = out_root
        self.settings = Settings(config_path)
        self.tasks = TaskRunner()
        self.papers = Papers(out_root / "papers")
        self.uploads = Uploads()
        self.reviews = Reviews(out_root / "reviews", self.settings, self.papers, self.uploads, self.tasks)
        self.drafts_dir = out_root / "drafts"
        self.transcripts_dir = out_root / "transcripts"
        self.drafts: dict[str, drafting.Draft] = {}  # most recently opened last
        self.drafts_lock = threading.Lock()  # shared by request and worker threads
        self.job: dict = {"state": "idle"}  # transcription
        self.job_cancel = threading.Event()
        self.update = {"state": "checking", "current": updates.installed_version()}

    def state(self) -> dict:
        """Return the settings and limits used by the browser."""
        base = self.settings.load()
        draft_step = base["drafting"]
        shortcut = shortcut_path()
        return {
            **self.settings.key_state(),
            "active_task": self.tasks.active_id(),
            "unsaved": self.tasks.unsaved(),
            "shortcut": {"supported": shortcut is not None, "added": bool(shortcut and shortcut.exists())},
            "drafting": {
                "model": step_row("drafting", draft_step),
                "limit": draft_step["max_cost_usd"],
                "min_transcript": drafting.MIN_TRANSCRIPT_CHARS,
                "max_transcript": drafting.MAX_TRANSCRIPT_CHARS,
                "max_note": drafting.MAX_NOTE_CHARS,
            },
            "transcribe": {"models": transcribe.MODELS, "glossary": transcribe.default_glossary(), "installed": transcribe.available()},
            "upload_limits": UPLOAD_LIMITS,
            "storage": str(home().expanduser().resolve() if self.out_root.is_relative_to(home().expanduser().resolve()) else self.out_root),
            "tools": [{"id": t, "label": base["tools"][t]["label"], "description": base["tools"][t]["description"],
                       "prompt": base["tools"][t]["prompt"],
                       "model": step_row(t, base["tools"][t]), "limit": base["tools"][t]["max_cost_usd"],
                       "fields": [{"key": k, "label": label, "help": help_text, "kind": kind, "required": blank is None}
                                  for k, label, help_text, kind, blank in tools.FIELDS[t]]}
                      for t in tools.tool_ids(base)],
            "checks": [{"tag": r["tag"], "label": r["label"], "input": r["input"],
                        "description": r.get("description", "")} for r in base["reviewers"]],
            "settings": {"rows": settings_rows(base), "efforts": list(EFFORTS),
                         "providers": list(PROVIDERS), "presets": self.settings.presets(base)},
            "limits": {k: {"label": label, "min": minimum, "value": base["limits"][k]}
                       for k, (label, minimum) in LIMIT_FIELDS.items()},
            "prices": self.settings.price_state(base["prices"]),
        }

    def request_quit(self) -> None:
        self.tasks.request_quit()
        self.job_cancel.set()

    def close(self) -> None:
        """Let in-flight paid requests finish and save before removing inputs."""
        self.request_quit()
        self.tasks.wait()
        self.reviews.clear_plans()
        self.uploads.close()

    def check_update(self) -> None:
        self.update = updates.status(updates.fetch(), self.update["current"])

    # Drafts

    def draft_estimate(self, form: dict) -> dict:
        return drafting.prepare(form, self.settings.load(), self.uploads.files, self.drafts_dir)[1]

    def draft_generate(self, form: dict) -> Task:
        config = self.settings.load()
        draft, plan = drafting.prepare(form, config, self.uploads.files, self.drafts_dir)
        keys = self.settings.env.merged(**(form.get("keys") or {}))
        _need_key(keys, draft.step["provider"])

        def work(task: Task):
            draft.budget.on_event = task.emit
            try:
                warnings = drafting.generate(draft, plan, keys, config["limits"], task.log, task.cancel)
            except Exception as e:
                drafting.save_failed(draft, str(e))
                raise
            drafting.save(draft, form["transcript"], warnings)
            with self.drafts_lock:
                self.drafts[draft.id] = draft
            task.emit({"type": "draft", "result": drafting.result(draft, warnings)})

        return self.tasks.start(work)

    def draft_dir(self, name: str) -> Path:
        path = child_path(self.drafts_dir, name)
        if not path or not path.is_dir():
            raise FileNotFoundError(name)
        return path

    def draft(self, name: str) -> drafting.Draft:
        with self.drafts_lock:
            draft = self.drafts.pop(name, None) or drafting.load(self.draft_dir(name), self.settings.load())
            self.drafts[name] = draft
            if not self.tasks.busy.locked():  # pin drafts during edits to avoid reloading stale versions
                for old in list(self.drafts)[:-MAX_OPEN_DRAFTS]:
                    del self.drafts[old]
        return draft

    def draft_open(self, name: str) -> dict:
        try:
            return drafting.result(self.draft(name))
        except (drafting.DraftError, BudgetExceeded) as e:
            folder = self.draft_dir(name)
            saved = drafting.versions(folder)
            if not saved:
                return drafting.recovered(folder)
            n = saved[-1]
            latest = drafting.version(folder, n)
            return {**latest, "draft_id": name, "title": drafting.title(latest["draft"]), "versions": n,
                    "folder": str(folder), "editable": False, "warnings": [str(e), *latest["warnings"]]}

    def draft_edit(self, form: dict) -> Task:
        try:
            draft = self.draft(form.get("draft_id") or "")
        except FileNotFoundError:
            raise ValueError("Couldn't find this draft's folder. Start a new draft to keep editing.") from None
        limit = drafting.parse_limit(form.get("limit"))
        keys = self.settings.env.merged(**(form.get("keys") or {}))
        config = self.settings.load()

        def work(task: Task):
            draft.budget.max_cost = limit
            draft.budget.on_event = task.emit
            try:
                warnings = drafting.edit(draft, form.get("request") or "", keys, config["limits"], task.log, task.cancel)
            except BaseException:
                drafting.save_accounting(draft)  # record the cost even if the edit failed
                raise
            drafting.save(draft, warnings=warnings)
            task.emit({"type": "draft", "result": drafting.result(draft, warnings)})

        return self.tasks.start(work)

    def tool_job(self, form: dict) -> tuple[tools.Job, dict, dict]:
        path = self.papers.path(form.get("paper") or "")
        config = self.settings.load()
        document = self.papers.load(path, config["limits"])
        job, plan = tools.prepare(form.get("tool") or "", form, config, document, self.out_root, path.name)
        return job, plan, config

    def tool_run(self, form: dict) -> Task:
        job, plan, config = self.tool_job(form)
        keys = self.settings.env.merged(**(form.get("keys") or {}))
        _need_key(keys, job.step["provider"])

        def work(task: Task):
            job.budget.on_event = task.emit
            task.emit({"type": "tool", "result": tools.run(job, plan, keys, config["limits"], task.log, task.cancel)})

        return self.tasks.start(work)

    def transcripts(self) -> list[dict]:
        files = sorted(self.transcripts_dir.glob("*.txt"), reverse=True) if self.transcripts_dir.is_dir() else []
        return [{"name": p.name, "date": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                 "chars": p.stat().st_size} for p in files]

    def transcript(self, name: str) -> dict:
        path = child_path(self.transcripts_dir, name)
        if not path or not path.is_file():
            raise FileNotFoundError(name)
        return {"text": path.read_text(encoding="utf-8").strip(), "file": str(path)}

    # Transcription runs independently of the model task lock.

    def transcribe_start(self, upload: str, model: str, terms: str) -> dict:
        if self.tasks.closing:
            raise ValueError("OmniCheck is quitting. No new transcriptions will start.")
        if self.job["state"] == "running":
            raise ValueError("A recording is already being transcribed. Wait for it to finish, or stop it.")
        if not transcribe.available():
            raise ValueError("Transcription isn't installed. See the top of this page to add it.")
        if model not in transcribe.MODELS:
            raise ValueError("Choose a transcription model.")
        path = self.uploads.files.pop(upload, None)
        if not path:
            raise ValueError("That upload expired. Add the recording again.")
        job = self.job = {"state": "running", "name": path.name, "progress": None, "started": datetime.now().timestamp()}
        self.job_cancel.clear()

        def work():
            try:
                text = transcribe.transcribe(path, model, terms, lambda f: job.update(progress=f), self.job_cancel)
                out = self.transcripts_dir / f"{datetime.now():%Y-%m-%d_%H%M%S}_{path.stem}.txt"
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(text + "\n", encoding="utf-8")
                job.update(state="done", text=text, file=str(out))
            except InterruptedError:
                job.update(state="stopped")
            except Exception as e:
                hint = "Is it an audio or video file?"
                if not transcribe.model_ready(model):
                    hint = "The first run downloads the speech model, which needs an internet connection."
                job.update(state="error", error=f"Couldn't transcribe {path.name}. {hint} ({type(e).__name__}: {e})")
            finally:
                shutil.rmtree(path.parent, ignore_errors=True)  # release large recordings promptly

        threading.Thread(target=work, daemon=True).start()
        return dict(job)
