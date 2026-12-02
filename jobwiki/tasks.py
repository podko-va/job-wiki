"""Background tasks for the web page, so it can show a progress bar.

A task runs in a thread. The pipeline log lines go into the task:
lines that start with "✓" or "✗" are finished steps (they move the bar).
The page asks GET /tasks/<id> every second.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field

from .applog import log


@dataclass
class Task:
    id: str
    slug: str
    kind: str              # research | generate
    total: int             # how many steps we expect
    done: int = 0
    status: str = "running"  # running | ok | error
    message: str = "Starting…"
    lines: list[str] = field(default_factory=list)
    error: str = ""
    event_id: int | None = None
    redirect: str = ""     # where to go when it is done
    usage: list = field(default_factory=list)  # the event's model calls (same list object)
    started: float = field(default_factory=time.monotonic)
    finished: float | None = None

    def on_log(self, message: str) -> None:
        self.lines.append(f"{time.strftime('%H:%M:%S')}  {message}")
        self.message = message.lstrip("✓✗ ").strip()
        if message.startswith(("✓", "✗")):
            self.done += 1
            self.total = max(self.total, self.done)  # more steps than we expected

    def as_dict(self) -> dict:
        end = self.finished or time.monotonic()
        if self.status == "ok":
            percent = 100
        else:
            percent = min(95, int(100 * self.done / max(self.total, 1)))
        return {
            "id": self.id, "slug": self.slug, "kind": self.kind, "status": self.status,
            "done": self.done, "total": self.total, "percent": percent,
            "message": self.message, "lines": self.lines[-30:], "error": self.error,
            "event_id": self.event_id, "redirect": self.redirect,
            "elapsed": round(end - self.started),
            "tokens_in": sum(c["input_tokens"] for c in self.usage),
            "tokens_out": sum(c["output_tokens"] for c in self.usage),
            "calls": len(self.usage),
        }


class TaskManager:
    def __init__(self, background: bool = True):
        self.tasks: dict[str, Task] = {}
        self.lock = threading.Lock()
        self.background = background  # False runs the work right away (tests)

    def running_for(self, slug: str) -> Task | None:
        with self.lock:
            return next((t for t in self.tasks.values() if t.slug == slug and t.status == "running"), None)

    def get(self, task_id: str) -> Task | None:
        return self.tasks.get(task_id)

    def start(self, slug: str, kind: str, total: int, work) -> Task:
        """work(task) does the job and returns the redirect URL."""
        task = Task(id=uuid.uuid4().hex[:12], slug=slug, kind=kind, total=max(total, 1))
        with self.lock:
            self.tasks[task.id] = task

        def run():
            log.info(f"task {task.id}: {kind} for {slug} started ({total} steps)")
            try:
                task.redirect = work(task)
                task.status = "ok"
                task.message = "Done"
            except Exception as e:
                task.status = "error"
                task.error = f"{type(e).__name__}: {e}"
                task.message = "Failed"
                log.error(f"task {task.id}: {kind} for {slug} FAILED: {task.error}")
            finally:
                task.finished = time.monotonic()
                log.info(f"task {task.id}: {kind} for {slug} {task.status} in {task.as_dict()['elapsed']}s")

        if self.background:
            threading.Thread(target=run, daemon=True, name=f"task-{task.id}").start()
        else:
            run()
        return task
