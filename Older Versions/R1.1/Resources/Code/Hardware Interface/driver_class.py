"""Abstract driver classes.

Every piece of hardware the program talks to (motors, camera, ...) derives from `Driver`.
Real drivers replace the simulated ones in drivers.py without the rest of the program changing.
"""
from abc import ABC, abstractmethod


class Driver(ABC):
    """Common interface: every device can connect, disconnect and report its connection state."""

    def __init__(self, name):
        self.name = name

    @abstractmethod
    def connect(self) -> bool:
        """Open the device. Return True when the device is ready."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close the device."""

    @property
    @abstractmethod
    def is_connected(self) -> bool:
        """True while the device is connected and responding."""


class MotorDriverBase(Driver):
    """One motor. `motor_num` is 1-based (Motor 1 ... Motor 6)."""

    def __init__(self, motor_num):
        super().__init__(f"Motor {motor_num}")
        self.motor_num = motor_num

    @abstractmethod
    def move(self, distance) -> None:
        """Start a RELATIVE move of `distance` (um for linear axes, uDeg for tip/tilt). Must not block."""

    @abstractmethod
    def stop(self) -> None:
        """Halt any move in progress and hold the current position (used by Freeze). Must not block."""

    @abstractmethod
    def poll_position(self) -> float:
        """Return the current ACTUAL position (um or uDeg)."""

    @property
    @abstractmethod
    def is_moving(self) -> bool:
        """True while a commanded move has not finished."""


class CameraDriverBase(Driver):
    """The camera used by the computer-vision centering algorithm and the live feed."""

    @abstractmethod
    def grab_frame(self):
        """Return the latest frame as a numpy array (H x W x 3, uint8) or None if unavailable."""
