"""experiment.py (e) - runs the experiment once the fiber is aligned.

Optional and probably out of scope for the project, so it is intentionally minimal.
Results would be written to "MicroPDV Resources/Saved Data".
"""
from __future__ import annotations


class Experiment:
    def __init__(self, settings, logger):
        self.settings = settings
        self.log = logger

    def run(self) -> None:
        self.log.placeholder("Experiment.run", "No experiment implemented yet")
