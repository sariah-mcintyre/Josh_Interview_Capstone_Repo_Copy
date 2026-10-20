"""Abstract driver classes. Every piece of hardware (motors, camera, power meter...) inherits Driver.

Required calls: connect, disconnect, get_pos, move. Error recovery is in handle_errors / safe_call.
"""
import time
from abc import ABC, abstractmethod

AXES = ("x", "y", "z", "tip", "tilt")
LINEAR_AXES = ("x", "y", "z")
AXIS_NAMES = {"x": "X", "y": "Y", "z": "Z", "tip": "Tip", "tilt": "Tilt"}
AXIS_UNITS = {"x": "µm", "y": "µm", "z": "µm", "tip": "µdeg", "tilt": "µdeg"}

# Placeholder: fill in with the real codes from the vendor DLL header files.
DLL_ERROR_CODES = {
    1: "disconnected",
    2: "timeout",
    3: "out_of_range",
}


class DriverError(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class Driver(ABC):
    def __init__(self, name, log=print, max_retries=3):
        self.name = name
        self.log = log
        self.max_retries = max_retries
        self.retry_delay = 0.1
        self.connected = False

    @abstractmethod
    def connect(self):
        """Open the device. Return True on success."""

    @abstractmethod
    def disconnect(self):
        """Close the device."""

    @abstractmethod
    def get_pos(self):
        """Return the current position/reading."""

    @abstractmethod
    def move(self, target):
        """Command a move (non-blocking)."""

    def classify_error(self, error):
        """Sort an exception into: out_of_range, timeout, disconnected, dll or unknown."""
        if isinstance(error, DriverError) and error.code in DLL_ERROR_CODES:
            return DLL_ERROR_CODES[error.code]
        text = str(error).lower()
        if isinstance(error, TimeoutError) or "timeout" in text or "timed out" in text:
            return "timeout"
        if isinstance(error, ConnectionError) or "not connected" in text or "disconnect" in text:
            return "disconnected"
        if "limit" in text or "range" in text:
            return "out_of_range"
        if isinstance(error, (OSError, AttributeError)):
            return "dll"  # e.g. ctypes access violations / missing DLL functions
        return "unknown"

    def handle_errors(self, error, context=""):
        """Try to recover from an error. Return True if the failed call is worth retrying."""
        kind = self.classify_error(error)
        self.log(f"[{self.name}] error in {context or 'call'}: {kind} ({error})")

        if kind == "timeout":
            time.sleep(self.retry_delay)  # device was busy, just try again
            return True
        if kind in ("disconnected", "dll"):
            try:  # reset the connection
                self.disconnect()
                time.sleep(self.retry_delay)
                return bool(self.connect())
            except Exception as reconnect_error:
                self.log(f"[{self.name}] reconnect failed: {reconnect_error}")
                return False
        return False  # out_of_range / unknown: retrying will not help

    def safe_call(self, func, *args, **kwargs):
        """Run a driver call with error handling and retries. Returns None if it finally fails."""
        for attempt in range(self.max_retries + 1):
            try:
                return func(*args, **kwargs)
            except Exception as error:
                if attempt == self.max_retries or not self.handle_errors(error, func.__name__):
                    self.log(f"[{self.name}] giving up on {func.__name__}")
                    return None


class MotorDriver(Driver):
    """Five-axis motion: positions/targets are dicts like {"x": 0.0, ..., "tilt": 0.0}."""

    @abstractmethod
    def stop(self):
        """Stop all motion immediately."""

    @abstractmethod
    def is_moving(self):
        """True while any axis is still moving."""


class CameraDriver(Driver):
    @abstractmethod
    def get_frame(self):
        """Return one BGR image as a numpy array (height x width x 3)."""

    def get_offset(self):
        """Return (dx, dy) laser-to-target offset in pixels, or None if unknown."""
        return None

    def get_pos(self):
        return None

    def move(self, target):
        self.log(f"[{self.name}] camera cannot move")


class PowerMeterDriver(Driver):
    @abstractmethod
    def get_power(self):
        """Return the reflected power in mW."""

    def get_pos(self):
        return self.get_power()

    def move(self, target):
        self.log(f"[{self.name}] power meter cannot move")
