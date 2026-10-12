"""Fiber power optimization. Placeholder for now; will interface with third-party software (PDV feed)."""
from __future__ import annotations

import driver_class as dc
import drivers as d
import logging_utils as lu
import settings_utils as su
import thread_utils as tu


class PowerOptimizer:
    """Reads the power feed and (eventually) drives the stages to maximize coupled power."""

    def __init__(self, settings: su.Settings, drivers: dict[str, dc.Driver]):
        self.log = lu.get_logger()
        self.sensor = d.get_driver(drivers, settings.get("power_optimization.sensor_driver"), dc.SensorDriver)
        self.motion = {name: drv for name, drv in drivers.items() if isinstance(drv, dc.MotionDriver)}
        self.placeholder_duration_s = float(settings.get("power_optimization.placeholder_duration_s"))

    def read_power(self) -> float | None:
        """Latest power reading (None while the feed is unavailable). Polled by its own thread."""
        if self.sensor is None or not self.sensor.is_connected:
            return None
        return self.sensor.read()

    def optimize_power(self, cancel: tu.CancelToken) -> dict[str, float]:
        """Run the optimization; returns relative corrections keyed by driver name (none for now)."""
        self.log.placeholder("power_optimization", "Optimizing power (no stage motion yet)")
        if cancel.sleep(self.placeholder_duration_s):
            self.log.placeholder("power_optimization", "Optimization cancelled")
            return {}
        self.log.placeholder("power_optimization", "Power optimization finished")
        return {}
