"""Abstract driver classes. Implement a few methods to add new hardware; the GUI and controller never change.

Hierarchy:
    Driver                 connect / disconnect / poll                      (every device)
      MotionDriver         + poll_position / move                           (stages, motors)
      CameraDriver         + grab_frame                                     (cameras)
      SensorDriver         + read                                           (power / PDV feeds)

To add hardware: subclass the right family in drivers.py, decorate it with ``@register_driver``,
then add an entry for it in the "drivers" section of settings.json.
"""
from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from typing import Any

import logging_utils as lu


class DriverError(RuntimeError):
    """A hardware driver could not complete a request."""


class Driver(ABC):
    family = "generic"

    def __init__(self, name: str, options: dict[str, Any] | None = None, logger: lu.VerboseLogger | None = None):
        self.name = name
        self.options = dict(options or {})
        self.log = logger or lu.get_logger()
        self._connected = False
        self._lock = threading.RLock()

    @property
    def is_connected(self) -> bool:
        return self._connected

    @abstractmethod
    def connect(self) -> bool:
        """Open the hardware link. Set ``self._connected`` and return True on success."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close the hardware link and clear ``self._connected``."""

    @abstractmethod
    def poll(self) -> Any:
        """Return the latest reading (position, frame or measurement). Families implement this."""

    def require_connection(self) -> None:
        if not self._connected:
            raise DriverError(f"{self.name} is not connected")

    def test_connection(self) -> bool:
        """Connect if needed and take one reading; never raises."""
        self.log.info(f"{self.name}: testing connection")
        try:
            if not self._connected and not self.connect():
                self.log.error(f"{self.name}: could not connect")
                return False
            self.poll()
        except Exception as exc:
            self.log.error(f"{self.name}: connection test failed ({type(exc).__name__}: {exc})")
            return False
        self.log.info(f"{self.name}: connection OK")
        return True

    def power_off(self) -> None:
        """Put the hardware in a safe, powered-down state. Override for devices with a real power-off."""
        self.disconnect()

    def __repr__(self) -> str:
        state = "connected" if self._connected else "disconnected"
        return f"<{type(self).__name__} '{self.name}' {state}>"


class MotionDriver(Driver):
    """Stage / motor axis. Positions and limits are in the units declared in settings.json."""

    family = "motion"

    def __init__(self, name, options=None, logger=None):
        super().__init__(name, options, logger)
        try:
            self.minimum = float(self.options["min"])
            self.maximum = float(self.options["max"])
        except KeyError as exc:
            raise DriverError(f"{name}: motion driver option {exc} is missing in settings.json") from exc
        self.home_position = float(self.options.get("home", 0.0))
        self.units = self.options.get("units", "")
        self.units_long = self.options.get("units_long", "units")
        self.action = self.options.get("action", f"Moving {name}")

    @abstractmethod
    def poll_position(self) -> float:
        """Return the current position."""

    @abstractmethod
    def move(self, target: float) -> None:
        """Command an absolute move to ``target`` (already limited to travel; use ``clamp`` if unsure)."""

    def poll(self) -> float:
        return self.poll_position()

    def clamp(self, target: float) -> float:
        return min(max(target, self.minimum), self.maximum)

    def move_by(self, delta: float) -> float:
        target = self.clamp(self.poll_position() + delta)
        self.move(target)
        return target

    def home(self) -> float:
        self.move(self.home_position)
        return self.home_position


class CameraDriver(Driver):
    family = "camera"

    @abstractmethod
    def grab_frame(self):
        """Return the newest frame as a numpy array (HxW or HxWx3, uint8), or None if none is ready."""

    def poll(self):
        return self.grab_frame()


class SensorDriver(Driver):
    """Scalar measurement source, e.g. optical power or the PDV feed from third-party software."""

    family = "sensor"

    @abstractmethod
    def read(self) -> float:
        """Return the latest measurement."""

    def poll(self) -> float:
        return self.read()
