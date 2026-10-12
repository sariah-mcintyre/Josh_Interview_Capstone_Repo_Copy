"""Command-line tests for isolated features and their integration (feedback goes to the terminal).

Run from the folder that holds the executable:
    python "MicroPDV Auto Alignment.py" --test [all|settings|drivers|processes|controller|gui]

Each test prints PASS/FAIL lines. The GUI test opens the real window briefly and drives
it through its widgets (no manual input needed).
"""
from __future__ import annotations

import copy
import io
import threading
import time
import traceback

import driver_class as dc
import drivers as d
import logging_utils as lu
import settings_utils as su


class TestFailure(AssertionError):
    pass


def check(condition, description: str) -> None:
    print(f"  [{'PASS' if condition else 'FAIL'}] {description}")
    if not condition:
        raise TestFailure(description)


def wait_until(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def fast_settings(settings: su.Settings) -> su.Settings:
    """Copy of the settings whose placeholder routines finish quickly."""
    clone = su.Settings(copy.deepcopy(settings.data), settings.path)
    clone.set("processes.centering.placeholder_duration_s", 0.05)
    clone.set("processes.power_optimization.placeholder_duration_s", 0.05)
    return clone


def capture_reporter() -> tuple[lu.TerminalReporter, io.StringIO]:
    stream = io.StringIO()
    return lu.TerminalReporter(enabled=True, stream=stream), stream


# ----------------------------------------------------------------------------- tests
def test_settings(settings, build_system) -> None:
    axes = dc.load_axes(settings)
    check(len(axes) == 5, "five axes are defined (x, y, z, tip, tilt)")
    check([a.id for a in axes] == ["x", "y", "z", "tip", "tilt"], "axes are in display order")
    palette = settings.get("visuals.colors.palette")
    roles = settings.get("visuals.colors.roles")
    check(all(name in palette for name in roles.values()), "every color role points at a palette color")
    styles = settings.get("visuals.button_styles")
    check(all(name in palette for spec in styles.values() for name in spec.values()),
          "every button style color exists in the palette")
    check(settings.get("app.verbose_default") is True, "verbose terminal defaults to on")
    try:
        settings.get("no.such.key")
    except su.SettingsError:
        check(True, "a missing key raises SettingsError")
    else:
        check(False, "a missing key raises SettingsError")


def test_drivers(settings, build_system) -> None:
    reporter, out = capture_reporter()
    drivers = d.build_drivers(settings, reporter)
    check(set(drivers) == {"stage", "camera", "pdv"}, "stage, camera and pdv drivers are built from settings")
    stage, camera, pdv = drivers["stage"], drivers["camera"], drivers["pdv"]
    try:
        stage.move("x", 1.0)
    except dc.DriverNotConnectedError:
        check(True, "moving before connect() raises DriverNotConnectedError")
    else:
        check(False, "moving before connect() raises DriverNotConnectedError")
    check(all(driver.connect() for driver in drivers.values()), "all drivers connect")
    check(stage.move("x", 25.0) == 25.0, "relative move returns the new position")
    check(stage.poll_position("x") == 25.0, "poll_position reads it back")
    check(stage.move("x", -5.0, relative=False) == -5.0, "absolute move works")
    check(stage.move("x", 99999.0) == stage.axes["x"].maximum, "moves are clamped to the travel limit")
    check(stage.poll()["tip"] == 0.0, "poll() returns every axis")
    check(camera.grab_frame() is None, "camera placeholder delivers no frame")
    check(pdv.read_power() is None, "PDV placeholder delivers no reading")
    check("Translating X by +25.0 microns" in out.getvalue(), "terminal reports 'Translating X by +25.0 microns'")
    for driver in drivers.values():
        driver.disconnect()
    check(not any(driver.connected for driver in drivers.values()), "all drivers disconnect")


def test_processes(settings, build_system) -> None:
    cfg = fast_settings(settings)
    reporter, out = capture_reporter()
    controller = build_system(cfg, reporter)
    check(controller.centering.run()["completed"], "centering placeholder completes")
    check(controller.optimizer.run()["completed"], "power optimization placeholder completes")
    cancelled = threading.Event()
    cancelled.set()
    check(not controller.centering.run(cancelled)["completed"], "centering honors cancellation")
    check("Optimizing power" in out.getvalue(), "terminal reports 'Optimizing power'")
    check("Centering fiber" in out.getvalue(), "terminal reports 'Centering fiber'")


def test_controller(settings, build_system) -> None:
    cfg = fast_settings(settings)
    cfg.set("processes.power_optimization.placeholder_duration_s", 0.4)
    reporter, out = capture_reporter()
    controller = build_system(cfg, reporter)
    try:
        check(controller.start(), "start() is accepted")
        check(wait_until(lambda: not controller.busy), "hardware connects in the background")
        events = controller.drain_events()
        check(any(e.name == "task_finished" and e.payload["task"] == "connect" for e in events), "connect event posted")
        check(all(driver.connected for driver in controller.drivers.values()), "every driver is connected")
        threads = {t.name for t in threading.enumerate()}
        check({"stage-poll", "camera-poll", "pdv-poll", "hardware-commands"} <= threads, "polling and command threads run")

        controller.jog_axis("x", 10.0)
        check(wait_until(lambda: controller.latest_positions().get("x") == 10.0), "jog updates the X position")
        controller.move_axis_to("tip", 1234.0)
        check(wait_until(lambda: controller.latest_positions().get("tip") == 1234.0), "slider move updates tip")
        controller.move_axis_to("x", 10_000.0)
        check(wait_until(lambda: controller.latest_positions().get("x") == 500.0), "moves clamp at the travel limit")
        check(controller.latest_frame()[0] is None, "camera frame stays empty (placeholder)")

        check(controller.align(), "align starts")
        check(controller.busy and controller.active_task == "align", "controller reports busy while aligning")
        check(controller.jog_axis("x", 1.0) is False, "motion is refused while aligning")
        check(controller.center() is False, "a second task is refused while aligning")
        check(wait_until(lambda: not controller.busy), "align finishes")
        check(controller.center() and wait_until(lambda: not controller.busy), "center runs and finishes")
        check(controller.test_connections() and wait_until(lambda: not controller.busy), "test connections runs")
        results = [e.payload["result"] for e in controller.drain_events() if e.payload["task"] == "test_connections"]
        check(results and all(results[0].values()), "test connections reports every driver OK")

        before = out.getvalue().count("Translating")
        controller.set_verbose(False)
        controller.jog_axis("y", 5.0)
        check(wait_until(lambda: controller.latest_positions().get("y") == 5.0), "motion still works with verbose off")
        check(out.getvalue().count("Translating") == before, "verbose off silences placeholder feedback")
        controller.set_verbose(True)
        controller.jog_axis("y", 5.0)
        check(wait_until(lambda: out.getvalue().count("Translating") == before + 1), "verbose on restores feedback")
    finally:
        controller.shutdown()
    controller.shutdown()
    check(not any(driver.connected for driver in controller.drivers.values()), "shutdown disconnects all hardware")
    check(wait_until(lambda: not {t.name for t in threading.enumerate()} & {"stage-poll", "camera-poll", "hardware-commands"}),
          "shutdown stops every worker thread (and is safe to repeat)")


def test_gui(settings, build_system) -> None:
    import GUI  # imported here so non-GUI tests do not need a display

    cfg = fast_settings(settings)
    cfg.set("processes.centering.placeholder_duration_s", 0.6)  # long enough to observe the busy state
    reporter, out = capture_reporter()
    controller = build_system(cfg, reporter)
    app = GUI.MicroPDVApp(cfg, controller, reporter)
    root = app.root

    def pump(seconds: float = 0.2) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            root.update()
            time.sleep(0.01)

    def pump_until(predicate, timeout: float = 5.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            root.update()
            if predicate():
                return True
            time.sleep(0.01)
        return predicate()

    try:
        app.show_screen("logo_screen")
        root.deiconify()
        app._pump_id = root.after(app.refresh_ms, app._pump)
        pump()
        check(app.screen_name == "logo_screen", "the logo screen opens first")
        check(app.verbose_var.get() is True, "verbose checkbox starts checked")

        app.screen.verbose_checkbox.toggle()
        check(app.verbose_var.get() is False and reporter.enabled is False, "unchecking verbose mutes the terminal")
        app.screen.verbose_checkbox.toggle()
        check(reporter.enabled is True, "re-checking verbose restores the terminal")

        app.screen.settings_button.invoke()
        pump()
        check("settings" in app._popups and app._popups["settings"].winfo_exists(), "Settings opens its screen")
        app._popups["settings"].close()
        pump()
        check("settings" not in app._popups, "the Settings screen closes")

        app.screen.start_button.invoke()
        check(app.screen_name == "control_screen", "Start opens the control screen")
        check(pump_until(lambda: not controller.busy), "hardware finishes connecting")
        pump()
        screen = app.screen
        check(len(screen.rows) == 5, "five axis rows are shown")
        check(screen.camera is not None and screen.camera.figure.get_facecolor()[:3] == (0.0, 0.0, 0.0),
              "camera feed is black")

        row = screen.rows[0]
        row.jog_buttons[3].invoke()  # coarse forward
        check(pump_until(lambda: row.readout.cget("text") == "10.0 \u00b5m"), "jog + updates the X cur_pos readout")
        row.jog_buttons[0].invoke()  # coarse back
        check(pump_until(lambda: row.readout.cget("text") == "0.0 \u00b5m"), "jog - returns X to 0.0")

        row = screen.rows[1]
        slider = row.slider
        row.cell.event_generate("<Enter>")
        pump(0.05)
        check(row.cell.cget("bg") == app.theme.color("slider_hover_background"), "hover highlights the slider area")
        row.hover._set(False)
        check(row.cell.cget("bg") == app.theme.color("background"), "leaving removes the highlight")

        g = slider._geometry()
        y = g["cy"]
        slider.event_generate("<ButtonPress-1>", x=int(slider._value_to_x(0.0, g)), y=int(y))
        slider.event_generate("<B1-Motion>", x=int(slider._value_to_x(100.0, g)), y=int(y))
        dragged_to = slider.value
        check(abs(dragged_to - 100.0) < 5.0, "dragging the slider moves the knob toward the pointer")
        check(row.readout.cget("text") == row.axis.format_value(dragged_to), "dragging previews the value in cur_pos")
        slider.event_generate("<ButtonRelease-1>", x=int(slider._value_to_x(100.0, g)), y=int(y))
        check(pump_until(lambda: controller.latest_positions().get("y") == dragged_to), "releasing the slider moves Y")
        check("Slider Y set to" in out.getvalue() and "Translating Y by" in out.getvalue(),
              "slider reports to the terminal")

        tilt_row = screen.rows[4]
        tilt_row.jog_buttons[2].invoke()  # fine forward
        check(pump_until(lambda: tilt_row.readout.cget("text") == "10 \u00b5\u00b0"), "tilt jog updates cur_pos")
        check("Tilting by +10 microdegrees" in out.getvalue(), "terminal reports 'Tilting by +10 microdegrees'")

        screen.center_button.invoke()
        check(pump_until(lambda: not screen.center_button.enabled), "CENTER starts a task and greys the controls")
        check(not row.jog_buttons[0].enabled and not row.slider._enabled and not screen.align_button.enabled,
              "axis controls and task buttons are disabled while busy")
        check(screen.power_button is not None, "Power Off stays available while busy")
        check(pump_until(lambda: not controller.busy), "CENTER finishes")
        check(pump_until(lambda: screen.center_button.enabled), "controls re-enable afterwards")
        screen.align_button.invoke()
        check(pump_until(lambda: not controller.busy and "Optimizing power" in out.getvalue()), "ALIGN runs")
        check(pump_until(lambda: screen.test_button.enabled), "controls re-enable after ALIGN")
        screen.test_button.invoke()
        check(pump_until(lambda: "All connections OK" in out.getvalue()), "Test Connections runs")
        pump(0.1)

        app.open_explain_controls()
        pump()
        check("explain" in app._popups, "Explain Controls opens its screen")
        app._popups["explain"].close()
        app.open_settings()
        pump()
        check("settings" in app._popups, "Settings opens from the control screen too")

        screen.verbose_checkbox.toggle()
        check(reporter.enabled is False, "the control-screen checkbox also mutes the terminal")
        screen.verbose_checkbox.toggle()
        check(reporter.enabled is True, "and turns it back on")

        app.power_off(confirm=True)
        pump()
        check("confirm" in app._popups, "Power Off asks for confirmation")
        app._popups["confirm"].no_button.invoke()
        pump()
        check(not app._closed, "answering No keeps the application open")
        app.power_off(confirm=False)
        check(app._closed, "Power Off closes the application")
    finally:
        if not app._closed:
            app.shutdown()
    check(not any(driver.connected for driver in controller.drivers.values()), "hardware is disconnected on exit")


TESTS = {
    "settings": test_settings,
    "drivers": test_drivers,
    "processes": test_processes,
    "controller": test_controller,
    "gui": test_gui,
}


def available_tests() -> list[str]:
    return ["all", *TESTS]


def run(selection: str, settings: su.Settings, build_system) -> int:
    """Run one test (or all) and return a process exit code."""
    names = list(TESTS) if selection == "all" else [selection]
    failed = []
    for name in names:
        print(f"\n=== test: {name}")
        try:
            TESTS[name](settings, build_system)
            print(f"--- {name}: PASSED")
        except Exception as exc:
            failed.append(name)
            if not isinstance(exc, TestFailure):
                traceback.print_exc()
            print(f"--- {name}: FAILED ({type(exc).__name__}: {exc})")
    print(f"\n{len(names) - len(failed)}/{len(names)} tests passed" + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0
