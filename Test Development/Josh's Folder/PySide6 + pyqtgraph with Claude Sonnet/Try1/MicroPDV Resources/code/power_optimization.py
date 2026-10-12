"""power_optimization.py (po) - fiber power optimization (PLACEHOLDER).

The real optimizer will read the PDV power feed (third party software, reached through
a PowerMeterDriver) and walk the stage axes to maximize it. It receives plain callables
so it never needs to know which hardware sits behind them.
"""
from __future__ import annotations

from typing import Callable

import thread_utils as tu


class PowerOptimizer:
    def __init__(self, settings, logger):
        self.settings = settings
        self.log = logger
        self.options = settings.get("process.power_optimization")

    def optimize(self, read_power: Callable[[], float], move_by: Callable[[str, float], None]) -> float:
        """Maximize the fiber power.

        read_power()        -> newest power reading
        move_by(axis, delta) -> relative stage move (blocking)
        Returns the final power reading.
        """
        axes = ", ".join(self.options["search_axes"])
        self.log.placeholder(
            "PowerOptimizer.optimize",
            f"optimizing power over axes [{axes}] (up to {self.options['max_iterations']} iterations)",
        )
        start_power = read_power()
        self.log.placeholder("PowerOptimizer.optimize", f"Starting PDV power: {start_power:.3f}")
        tu.simulate_work(self.settings.get("process.placeholder_task_delay_s"))
        final_power = read_power()
        self.log.placeholder("PowerOptimizer.optimize", f"Power optimization complete, PDV power: {final_power:.3f}")
        return final_power
