"""Terminal feedback for the software. Verbose messages can be switched on and off at any time."""
from __future__ import annotations

import sys
import threading
from datetime import datetime


class VerboseLogger:
    """Thread-safe printer. Verbose categories are muted when verbose is off; warnings and errors never are."""

    def __init__(self, verbose: bool = True, timestamps: bool = True, log_polling: bool = False):
        self._verbose = verbose
        self.timestamps = timestamps
        self.log_polling = log_polling
        self._lock = threading.Lock()

    @property
    def verbose(self) -> bool:
        return self._verbose

    def set_verbose(self, enabled: bool) -> None:
        self._verbose = bool(enabled)

    def _emit(self, category: str, message: str, always: bool) -> None:
        if not (always or self._verbose):
            return
        stamp = f"[{datetime.now().strftime('%H:%M:%S.%f')[:-3]}] " if self.timestamps else ""
        line = f"{stamp}[{category:<11}] {message}"
        with self._lock:
            stream = sys.stdout
            if stream is None:
                return
            encoding = getattr(stream, "encoding", None) or "utf-8"
            safe = line.encode(encoding, "replace").decode(encoding, "replace")
            stream.write(safe + "\n")
            stream.flush()

    def input(self, message: str) -> None:
        """A user input arrived through the GUI."""
        self._emit("INPUT", message, always=False)

    def placeholder(self, source: str, message: str) -> None:
        """A placeholder function fired (stands in for real hardware / algorithm work)."""
        self._emit("PLACEHOLDER", f"{source}: {message}", always=False)

    def thread(self, message: str) -> None:
        self._emit("THREAD", message, always=False)

    def info(self, message: str) -> None:
        self._emit("INFO", message, always=False)

    def poll(self, message: str) -> None:
        if self.log_polling:
            self._emit("POLL", message, always=False)

    def notice(self, message: str) -> None:
        self._emit("SYSTEM", message, always=True)

    def warning(self, message: str) -> None:
        self._emit("WARNING", message, always=True)

    def error(self, message: str) -> None:
        self._emit("ERROR", message, always=True)


_logger = VerboseLogger()


def get_logger() -> VerboseLogger:
    return _logger


def configure_logger(settings) -> VerboseLogger:
    """Apply the logging section of settings.json to the shared logger."""
    _logger.set_verbose(settings.get("logging.verbose_default"))
    _logger.timestamps = settings.get("logging.show_timestamps")
    _logger.log_polling = settings.get("logging.log_polling")
    return _logger
