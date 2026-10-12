"""Optional: run the experiment once the fiber is aligned. Out of scope for now, so this is a stub."""
from __future__ import annotations

import logging_utils as lu
import settings_utils as su


class Experiment:
    def __init__(self, settings: su.Settings):
        self.log = lu.get_logger()
        self.enabled = bool(settings.get("experiment.enabled", False))

    def run(self) -> None:
        self.log.placeholder("experiment", "Experiment is not implemented yet")
