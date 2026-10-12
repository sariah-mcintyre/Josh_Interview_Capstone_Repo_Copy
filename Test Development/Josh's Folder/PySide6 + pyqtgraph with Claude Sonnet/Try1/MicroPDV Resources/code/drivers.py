"""drivers.py (d) - one class per specific piece of hardware, built on the families in driver_class.py.

Every class below is a PLACEHOLDER: it only prints what the real driver would do.
Replace the body of a method with real hardware calls (or add a new registered class)
and the rest of the application keeps working unchanged.
"""
from __future__ import annotations

import numpy as np

import driver_class as dc

DRIVER_TYPES: dict[str, type[dc.Driver]] = {}


def register_driver(type_name: str):
    """Class decorator that makes a driver selectable through "type" in settings.json."""

    def decorator(driver_cls: type[dc.Driver]) -> type[dc.Driver]:
        DRIVER_TYPES[type_name] = driver_cls
        return driver_cls

    return decorator


@register_driver("placeholder_motion")
class PlaceholderMotionDriver(dc.MotionDriver):
    """Simulated stage: remembers positions and reports every move to the terminal."""

    def __init__(self, name, config, logger, axes):
        super().__init__(name, config, logger, axes)
        self._positions = {axis_id: float(axis.get("start", 0.0)) for axis_id, axis in self.axes.items()}

    def connect(self) -> bool:
        self.placeholder("connect", f"Connecting to motion hardware for axes: {', '.join(self.axis_ids)}")
        self._connected = True
        return True

    def disconnect(self) -> None:
        self.placeholder("disconnect", "Disconnecting motion hardware")
        self._connected = False

    def poll_position(self, axis: str | None = None) -> dict[str, float]:
        self.require_connection()
        self.poll_note("poll_position", "Reading stage positions")
        if axis is None:
            return dict(self._positions)
        return {axis: self._positions[axis]}

    def move_to(self, axis: str, position: float) -> None:
        self.require_connection()
        info = self.axes[axis]
        self.placeholder("move_to", f"{info['verb_phrase']} to {position:+g} {info['unit']}")
        self._positions[axis] = position

    def move_by(self, axis: str, delta: float) -> None:
        self.require_connection()
        info = self.axes[axis]
        self._positions[axis] += delta
        self.placeholder(
            "move_by",
            f"{info['verb_phrase']} by {delta:+g} {info['unit']} (now at {self._positions[axis]:+g} {info['unit']})",
        )


@register_driver("placeholder_camera")
class PlaceholderCameraDriver(dc.CameraDriver):
    """Simulated camera: every frame is black."""

    def __init__(self, name, config, logger):
        super().__init__(name, config, logger)
        width = self.options.get("width", 640)
        height = self.options.get("height", 480)
        channels = self.options.get("channels", 3)
        self._blank = np.zeros((height, width, channels), dtype=np.uint8)

    def connect(self) -> bool:
        self.placeholder("connect", "Connecting to camera")
        self._connected = True
        return True

    def disconnect(self) -> None:
        self.placeholder("disconnect", "Disconnecting camera")
        self._connected = False

    def grab_frame(self) -> np.ndarray:
        self.require_connection()
        self.poll_note("grab_frame", "Grabbing a (black) frame")
        return self._blank.copy()


@register_driver("placeholder_pdv")
class PlaceholderPDVDriver(dc.PowerMeterDriver):
    """Simulated PDV power feed; the real one will bridge to the third party PDV software."""

    def connect(self) -> bool:
        self.placeholder("connect", "Connecting to the PDV feed (third party software)")
        self._connected = True
        return True

    def disconnect(self) -> None:
        self.placeholder("disconnect", "Disconnecting from the PDV feed")
        self._connected = False

    def read_power(self) -> float:
        self.require_connection()
        self.poll_note("read_power", "Reading PDV power")
        return 0.0


def build_drivers(settings, logger) -> dict[str, dc.Driver]:
    """Create every enabled driver listed in settings.json (not yet connected)."""
    drivers: dict[str, dc.Driver] = {}
    for name, config in settings.get("drivers").items():
        if not config.get("enabled", True):
            continue
        driver_cls = DRIVER_TYPES.get(config["type"])
        if driver_cls is None:
            known = ", ".join(sorted(DRIVER_TYPES))
            raise ValueError(f"Driver '{name}' has unknown type '{config['type']}' (known types: {known})")
        drivers[name] = driver_cls.from_settings(name, config, settings, logger)
    return drivers
