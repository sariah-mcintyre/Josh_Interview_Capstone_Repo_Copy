"""Records every user input and system output to a log file named with project/date/time."""
import re
import threading
from datetime import datetime
from pathlib import Path


class LoggerManager:
    def __init__(self, log_dir, verbose=True):
        self.log_dir = Path(log_dir)
        self.verbose = verbose
        self.file = None
        self.file_path = None
        self._buffer = []  # lines written before a project/session exists
        self._lock = threading.Lock()

    def set_verbose(self, verbose):
        self.verbose = bool(verbose)

    def start_session(self, project):
        """Open a new log file: <project>_<YYYY-MM-DD>_<HH-MM-SS>.log"""
        self.close()
        now = datetime.now()
        safe_name = re.sub(r"[^\w\-]+", "_", project).strip("_") or "Untitled"
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.file_path = self.log_dir / f"{safe_name}_{now:%Y-%m-%d_%H-%M-%S}.log"
        with self._lock:
            self.file = open(self.file_path, "a", encoding="utf-8")
            self.file.write(f"# Project: {project} | Started: {now:%Y-%m-%d %H:%M:%S}\n")
            for line in self._buffer:
                self.file.write(line + "\n")
            self._buffer.clear()
            self.file.flush()

    def close(self):
        with self._lock:
            if self.file:
                self.file.close()
                self.file = None

    # --- log helpers: keep messages short, one line each ---
    def input(self, message):
        self._write("INPUT", message)

    def output(self, message):
        self._write("OUTPUT", message)

    def error(self, message):
        self._write("ERROR", message)

    def system(self, message):
        self._write("SYSTEM", message)

    def _write(self, tag, message):
        now = datetime.now()
        message = message.replace("µ", "u")  # keep log files and consoles ASCII-friendly
        line =  f"{now:%Y-%m-%d %H:%M:%S} [{tag:<6}] {message}"
        with self._lock:
            if self.file:
                self.file.write(line + "\n")
                self.file.flush()
            else:
                self._buffer.append(line)
        if self.verbose:
            print(f"{now:%H:%M:%S} [{tag:<6}] {message}")
