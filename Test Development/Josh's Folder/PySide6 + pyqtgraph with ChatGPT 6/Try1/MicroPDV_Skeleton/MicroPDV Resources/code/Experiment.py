"""Optional experiment workflow placeholder."""
import logging
log = logging.getLogger(__name__)


class ExperimentRunner:
    def __init__(self, drivers, settings):
        self.drivers = drivers
        self.settings = settings

    def run(self) -> None:
        log.info("[PLACEHOLDER] Experiment workflow is not implemented")
