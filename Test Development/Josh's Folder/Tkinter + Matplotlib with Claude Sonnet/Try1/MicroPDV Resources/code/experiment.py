"""Experiment runner (optional, out of scope for now).

Once the system is aligned this module would run the experiment and save its results
into the "Saved Data" folder (see settings_utils.saved_data_path). It is intentionally
left as a stub; the controller already has a hook for it.
"""
from __future__ import annotations


class Experiment:
    """Placeholder experiment that does nothing yet."""

    def __init__(self, settings, drivers, reporter):
        self.file_prefix = settings.get("processes.experiment.file_prefix")
        self.drivers = drivers
        self.reporter = reporter

    def run(self, cancel_event=None) -> dict:
        self.reporter.report("Experiment not implemented yet (placeholder)", "EXPERIMENT")
        return {"completed": False}
