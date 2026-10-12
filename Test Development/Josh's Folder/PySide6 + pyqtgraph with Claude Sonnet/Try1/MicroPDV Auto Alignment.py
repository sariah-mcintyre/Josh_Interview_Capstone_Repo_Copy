"""MicroPDV Auto Alignment - main executable.

Run with:  python "MicroPDV Auto Alignment.py"
Self-tests (command line only, no window):  python "MicroPDV Auto Alignment.py" --test [NAME ...]

This file only wires the project together and runs it; the work happens in the modules
under "MicroPDV Resources/code".
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "MicroPDV Resources" / "code"))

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


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="MicroPDV Auto Alignment")
    parser.add_argument("--test", nargs="*", metavar="NAME",
                        help="run command line tests instead of the GUI (no NAME runs all of them)")
    args = parser.parse_args(argv)
    if args.test is not None:
        return test.run(args.test)

    settings = su.load_settings()
    logger = lu.VerboseLogger.from_settings(settings)

    drivers: dict[str, dc.Driver] = d.build_drivers(settings, logger)
    controller = ac.AppController(
        settings, logger, drivers,
        optimizer=po.PowerOptimizer(settings, logger),
        vision=cvc.CenteringVision(settings, logger),
        experiment=e.Experiment(settings, logger),
    )
    try:
        return GUI.MicroPDVApp(settings, logger, controller).run()
    finally:
        controller.shutdown()


if __name__ == "__main__":
    sys.exit(main())
