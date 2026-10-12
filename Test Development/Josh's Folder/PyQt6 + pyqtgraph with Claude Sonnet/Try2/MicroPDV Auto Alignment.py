"""MicroPDV Auto Alignment - main executable.

Project flow: load settings -> build drivers -> build vision / optimization / experiment -> build the
controller -> hand the controller to the GUI.  Everything else lives in "MicroPDV Resources/code".

    python "MicroPDV Auto Alignment.py"                 start the application
    python "MicroPDV Auto Alignment.py" --test          run every command-line test (no window needed)
    python "MicroPDV Auto Alignment.py" --test drivers  run one group (settings, drivers, threads, controller, gui)
"""
import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
RESOURCES_DIR = ROOT_DIR / "MicroPDV Resources"
SETTINGS_FILE = RESOURCES_DIR / "Settings" / "settings.json"
sys.path.insert(0, str(RESOURCES_DIR / "code"))

import app_controller as ac  # noqa: E402
import computer_vision_centering as cvc  # noqa: E402
import driver_class as dc  # noqa: E402
import drivers as d  # noqa: E402
import experiment as e  # noqa: E402
import GUI  # noqa: E402
import logging_utils as lu  # noqa: E402
import power_optimization as po  # noqa: E402
import settings_utils as su  # noqa: E402
import testing as test  # noqa: E402


def build_controller(settings: su.Settings) -> ac.AppController:
    """Wire hardware, algorithms and the controller together (nothing is started yet)."""
    hardware: dict[str, dc.Driver] = d.build_drivers(settings)
    vision = cvc.CenteringVision(settings, hardware)
    optimizer = po.PowerOptimizer(settings, hardware)
    experiment = e.Experiment(settings)
    return ac.AppController(settings, hardware, vision, optimizer, experiment)


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MicroPDV Auto Alignment")
    parser.add_argument("--test", nargs="*", metavar="NAME",
                        help="run command-line tests instead of the GUI (all, a group, or specific test names)")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    settings = su.Settings.load(SETTINGS_FILE, RESOURCES_DIR)
    lu.configure_logger(settings)
    if args.test is not None:
        return test.run(args.test, settings, build_controller)
    lu.get_logger().notice(f"{settings.get('app.name')} v{settings.get('app.version')} starting "
                           f"(verbose terminal {'ON' if lu.get_logger().verbose else 'OFF'})")
    return GUI.MicroPDVGui(settings, build_controller(settings)).run()


if __name__ == "__main__":
    sys.exit(main())
