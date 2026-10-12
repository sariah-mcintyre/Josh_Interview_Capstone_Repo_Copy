"""Concrete drivers. Today these are placeholders that print what real hardware would do."""
from __future__ import annotations

from typing import Any, TypeVar

import numpy as np

import driver_class as dc
import logging_utils as lu
import settings_utils as su

DRIVER_REGISTRY: dict[str, type[dc.Driver]] = {}
D = TypeVar("D", bound=dc.Driver)


def register_driver(cls: type[D]) -> type[D]:
    """Make a driver class selectable by name from the "drivers" section of settings.json."""
    DRIVER_REGISTRY[cls.__name__] = cls
    return cls


@register_driver
class SimulatedStage(dc.MotionDriver):
    """Placeholder stage: remembers its position in memory and reports each move to the terminal."""

    def __init__(self, name, options=None, logger=None):
        super().__init__(name, options, logger)
        self._position = self.home_position

    def connect(self) -> bool:
        self.log.placeholder(self.name, "connect() - pretending to open the stage link")
        self._connected = True
        return True

    def disconnect(self) -> None:
        self.log.placeholder(self.name, "disconnect() - pretending to close the stage link")
        self._connected = False

    def poll_position(self) -> float:
        self.require_connection()
        with self._lock:
            position = self._position
        self.log.poll(f"{self.name}: position {position:.3f} {self.units_long}")
        return position

    def move(self, target: float) -> None:
        self.require_connection()
        target = self.clamp(target)
        with self._lock:
            delta = target - self._position
            self._position = target
        self.log.placeholder(self.name, f"{self.action} by {delta:+.2f} {self.units_long}")


@register_driver
class SimulatedCamera(dc.CameraDriver):
    """Placeholder camera: always returns a black frame."""

    def __init__(self, name, options=None, logger=None):
        super().__init__(name, options, logger)
        width, height = int(self.options.get("width", 640)), int(self.options.get("height", 480))
        self._black = np.zeros((height, width), dtype=np.uint8)
        self._black.flags.writeable = False

    def connect(self) -> bool:
        self.log.placeholder(self.name, "connect() - pretending to open the camera")
        self._connected = True
        return True

    def disconnect(self) -> None:
        self.log.placeholder(self.name, "disconnect() - pretending to close the camera")
        self._connected = False

    def grab_frame(self) -> np.ndarray:
        self.require_connection()
        self.log.poll(f"{self.name}: grab_frame() returned a black frame")
        return self._black


@register_driver
class SimulatedPowerSensor(dc.SensorDriver):
    """Placeholder for the PDV / optical power feed that will come from third-party software."""

    def __init__(self, name, options=None, logger=None):
        super().__init__(name, options, logger)
        self.baseline = float(self.options.get("baseline", 0.0))
        self.units = self.options.get("units", "")

    def connect(self) -> bool:
        self.log.placeholder(self.name, "connect() - pretending to open the power feed")
        self._connected = True
        return True

    def disconnect(self) -> None:
        self.log.placeholder(self.name, "disconnect() - pretending to close the power feed")
        self._connected = False

    def read(self) -> float:
        self.require_connection()
        self.log.poll(f"{self.name}: read() returned {self.baseline} {self.units}")
        return self.baseline


def build_drivers(settings: su.Settings, logger: lu.VerboseLogger | None = None) -> dict[str, dc.Driver]:
    """Instantiate every enabled driver listed in settings.json."""
    drivers: dict[str, dc.Driver] = {}
    for name, entry in settings.get("drivers").items():
        if not entry.get("enabled", True):
            continue
        class_name = entry["class"]
        if class_name not in DRIVER_REGISTRY:
            known = ", ".join(sorted(DRIVER_REGISTRY))
            raise KeyError(f"Driver '{name}' uses unknown class '{class_name}' (known: {known})")
        drivers[name] = DRIVER_REGISTRY[class_name](name, entry.get("options", {}), logger)
    return drivers


def get_driver(drivers: dict[str, dc.Driver], name: str | None, family: type[D], required: bool = False) -> D | None:
    """Look up a driver by name and check its family; returns None if it is disabled/absent unless required."""
    driver: Any = drivers.get(name) if name else None
    if driver is None:
        if required:
            raise KeyError(f"Driver '{name}' is disabled or not defined in settings.json")
        return None
    if not isinstance(driver, family):
        raise TypeError(f"Driver '{name}' is a {type(driver).__name__}, expected a {family.__name__}")
    return driver
