"""Command-line sub-tests for isolated pieces (settings, drivers, threads, controller) and the GUI.

Run from the executable:
    python "MicroPDV Auto Alignment.py" --test                 every test
    python "MicroPDV Auto Alignment.py" --test drivers gui     whole groups
    python "MicroPDV Auto Alignment.py" --test slider_and_jog  one test by name

Results are printed to the terminal. GUI tests use Qt's offscreen platform, so no window appears.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
import time
from dataclasses import dataclass
from typing import Callable

import driver_class as dc
import drivers as d
import GUI
import GUI_utils as gu
import logging_utils as lu
import settings_utils as su
import thread_utils as tu

GROUPS = ("settings", "drivers", "threads", "controller", "gui")


@dataclass
class Case:
    group: str
    name: str
    func: Callable[["Context"], None]


CASES: list[Case] = []


def case(group: str):
    """Register a test function in one of GROUPS (its name minus the 'test_' prefix becomes the test name)."""
    def register(func):
        CASES.append(Case(group, func.__name__.removeprefix("test_"), func))
        return func
    return register


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


class Context:
    """Tools shared by the tests: fresh controllers/GUIs, terminal capture, and Qt event pumping."""

    def __init__(self, settings: su.Settings, build_controller):
        self.settings = settings
        self.build_controller = build_controller
        self._app = None
        self._controllers = []
        self._guis = []
        self._excepthook = sys.excepthook

    @property
    def app(self):
        if self._app is None:
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
            from PyQt6.QtWidgets import QApplication
            self._app = QApplication.instance() or QApplication([])
        return self._app

    def controller(self):
        self.app
        controller = self.build_controller(self.settings)
        self._controllers.append(controller)
        return controller

    def gui(self):
        gui = GUI.MicroPDVGui(self.settings, self.controller())
        self._guis.append(gui)
        return gui

    @contextlib.contextmanager
    def capture(self):
        """Collect everything printed to the terminal (the verbose log) inside the with-block."""
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            yield buffer

    def pump(self, seconds: float = 0.05) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.005)

    def wait_until(self, predicate: Callable[[], bool], timeout: float = 5.0, what: str = "condition") -> None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.app.processEvents()
            if predicate():
                return
            time.sleep(0.005)
        raise AssertionError(f"timed out waiting for {what}")

    def settle(self, controller) -> None:
        """Wait for queued hardware work to finish and for its signals to reach the GUI thread."""
        check(controller.wait_idle(10), "command worker did not become idle")
        self.wait_until(lambda: controller.busy_task is None, what="busy task to clear")
        self.pump(0.1)

    def start_controller(self, controller) -> None:
        with contextlib.redirect_stdout(io.StringIO()):          # start-up chatter is not part of the test output
            controller.start()
            self.settle(controller)

    def reset(self) -> None:
        lu.get_logger().set_verbose(True)

    def cleanup(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):          # shutdown chatter is not part of the test output
            for gui in self._guis:
                for window in (gui.logo, gui.control, gui.settings_screen, gui.explain_screen):
                    if window is not None:
                        window.close()
            for controller in self._controllers:
                controller.shutdown()
            if self._app is not None:
                self._app.processEvents()
        self._guis.clear()
        self._controllers.clear()
        sys.excepthook = self._excepthook


# ---- settings ----------------------------------------------------------------------------------------

@case("settings")
def test_settings_axes(ctx: Context) -> None:
    specs = ctx.settings.axis_specs()
    enabled = [entry for entry in ctx.settings.get("axes") if entry.get("enabled", True)]
    check(len(specs) == len(enabled) > 0, "axis_specs() should return every enabled axis")
    check(len({spec.id for spec in specs}) == len(specs), "axis ids must be unique")
    for spec in specs:
        low, high = spec.tick_range
        check(low < high, f"{spec.id}: slider range is empty")
        check(spec.from_tick(spec.to_tick(spec.home)) == spec.home, f"{spec.id}: home does not land on a slider tick")
        check(spec.clamp(spec.maximum * 10) == spec.maximum, f"{spec.id}: clamp above max failed")
        check(spec.clamp(spec.minimum * 10) == spec.minimum, f"{spec.id}: clamp below min failed")
        check(spec.units in spec.format(spec.home), f"{spec.id}: format() should include units")


@case("settings")
def test_settings_access(ctx: Context) -> None:
    check(ctx.settings.get("gui.layout.screen_margin") > 0, "dotted get failed")
    check(ctx.settings.get("no.such.key", "fallback") == "fallback", "default value not returned")
    try:
        ctx.settings.get("no.such.key")
    except su.SettingsError:
        pass
    else:
        raise AssertionError("missing key without default should raise SettingsError")
    check(ctx.settings.color("background") == ctx.settings.get("theme.palette.navy"), "role -> palette lookup failed")
    check(ctx.settings.to_json().strip().startswith("{"), "to_json() failed")


# ---- drivers ---------------------------------------------------------------------------------------------

@case("drivers")
def test_driver_lifecycle(ctx: Context) -> None:
    drivers = d.build_drivers(ctx.settings)
    check(len(drivers) > 0, "no drivers were built")
    with ctx.capture() as output:
        for name, driver in drivers.items():
            check(not driver.is_connected, f"{name} should start disconnected")
            check(driver.connect() and driver.is_connected, f"{name} failed to connect")
            check(driver.poll() is not None, f"{name} returned nothing from poll()")
            check(driver.test_connection(), f"{name} failed test_connection()")
            driver.disconnect()
            check(not driver.is_connected, f"{name} should be disconnected afterwards")
    check("[PLACEHOLDER]" in output.getvalue(), "placeholder drivers should report to the terminal")


@case("drivers")
def test_motion_driver(ctx: Context) -> None:
    stage = d.get_driver(d.build_drivers(ctx.settings), "stage_x", dc.MotionDriver, required=True)
    with ctx.capture() as output:
        try:
            stage.move(1.0)
        except dc.DriverError:
            pass
        else:
            raise AssertionError("moving a disconnected stage should raise DriverError")
        stage.connect()
        stage.move(25.0)
        check(stage.poll_position() == 25.0, "poll_position() should return the last move")
        check(stage.move_by(-5.0) == 20.0 and stage.poll_position() == 20.0, "move_by() failed")
        stage.move(stage.maximum * 10)
        check(stage.poll_position() == stage.maximum, "moves must be limited to the travel range")
        check(stage.home() == stage.home_position and stage.poll_position() == stage.home_position, "home() failed")
    check("Translating X by +25.00 microns" in output.getvalue(), "move should print 'Translating X by ## microns'")


@case("drivers")
def test_driver_registry(ctx: Context) -> None:
    for abstract in (dc.Driver, dc.MotionDriver, dc.CameraDriver, dc.SensorDriver):
        try:
            abstract("x", {"min": 0, "max": 1})
        except TypeError:
            continue
        raise AssertionError(f"{abstract.__name__} should be abstract")
    broken = su.Settings({"drivers": {"bad": {"class": "NoSuchDriver"}}}, ctx.settings.path, ctx.settings.resources_dir)
    try:
        d.build_drivers(broken)
    except KeyError:
        pass
    else:
        raise AssertionError("unknown driver class should raise KeyError")
    try:
        d.get_driver(d.build_drivers(ctx.settings), "camera", dc.MotionDriver)
    except TypeError:
        pass
    else:
        raise AssertionError("get_driver() should reject the wrong driver family")


# ---- threads --------------------------------------------------------------------------------------------------

@case("threads")
def test_command_worker(ctx: Context) -> None:
    from PyQt6.QtCore import Qt
    ctx.app
    worker = tu.CommandWorker()
    ran, failures = [], []
    worker.command_failed.connect(lambda name, message: failures.append((name, message)),
                                  Qt.ConnectionType.DirectConnection)
    worker.submit("move", ran.append, 1, key="move")
    worker.submit("move", ran.append, 2, key="move")      # replaces the pending command with the same key
    worker.submit("other", ran.append, "other")
    worker.submit("boom", lambda: 1 / 0)
    worker.submit("after", ran.append, "after")
    worker.start()
    try:
        check(worker.wait_idle(5), "worker never became idle")
    finally:
        check(worker.stop(), "worker did not stop")
    check(ran == [2, "other", "after"], f"commands ran as {ran}")
    check(len(failures) == 1 and failures[0][0] == "boom", "failing command should emit command_failed")


@case("threads")
def test_poll_worker(ctx: Context) -> None:
    from PyQt6.QtCore import Qt
    ctx.app
    counter = {"n": 0}

    def poll():
        counter["n"] += 1
        if counter["n"] == 1:
            return None                      # None must be skipped
        if counter["n"] == 2:
            raise RuntimeError("sensor offline")
        return counter["n"]

    worker = tu.PollWorker("test-poller", poll, 10)
    readings, errors = [], []
    worker.reading.connect(readings.append, Qt.ConnectionType.DirectConnection)
    worker.poll_failed.connect(errors.append, Qt.ConnectionType.DirectConnection)
    worker.start()
    time.sleep(0.25)
    check(worker.stop(), "poll worker did not stop")
    check(len(readings) >= 3 and readings[0] >= 3, f"unexpected readings {readings}")
    check(len(errors) == 1 and "sensor offline" in errors[0], f"poll error should be reported once: {errors}")
    n_after = counter["n"]
    time.sleep(0.05)
    check(counter["n"] == n_after, "poll worker kept polling after stop()")


@case("threads")
def test_cancel_token(ctx: Context) -> None:
    token = tu.CancelToken()
    check(token.sleep(0.01) is False and not token.cancelled, "an un-cancelled sleep should time out")
    token.cancel()
    check(token.sleep(5) is True and token.cancelled, "a cancelled sleep should return immediately")
    token.reset()
    check(not token.cancelled, "reset() should clear the cancel flag")


# ---- controller ------------------------------------------------------------------------------------------------

@case("controller")
def test_controller_input_paths(ctx: Context) -> None:
    controller = ctx.controller()
    busy_events = []
    controller.busy_changed.connect(lambda busy, task: busy_events.append((busy, task)))
    with ctx.capture() as output:
        ctx.start_controller(controller)
        controller.request_move("x", 12.5)
        controller.request_jog("tip", 100.0)
        controller.request_jog("tilt", -50.0)
        ctx.settle(controller)
        controller.center()
        ctx.settle(controller)
        controller.align()
        ctx.settle(controller)
        controller.test_connections()
        ctx.settle(controller)
    text = output.getvalue()
    for expected in ("Translating X by +12.50 microns", "Tipping by +100.00 microdegrees", "Tilting by -50.00 microdegrees",
                     "Centering fiber", "Optimizing power", "CENTER button pressed", "ALIGN button pressed",
                     "Test Connections button pressed", "stage_x: connection OK"):
        check(expected in text, f"terminal output is missing '{expected}'")
    check(controller.target("x") == 12.5 and controller.target("tip") == 100.0, "targets were not updated")
    check((True, "center") in busy_events and (False, "center") in busy_events, "busy_changed not emitted for center")


@case("controller")
def test_jog_limits_and_bursts(ctx: Context) -> None:
    controller = ctx.controller()
    spec = controller.axis_specs[0]
    with ctx.capture() as output:
        ctx.start_controller(controller)
        for _ in range(int(spec.maximum / spec.coarse_step) + 3):
            controller.request_jog(spec.id, spec.coarse_step)
        ctx.settle(controller)
        check(controller.target(spec.id) == spec.maximum, "jogging must stop at the travel limit")
        for value in range(0, 60):
            controller.request_move(spec.id, float(value))
        ctx.settle(controller)
    check("already at the travel limit" in output.getvalue(), "hitting the limit should be reported")
    final = controller._motion_driver(spec.id).poll_position()
    check(final == 59.0 == controller.target(spec.id), f"a burst of moves must end at the last target, got {final}")


@case("controller")
def test_verbose_toggle(ctx: Context) -> None:
    controller = ctx.controller()
    changes = []
    controller.verbose_changed.connect(changes.append)
    ctx.start_controller(controller)
    with ctx.capture() as output:
        controller.set_verbose(False)
        controller.request_move("y", 5.0)
        controller.request_move("nope", 1.0)           # warnings still print with verbose off
        controller.center()
        controller.align()                              # refused: center is still running
        ctx.settle(controller)
    text = output.getvalue()
    check("Translating" not in text and "Centering" not in text, "verbose off must silence placeholder messages")
    check("Verbose terminal OFF" in text, "turning verbose off should be announced")
    check("Ignored align" in text and "unknown axis 'nope'" in text, "warnings must be shown even when verbose is off")
    with ctx.capture() as output:
        controller.set_verbose(True)
        controller.request_move("y", 6.0)
        ctx.settle(controller)
    check("Translating Y by +1.00 microns" in output.getvalue(), "verbose on should restore placeholder messages")
    check(changes == [False, True], f"verbose_changed emitted {changes}")


@case("controller")
def test_motion_locked_while_busy(ctx: Context) -> None:
    controller = ctx.controller()
    ctx.start_controller(controller)
    with ctx.capture() as output:
        controller.center()
        controller.request_move("x", 30.0)
        ctx.settle(controller)
    check("Ignored slider move" in output.getvalue(), "moves should be refused while centering")
    check(controller.target("x") == 0.0, "a refused move must not change the target")


@case("controller")
def test_pollers_feed_signals(ctx: Context) -> None:
    controller = ctx.controller()
    frames, powers, positions = [], [], []
    controller.frame_ready.connect(frames.append)
    controller.power_updated.connect(powers.append)
    controller.position_changed.connect(lambda axis, value, source: positions.append((axis, value, source)))
    with ctx.capture():
        ctx.start_controller(controller)
        ctx.wait_until(lambda: frames and powers, timeout=3, what="camera and power polls")
    check(frames[0].shape == (480, 640) and not frames[0].any(), "camera placeholder should be a black frame")
    check(powers[0] == -40.0, f"unexpected power reading {powers[0]}")
    check({axis for axis, _value, source in positions if source == "init"} == {s.id for s in controller.axis_specs},
          "every axis should be synced after connecting")


@case("controller")
def test_shutdown(ctx: Context) -> None:
    controller = ctx.controller()
    with ctx.capture():
        ctx.start_controller(controller)
        controller.power_off()
        controller.shutdown()                      # second call must be harmless
    check(not controller.is_started, "controller should be stopped")
    check(all(not driver.is_connected for driver in controller.drivers.values()), "drivers should be disconnected")
    check(all(not poller.isRunning() for poller in controller._pollers), "pollers should have stopped")
    check(not controller._commands.isRunning(), "command worker should have stopped")


# ---- GUI (offscreen) ------------------------------------------------------------------------------------------------

def _open_controls(ctx: Context) -> tuple["GUI.MicroPDVGui", "GUI.ControlScreen"]:
    gui = ctx.gui()
    gui.logo.show()
    with ctx.capture():
        gui.logo.start_button.click()
        ctx.settle(gui.controller)
    return gui, gui.control


@case("gui")
def test_theme_and_stylesheet(ctx: Context) -> None:
    ctx.app
    for role in ctx.settings.get("theme.roles"):
        check(gu.parse_color(ctx.settings.color(role)).isValid(), f"theme role '{role}' is not a valid colour")
    sheet = gu.build_stylesheet(ctx.settings)
    check("@" not in sheet, "unresolved @token@ left in the stylesheet")
    check(ctx.settings.color("background").lower() in sheet.lower(), "background colour missing from stylesheet")
    created = gu.ensure_placeholder_visuals(ctx.settings)
    for key in ctx.settings.get("placeholder_visuals"):
        check(ctx.settings.resolve_path(ctx.settings.get(f"visuals.{key}")).exists(), f"visual '{key}' is missing")
    check(created == [] or all(path.exists() for path in created), "placeholder visuals were not written")


@case("gui")
def test_logo_screen(ctx: Context) -> None:
    gui = ctx.gui()
    gui.logo.show()
    check(gui.logo.verbose_check.isChecked(), "verbose check box should default to checked")
    with ctx.capture() as output:
        gui.logo.settings_button.click()
        check(gui.settings_screen.isVisible(), "Settings should open the settings screen")
        check(gui.settings_screen.text_label.text() == "Settings set here", "settings screen text")
        gui.logo.start_button.click()
        ctx.settle(gui.controller)
    check(gui.control is not None and gui.control.isVisible(), "Start should open the control screen")
    check(not gui.logo.isVisible(), "Start should close the logo screen")
    check(gui.control.verbose_check.isChecked(), "control screen should inherit the verbose setting")
    check("Start button pressed" in output.getvalue() and "Settings button pressed" in output.getvalue(),
          "button presses should be reported")


@case("gui")
def test_hover_highlight(ctx: Context) -> None:
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QEnterEvent
    gui, control = _open_controls(ctx)
    frame = control.axis_controls["x"].slider_frame
    frame.resize(300, 70)
    spot = (6, 35)                                  # inside the frame, left of the slider
    idle = frame.grab().toImage().pixelColor(*spot)
    check(not frame.is_hovered, "frame should start un-highlighted")
    point = QPointF(5, 5)
    ctx.app.sendEvent(frame, QEnterEvent(point, point, point))
    hovered = frame.grab().toImage().pixelColor(*spot)
    check(frame.is_hovered, "entering the slider area should highlight it")
    check(hovered.name().lower() == ctx.settings.color("hover_fill").lower() and hovered != idle,
          f"highlight colour should be the hover_fill role, got {hovered.name()}")
    ctx.app.sendEvent(frame, QEvent(QEvent.Type.Leave))
    check(not frame.is_hovered and frame.grab().toImage().pixelColor(*spot) == idle, "leaving should remove it")


@case("gui")
def test_slider_and_jog(ctx: Context) -> None:
    gui, control = _open_controls(ctx)
    controller = gui.controller
    with ctx.capture() as output:
        for spec in controller.axis_specs:
            axis = control.axis_controls[spec.id]
            target = spec.clamp(spec.coarse_step * 4)
            axis.slider.setValue(spec.to_tick(target))
            ctx.settle(controller)
            check(axis.pos_label.text() == spec.format(target), f"{spec.id}: cur_pos should show the slider value")
            check(controller.target(spec.id) == target, f"{spec.id}: controller target not updated")

            axis.jog_buttons[3].click()                    # >> coarse +
            axis.jog_buttons[1].click()                    # <  fine -
            ctx.settle(controller)
            expected = spec.clamp(target + spec.coarse_step - spec.fine_step)
            check(axis.pos_label.text() == spec.format(expected), f"{spec.id}: jog should update cur_pos")
            check(axis.slider.value() == spec.to_tick(expected), f"{spec.id}: slider should follow jog moves")
            axis.jog_buttons[0].click()                    # << coarse -
            ctx.settle(controller)
            check(axis.pos_label.text() == spec.format(expected - spec.coarse_step), f"{spec.id}: coarse jog back")
    text = output.getvalue()
    check("Slider X ->" in text and "Jog X by +10 microns" in text and "Jog Tip by +100 microdegrees" in text,
          "slider and jog inputs should be reported to the terminal")
    check("Translating X by" in text and "Tipping by" in text and "Tilting by" in text, "placeholders should fire")


@case("gui")
def test_buttons_and_busy_state(ctx: Context) -> None:
    gui, control = _open_controls(ctx)
    with ctx.capture() as output:
        control.center_button.click()
        check(not control.center_button.isEnabled() and not control.align_button.isEnabled(), "buttons lock while busy")
        check(not control.axis_controls["x"].slider.isEnabled(), "sliders lock while a routine is running")
        check(control.status.text() == ctx.settings.get("gui.busy_messages.center"), "status line should say what is running")
        ctx.settle(gui.controller)
        check(control.center_button.isEnabled() and control.axis_controls["x"].slider.isEnabled(), "controls unlock after")
        check(control.status.text() == "Centering complete", "status line should report completion")
        control.align_button.click()
        ctx.settle(gui.controller)
        control.test_button.click()
        ctx.settle(gui.controller)
        check(control.status.text().startswith("Connection test passed"), "Test Connections should report success")
        control.explain_button.click()
        check(gui.explain_screen.isVisible() and gui.explain_screen.text_label.text() == "Explain controls here",
              "Explain Controls should open its screen")
        control.settings_button.click()
        check(gui.settings_screen.isVisible(), "Settings should open the settings screen")
    text = output.getvalue()
    for expected in ("Centering fiber", "Optimizing power", "Test Connections button pressed",
                     "Explain Controls button pressed", "Settings button pressed"):
        check(expected in text, f"terminal output is missing '{expected}'")


@case("gui")
def test_verbose_checkbox(ctx: Context) -> None:
    gui, control = _open_controls(ctx)
    with ctx.capture() as output:
        control.verbose_check.setChecked(False)
        check(not lu.get_logger().verbose, "unchecking should switch verbose logging off")
        check(not gui.logo.verbose_check.isChecked(), "every check box should follow the setting")
        control.center_button.click()
        ctx.settle(gui.controller)
        check("Centering fiber" not in output.getvalue(), "no placeholder output while verbose is off")
        control.verbose_check.setChecked(True)
        check(lu.get_logger().verbose, "checking should switch verbose logging on")


@case("gui")
def test_camera_and_features(ctx: Context) -> None:
    gui, control = _open_controls(ctx)
    ctx.wait_until(lambda: control.camera_view._shape == (480, 640), what="a camera frame")
    check(control.camera_view.image_item.image is not None and not control.camera_view.image_item.image.any(),
          "camera feed should be black")
    for name in ("camera_feed", "test_connections", "center", "align", "explain_controls", "settings", "verbose_terminal",
                 "power_off", "compact_logos", "status_line"):
        check(ctx.settings.feature_enabled(name), f"feature '{name}' should default to enabled")
    saved = ctx.settings.get("gui.features")
    try:
        ctx.settings.set("gui.features", {**saved, "align": False, "camera_feed": False, "settings": False})
        slim = GUI.ControlScreen(ctx.settings, gui.controller)
        check(slim.align_button is None and slim.camera_view is None and slim.settings_button is None,
              "features switched off in settings.json must not be built")
        check(slim.center_button is not None, "other features must be unaffected")
        slim.close()
    finally:
        ctx.settings.set("gui.features", saved)


@case("gui")
def test_power_off(ctx: Context) -> None:
    gui, control = _open_controls(ctx)
    real_confirm = gu.confirm
    try:
        with ctx.capture() as output:
            gu.confirm = lambda *args, **kwargs: False
            control.power_button.click()
            check(gui.controller.is_started, "declining the confirmation must keep everything running")
            gu.confirm = lambda *args, **kwargs: True
            control.power_button.click()
        check(not gui.controller.is_started, "Power Off should stop the controller")
        check(all(not driver.is_connected for driver in gui.controller.drivers.values()), "Power Off should disconnect hardware")
        check("Power Off button pressed" in output.getvalue(), "Power Off should be reported")
    finally:
        gu.confirm = real_confirm


# ---- runner ----------------------------------------------------------------------------------------------------------

def _select(names: list[str]) -> list[Case]:
    if not names or "all" in names:
        return list(CASES)
    unknown = [name for name in names if name not in GROUPS and name not in {c.name for c in CASES}]
    if unknown:
        known = ", ".join(sorted({c.name for c in CASES}))
        raise SystemExit(f"Unknown test(s): {', '.join(unknown)}\nGroups: {', '.join(GROUPS)}\nTests: {known}")
    return [c for c in CASES if c.group in names or c.name in names]


def run(selection: list[str], settings: su.Settings, build_controller) -> int:
    """Run the selected tests, print PASS/FAIL for each, and return a process exit code."""
    chosen = _select(list(selection))
    ctx = Context(settings, build_controller)
    failures = 0
    print(f"Running {len(chosen)} test(s)\n")
    for item in chosen:
        ctx.reset()
        started = time.monotonic()
        try:
            item.func(ctx)
        except Exception as exc:
            failures += 1
            print(f"[FAIL] {item.group}.{item.name}: {type(exc).__name__}: {exc}")
        else:
            print(f"[PASS] {item.group}.{item.name} ({time.monotonic() - started:.2f} s)")
        finally:
            ctx.cleanup()
    print(f"\n{len(chosen) - failures} passed, {failures} failed")
    return 1 if failures else 0
