"""thread_utils.py (tu) - the Qt thread helpers that give the app its threading structure.

Threads used by the application (all created by app_controller.py):
    GUI (main) thread  - Qt event loop, widgets, pyqtgraph drawing. Never blocks.
    CameraPoll         - PollingThread: grabs camera frames.
    MotionPoll         - PollingThread: reads stage positions from the motor controllers.
    PDVPoll            - PollingThread: reads the PDV power feed (third party software).
    MotionCommands     - JobWorker: executes slider / jog moves one after another.
    LongTasks          - JobWorker: connect, test connections, center, align.

Threads never touch widgets. Results travel back to the GUI thread through Qt signals.
"""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal


def simulate_work(seconds: float) -> None:
    """Stand-in for a long running hardware or algorithm step inside placeholders."""
    if seconds > 0:
        time.sleep(seconds)


class PollingThread(QThread):
    """Calls `poll_fn` every `interval_ms` and emits whatever it returns (None is skipped)."""

    data_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, name: str, poll_fn: Callable[[], Any], interval_ms: int, parent=None):
        super().__init__(parent)
        self.setObjectName(name)
        self._poll_fn = poll_fn
        self._interval_s = max(int(interval_ms), 1) / 1000.0
        self._stop_event = threading.Event()

    def start(self, *args) -> None:
        self._stop_event.clear()
        super().start(*args)

    def run(self) -> None:
        last_error = None
        while not self._stop_event.is_set():
            try:
                result = self._poll_fn()
            except Exception as exc:  # keep polling; report each new error only once
                message = f"{self.objectName()}: {type(exc).__name__}: {exc}"
                if message != last_error:
                    self.failed.emit(message)
                    last_error = message
            else:
                last_error = None
                if result is not None:
                    self.data_ready.emit(result)
            self._stop_event.wait(self._interval_s)

    def stop(self, timeout_ms: int = 3000) -> bool:
        self._stop_event.set()
        return self.wait(timeout_ms)


@dataclass
class Job:
    label: str
    fn: Callable[..., Any]
    args: tuple = ()
    kwargs: dict = field(default_factory=dict)
    tag: Any = None
    result: Any = None
    error: str | None = None


class JobWorker(QThread):
    """Runs submitted jobs strictly one after another on its own thread."""

    job_finished = Signal(object)
    job_failed = Signal(object)

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.setObjectName(name)
        self._jobs: queue.Queue = queue.Queue()

    def submit(self, label: str, fn: Callable[..., Any], *args, tag: Any = None, **kwargs) -> None:
        self._jobs.put(Job(label, fn, args, kwargs, tag))

    def run(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                break
            try:
                job.result = job.fn(*job.args, **job.kwargs)
            except Exception as exc:
                job.error = f"{type(exc).__name__}: {exc}"
                self.job_failed.emit(job)
            else:
                self.job_finished.emit(job)

    def stop(self, timeout_ms: int = 3000) -> bool:
        """Drop queued jobs, let the running job finish, then end the thread."""
        try:
            while True:
                self._jobs.get_nowait()
        except queue.Empty:
            pass
        if self.isRunning():
            self._jobs.put(None)
        return self.wait(timeout_ms)
