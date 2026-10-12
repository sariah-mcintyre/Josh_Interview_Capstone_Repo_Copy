"""Loading, saving and path resolution for Settings.json."""
import json
from pathlib import Path

RESOURCES_DIR = Path(__file__).resolve().parent.parent
SETTINGS_PATH = RESOURCES_DIR / "Settings" / "Settings.json"


def load_settings(path=SETTINGS_PATH):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_settings(settings, path=SETTINGS_PATH):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=4, ensure_ascii=False)


def resolve_path(relative_path):
    """Turn a path stored in Settings.json (relative to MicroPDV Resources) into an absolute Path."""
    return RESOURCES_DIR / relative_path
