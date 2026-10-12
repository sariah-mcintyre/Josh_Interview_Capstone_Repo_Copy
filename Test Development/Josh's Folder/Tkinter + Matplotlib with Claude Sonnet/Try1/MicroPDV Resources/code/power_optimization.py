"""Fiber power optimization (placeholders for now).

Power readings come from a PowerFeedDriver, which will wrap the third-party PDV software.
This module only decides how to move the stage to maximize the reading.
"""
from __future__ import annotations

import driver_class as dc
import thread_utils as tu


class PowerOptimizer:
    """Maximizes fiber-coupled power by adjusting the stage while watching the power feed."""

    def __init__(self, settings, drivers: dict[str, dc.Driver], reporter):
        config = settings.get("processes.power_optimization")
        self.power_feed = dc.require_driver(drivers, config["power_driver"], "power_feed")
        self.stage = dc.require_driver(drivers, config["motion_driver"], "motion")
        self.algorithm = config["algorithm"]
        self.max_iterations = config["max_iterations"]
        self.placeholder_duration_s = config["placeholder_duration_s"]
        self.reporter = reporter

    def read_power(self):
        """Return the newest power reading from the PDV feed (None until a real feed exists)."""
        return self.power_feed.read_power()

    def optimize_axis(self, axis_id: str) -> None:
        """Scan one axis for the power maximum. Placeholder."""
        self.reporter.report(f"Scanning axis '{axis_id}' for maximum power", "POWER")

    def run(self, cancel_event=None) -> dict:
        """Run the optimization until converged, out of iterations, or cancelled."""
        self.reporter.report(
            f"Optimizing power with '{self.algorithm}' using PDV feed '{self.power_feed.name}' "
            f"and stage '{self.stage.name}' (placeholder: up to {self.max_iterations} iterations)",
            "POWER",
        )
        completed = tu.sleep_cancellable(self.placeholder_duration_s, cancel_event)
        self.reporter.report("Power optimization complete" if completed else "Power optimization cancelled", "POWER")
        return {"completed": completed}
