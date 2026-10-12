"""Placeholder hardware implementations. Replace these classes with vendor APIs."""
import logging
from Driver_Class import StageDriver, PowerMeterDriver, CameraDriver, DriverBundle

log = logging.getLogger(__name__)


class PlaceholderStage(StageDriver):
    def translate(self, axis: str, microns: float) -> None:
        log.info("[PLACEHOLDER DRIVER] stage.translate(axis=%r, microns=%g)", axis, microns)

    def tip(self, axis: str, microdegrees: float) -> None:
        log.info("[PLACEHOLDER DRIVER] stage.tip(axis=%r, microdegrees=%g)", axis, microdegrees)

    def stop(self) -> None:
        log.info("[PLACEHOLDER DRIVER] stage.stop()")


class PlaceholderPowerMeter(PowerMeterDriver):
    def read_power(self) -> float:
        log.info("[PLACEHOLDER DRIVER] power_meter.read_power()")
        return 0.0


class PlaceholderCamera(CameraDriver):
    def capture_frame(self):
        log.info("[PLACEHOLDER DRIVER] camera.capture_frame()")
        return None


class DefaultDriverBundle(DriverBundle):
    def __init__(self):
        self.stage = PlaceholderStage()
        self.power_meter = PlaceholderPowerMeter()
        self.camera = PlaceholderCamera()


def create_default_drivers(settings) -> DriverBundle:
    """Factory seam for later selection of real hardware drivers from settings."""
    return DefaultDriverBundle()
