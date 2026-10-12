"""Loading, reading and saving settings.json - the single source of truth for every tunable value."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

REQUIRED_SECTIONS = (
    "app", "logging", "visuals", "placeholder_visuals", "theme", "fonts", "gui",
    "axes", "drivers", "threads", "vision", "power_optimization",
)
_MISSING = object()


class SettingsError(ValueError):
    """settings.json is missing something the software needs."""


@dataclass(frozen=True)
class AxisSpec:
    """Everything the GUI and controller need to know about one controllable axis."""

    id: str
    label: str
    driver: str
    units: str
    units_long: str
    action: str
    minimum: float
    maximum: float
    home: float
    resolution: float
    fine_step: float
    coarse_step: float

    @property
    def decimals(self) -> int:
        exponent = Decimal(str(self.resolution)).normalize().as_tuple().exponent
        return max(0, -int(exponent))

    @property
    def tick_range(self) -> tuple[int, int]:
        return self.to_tick(self.minimum), self.to_tick(self.maximum)

    def to_tick(self, value: float) -> int:
        return int(round(value / self.resolution))

    def from_tick(self, tick: int) -> float:
        return round(tick * self.resolution, 9)

    def clamp(self, value: float) -> float:
        return round(min(max(value, self.minimum), self.maximum), 9)

    def format(self, value: float, long_units: bool = False) -> str:
        shown = round(value, self.decimals) + 0.0
        units = self.units_long if long_units else self.units
        return f"{shown:.{self.decimals}f} {units}".strip()


class Settings:
    """Dictionary-backed settings with dotted-path access (e.g. ``settings.get("gui.layout.screen_margin")``)."""

    def __init__(self, data: dict[str, Any], path: Path, resources_dir: Path):
        self._data = data
        self.path = Path(path)
        self.resources_dir = Path(resources_dir)

    @classmethod
    def load(cls, path: str | Path, resources_dir: str | Path | None = None) -> "Settings":
        path = Path(path)
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        settings = cls(data, path, Path(resources_dir) if resources_dir else path.parent.parent)
        settings.validate()
        return settings

    def validate(self) -> None:
        missing = [name for name in REQUIRED_SECTIONS if name not in self._data]
        if missing:
            raise SettingsError(f"{self.path.name} is missing section(s): {', '.join(missing)}")
        self.axis_specs()

    def get(self, key_path: str, default: Any = _MISSING) -> Any:
        node: Any = self._data
        for part in key_path.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            elif default is _MISSING:
                raise SettingsError(f"Setting '{key_path}' not found in {self.path.name}")
            else:
                return default
        return node

    def set(self, key_path: str, value: Any) -> None:
        *parents, leaf = key_path.split(".")
        node = self._data
        for part in parents:
            node = node.setdefault(part, {})
        node[leaf] = value

    def to_json(self) -> str:
        return json.dumps(self._data, indent=2, ensure_ascii=False)

    def save(self, path: str | Path | None = None) -> Path:
        target = Path(path) if path else self.path
        target.write_text(self.to_json() + "\n", encoding="utf-8")
        return target

    def resolve_path(self, relative: str | Path) -> Path:
        return (self.resources_dir / relative).resolve()

    def feature_enabled(self, name: str) -> bool:
        return bool(self.get(f"gui.features.{name}", True))

    def color(self, role: str) -> str:
        """Resolve a theme role (or palette name) to a colour string usable in a stylesheet."""
        palette = self.get("theme.palette")
        value = self.get("theme.roles").get(role, role)
        return palette.get(value, value)

    def theme_colors(self) -> dict[str, str]:
        return {role: self.color(role) for role in self.get("theme.roles")}

    def axis_specs(self) -> list[AxisSpec]:
        """Merge each enabled axis entry with its driver's travel limits and units."""
        drivers = self.get("drivers")
        specs: list[AxisSpec] = []
        for entry in self.get("axes"):
            if not entry.get("enabled", True):
                continue
            driver_name = entry["driver"]
            if driver_name not in drivers:
                raise SettingsError(f"Axis '{entry['id']}' uses unknown driver '{driver_name}'")
            if not drivers[driver_name].get("enabled", True):
                continue
            options = drivers[driver_name].get("options", {})
            label = entry.get("label", entry["id"].upper())
            spec = AxisSpec(
                id=entry["id"],
                label=label,
                driver=driver_name,
                units=options.get("units", ""),
                units_long=options.get("units_long", "units"),
                action=options.get("action", f"Moving {label}"),
                minimum=float(options["min"]),
                maximum=float(options["max"]),
                home=float(options.get("home", 0.0)),
                resolution=float(entry.get("slider_resolution", 1.0)),
                fine_step=float(entry["fine_step"]),
                coarse_step=float(entry["coarse_step"]),
            )
            self._check_axis(spec)
            specs.append(spec)
        return specs

    @staticmethod
    def _check_axis(spec: AxisSpec) -> None:
        problems = []
        if not spec.minimum < spec.maximum:
            problems.append("min must be below max")
        if not spec.minimum <= spec.home <= spec.maximum:
            problems.append("home must lie within min..max")
        if not (spec.resolution > 0 and spec.fine_step > 0 and spec.coarse_step > 0):
            problems.append("resolution and jog steps must be positive")
        if not all(math.isfinite(v) for v in (spec.minimum, spec.maximum, spec.home)):
            problems.append("limits must be finite")
        if problems:
            raise SettingsError(f"Axis '{spec.id}': {'; '.join(problems)}")
