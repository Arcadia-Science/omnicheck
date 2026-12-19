"""Serialize model work and retain progress for reconnecting tabs."""

import threading
import uuid
from collections.abc import Callable

from ..sources import hide_token
from .desktop import stay_awake

MAX_TASKS = 20  # completed tasks available for polling


class Task:
    """Background work with a polled event log."""

    def __init__(self):
        self.id = uuid.uuid4().hex
        self.events: list[dict] = []
        self.done = False
        self.cancel = threading.Event()
        self.lock = threading.Lock()

    def emit(self, event: dict) -> None:
        with self.lock:
            if event["type"] == "unsaved":
                event = {**event, "id": f"{self.id}-{len(self.events)}"}
            self.events.append(event)

    def log(self, text: str) -> None:
        self.emit({"type": "log", "text": text})

    def since(self, after: int) -> tuple[list[dict], bool]:
        with self.lock:
            return self.events[after:], self.done


class TaskRunner:
    def __init__(self):
        self._tasks: dict[str, Task] = {}
        self.busy = threading.Lock()
        self.closing = False

    def active_id(self) -> str | None:
        return next((t.id for t in list(self._tasks.values()) if not t.done), None)

    def unsaved(self) -> list[dict]:
        """Reoffer in-memory replies if the browser disconnected during a save failure."""
        return [event for task in list(self._tasks.values()) for event in task.since(0)[0] if event["type"] == "unsaved"]

    def events(self, task_id: str, after: int) -> dict:
        events, done = self._tasks[task_id].since(after)
        return {"events": events, "done": done}

    def stop(self, task_id: str) -> None:
        task = self._tasks.get(task_id)
        if task:
            task.cancel.set()

    def start(self, work: Callable[[Task], None]) -> Task:
        """Start a background task under the busy lock."""
        if not self.busy.acquire(blocking=False):
            raise RuntimeError("Something is already running. Wait for it to finish, or stop it.")
        if self.closing:
            self.busy.release()
            raise RuntimeError("OmniCheck is quitting. No new requests will start.")
        task = Task()
        self._tasks[task.id] = task
        for old in list(self._tasks)[:-MAX_TASKS]:
            self._tasks.pop(old, None)

        def run():
            try:
                with stay_awake():
                    if self.closing:
                        task.cancel.set()
                    work(task)
            except Exception as exc:
                task.emit({"type": "error", "message": hide_token(str(exc))})
            finally:
                task.done = True
                self.busy.release()

        threading.Thread(target=run, daemon=False).start()
        return task

    def request_quit(self) -> None:
        """Cancel queued work and prevent new tasks from starting."""
        self.closing = True
        for task in list(self._tasks.values()):
            task.cancel.set()

    def wait(self) -> None:
        with self.busy:
            pass
