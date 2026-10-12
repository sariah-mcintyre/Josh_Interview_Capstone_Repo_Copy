"""Terminal feedback used by every placeholder function.

One TerminalReporter is created by the executable and handed to the GUI,
controller, drivers and processes. The "Verbose Terminal" checkbox simply flips
``reporter.enabled``; errors and status lines marked ``always`` are never muted.
"""
from __future__ import annotations

import sys
import threading
import time


class TerminalReporter:
    """Thread-safe, switchable terminal logger."""

    def __init__(self, enabled: bool = True, stream=None):
        self._enabled = bool(enabled)
        self._stream = stream
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = bool(value)

    def report(self, message: str, source: str = "APP") -> None:
        """Verbose feedback: printed only while the verbose terminal is on."""
        if self._enabled:
            self._emit(message, source, sys.stdout if self._stream is None else self._stream)

    def always(self, message: str, source: str = "APP") -> None:
        """Status feedback that is printed even when verbose is off."""
        self._emit(message, source, sys.stdout if self._stream is None else self._stream)

    def error(self, message: str, source: str = "APP") -> None:
        """Error feedback: always printed, on stderr."""
        self._emit(f"ERROR: {message}", source, sys.stderr if self._stream is None else self._stream)

    def _emit(self, message: str, source: str, stream) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] [{source:<10}] {message}"
        with self._lock:
            try:
                print(line, file=stream, flush=True)
            except UnicodeEncodeError:
                encoding = getattr(stream, "encoding", None) or "ascii"
                print(line.encode(encoding, "replace").decode(encoding), file=stream, flush=True)
            except (OSError, ValueError):
                pass  # closed or detached console: never let logging crash the app
