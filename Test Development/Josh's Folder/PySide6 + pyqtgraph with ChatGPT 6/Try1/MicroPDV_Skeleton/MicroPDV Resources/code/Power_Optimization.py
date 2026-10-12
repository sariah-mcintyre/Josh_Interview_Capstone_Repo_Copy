"""Power optimization workflow placeholder."""
import logging
log = logging.getLogger(__name__)


class PowerOptimizer:
    def __init__(self, drivers, settings):
        self.drivers = drivers
        self.settings = settings

    def optimize(self) -> None:
        log.info("[PLACEHOLDER] Power optimization algorithm would run here")
        log.info("[PLACEHOLDER] Current power reading: %g", self.drivers.power_meter.read_power())
