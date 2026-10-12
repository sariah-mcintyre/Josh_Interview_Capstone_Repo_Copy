import logging, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "MicroPDV Resources" / "code"))
from app_controller import AppController

class Settings:
    def get(self, *keys, default=None): return default


def test_placeholder_actions(caplog):
    controller = AppController(Settings())
    with caplog.at_level(logging.INFO):
        assert controller.translate("X", 12) == "Translating X by 12 microns"
        assert controller.tip("Yaw", 3) == "Tipping Yaw by 3 microdegrees"
        controller.optimize_power()
        controller.center_camera()
        controller.stop()
    assert "PLACEHOLDER" in caplog.text
