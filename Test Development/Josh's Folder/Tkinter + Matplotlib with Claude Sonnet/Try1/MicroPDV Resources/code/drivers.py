"""Concrete hardware drivers.

Every class here is a placeholder: it keeps simulated state where needed and reports
what a real driver would do to the verbose terminal. To support real hardware, add a
class that inherits the matching family from driver_class.py, register it, and select
it by name in settings.json ("drivers" section).
"""
from __future__ import annotations

import driver_class as dc


@dc.register_driver
class PlaceholderStageDriver(dc.MotionDriver):
    """Simulated multi-axis stage (X, Y, Z, tip, tilt) that tracks positions in memory."""

    def __init__(self, name, config, reporter, axes=()):
        super().__init__(name, config, reporter, axes)
        self._positions = {axis_id: 0.0 for axis_id in self.axes}

    def connect(self) -> bool:
        port = self.connection.get("port", "?")
        self.report(f"Connecting to stage controller on {port} (placeholder)")
        self.connected = True
        return self.connected

    def disconnect(self) -> None:
        self.report("Disconnecting stage controller (placeholder)")
        self.connected = False

    def poll_position(self, axis_id: str) -> float:
        self.require_connection()
        with self.io_lock:
            return self._positions[axis_id]

    def move(self, axis_id: str, amount: float, relative: bool = True) -> float:
        self.require_connection()
        axis = self.axes[axis_id]
        with self.io_lock:
            current = self._positions[axis_id]
            target = axis.clamp(current + amount if relative else amount)
            self._positions[axis_id] = target
        delta = target - current
        if delta == 0:
            self.report(f"{axis.label} not moved: already at {axis.format_amount(target, signed=False)}")
        else:
            self.report(f"{axis.move_message(delta)} (now at {axis.format_amount(target, signed=False)})")
        return target


@dc.register_driver
class PlaceholderCameraDriver(dc.CameraDriver):
    """Camera stand-in: never produces a frame, so the GUI feed stays black."""

    def connect(self) -> bool:
        index = self.connection.get("device_index", "?")
        self.report(f"Connecting to camera {index} (placeholder)")
        self.connected = True
        return self.connected

    def disconnect(self) -> None:
        self.report("Disconnecting camera (placeholder)")
        self.connected = False

    def grab_frame(self):
        self.require_connection()
        return None


@dc.register_driver
class PlaceholderPDVDriver(dc.PowerFeedDriver):
    """Stand-in for the third-party PDV software feed; never returns a reading."""

    def connect(self) -> bool:
        host, port = self.connection.get("host", "?"), self.connection.get("port", "?")
        self.report(f"Connecting to PDV software feed at {host}:{port} (placeholder)")
        self.connected = True
        return self.connected

    def disconnect(self) -> None:
        self.report("Disconnecting PDV feed (placeholder)")
        self.connected = False

    def read_power(self):
        self.require_connection()
        return None


def build_drivers(settings, reporter) -> dict[str, dc.Driver]:
    """Instantiate every enabled driver from settings.json and check axis-to-driver wiring."""
    axes = dc.load_axes(settings)
    drivers: dict[str, dc.Driver] = {}
    for name, config in settings.get("drivers").items():
        if not config.get("enabled", True):
            continue
        driver_axes = [axis for axis in axes if axis.driver == name]
        drivers[name] = dc.create_driver(config["class"], name, config, reporter, driver_axes)
    for axis in axes:
        dc.require_driver(drivers, axis.driver, "motion")
    return drivers
