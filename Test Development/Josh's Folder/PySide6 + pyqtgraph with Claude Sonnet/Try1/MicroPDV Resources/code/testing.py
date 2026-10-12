"""testing.py (test) - command line sub-tests for GUI features, drivers and their integration.

Run through the executable:
    python "MicroPDV Auto Alignment.py" --test            (all tests)
    python "MicroPDV Auto Alignment.py" --test drivers    (selected tests)
Results are printed to the terminal; GUI tests use Qt's offscreen platform (no window opens).
Placeholder output is captured into a buffer so the tests can check what was reported.
"""
from __future__ import annotations

import io
import os
import time
import threading
import traceback
from typing import Callable

import app_controller as ac
import computer_vision_centering as cvc
import driver_class as dc
import drivers as d
import experiment as e
import logging_utils as lu
import power_optimization as po
import settings_utils as su

TESTS: dict[str, Callable[[], None]] = {}


def register_test(name: str):
    def decorator(fn: Callable[[], None]) -> Callable[[], None]:
        TESTS[name] = fn
        return fn

    return decorator


def run(names: list[str] | None = None) -> int:
    """Run the named tests (all when empty). Returns 0 when every test passed."""
    selected = names or list(TESTS)
    unknown = [name for name in selected if name not in TESTS]
    if unknown:
        print(f"Unknown test(s): {', '.join(unknown)}. Available: {', '.join(TESTS)}")
        return 2
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # tests never open windows

    failures = 0
    for name in selected:
        started = time.monotonic()
        try:
            TESTS[name]()
        except Exception:
            failures += 1
            print(f"[FAIL] {name}\n{traceback.format_exc()}")
        else:
            print(f"[PASS] {name} ({time.monotonic() - started:.2f} s)")
    print(f"{len(selected) - failures}/{len(selected)} tests passed")
    return 1 if failures else 0


# --------------------------------------------------------------------------- helpers
def _check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _build_stack(task_delay_s: float = 0.05, configure: Callable[[su.Settings], None] | None = None):
    """Settings, a capturing logger and a controller wired to the placeholder drivers."""
    settings = su.load_settings()
    settings.set("process.placeholder_task_delay_s", task_delay_s)
    if configure is not None:
        configure(settings)
    buffer = io.StringIO()
    logger = lu.VerboseLogger(enabled=True, stream=buffer)
    controller = ac.AppController(
        settings, logger, d.build_drivers(settings, logger),
        optimizer=po.PowerOptimizer(settings, logger),
        vision=cvc.CenteringVision(settings, logger),
        experiment=e.Experiment(settings, logger),
    )
    return settings, logger, buffer, controller


def _wait_until(predicate: Callable[[], bool], what: str, timeout_s: float = 5.0) -> None:
    from PySide6.QtCore import QCoreApplication

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError(f"Timed out waiting for {what}")


def _idle(controller: ac.AppController) -> bool:
    return not controller.is_busy and not any(controller._pending_moves.values())


# --------------------------------------------------------------------------- tests
@register_test("settings")
def test_settings() -> None:
    import GUI_utils as gu

    settings = su.load_settings()
    for section in ("app", "paths", "process", "axes", "drivers", "gui", "visuals"):
        _check(section in settings.data, f"settings.json is missing section '{section}'")
    for role in settings.get("visuals.colors.roles"):
        _check(settings.color(role).startswith("#"), f"color role '{role}' does not resolve to a hex color")
    for axis in settings.axes():
        for key in ("id", "label", "verb_phrase", "unit", "unit_symbol", "min", "max", "slider_step", "decimals",
                    "start", "jog_fine", "jog_coarse"):
            _check(key in axis, f"axis '{axis.get('id')}' is missing '{key}'")
    for folder in ("saved_data", "visuals"):
        _check(settings.path(folder).is_dir(), f"folder for paths.{folder} does not exist")
    for key, spec in settings.get("visuals.logos").items():
        _check(settings.visual_path(spec["file"]).is_file(), f"logo file for '{key}' is missing")
    _check(settings.visual_path(settings.get("visuals.app_icon")).is_file(), "app icon file is missing")
    _check("$" not in gu.build_stylesheet(settings), "style sheet still contains unresolved $placeholders")


@register_test("logging")
def test_logging() -> None:
    buffer = io.StringIO()
    log = lu.VerboseLogger(enabled=True, stream=buffer)
    log.info("GUI", "hello")
    log.placeholder("Thing.method", "firing")
    log.poll("Thing.poll", "quiet")
    _check("[GUI] hello" in buffer.getvalue(), "info line missing")
    _check("[PLACEHOLDER] Thing.method: firing" in buffer.getvalue(), "placeholder line missing")
    _check("quiet" not in buffer.getvalue(), "poll line printed although log_polling is off")
    log.enabled = False
    before = buffer.getvalue()
    log.info("GUI", "hidden")
    log.placeholder("Thing.method", "hidden")
    _check(buffer.getvalue() == before, "verbose off still printed info/placeholder lines")
    log.warning("still shown")
    log.error("also shown")
    _check("[WARNING] still shown" in buffer.getvalue() and "[ERROR] also shown" in buffer.getvalue(),
           "warnings and errors must print even when verbose is off")
    log.enabled, log.log_polling = True, True
    log.poll("Thing.poll", "now visible")
    _check("now visible" in buffer.getvalue(), "poll line missing with log_polling on")


@register_test("drivers")
def test_drivers() -> None:
    settings = su.load_settings()
    buffer = io.StringIO()
    log = lu.VerboseLogger(enabled=True, stream=buffer)
    drivers = d.build_drivers(settings, log)

    motion = [drv for drv in drivers.values() if isinstance(drv, dc.MotionDriver)]
    _check(len(motion) == 2, "expected two motion drivers")
    _check(sum(isinstance(drv, dc.CameraDriver) for drv in drivers.values()) == 1, "expected one camera")
    _check(sum(isinstance(drv, dc.PowerMeterDriver) for drv in drivers.values()) == 1, "expected one PDV feed")

    try:
        motion[0].move_to("x", 1.0)
    except dc.DriverNotConnectedError:
        pass
    else:
        raise AssertionError("moving before connect() must raise DriverNotConnectedError")

    _check(all(drv.connect() for drv in drivers.values()), "connect() failed")
    stage, tip_tilt = drivers["xyz_stage"], drivers["tip_tilt_stage"]
    stage.move_to("x", 12.5)
    stage.move_by("y", -3)
    tip_tilt.move_by("tip", 100)
    _check(stage.poll_position() == {"x": 12.5, "y": -3.0, "z": 0.0}, "xyz positions wrong")
    _check(tip_tilt.poll_position("tip") == {"tip": 100.0}, "tip position wrong")
    _check("Translating X to +12.5 microns" in buffer.getvalue(), "move_to placeholder text missing")
    _check("Translating Y by -3 microns" in buffer.getvalue(), "move_by placeholder text missing")
    _check("Tipping by +100 microdegrees" in buffer.getvalue(), "tip placeholder text missing")

    frame = drivers["camera"].grab_frame()
    _check(frame.shape == (480, 640, 3) and not frame.any(), "camera frame should be a black 640x480 image")
    _check(drivers["pdv_feed"].read_power() == 0.0, "placeholder PDV power should be 0")
    _check(all(drv.test_connection() for drv in drivers.values()), "test_connection() failed")
    for drv in drivers.values():
        drv.disconnect()
    _check(not any(drv.is_connected for drv in drivers.values()), "disconnect() left a driver connected")

    settings.set("drivers.camera.type", "does_not_exist")
    try:
        d.build_drivers(settings, log)
    except ValueError:
        pass
    else:
        raise AssertionError("unknown driver type must raise ValueError")


@register_test("controller")
def test_controller() -> None:
    import GUI_utils as gu

    settings, logger, buffer, controller = _build_stack()
    gu.create_application(settings)
    positions, frames, powers, checks, statuses = [], [], [], [], []
    controller.position_changed.connect(lambda axis, value: positions.append((axis, value)))
    controller.frame_ready.connect(frames.append)
    controller.power_changed.connect(powers.append)
    controller.connections_checked.connect(checks.append)
    controller.status_changed.connect(statuses.append)
    try:
        controller.jog_axis("x", 5)  # before start(): must be refused, not queued
        _check("not running" in buffer.getvalue(), "request before start() should be refused with a warning")

        controller.start()
        _wait_until(lambda: _idle(controller), "initial connection")
        _check(checks and all(checks[-1].values()) and len(checks[-1]) == 4, "all four drivers should connect")
        _check(statuses[:2] == ["connecting", "idle"], f"unexpected status sequence {statuses}")

        _wait_until(lambda: len(frames) >= 2 and powers, "camera frames and PDV power from the poll threads")
        _check(not frames[0].any(), "camera frames should be black")
        threads = [*controller._pollers.values(), controller._motion_worker, controller._task_worker]
        _check(len(threads) == 5 and all(t.isRunning() for t in threads), "expected 5 running worker/poll threads")

        controller.jog_axis("x", 10)
        _check(controller.cur_pos["x"] == 10 and positions[-1] == ("x", 10.0), "jog must update cur_pos immediately")
        controller.move_axis_to("tip", 250)
        _wait_until(lambda: _idle(controller), "motion commands")
        _check(controller.drivers["xyz_stage"].poll_position("x")["x"] == 10, "driver did not receive the jog")
        _check(controller.drivers["tip_tilt_stage"].poll_position("tip")["tip"] == 250, "driver did not receive move")
        text = buffer.getvalue()
        _check("Translating X by +10 microns" in text and "Tipping to +250 microdegrees" in text,
               "motion placeholders did not report to the terminal")

        controller.jog_axis("x", 10_000)  # clamps to the travel limit (500)
        _check(controller.cur_pos["x"] == 500, "jog must be limited to the travel range")
        _wait_until(lambda: _idle(controller), "clamped jog")
        controller.jog_axis("x", 1)
        _check("already at the travel limit" in buffer.getvalue(), "jog beyond the limit should be ignored")

        # polling must not fight the commanded position while a move is pending, but must reconcile afterwards
        controller.drivers["xyz_stage"]._positions["z"] = 42.0
        _wait_until(lambda: controller.cur_pos["z"] == 42.0, "motor poll thread to report the new z position")

        controller.center()
        _check(controller.is_busy and statuses[-1] == "centering", "center() should mark the controller busy")
        controller.align()  # refused while busy
        _check("Busy (centering)" in buffer.getvalue(), "second long task should be refused while busy")
        _wait_until(lambda: _idle(controller), "centering")
        controller.align()
        _wait_until(lambda: _idle(controller) and statuses[-1] == "idle", "alignment")
        text = buffer.getvalue()
        _check("Computer vision centering" in text and "optimizing power" in text, "center/align placeholders silent")

        threading.Thread(target=controller.move_axis_by_blocking, args=("y", 5.0)).start()
        _wait_until(lambda: controller.cur_pos["y"] == 5.0, "blocking move from an algorithm thread")

        controller.test_connections()
        _wait_until(lambda: _idle(controller) and len(checks) >= 2, "connection test")
        _check(all(checks[-1].values()), "connection test should pass for placeholder drivers")

        controller.set_verbose(False)
        before = buffer.getvalue()
        controller.jog_axis("y", -1)
        _wait_until(lambda: _idle(controller), "silent jog")
        _check(buffer.getvalue() == before, "verbose off must silence placeholder output")
        controller.set_verbose(True)
        _check(buffer.getvalue().rstrip().endswith("Verbose terminal ON"), "verbose on should announce itself")
    finally:
        controller.shutdown()
    _check(not any(t.isRunning() for t in threads), "threads still running after shutdown")
    _check(not any(drv.is_connected for drv in controller.drivers.values()), "drivers still connected")


@register_test("faults")
def test_faults() -> None:
    import GUI_utils as gu

    def remove_hardware(settings) -> None:
        settings.set("drivers.camera.enabled", False)
        settings.set("drivers.tip_tilt_stage.enabled", False)

    settings, logger, buffer, controller = _build_stack(configure=remove_hardware)
    gu.create_application(settings)
    statuses = []
    controller.status_changed.connect(statuses.append)
    try:
        _check("Axis 'tip' has no motion driver" in buffer.getvalue(), "an axis without a driver should warn at start-up")
        controller.start()
        _wait_until(lambda: _idle(controller), "start-up without a camera")

        controller.move_axis_to("tip", 10)
        _check(controller.cur_pos["tip"] == 0 and "no motion driver; request ignored" in buffer.getvalue(),
               "a request for an axis without a driver must be ignored with a warning")

        controller.center()  # no camera -> the task fails, the error is reported, the app keeps running
        _wait_until(lambda: _idle(controller), "failing centering task")
        _check("center failed: RuntimeError: no camera driver is configured" in buffer.getvalue(),
               "task errors must be reported")
        _check(statuses[-1] == "error", "status should show the error")

        controller.drivers["xyz_stage"].disconnect()  # moving unconnected hardware fails but must not crash
        controller.jog_axis("x", 5)
        _wait_until(lambda: _idle(controller), "failing move")
        _check("DriverNotConnectedError" in buffer.getvalue(), "a move on unconnected hardware must be reported")
        controller.drivers["xyz_stage"].connect()
        controller.jog_axis("x", 5)
        _wait_until(lambda: _idle(controller) and statuses[-1] == "idle", "successful move clears the error status")
    finally:
        controller.shutdown()


@register_test("gui_options")
def test_gui_options() -> None:
    """Every control can be suppressed in settings.json without breaking the screens."""
    import GUI

    names = list(su.load_settings().get("gui.controls"))
    for suppressed in [[name] for name in names] + [names]:
        def configure(settings, suppressed=suppressed) -> None:
            for name in suppressed:
                settings.set(f"gui.controls.{name}.enabled", False)

        settings, logger, buffer, controller = _build_stack(configure=configure)
        app = GUI.MicroPDVApp(settings, logger, controller)
        try:
            app.logo_screen.show()
            app.control_screen.show()
            controller.start()
            _wait_until(lambda: _idle(controller), f"start-up with {suppressed} suppressed")
            control = app.control_screen
            _check(("axis_sliders" in suppressed) == (not control.sliders), f"sliders vs {suppressed}")
            _check(("jog_buttons" in suppressed) == (not control.jog_buttons), f"jog buttons vs {suppressed}")
            _check(("camera_feed" in suppressed) == (control.camera_view is None), f"camera vs {suppressed}")
            _check(("status_readout" in suppressed) == (control.status_label is None), f"status vs {suppressed}")
            for name in ("center", "align", "test_connections", "explain_controls", "settings", "power_off"):
                _check((name in suppressed) == (name not in control.buttons), f"button '{name}' vs {suppressed}")
            _check("ERROR" not in buffer.getvalue(), f"errors reported with {suppressed} suppressed")
        finally:
            controller.shutdown()
            for screen in (app.logo_screen, app.control_screen):
                screen.close()


@register_test("gui")
def test_gui() -> None:
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QEnterEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel

    import GUI

    settings, logger, buffer, controller = _build_stack()
    app = GUI.MicroPDVApp(settings, logger, controller)
    logo, control = app.logo_screen, app.control_screen

    def label_text(screen) -> str:
        return screen.findChild(QLabel, "InfoMessage").text()

    try:
        logo.show()
        _check(logo.verbose_checkbox.isChecked(), "verbose terminal should start checked")
        logo.verbose_checkbox.setChecked(False)
        _check(not controller.verbose and not control.verbose_checkbox.isChecked(), "verbose toggle must propagate")
        logo.verbose_checkbox.setChecked(True)

        logo.settings_button.click()
        _check(app.settings_screen.isVisible() and label_text(app.settings_screen) == "Settings set here",
               "settings screen should show 'Settings set here'")
        app.settings_screen.close()

        logo.start_button.click()
        _check(control.isVisible() and not logo.isVisible(), "Start should close the logo screen and open controls")
        _wait_until(lambda: _idle(controller) and controller.status == "idle", "controller start-up")
        _wait_until(lambda: control.camera_view._frame_shape == (480, 640), "first camera frame")
        _check(not control.camera_view._image.image.any(), "camera feed should be black")

        # hover highlight around the slider
        frame = control.sliders["x"]
        QApplication.sendEvent(frame, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
        _check(frame.hovered, "slider frame should highlight when the mouse enters")
        QApplication.sendEvent(frame, QEvent(QEvent.Type.Leave))
        _check(not frame.hovered, "slider frame should un-highlight when the mouse leaves")

        # dragging the slider: live readout, one terminal report and cur_pos update on release
        slider = control.sliders["x"].slider
        slider.setSliderDown(True)
        slider.setValue(slider.value() + 120)
        _check(control.readouts["x"].value_label.text() == "+120.0 µm", "readout should follow the slider while dragging")
        _check("Slider X" not in buffer.getvalue(), "dragging must not report until released")
        slider.setSliderDown(False)
        _check("Slider X released at +120 microns" in buffer.getvalue(), "slider release not reported")
        _check(controller.cur_pos["x"] == 120, "slider must update cur_pos")

        # keyboard / wheel change commits after a short delay
        slider.setValue(slider.value() - 20)
        _wait_until(lambda: controller.cur_pos["x"] == 100, "debounced slider commit")

        # jog buttons: coarse -, fine -, fine +, coarse +
        _wait_until(lambda: _idle(controller), "slider moves")
        for button, expected in zip(control.jog_buttons["x"], (-10, -1, 1, 10)):
            before = controller.cur_pos["x"]
            button.click()
            _check(controller.cur_pos["x"] == before + expected, f"jog {expected:+d} did not change cur_pos")
            _check(f"Jog X pressed: {expected:+g} microns" in buffer.getvalue(), f"jog {expected:+d} not reported")
        control.jog_buttons["tip"][3].click()
        _wait_until(lambda: _idle(controller), "jog moves")
        _check("Tipping by +100 microdegrees" in buffer.getvalue(), "tip jog placeholder did not report")
        _check(control.readouts["tip"].value_label.text() == "+100 µdeg", "tip readout wrong")

        # long tasks lock the motion controls while they run
        control.buttons["center"].click()
        _check(not control.buttons["center"].isEnabled() and not control.sliders["x"].isEnabled(),
               "controls should be locked while a task runs")
        _wait_until(lambda: control.buttons["center"].isEnabled(), "centering to finish")
        control.buttons["align"].click()
        _wait_until(lambda: control.buttons["align"].isEnabled(), "alignment to finish")
        _check("Center button pressed" in buffer.getvalue() and "optimizing power" in buffer.getvalue(),
               "center/align not reported")

        control.buttons["test_connections"].click()
        _wait_until(lambda: "4/4 OK" in control.status_label.text(), "connection test result in the status text")

        control.buttons["explain_controls"].click()
        _check(app.explain_screen.isVisible() and label_text(app.explain_screen) == "Explain controls here",
               "explain screen should show 'Explain controls here'")
        QTest.keyClick(app.explain_screen, Qt.Key.Key_Escape)
        _check(not app.explain_screen.isVisible(), "Esc should close the explain screen")
        control.buttons["settings"].click()
        _check(app.settings_screen.isVisible(), "settings button on the control screen should open settings")
        app.settings_screen.close()

        control.verbose_checkbox.setChecked(False)
        _check(not controller.verbose and not logo.verbose_checkbox.isChecked(), "control screen verbose toggle")
        control.verbose_checkbox.setChecked(True)

        control.buttons["power_off"].click()
        _check(not any(t.isRunning() for t in controller._pollers.values()), "Power Off should stop the threads")
        _check(not any(drv.is_connected for drv in controller.drivers.values()), "Power Off should disconnect")
    finally:
        controller.shutdown()
        for screen in (logo, control, app.settings_screen, app.explain_screen):
            screen.close()
