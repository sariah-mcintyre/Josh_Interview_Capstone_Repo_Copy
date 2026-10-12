"""Abstract interfaces for hardware families."""
from abc import ABC, abstractmethod


class StageDriver(ABC):
    @abstractmethod
    def translate(self, axis: str, microns: float) -> None: ...

    @abstractmethod
    def tip(self, axis: str, microdegrees: float) -> None: ...

    @abstractmethod
    def stop(self) -> None: ...


class PowerMeterDriver(ABC):
    @abstractmethod
    def read_power(self) -> float: ...


class CameraDriver(ABC):
    @abstractmethod
    def capture_frame(self): ...


class DriverBundle(ABC):
    """Container for the hardware interfaces used by the application."""
    stage: StageDriver
    power_meter: PowerMeterDriver
    camera: CameraDriver

    def stop_all(self) -> None:
        self.stage.stop()
