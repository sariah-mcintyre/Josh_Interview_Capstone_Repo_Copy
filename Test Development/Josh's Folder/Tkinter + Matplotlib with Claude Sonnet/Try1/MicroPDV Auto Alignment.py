"""MicroPDV Auto Alignment - main executable.

Run the application:   python "MicroPDV Auto Alignment.py"
Start with verbose off: python "MicroPDV Auto Alignment.py" --quiet
Run command-line tests: python "MicroPDV Auto Alignment.py" --test [all|settings|drivers|processes|controller|gui]

This script only wires the pieces together and starts the GUI:
settings -> drivers -> vision / optimization / experiment -> controller -> GUI.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "MicroPDV Resources" / "code"))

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


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MicroPDV Auto Alignment")
    parser.add_argument("--quiet", action="store_true", help="start with the verbose terminal turned off")
    parser.add_argument("--test", nargs="?", const="all", choices=test.available_tests(),
                        help="run command-line tests instead of opening the GUI")
    return parser.parse_args(argv)


def build_system(settings, reporter) -> ac.AppController:
    """Create the drivers and the processes that use them, and hand them to the controller."""
    drivers: dict[str, dc.Driver] = d.build_drivers(settings, reporter)
    centering = cvc.CenteringProcess(settings, drivers, reporter)
    optimizer = po.PowerOptimizer(settings, drivers, reporter)
    experiment = e.Experiment(settings, drivers, reporter)
    return ac.AppController(settings, drivers, centering, optimizer, experiment, reporter)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        settings = su.load_settings()
        if args.test:
            return test.run(args.test, settings, build_system)
        reporter = lu.TerminalReporter(enabled=settings.get("app.verbose_default") and not args.quiet)
        controller = build_system(settings, reporter)
        app = GUI.MicroPDVApp(settings, controller, reporter)
    except (su.SettingsError, dc.DriverError) as exc:
        print(f"Startup error: {exc}", file=sys.stderr)
        return 1
    reporter.always(f"{settings.get('app.title')} started (verbose terminal "
                    f"{'ON' if reporter.enabled else 'OFF'})", "MAIN")
    app.run()
    reporter.always("Application closed", "MAIN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
