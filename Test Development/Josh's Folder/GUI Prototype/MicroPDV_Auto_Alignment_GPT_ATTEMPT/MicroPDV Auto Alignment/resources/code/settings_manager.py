"""Load and persist application settings as JSON."""
import json
from pathlib import Path

DEFAULTS = {
    "project_name": "default", "verbose_terminal": True, "camera_enabled": True,
    "motor_history_enabled": True, "hold_to_move": True, "poll_interval_ms": 250,
    "step_size": 100.0, "step_unit": "µm / µdeg",
    "theme": {"navy": "#002E5D", "white": "#FFFFFF", "royal": "#0047BA", "dark_gray": "#141414", "medium_gray": "#666666"},
    "drivers": {"mode": "simulation", "camera_index": 0, "motor_dll_path": "", "power_meter_dll_path": ""},
    "limits": {"x": [-5000, 5000], "y": [-5000, 5000], "z": [0, 10000], "tip": [-500000, 500000], "tilt": [-500000, 500000]}
}

class SettingsManager:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.settings = self.load()

    def load(self):
        data = {}
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                data = {}
        return self._merge(DEFAULTS, data)

    def _merge(self, base, override):
        result = dict(base)
        for key, value in override.items():
            if isinstance(value, dict) and isinstance(result.get(key), dict):
                result[key] = self._merge(result[key], value)
            else:
                result[key] = value
        return result

    def get(self, key, default=None):
        return self.settings.get(key, default)

    def update(self, key, value):
        self.settings[key] = value
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
