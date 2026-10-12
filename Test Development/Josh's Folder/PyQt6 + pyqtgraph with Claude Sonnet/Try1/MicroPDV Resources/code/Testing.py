"""Small command-line tests for isolated driver, settings and GUI features. Run: python "MicroPDV Auto Alignment.py" --test"""
import os
import traceback

import Computer_Vision_Centering as cvc
import Drivers as d
import Logging_utils as lu
import Power_Optimization as po
import Settings_utils as su


def test_settings_load():
    settings = su.load_settings()
    assert settings["axes"], "no axes defined"
    assert {"theme", "controls"} <= set(settings["gui"])


def test_driver_clamping_and_jog():
    settings = su.load_settings()
    axis = d.build_hardware(settings).axes["x"]
    axis.move_to(5)
    assert axis.get_position() == 5
    axis.move_by(-2)
    assert axis.get_position() == 3
    axis.move_to(10 ** 9)
    assert axis.get_position() == axis.limits[1]


def test_unknown_driver_rejected():
    try:
        d._build("DoesNotExist", "x", {})
    except ValueError:
        return
    raise AssertionError("unknown driver type was accepted")


def test_placeholders_run():
    settings = su.load_settings()
    hardware = d.build_hardware(settings)
    hardware.connect_all()
    assert cvc.get_camera_frame(hardware.camera) is None
    cvc.center_fiber(hardware, settings)
    po.optimize_power(hardware, settings)
    hardware.disconnect_all()


def test_axis_control_gui():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    import GUI_utils as gu
    app = QApplication.instance() or QApplication([])
    settings = su.load_settings()
    app.setStyleSheet(gu.build_stylesheet(settings["gui"]["theme"]))
    axis = d.build_hardware(settings).axes["y"]
    control = gu.AxisControl(axis, settings["gui"]["controls"], settings["gui"]["theme"])
    control.jog(10)
    assert axis.get_position() == 10 and control.slider.value() == 10
    control.slider.setValue(-25)
    assert axis.get_position() == -25 and control.readout.text().startswith("-25")


TESTS = [test_settings_load, test_driver_clamping_and_jog, test_unknown_driver_rejected,
         test_placeholders_run, test_axis_control_gui]


def run_all():
    failures = 0
    for test in TESTS:
        try:
            test()
            lu.always("Testing", f"PASS  {test.__name__}")
        except Exception:
            failures += 1
            lu.always("Testing", f"FAIL  {test.__name__}\n{traceback.format_exc()}")
    lu.always("Testing", f"{len(TESTS) - failures}/{len(TESTS)} tests passed")
    return failures


if __name__ == "__main__":
    raise SystemExit(run_all())
