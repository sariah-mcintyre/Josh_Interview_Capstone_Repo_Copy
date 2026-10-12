"""Camera-based centering workflow placeholder."""
import logging
log = logging.getLogger(__name__)


class CenteringService:
    def __init__(self, drivers, settings):
        self.drivers = drivers
        self.settings = settings

    def center(self) -> None:
        log.info("[PLACEHOLDER] Camera centering algorithm would run here")
        self.drivers.camera.capture_frame()
