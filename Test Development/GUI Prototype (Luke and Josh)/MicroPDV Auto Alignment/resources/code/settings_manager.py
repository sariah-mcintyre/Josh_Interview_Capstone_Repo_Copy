"""Loads, stores and saves app_settings.json. Missing keys fall back to DEFAULT_SETTINGS."""
import copy
import json
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent
RESOURCES_DIR = CODE_DIR.parent
SETTINGS_FILE = RESOURCES_DIR / "settings" / "app_settings.json"

# Positions are in micro units: um for x/y/z, microdegrees (udeg) for tip/tilt.
DEFAULT_SETTINGS = {
    "project_name": "Untitled",
    "features": {  # which parts of the controls screen are shown
        "show_camera": True,
        "show_power": True,
        "show_step_control": True,
        "show_jog_buttons": True,
        "show_motor_history": True,
    },
    "process": {
        "hold_to_move": True,         # holding a key/button keeps moving
        "motor_poll_ms": 40,
        "power_poll_ms": 40,
        "camera_fps": 20,
        "history_seconds": 30,
        "launch_external_software": False,
    },
    "drivers": {  # simulated | kinesis ; usb | simulated ; simulated | thorlabs
        "motors": "simulated",
        "camera": "usb",
        "power_meter": "simulated",
        "camera_index": 0,
        "max_retries": 3,
        "external_software_path": "",
    },
    "logging": {"verbose_terminal": True},
    "steps": {
        "fine": {"linear": 100.0, "rotation": 100.0},
        "coarse": {"linear": 1000.0, "rotation": 10000.0},
    },
    "limits": {  # [min, max] per axis
        "x": [-12500.0, 12500.0],
        "y": [-12500.0, 12500.0],
        "z": [-12500.0, 12500.0],
        "tip": [-5000000.0, 5000000.0],
        "tilt": [-5000000.0, 5000000.0],
    },
    "home": {"x": 0.0, "y": 0.0, "z": 0.0, "tip": 0.0, "tilt": 0.0},
    "alignment": {
        "start_step_linear": 1000.0,
        "start_step_rotation": 50000.0,
        "min_step_linear": 1.0,
        "min_step_rotation": 100.0,
        "shrink": 0.4,
        "settle_ms": 80,
        "max_evaluations": 400,
    },
    "paths": {  # relative to the resources folder
        "byu_logo": "GUI visuals/logos/byu_capstone_logo.png",
        "lanl_logo": "GUI visuals/logos/lanl_logo.png",
        "home_icon": "GUI visuals/icons/home.png",
        "logs_dir": "saved_data/logs",
    },
    "colors": {
        "window_bg": "#ebebeb",
        "text": "#111111",
        "button_bg": "#f4f4f4",
        "button_border": "#9a9a9a",
        "camera_bg": "#222222",
        "offset_text": "#ffee33",
        "badge_current": "#8cf08c",
        "badge_stale": "#ffb000",
        "moving_idle_bg": "#c8c8c8",
        "moving_idle_text": "#808080",
        "moving_active_bg": "#ffb000",
        "moving_active_text": "#000000",
        "stop_idle_bg": "#e4e4e4",
        "stop_idle_text": "#9a9a9a",
        "stop_active_bg": "#d62828",
        "stop_active_text": "#ffffff",
        "plot_bg": "#ffffff",
        "plot_lines": ["#d62828", "#2a9d8f", "#264de4", "#f4a300", "#7b2cbf"],
    },
}


def _merge(defaults, loaded):
    result = copy.deepcopy(defaults)
    for key, value in loaded.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


class SettingsManager:
    def __init__(self, path=SETTINGS_FILE, log=print):
        self.path = Path(path)
        self.log = log
        self.data = copy.deepcopy(DEFAULT_SETTINGS)
        self.load()

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = _merge(DEFAULT_SETTINGS, json.load(f))
        except FileNotFoundError:
            self.log("[settings] no settings file, using defaults")
            self.save()
        except json.JSONDecodeError as e:
            self.log(f"[settings] bad settings file ({e}), using defaults")

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)

    def get(self, key_path, default=None):
        """key_path looks like 'features.show_camera'."""
        value = self.data
        for key in key_path.split("."):
            if not isinstance(value, dict) or key not in value:
                return default
            value = value[key]
        return value

    def set(self, key_path, value, save=True):
        keys = key_path.split(".")
        target = self.data
        for key in keys[:-1]:
            target = target.setdefault(key, {})
        target[keys[-1]] = value
        if save:
            self.save()

    def resolve_path(self, key_path):
        """Turn a 'paths.*' setting into an absolute path."""
        return RESOURCES_DIR / self.get(key_path, "")
