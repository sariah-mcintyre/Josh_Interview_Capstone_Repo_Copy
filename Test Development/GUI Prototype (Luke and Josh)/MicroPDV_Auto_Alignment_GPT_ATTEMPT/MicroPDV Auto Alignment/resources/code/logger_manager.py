"""Concise event logging to date/project-specific files."""
import logging
import re
from datetime import datetime
from pathlib import Path

class LoggerManager:
    def __init__(self, log_dir: Path, project_name="default", verbose=True):
        safe_project = re.sub(r"[^A-Za-z0-9_.-]+", "_", project_name).strip("._") or "default"
        folder = Path(log_dir) / datetime.now().strftime("%Y-%m-%d")
        folder.mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger(f"micropdv.{safe_project}.{id(self)}")
        self.logger.setLevel(logging.INFO)
        self.logger.propagate = False
        handler = logging.FileHandler(folder / f"{safe_project}.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s", "%Y-%m-%d %H:%M:%S"))
        self.logger.addHandler(handler)
        self.verbose = verbose

    def log(self, message, level="info"):
        getattr(self.logger, level if level in ("debug", "info", "warning", "error", "critical") else "info")(message)
        if self.verbose:
            print(f"[{level.upper()}] {message}", flush=True)
