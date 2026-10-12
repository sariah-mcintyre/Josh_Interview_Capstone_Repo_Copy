import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "MicroPDV Resources" / "code"))
from settings_manager import SettingsManager


def test_defaults_and_save(tmp_path):
    path = tmp_path / "Settings.json"
    settings = SettingsManager(path)
    assert settings.get("gui", "show_advanced_controls") is True
    settings.set("gui", "show_advanced_controls", False)
    settings.save()
    assert SettingsManager(path).get("gui", "show_advanced_controls") is False
