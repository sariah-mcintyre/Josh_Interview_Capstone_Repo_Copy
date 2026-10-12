"""Abstract driver families used to interface unique hardware with the GUI controls.

To support a new piece of hardware:
  1. Subclass the family that matches it (MotionDriver, CameraDriver or PowerFeedDriver).
  2. Implement the abstract methods (connect, disconnect, poll_position/move, ...).
  3. Decorate the class with ``@register_driver`` (see drivers.py).
  4. Point a driver entry in settings.json at the class name. No other code changes.
"""
from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Iterable


class DriverError(RuntimeError):
    """Base error for driver and driver-configuration problems."""


class DriverNotConnectedError(DriverError):
    """Raised when hardware is accessed before connect() succeeded."""


# ----------------------------------------------------------------------------- axes
@dataclass(frozen=True)
class AxisConfig:
    """One motion axis (a slider and jog row in the GUI, a degree of freedom in a driver)."""

    id: str
    label: str
    driver: str
    unit: str
    unit_symbol: str
    move_phrase: str
    minimum: float
    maximum: float
    fine_step: float
    coarse_step: float
    decimals: int = 1
    enabled: bool = True

    @classmethod
    def from_dict(cls, data: dict) -> "AxisConfig":
        try:
            axis = cls(
                id=str(data["id"]), label=str(data["label"]), driver=str(data["driver"]),
                unit=str(data["unit"]), unit_symbol=str(data["unit_symbol"]),
                move_phrase=str(data["move_phrase"]),
                minimum=float(data["min"]), maximum=float(data["max"]),
                fine_step=float(data["fine_step"]), coarse_step=float(data["coarse_step"]),
                decimals=int(data.get("decimals", 1)), enabled=bool(data.get("enabled", True)),
            )
        except KeyError as exc:
            raise DriverError(f"Axis entry {data.get('id', '?')!r} is missing setting {exc}") from exc
        if axis.minimum >= axis.maximum:
            raise DriverError(f"Axis '{axis.id}': min must be smaller than max")
        if axis.fine_step <= 0 or axis.coarse_step <= 0:
            raise DriverError(f"Axis '{axis.id}': step sizes must be positive")
        return axis

    def clamp(self, value: float) -> float:
        return min(max(value, self.minimum), self.maximum)

    def format_value(self, value: float | None) -> str:
        """Short GUI text such as '125.0 µm'."""
        if value is None:
            return "\u2014"
        return f"{value:.{self.decimals}f} {self.unit_symbol}"

    def format_amount(self, amount: float, signed: bool = True) -> str:
        """Spelled-out terminal text such as '+25.0 microns'."""
        sign = "+" if signed else ""
        return f"{amount:{sign}.{self.decimals}f} {self.unit}"

    def move_message(self, delta: float) -> str:
        """Terminal text such as 'Translating X by +25.0 microns'."""
        return f"{self.move_phrase} by {self.format_amount(delta)}"


def load_axes(settings) -> list[AxisConfig]:
    """Build the enabled axes from settings.json, in display order."""
    axes = [AxisConfig.from_dict(entry) for entry in settings.get("axes")]
    axes = [axis for axis in axes if axis.enabled]
    ids = [axis.id for axis in axes]
    if len(ids) != len(set(ids)):
        raise DriverError("Axis ids in settings.json must be unique")
    return axes


# ----------------------------------------------------------------------------- driver families
class Driver(ABC):
    """Root of every hardware driver. Subclass one of the family classes below instead."""

    family = "generic"

    def __init__(self, name: str, config: dict, reporter, axes: Iterable[AxisConfig] = ()):
        self.name = name
        self.config = dict(config)
        self.connection = dict(self.config.get("connection", {}))
        self.poll_hz = float(self.config.get("poll_hz", 5.0))
        self.reporter = reporter
        self.axes = {axis.id: axis for axis in axes}
        self.connected = False
        self.io_lock = threading.RLock()  # guard hardware I/O: polling threads and commands overlap

    @abstractmethod
    def connect(self) -> bool:
        """Open the connection. Set ``self.connected`` and return it."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close the connection and clear ``self.connected``."""

    @abstractmethod
    def poll(self) -> Any:
        """Return the newest data for this driver; called repeatedly from its polling thread."""

    def test_connection(self) -> bool:
        """Check the hardware still answers. Override with a real ping for actual hardware."""
        return self.connected

    def report(self, message: str) -> None:
        self.reporter.report(message, self.name)

    def require_connection(self) -> None:
        if not self.connected:
            raise DriverNotConnectedError(f"Driver '{self.name}' is not connected")

    def __repr__(self) -> str:
        return f"<{type(self).__name__} '{self.name}' connected={self.connected}>"


class MotionDriver(Driver):
    """Motor controllers and stages: one or more axes that can move and report position."""

    family = "motion"

    @abstractmethod
    def poll_position(self, axis_id: str) -> float:
        """Return the current position of one axis."""

    @abstractmethod
    def move(self, axis_id: str, amount: float, relative: bool = True) -> float:
        """Move an axis by ``amount`` (relative) or to ``amount`` (absolute). Return the new position."""

    def poll_positions(self) -> dict[str, float]:
        return {axis_id: self.poll_position(axis_id) for axis_id in self.axes}

    def poll(self) -> dict[str, float]:
        return self.poll_positions()


class CameraDriver(Driver):
    """Cameras: deliver image frames as NumPy arrays (HxW or HxWx3), or None when no frame is ready."""

    family = "camera"

    @abstractmethod
    def grab_frame(self):
        """Return the newest frame, or None."""

    def poll(self):
        return self.grab_frame()


class PowerFeedDriver(Driver):
    """Optical power feeds (for example the third-party PDV software)."""

    family = "power_feed"

    @abstractmethod
    def read_power(self) -> float | None:
        """Return the newest power reading, or None when no reading is available."""

    def poll(self) -> float | None:
        return self.read_power()


# ----------------------------------------------------------------------------- registry
_REGISTRY: dict[str, type[Driver]] = {}


def register_driver(cls: type[Driver]) -> type[Driver]:
    """Class decorator that makes a driver selectable by class name from settings.json."""
    _REGISTRY[cls.__name__] = cls
    return cls


def create_driver(class_name: str, name: str, config: dict, reporter, axes: Iterable[AxisConfig] = ()) -> Driver:
    try:
        cls = _REGISTRY[class_name]
    except KeyError:
        known = ", ".join(sorted(_REGISTRY)) or "none registered"
        raise DriverError(f"Unknown driver class '{class_name}' for '{name}'. Known classes: {known}") from None
    return cls(name, config, reporter, axes)


def require_driver(drivers: dict[str, Driver], name: str, family: str) -> Driver:
    """Look up a driver by settings name and check it belongs to the expected family."""
    driver = drivers.get(name)
    if driver is None:
        raise DriverError(f"Driver '{name}' is not defined or not enabled in settings.json")
    if driver.family != family:
        raise DriverError(f"Driver '{name}' is a {driver.family} driver, expected {family}")
    return driver
