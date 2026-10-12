"""Coordinates GUI requests and application services; contains no Qt widgets."""
import logging
from Drivers import create_default_drivers
from Power_Optimization import PowerOptimizer
from Computer_Vision_Centering import CenteringService
from Experiment import ExperimentRunner

log = logging.getLogger(__name__)


class AppController:
    def __init__(self, settings):
        self.settings = settings
        self.drivers = create_default_drivers(settings)
        self.power_optimizer = PowerOptimizer(self.drivers, settings)
        self.centering = CenteringService(self.drivers, settings)
        self.experiment = ExperimentRunner(self.drivers, settings)

    def translate(self, axis: str, microns: float) -> str:
        message = f"Translating {axis} by {microns:g} microns"
        log.info(message)
        self.drivers.stage.translate(axis, microns)
        return message

    def tip(self, axis: str, microdegrees: float) -> str:
        message = f"Tipping {axis} by {microdegrees:g} microdegrees"
        log.info(message)
        self.drivers.stage.tip(axis, microdegrees)
        return message

    def optimize_power(self) -> str:
        message = "Optimizing optical power"
        log.info(message)
        self.power_optimizer.optimize()
        return message

    def center_camera(self) -> str:
        message = "Running camera centering routine"
        log.info(message)
        self.centering.center()
        return message

    def stop(self) -> str:
        message = "Stop requested"
        log.warning(message)
        self.drivers.stop_all()
        return message
