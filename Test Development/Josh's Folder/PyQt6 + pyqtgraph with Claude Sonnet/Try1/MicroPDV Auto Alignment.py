"""MicroPDV Auto Alignment: main executable. Keep this file short; it only describes the project flow.

Install layout (this file sits next to the "MicroPDV Resources" folder):
    MicroPDV Auto Alignment.py
    MicroPDV Resources/code, Saved Data, Settings, GUI Visuals
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "MicroPDV Resources" / "code"))

import Computer_Vision_Centering as cvc  # noqa: E402
import Driver_Class as dc  # noqa: E402
import Drivers as d  # noqa: E402
import Experiment as e  # noqa: E402
import GUI  # noqa: E402
import Logging_utils as lu  # noqa: E402
import Power_Optimization as po  # noqa: E402
import Settings_utils as su  # noqa: E402
import Testing as test  # noqa: E402


class Workflow:
    """The actions the GUI can trigger. Each one hands off to the module that owns that job."""

    def __init__(self, hardware: dc.Hardware, settings):
        self.hardware = hardware
        self.settings = settings

    def get_camera_frame(self):
        return cvc.get_camera_frame(self.hardware.camera)

    def center(self):
        cvc.center_fiber(self.hardware, self.settings)

    def align(self):
        po.optimize_power(self.hardware, self.settings)

    def run_experiment(self):
        e.run_experiment(self.hardware, self.settings)


def main():
    if "--test" in sys.argv:
        return test.run_all()

    settings = su.load_settings()
    lu.set_verbose(settings["terminal"]["verbose"])

    hardware = d.build_hardware(settings)
    hardware.connect_all()
    po.connect_third_party_software()
    try:
        return GUI.Application(settings, hardware, Workflow(hardware, settings)).run()
    finally:
        hardware.disconnect_all()


if __name__ == "__main__":
    sys.exit(main())
