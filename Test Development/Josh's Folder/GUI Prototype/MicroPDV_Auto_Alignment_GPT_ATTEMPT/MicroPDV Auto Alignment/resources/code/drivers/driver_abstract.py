"""Hardware-independent driver contracts."""
from abc import ABC, abstractmethod

class DriverError(RuntimeError):
    pass

class DriverBase(ABC):
    @abstractmethod
    def connect(self): ...
    @abstractmethod
    def disconnect(self): ...
    @abstractmethod
    def handle_errors(self, error):
        """Translate/log vendor errors and return a safe, actionable message."""
        return f"Driver error: {error}"

class MotorDriver(DriverBase):
    AXES = ("x", "y", "z", "tip", "tilt")
    @abstractmethod
    def get_pos(self, axis: str) -> float: ...
    @abstractmethod
    def move(self, axis: str, target: float) -> bool: ...
    @abstractmethod
    def stop(self): ...

class CameraDriver(DriverBase):
    @abstractmethod
    def get_frame(self): ...

class PowerMeterDriver(DriverBase):
    @abstractmethod
    def get_power(self) -> float: ...
