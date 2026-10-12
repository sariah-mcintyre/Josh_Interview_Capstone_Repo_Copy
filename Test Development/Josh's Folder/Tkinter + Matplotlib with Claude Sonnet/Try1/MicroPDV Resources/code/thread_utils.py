"""Threading building blocks.

Thread map of the application (the GUI never touches hardware directly):

    main thread           Tk mainloop. Reads the newest data from LatestValue holders and
                          drains controller events on a short ``after`` timer.
    <driver>-poll         One PollingWorker per driver (motor positions, camera frames,
                          PDV feed). Each publishes into its own LatestValue.
    hardware-commands     One CommandWorker that runs moves and long routines (center,
                          align, test connections) one at a time, so hardware access is
                          serialised and the GUI never blocks.
"""
from __future__ import annotations

import queue
import threading
import time
from typing import Any, Callable


class LatestValue:
    """Thread-safe "newest value wins" holder with a version counter."""

    def __init__(self, initial: Any = None):
        self._lock = threading.Lock()
        self._value = initial
        self._version = 0

    def set(self, value: Any) -> None:
        with self._lock:
            self._value = value
            self._version += 1

    def get(self) -> Any:
        with self._lock:
            return self._value

    def snapshot(self) -> tuple[Any, int]:
        """Return (value, version); the version changes every time a new value is published."""
        with self._lock:
            return self._value, self._version


class PollingWorker:
    """Calls ``poll_fn`` at ``rate_hz`` on its own daemon thread and publishes into ``sink``."""

    def __init__(self, name: str, poll_fn: Callable[[], Any], rate_hz: float, sink: LatestValue, reporter):
        self.name = name
        self._poll_fn = poll_fn
        self._period = 1.0 / max(float(rate_hz), 0.1)
        self._sink = sink
        self._reporter = reporter
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name=self.name, daemon=True)
        self._thread.start()
        self._reporter.report(f"Thread '{self.name}' started ({1.0 / self._period:g} Hz)", "THREAD")

    def stop(self, timeout: float = 1.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._reporter.report(f"Thread '{self.name}' stopped", "THREAD")
            self._thread = None

    def _run(self) -> None:
        failing = False
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                self._sink.set(self._poll_fn())
                if failing:
                    self._reporter.always(f"Polling '{self.name}' recovered", "THREAD")
                    failing = False
            except Exception as exc:  # keep polling; report only the first failure of a streak
                if not failing:
                    self._reporter.error(f"Polling '{self.name}' failed: {exc}", "THREAD")
                    failing = True
            self._stop.wait(max(0.0, self._period - (time.monotonic() - started)))


class CommandWorker:
    """Runs submitted callables one at a time on a single background thread."""

    def __init__(self, name: str, reporter):
        self.name = name
        self.cancel = threading.Event()
        self._reporter = reporter
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._accepting = False

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self.cancel.clear()
        self._accepting = True
        self._thread = threading.Thread(target=self._run, name=self.name, daemon=True)
        self._thread.start()
        self._reporter.report(f"Thread '{self.name}' started", "THREAD")

    def submit(self, fn: Callable, *args, label: str = "") -> bool:
        """Queue a job. Returns False when the worker is not accepting jobs."""
        if not self._accepting:
            return False
        self._jobs.put((fn, args, label or getattr(fn, "__name__", "job")))
        return True

    def stop(self, timeout: float = 3.0) -> None:
        """Cancel the running job, discard queued jobs and join the thread."""
        self._accepting = False
        self.cancel.set()
        while True:
            try:
                self._jobs.get_nowait()
            except queue.Empty:
                break
        if self._thread is not None:
            self._jobs.put(None)
            self._thread.join(timeout)
            self._reporter.report(f"Thread '{self.name}' stopped", "THREAD")
            self._thread = None

    def _run(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            fn, args, label = job
            try:
                fn(*args)
            except Exception as exc:
                self._reporter.error(f"Command '{label}' failed: {exc}", "THREAD")


def sleep_cancellable(seconds: float, cancel_event: threading.Event | None) -> bool:
    """Sleep for ``seconds`` (placeholder 'work'). Returns False if cancelled early."""
    if cancel_event is None:
        time.sleep(max(seconds, 0.0))
        return True
    return not cancel_event.wait(max(seconds, 0.0))
