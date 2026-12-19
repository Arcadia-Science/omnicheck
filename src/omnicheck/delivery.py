"""Save API responses before parsing or further model calls."""

import json
import os
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path


FSYNC_EVERY = 1.0  # seconds between forced disk writes while text streams in


def durable_write(path: Path, text: str) -> None:
    """Replace a file only after the new contents have reached the filesystem."""
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    for attempt in range(5):
        try:
            tmp.replace(path)
            return
        except PermissionError:  # Windows can block replacement while a reader has the file open
            if attempt == 4:
                raise
            time.sleep(0.1)


def write_json(path: Path, data: dict) -> None:
    durable_write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


class Capture:
    """Capture one request in memory and optionally on disk. Open files before sending."""

    def __init__(self, folder: Path | None, label: str, model: str, estimate: float, on_save_error=None):
        self.label, self.model, self.estimate = label, model, estimate
        self.on_save_error = on_save_error
        self.start(folder)

    def start(self, folder: Path | None) -> None:
        self.fragments: list[str] = []
        self.save_error: str | None = None
        self.synced = 0.0
        self.path: Path | None = None
        self.record = {"step": self.label, "model": self.model, "estimated_cost": self.estimate, "status": "prepared", "attempted": False}
        self.header = f"# API response: {self.label}\n\n> Original API output; it may be incomplete or unprocessed.\n\n"
        if folder is not None:
            root = folder / "responses"
            root.mkdir(parents=True, exist_ok=True)
            self.path = root / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{uuid.uuid4().hex}.md"
            durable_write(self.path, self.header)
            self._record()

    @property
    def text(self) -> str:
        return "".join(self.fragments)

    def _record(self) -> None:
        if self.path:
            durable_write(self.path.with_suffix(".json"), json.dumps(self.record, indent=2) + "\n")

    @contextmanager
    def _stream_write(self):
        """A failed checkpoint must never abort an in-flight response."""
        try:
            yield
        except OSError as exc:
            if self.save_error is None:
                self.save_error = f"couldn't save a response checkpoint: {exc}"
                if self.on_save_error:
                    self.on_save_error(self.save_error)

    def delta(self, text: str) -> None:
        """Flush each chunk and sync to disk periodically until finish()."""
        self.fragments.append(text)  # retain it even if saving fails
        if self.path and not self.save_error:
            with self._stream_write(), self.path.open("a", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                if time.monotonic() - self.synced >= FSYNC_EVERY:
                    os.fsync(f.fileno())
                    self.synced = time.monotonic()

    def sent(self) -> None:
        self.record.update(status="sending", attempted=True)
        self._record()

    def identify(self, response_id: str, request_id: str | None = None) -> None:
        self.record["response_id"] = response_id
        if request_id:
            self.record["request_id"] = request_id
        with self._stream_write():
            self._record()

    def response(self, response) -> None:
        """Save response output and IDs before parsing. Exclude credentials and echoed inputs."""
        if self.path and hasattr(response, "model_dump"):
            data = response.model_dump(mode="json", include={
                "id", "model", "status", "output", "content", "usage", "error",
                "incomplete_details", "stop_reason", "stop_details",
            })
            with self._stream_write():
                durable_write(self.path.with_suffix(".response.json"), json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        self.record["response_id"] = getattr(response, "id", None)
        with self._stream_write():
            self._record()

    def finish(self, text: str, *, error: str | None = None, incomplete: str | None = None, cost: float) -> None:
        if self.path:
            # The final text can include citations or a refusal absent from the stream.
            durable_write(self.path, self.header + (text or self.text))
        self.record.update(status="failed" if error else "partial" if incomplete else "received",
                           error=error, incomplete=incomplete, estimated_cost=cost)
        self._record()


def responses(folder: Path) -> list[Path]:
    """List nonempty response files, including interrupted streams."""
    return [p for p in sorted((folder / "responses").glob("*.md"))
            if p.read_text(encoding="utf-8").partition("\n\n> Original API output; it may be incomplete or unprocessed.\n\n")[2].strip()]


def recovered_text(folder: Path) -> str:
    return "\n\n---\n\n".join(p.read_text(encoding="utf-8") for p in responses(folder))


def attempt_summary(folder: Path) -> dict:
    """Recovery information when a run has no formatted output or final record."""
    rows = []
    for path in sorted((folder / "responses").glob("*.json")):
        if path.name.endswith(".response.json"):
            continue
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
            if row.get("attempted"):
                rows.append(row)
        except (OSError, ValueError):
            continue
    return {"requests": len(rows), "spent": sum(r["estimated_cost"] for r in rows),
            "model": ", ".join(dict.fromkeys(r["model"] for r in rows)),
            "error": next((r["error"] for r in reversed(rows) if r.get("error")), "")}


def unfinished(folder: Path, error: str | None = None) -> dict | None:
    """Recover text, estimated cost, and warnings for an unfinished run."""
    text = recovered_text(folder)
    summary = attempt_summary(folder)
    if not text and not summary["requests"] and not error:
        return None
    return {"text": text, "spent": summary["spent"], "model": summary["model"],
            "warnings": [error or summary["error"] or "The run did not finish.",
                         "Received text may be incomplete." if text else "No answer was received. Check provider usage before retrying."]}


def accounting(folder: Path) -> tuple[float, int]:
    """Conservative spending and request counts, even after an interrupted save."""
    summary = attempt_summary(folder)
    return summary["spent"], summary["requests"]
