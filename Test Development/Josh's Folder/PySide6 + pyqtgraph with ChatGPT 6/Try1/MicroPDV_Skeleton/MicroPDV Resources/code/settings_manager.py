"""Centralized JSON settings loading, defaults, and persistence."""
import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)
DEFAULTS = {
    "logging": {"terminal_feedback": True, "level": "INFO"},
    "gui": {"show_advanced_controls": True, "highlight_on_hover": True},
    "application": {"window_width": 1200, "window_height": 800},
    "drivers": {"mode": "placeholder"}
}


class SettingsManager:
    def __init__(self, path):
        self.path = Path(path)
        self.data = self._load()

    def _load(self):
        data = json.loads(json.dumps(DEFAULTS))
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                _merge(data, loaded)
            except (OSError, json.JSONDecodeError) as exc:
                log.warning("Could not load settings (%s); using defaults", exc)
        return data

    def get(self, *keys, default=None):
        value = self.data
        for key in keys:
            if not isinstance(value, dict) or key not in value:
                return default
            value = value[key]
        return value

    def set(self, *keys_and_value):
        *keys, value = keys_and_value
        target = self.data
        for key in keys[:-1]:
            target = target.setdefault(key, {})
        target[keys[-1]] = value

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2) + "\n", encoding="utf-8")


def _merge(target, source):
    for key, value in source.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge(target[key], value)
        else:
            target[key] = value
