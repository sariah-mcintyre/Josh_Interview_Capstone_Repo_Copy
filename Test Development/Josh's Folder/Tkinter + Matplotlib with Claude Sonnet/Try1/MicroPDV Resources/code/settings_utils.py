"""Settings and resource-path helpers shared by every module.

The folder layout is resolved relative to this file, so the application works
wherever it is installed:

    <install folder>/MicroPDV Auto Alignment.py
    <install folder>/MicroPDV Resources/code          (this file)
    <install folder>/MicroPDV Resources/Settings      (settings.json)
    <install folder>/MicroPDV Resources/Saved Data    (experiment results)
    <install folder>/MicroPDV Resources/GUI Visuals   (logos, icon)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CODE_DIR = Path(__file__).resolve().parent
RESOURCES_DIR = CODE_DIR.parent
SETTINGS_DIR = RESOURCES_DIR / "Settings"
SAVED_DATA_DIR = RESOURCES_DIR / "Saved Data"
VISUALS_DIR = RESOURCES_DIR / "GUI Visuals"
DEFAULT_SETTINGS_FILE = SETTINGS_DIR / "settings.json"

_MISSING = object()


class SettingsError(Exception):
    """Raised when settings.json is missing, malformed, or lacks a required key."""


class Settings:
    """Dictionary wrapper with dotted-key access, e.g. settings.get("gui.camera.driver")."""

    def __init__(self, data: dict, path: Path):
        self.data = data
        self.path = Path(path)

    def get(self, key: str, default: Any = _MISSING) -> Any:
        """Return the value at a dotted key; raise SettingsError if absent and no default is given."""
        node: Any = self.data
        for part in key.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            elif default is _MISSING:
                raise SettingsError(f"Missing setting '{key}' in {self.path.name}")
            else:
                return default
        return node

    def set(self, key: str, value: Any) -> None:
        """Set the value at a dotted key, creating intermediate sections as needed."""
        parts = key.split(".")
        node = self.data
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value

    def save(self, path: Path | None = None) -> Path:
        """Write the settings back to disk (defaults to the file they were loaded from)."""
        target = Path(path) if path else self.path
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            json.dump(self.data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        return target


def load_settings(path: Path | str | None = None) -> Settings:
    """Load settings.json (or another settings file) into a Settings object."""
    target = Path(path) if path else DEFAULT_SETTINGS_FILE
    try:
        with open(target, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except FileNotFoundError as exc:
        raise SettingsError(f"Settings file not found: {target}") from exc
    except json.JSONDecodeError as exc:
        raise SettingsError(f"Invalid JSON in {target.name} (line {exc.lineno}, column {exc.colno}): {exc.msg}") from exc
    return Settings(data, target)


def visual_path(name: str) -> Path:
    """Resolve a file name from settings against the GUI Visuals folder (absolute paths pass through)."""
    return VISUALS_DIR / name


def saved_data_path(name: str) -> Path:
    """Resolve a file name against the Saved Data folder, creating the folder if needed."""
    SAVED_DATA_DIR.mkdir(parents=True, exist_ok=True)
    return SAVED_DATA_DIR / name
