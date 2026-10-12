"""logging_utils.py (lu) - the terminal feedback used by every placeholder.

One shared VerboseLogger is created by the executable and handed to every module.
The "Verbose Terminal" check boxes in the GUI simply flip `enabled`; warnings and
errors always print so real problems are never hidden.
"""
from __future__ import annotations

import sys
import threading
import time


class VerboseLogger:
    def __init__(self, enabled: bool = True, log_polling: bool = False,
                 time_format: str = "%H:%M:%S", stream=None):
        self.enabled = enabled
        self.log_polling = log_polling
        self.time_format = time_format
        self._stream = stream
        self._lock = threading.Lock()

    @classmethod
    def from_settings(cls, settings) -> "VerboseLogger":
        return cls(
            enabled=settings.get("process.verbose_default"),
            log_polling=settings.get("process.log_polling"),
            time_format=settings.get("process.log_time_format"),
        )

    def info(self, category: str, message: str) -> None:
        """A user-level event, e.g. info('GUI', 'Jog pressed: X +10 microns')."""
        self._emit(category.upper(), message, force=False)

    def placeholder(self, location: str, message: str) -> None:
        """A placeholder function firing, e.g. 'Translating X by +10 microns'."""
        self._emit("PLACEHOLDER", f"{location}: {message}", force=False)

    def poll(self, location: str, message: str) -> None:
        """Real-time polling chatter; only printed when process.log_polling is true."""
        if self.log_polling:
            self._emit("POLL", f"{location}: {message}", force=False)

    def warning(self, message: str) -> None:
        self._emit("WARNING", message, force=True)

    def error(self, message: str) -> None:
        self._emit("ERROR", message, force=True)

    def _emit(self, tag: str, message: str, force: bool) -> None:
        if not (force or self.enabled):
            return
        stream = self._stream or sys.stdout
        if stream is None:  # e.g. started with pythonw.exe
            return
        line = f"[{time.strftime(self.time_format)}] [{tag}] {message}\n"
        with self._lock:
            try:
                stream.write(line)
            except UnicodeEncodeError:
                encoding = getattr(stream, "encoding", None) or "ascii"
                stream.write(line.encode(encoding, "replace").decode(encoding))
            stream.flush()
