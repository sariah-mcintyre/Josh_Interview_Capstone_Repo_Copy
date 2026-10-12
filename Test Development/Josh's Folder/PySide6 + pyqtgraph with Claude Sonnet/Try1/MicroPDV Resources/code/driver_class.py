"""driver_class.py (dc) - abstract driver families used to interface hardware with the GUI controls.

To support new hardware:
    1. Subclass the family that matches it (MotionDriver, CameraDriver, PowerMeterDriver)
       in drivers.py and implement only the abstract methods listed below.
    2. Register it with @register_driver("my_type") in drivers.py.
    3. Add an entry to the "drivers" section of settings.json that uses "type": "my_type".
Nothing else in the code base has to change. Drivers are guarded by `driver.lock`
because the GUI commands, the polling threads and the long tasks run on different threads.
"""
from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from typing import Sequence

import numpy as np


class DriverNotConnectedError(ConnectionError):
    """Raised when hardware is used before connect() succeeded."""


class Driver(ABC):
    """Root of every driver family. Implement connect() and disconnect()."""

    def __init__(self, name: str, config: dict, logger):
        self.name = name
        self.config = config
        self.options: dict = config.get("options", {})
        self.log = logger
        self.lock = threading.RLock()
        self._connected = False  # set by connect() / disconnect()

    @classmethod
    def from_settings(cls, name: str, config: dict, settings, logger) -> "Driver":
        """Factory used by drivers.build_drivers(); families may resolve extra settings here."""
        return cls(name, config, logger)

    @property
    def is_connected(self) -> bool:
        return self._connected

    @abstractmethod
    def connect(self) -> bool:
        """Open the link to the hardware, set self._connected and return True on success."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close the link to the hardware and clear self._connected."""

    def test_connection(self) -> bool:
        """Health check used by the Test Connections button. Override to really ping the hardware."""
        ok = self.is_connected
        self.log.info("DRIVER", f"{self.name}: connection {'OK' if ok else 'NOT CONNECTED'}")
        return ok

    def require_connection(self) -> None:
        if not self._connected:
            raise DriverNotConnectedError(f"Driver '{self.name}' is not connected")

    def placeholder(self, method: str, message: str) -> None:
        self.log.placeholder(f"{type(self).__name__}[{self.name}].{method}", message)

    def poll_note(self, method: str, message: str) -> None:
        self.log.poll(f"{type(self).__name__}[{self.name}].{method}", message)


class MotionDriver(Driver):
    """Motor controller / stage that owns one or more axes (ids come from settings.json).

    Implement: connect, disconnect, move_to, poll_position.
    move_by() has a working default built from poll_position() and move_to().
    """

    def __init__(self, name: str, config: dict, logger, axes: Sequence[dict]):
        super().__init__(name, config, logger)
        self.axes = {axis["id"]: axis for axis in axes}

    @classmethod
    def from_settings(cls, name: str, config: dict, settings, logger) -> "MotionDriver":
        axes = [settings.axis(axis_id) for axis_id in config["axes"]]
        return cls(name, config, logger, axes)

    @property
    def axis_ids(self) -> list[str]:
        return list(self.axes)

    @abstractmethod
    def move_to(self, axis: str, position: float) -> None:
        """Move one axis to an absolute position (axis units from settings.json)."""

    @abstractmethod
    def poll_position(self, axis: str | None = None) -> dict[str, float]:
        """Return {axis_id: position}; all owned axes when `axis` is None."""

    def move_by(self, axis: str, delta: float) -> None:
        """Move one axis by a relative amount."""
        self.move_to(axis, self.poll_position(axis)[axis] + delta)


class CameraDriver(Driver):
    """Camera. Implement: connect, disconnect, grab_frame."""

    @abstractmethod
    def grab_frame(self) -> np.ndarray:
        """Return the newest frame as a (height, width) or (height, width, channels) uint8 array."""


class PowerMeterDriver(Driver):
    """Optical power / PDV feed (often a bridge to third party software).

    Implement: connect, disconnect, read_power.
    """

    @property
    def units(self) -> str:
        return self.options.get("units", "")

    @abstractmethod
    def read_power(self) -> float:
        """Return the newest power reading in `units`."""
