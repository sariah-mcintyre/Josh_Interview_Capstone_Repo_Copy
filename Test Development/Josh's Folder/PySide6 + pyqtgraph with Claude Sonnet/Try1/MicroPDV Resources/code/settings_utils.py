"""settings_utils.py (su) - load, query and save settings.json.

settings.json lives in "MicroPDV Resources/Settings" and is the single place that
defines visual, process and driver preferences. Every other module receives a
`Settings` object instead of hard coding colors, paths, axes or timings.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SETTINGS_FILE = Path(__file__).resolve().parent.parent / "Settings" / "settings.json"

_MISSING = object()


class Settings:
    """Dictionary wrapper that supports dotted lookups such as 'visuals.sizes.font_base'."""

    def __init__(self, data: dict, file_path: Path = SETTINGS_FILE):
        self.data = data
        self.file_path = Path(file_path)

    @property
    def resources_dir(self) -> Path:
        """The 'MicroPDV Resources' folder (parent of the Settings folder)."""
        return self.file_path.parent.parent

    def get(self, dotted_key: str, default: Any = _MISSING) -> Any:
        node: Any = self.data
        for part in dotted_key.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            elif default is _MISSING:
                raise KeyError(f"Missing setting '{dotted_key}' in {self.file_path.name}")
            else:
                return default
        return node

    def set(self, dotted_key: str, value: Any) -> None:
        """Change a value in memory (call save() to persist it)."""
        *parents, leaf = dotted_key.split(".")
        node = self.data
        for part in parents:
            node = node.setdefault(part, {})
        node[leaf] = value

    def save(self) -> None:
        with open(self.file_path, "w", encoding="utf-8") as handle:
            json.dump(self.data, handle, indent=2, ensure_ascii=False)

    def color(self, role: str) -> str:
        """Resolve a color role (or a palette name) to its hex string."""
        palette = self.get("visuals.colors.palette")
        name = self.get("visuals.colors.roles").get(role, role)
        return palette[name]

    def path(self, key: str) -> Path:
        """Resolve an entry of the 'paths' section inside the resources folder."""
        return self.resources_dir / self.get(f"paths.{key}")

    def visual_path(self, filename: str) -> Path:
        return self.path("visuals") / filename

    def axes(self) -> list[dict]:
        return [axis for axis in self.get("axes") if axis.get("enabled", True)]

    def axis(self, axis_id: str) -> dict:
        for axis in self.get("axes"):
            if axis["id"] == axis_id:
                return axis
        raise KeyError(f"Unknown axis '{axis_id}'")

    def control(self, name: str) -> dict:
        return self.get(f"gui.controls.{name}")

    def control_enabled(self, name: str) -> bool:
        return bool(self.get(f"gui.controls.{name}.enabled", False))


def load_settings(file_path: Path | str = SETTINGS_FILE) -> Settings:
    with open(file_path, "r", encoding="utf-8") as handle:
        return Settings(json.load(handle), Path(file_path))
