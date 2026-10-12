"""Thread building blocks: a polling worker for real-time feeds and a FIFO command worker for actions."""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from PyQt6.QtCore import QThread, pyqtSignal


class CancelToken:
    """Lets long-running routines (centering, optimization) be abandoned quickly."""

    def __init__(self) -> None:
        self._event = threading.Event()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()

    def reset(self) -> None:
        self._event.clear()

    def sleep(self, seconds: float) -> bool:
        """Sleep for up to ``seconds``; returns True if cancelled in the meantime."""
        return self._event.wait(seconds)


class PollWorker(QThread):
    """Calls ``poll_fn`` every ``interval_ms`` on its own thread and emits whatever it returns (None is skipped)."""

    reading = pyqtSignal(object)
    poll_failed = pyqtSignal(str)

    SLICE_MS = 25

    def __init__(self, name: str, poll_fn: Callable[[], Any], interval_ms: int, parent=None):
        super().__init__(parent)
        self.setObjectName(name)
        self.name = name
        self.interval_ms = int(interval_ms)
        self._poll_fn = poll_fn

    def run(self) -> None:
        last_error = None
        while not self.isInterruptionRequested():
            started = time.monotonic()
            try:
                value = self._poll_fn()
            except Exception as exc:
                message = f"{type(exc).__name__}: {exc}"
                if message != last_error:
                    self.poll_failed.emit(f"{self.name}: {message}")
                last_error = message
            else:
                last_error = None
                if value is not None:
                    self.reading.emit(value)
            remaining = self.interval_ms - (time.monotonic() - started) * 1000
            while remaining > 0 and not self.isInterruptionRequested():
                step = min(self.SLICE_MS, remaining)
                self.msleep(max(1, int(step)))
                remaining -= step

    def stop(self, timeout_ms: int = 3000) -> bool:
        self.requestInterruption()
        return self.wait(timeout_ms)


@dataclass
class _Command:
    name: str
    func: Callable[..., Any]
    args: tuple = ()
    kwargs: dict = field(default_factory=dict)
    key: str | None = None


class CommandWorker(QThread):
    """Runs submitted commands one at a time, in order, off the GUI thread.

    A pending command submitted with the same ``key`` is replaced instead of queued twice,
    so dragging a slider only ever sends the latest target to the hardware.
    """

    command_started = pyqtSignal(str)
    command_finished = pyqtSignal(str, object)
    command_failed = pyqtSignal(str, str)

    IDLE_WAKE_S = 0.2

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("command-worker")
        self._condition = threading.Condition()
        self._pending: deque[_Command] = deque()
        self._running = False

    def submit(self, name: str, func: Callable[..., Any], *args, key: str | None = None, **kwargs) -> None:
        with self._condition:
            if key is not None:
                for queued in self._pending:
                    if queued.key == key:
                        queued.name, queued.func, queued.args, queued.kwargs = name, func, args, kwargs
                        return
            self._pending.append(_Command(name, func, args, kwargs, key))
            self._condition.notify()

    def run(self) -> None:
        while True:
            with self._condition:
                while not self._pending and not self.isInterruptionRequested():
                    self._condition.wait(self.IDLE_WAKE_S)
                if self.isInterruptionRequested():
                    return
                command = self._pending.popleft()
                self._running = True
            self.command_started.emit(command.name)
            try:
                result = command.func(*command.args, **command.kwargs)
            except Exception as exc:
                self.command_failed.emit(command.name, f"{type(exc).__name__}: {exc}")
            else:
                self.command_finished.emit(command.name, result)
            finally:
                with self._condition:
                    self._running = False
                    self._condition.notify_all()

    def wait_idle(self, timeout_s: float = 5.0) -> bool:
        """Block until the queue is empty and nothing is running (mainly for tests)."""
        with self._condition:
            return self._condition.wait_for(lambda: not self._pending and not self._running, timeout_s)

    def stop(self, timeout_ms: int = 3000) -> bool:
        self.requestInterruption()
        with self._condition:
            self._pending.clear()
            self._condition.notify_all()
        return self.wait(timeout_ms)
