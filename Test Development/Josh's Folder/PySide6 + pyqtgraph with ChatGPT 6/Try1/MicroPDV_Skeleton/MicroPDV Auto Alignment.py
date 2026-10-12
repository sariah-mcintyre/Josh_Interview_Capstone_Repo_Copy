"""MicroPDV Auto Alignment application entry point."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
RESOURCES = ROOT / "MicroPDV Resources"
CODE = RESOURCES / "code"
sys.path.insert(0, str(CODE))

from app_controller import AppController
from GUI import run_gui
from settings_manager import SettingsManager
from logging_setup import configure_logging


def main() -> int:
    settings = SettingsManager(RESOURCES / "Settings" / "Settings.json")
    configure_logging(settings)
    controller = AppController(settings)
    return run_gui(controller, settings, RESOURCES)


if __name__ == "__main__":
    raise SystemExit(main())
