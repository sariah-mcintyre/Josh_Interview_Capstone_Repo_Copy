"""Top-level logic: AppController (state, hardware, threads, commands) and MainWindow (window chrome, tabs).

Threads
  * main thread        - the Qt GUI (this file, the tabs)
  * "PollThread"       - poll_motors()      : reads motor positions / power / camera, reconnects lost devices
  * "LoggingThread"    - logging_loop()     : (app_utils.py) writes the test log at the log sample rate
  * "OptimizationThread" - one algorithm at a time (Center / Optimize Power); ends when it finishes
Data shared between threads lives in AppState (guarded by a lock); events travel to the logging thread
through a queue; results come back to the GUI as Qt signals.
"""
import logging
import logging.handlers
import sys
import threading
import time
from datetime import datetime

from PyQt6.QtCore import QEvent, QObject, QPoint, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QKeySequence, QPainter, QPalette, QPen, QShortcut
from PyQt6.QtWidgets import (QAbstractSpinBox, QApplication, QComboBox, QFrame, QLabel, QLineEdit, QMessageBox,
                             QPlainTextEdit, QPushButton, QStackedWidget, QTextEdit, QVBoxLayout, QWidget)

import computer_vision_centering
import power_optimization
from app_utils import (AXES, AXIS_MOTOR, AXIS_UNITS, BLACK, BROWN, CYAN, FONT_FAMILIES, GREY, LIGHT_BLUE,
                       NAVY, NUM_MOTORS, RED, STATUS_H, TEAL, TOP_H, UDEG_PER_DEG, UM_PER_MM, WHITE, AppState,
                       ElidedLabel, LogManager, ScaledCanvas, SettingsManager, build_stylesheet, fmt_date,
                       fmt_time12, is_linear, log_root, set_prop, show_message)
from control_tab import ControlTab
from drivers import SimCameraDriver, SimMotorDriver
from log_tab import LogTab
from project_start_tab import ProjectStartTab
from settings_tab import SettingsTab
from software_interface import UPDVSoftwareInterface

log = logging.getLogger("microPDV")

STATUS_COLORS = {"ready": TEAL, "moving": BROWN, "error": RED}
STATUS_TEXT = {"ready": "Ready", "moving": "Moving", "error": "Error"}
REF_STATUS_TOP = 1125 - STATUS_H  # top of the status bar on the PDF page


# ==============================================================================================
# Poll thread
# ==============================================================================================
def poll_motors(controller):
    """POLL THREAD: keeps AppState up to date (motor positions, power, camera frame, connection status)
    and tries to reconnect lost devices every `reconnect_interval_s`."""
    last_reconnect = time.time()
    while not controller.stop_requested.is_set():
        period = 1.0 / max(1.0, float(controller.settings.get("motor_poll_rate_hz")))
        if time.time() - last_reconnect >= float(controller.settings.get("reconnect_interval_s")):
            controller.reconnect_devices()
            last_reconnect = time.time()
        try:
            controller.poll_once()
        except Exception:  # a failing driver must never kill the poll thread
            log.exception("poll_once failed")
        controller.stop_requested.wait(period)


# ==============================================================================================
# Controller
# ==============================================================================================
class AppController(QObject):
    appStateChanged = pyqtSignal(str, str)   # "ready" | "moving" | "error", message for the status bar
    limitWarning = pyqtSignal(str)
    sessionStarted = pyqtSignal()
    projectNameChanged = pyqtSignal(str)
    operatorChanged = pyqtSignal(str)
    notesChanged = pyqtSignal(str)
    requestTab = pyqtSignal(str)
    algorithmFinished = pyqtSignal(str)
    frozenChanged = pyqtSignal(bool)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.state = AppState()
        self.log = LogManager(self.state, settings)
        self.main_window = None

        self.notes_text = ""  # shared by the Project Start and Control notes boxes
        self.project_name = ""
        self.operator_name = ""
        self.session_active = False
        self.exiting = False  # True once quit_app() has started, so shutdown can only ever run once

        # Hardware (PLACEHOLDER simulated drivers - swap in drivers.py)
        self.motors = [SimMotorDriver(n) for n in range(1, NUM_MOTORS + 1)]
        self.camera = SimCameraDriver(int(settings.get("camera_index")))
        self.software_interface = UPDVSoftwareInterface()
        self.apply_sim_failures()

        self.stop_requested = threading.Event()
        self._poll_thread = None
        self._algorithm_thread = None
        self.algorithm_running = False
        self.jog_hold_count = 0
        self.frozen = False  # Freeze: motors held where they are (no commands are sent), graphs paused
        self.optimized_power_mw = None  # power reached by the last Optimize Power (None: not run yet)
        self.busy_message = ""
        self.app_state, self.message = "ready", ""

        self.state_timer = QTimer(self)
        self.state_timer.timeout.connect(self._update_state)
        settings.changed.connect(self._setting_changed)

    # -- startup / shutdown ----------------------------------------------------------------
    def start(self):
        self.reconnect_devices()
        self.poll_once()
        self._poll_thread = threading.Thread(target=poll_motors, args=(self,), name="PollThread", daemon=True)
        self._poll_thread.start()
        self.state_timer.start(50)

    def stop_threads(self):
        self.stop_requested.set()
        for thread in (self._algorithm_thread, self._poll_thread):
            if thread and thread.is_alive() and thread is not threading.current_thread():
                thread.join(timeout=2.0)
        self.log.stop()

    def shutdown(self, save):
        """Stop every thread, then (optionally) write the log. Always followed by quitting the app."""
        self.jog_hold_count = 0
        self.state_timer.stop()
        self.stop_threads()
        if save and self.session_active:
            try:
                self.log.save(self.display_project_name(), self.display_operator_name(), self.notes_text,
                              self.optimized_power_mw)
            except OSError as exc:
                log.exception("Saving the log failed")
                show_message(self.main_window, "Save Failed", f"The log could not be saved:\n{exc}")
        for driver in (*self.motors, self.camera, self.software_interface):
            driver.disconnect()

    # -- project / session -----------------------------------------------------------------
    def log_event(self, text):
        """Convenience for the algorithms: write a timestamped event line to the test log."""
        self.log.log_event(text)
    def display_project_name(self):
        return self.project_name.strip() or "Untitled Project"

    def set_project_name(self, name):
        self.project_name = name
        self.projectNameChanged.emit(name)

    def display_operator_name(self):
        return self.operator_name.strip() or "Unknown Operator"

    def set_operator_name(self, name):
        self.operator_name = name
        self.operatorChanged.emit(name)

    def set_notes(self, text):
        if text != self.notes_text:
            self.notes_text = text
            self.notesChanged.emit(text)

    def begin_or_continue(self):
        if not self.session_active:
            self.session_active = True
            self.log.start()
            self.log.log_event(f"BEGIN project '{self.display_project_name()}' "
                               f"operator '{self.display_operator_name()}'")
            self.sessionStarted.emit()
        self.requestTab.emit("control")

    # -- hardware / polling ----------------------------------------------------------------
    def apply_sim_failures(self):
        """PLACEHOLDER testing aid: Settings > 'Simulate disconnected devices' forces the Error state."""
        wanted = {t.strip().lower() for t in str(self.settings.get("sim_disconnected")).split(",") if t.strip()}
        for motor in self.motors:
            motor.simulate_failure = str(motor.motor_num) in wanted
        self.camera.simulate_failure = "camera" in wanted
        self.software_interface.simulate_failure = "updv" in wanted

    def devices(self):
        return [(f"Motor {m.motor_num}", m) for m in self.motors] + [("uPDV", self.software_interface), ("Camera", self.camera)]

    def reconnect_devices(self):
        for _, device in self.devices():
            if not device.is_connected:
                try:
                    device.connect()
                except Exception as exc:
                    log.warning("Could not connect %s: %s", getattr(device, "name", device), exc)

    def poll_once(self):
        """One pass of the poll thread."""
        actual = self.state.actual_values()
        moving = False
        for axis, motor_number in enumerate(AXIS_MOTOR):
            motor = self.motors[motor_number - 1]
            if motor.is_connected:
                actual[axis] = motor.poll_position()
                moving = moving or motor.is_moving
        power = self.software_interface.read_power_mw() if self.software_interface.is_connected else None
        frame = self.camera.grab_frame() if self.camera.is_connected else None
        with self.state.lock:
            self.state.actual = actual
            self.state.motors_moving = moving
            self.state.devices = {name: device.is_connected for name, device in self.devices()}
            if power is not None:
                self.state.power_mw = power
            self.state.camera_frame = frame

    def error_message(self):
        bad = self.state.disconnected_devices()
        motors = [name.split()[1] for name in bad if name.startswith("Motor")]
        parts = []
        if motors:
            if len(motors) == 1:
                parts.append(f"Motor {motors[0]} is not responding")
            else:
                parts.append(f"Motors {', '.join(motors[:-1])} and {motors[-1]} are not responding")
        if "uPDV" in bad:
            parts.append("uPDV is not responding")
        if "Camera" in bad:
            parts.append("Camera is Disconnected")
        return ". ".join(parts)

    def _update_state(self):
        if self.state.disconnected_devices():
            new_state, message = "error", self.error_message()
        elif self.algorithm_running or self.state.motors_moving or self.jog_hold_count > 0:
            new_state, message = "moving", self.busy_message if self.algorithm_running else ""
        else:
            new_state, message = "ready", ""
        if self.frozen and new_state != "error":
            message = "Frozen (Ctrl P to resume)"
        if (new_state, message) != (self.app_state, self.message):
            if new_state == "error" and self.app_state != "error":
                self.log.log_event(f"ERROR: {message}")
            self.app_state, self.message = new_state, message
            self.appStateChanged.emit(new_state, message)

    def _setting_changed(self, key, value):
        if key == "sim_disconnected":
            self.apply_sim_failures()

    # -- freeze ------------------------------------------------------------------------------
    def set_frozen(self, frozen):
        """Freeze stops every motor where it is and blocks all motor commands (jogs, typed values, Home,
        Center, Optimize Power) until Resume; the Control tab also pauses its graphs while frozen.
        Not allowed while Center / Optimize Power is running (that would stall it half-way)."""
        frozen = bool(frozen)
        if frozen == self.frozen or (frozen and self.algorithm_running):
            return False
        self.frozen = frozen  # set before stopping, so no new command can slip in
        if frozen:
            self.stop_motors()
            self.log.log_event("FREEZE (motors stopped and held, graphs paused)")
        else:
            self.log.log_event("RESUME (motors and graphs live)")
        self.frozenChanged.emit(frozen)
        self._update_state()
        return True

    def toggle_frozen(self):
        return self.set_frozen(not self.frozen)

    def stop_motors(self):
        """Halt every motor where it is, and make that position the commanded one for each axis."""
        for motor in self.motors:
            if motor.is_connected:
                try:
                    motor.stop()
                except Exception as exc:
                    log.error("%s stop failed: %s", motor.name, exc)
                    self.log.log_event(f"{motor.name.upper()} STOP FAILED: {exc}")
        for axis, motor_number in enumerate(AXIS_MOTOR):
            motor = self.motors[motor_number - 1]
            if not motor.is_connected:
                continue
            try:
                position = motor.poll_position()
            except Exception as exc:
                log.error("%s poll failed: %s", motor.name, exc)
                continue
            with self.state.lock:
                self.state.actual[axis] = position
                self.state.target[axis] = position

    # -- motor commands (safe to call from the GUI thread or the optimization thread) ---------
    def limit(self, axis):
        if is_linear(axis):
            return float(self.settings.get("linear_limit_mm")) * UM_PER_MM
        return float(self.settings.get("angular_limit_deg")) * UDEG_PER_DEG

    def jog_axis(self, axis, delta, source="program"):
        """Move one axis by `delta` (um / uDeg) relative to where it was last commanded. The command is
        NEVER sent to the motor if the ACTUAL position would pass the limit; a warning is raised instead.
        Nothing is sent while frozen."""
        if self.frozen:
            return False
        unit = AXIS_UNITS[axis]
        limit = self.limit(axis)
        with self.state.lock:
            new_target = self.state.target[axis] + delta
            home = self.state.home[axis]
            allowed = abs(new_target) <= limit + 1e-9
            if allowed:
                self.state.target[axis] = new_target
        if not allowed:
            limit_text = (f"{limit / UM_PER_MM:g} mm" if is_linear(axis) else f"{limit / UDEG_PER_DEG:g} deg")
            self.log.log_event(f"BLOCKED {AXES[axis]} {delta:+.3f} {unit} [{source}] - would pass the +/-{limit_text} limit")
            self.limitWarning.emit(
                f"{AXES[axis]} cannot move to {new_target - home:.2f} {unit}.\n\n"
                f"That would pass the +/-{limit_text} limit (actual position {new_target:.2f} {unit}).\n"
                f"The command was not sent and {AXES[axis]} is unchanged.")
            return False
        motor_number = AXIS_MOTOR[axis]
        self.log.log_event(f"MOVE MOTOR {motor_number} ({AXES[axis]}) {delta:+.3f} {unit} [{source}]")
        try:
            self.motors[motor_number - 1].move(delta)
        except Exception as exc:
            with self.state.lock:
                self.state.target[axis] -= delta
            log.error("Motor %s move failed: %s", motor_number, exc)
            self.log.log_event(f"MOTOR {motor_number} MOVE FAILED: {exc}")
            return False
        return True

    def set_axis_display(self, axis, value):
        """The user typed a new POS / orientation value: move there (display values are relative to Home)."""
        with self.state.lock:
            delta = value + self.state.home[axis] - self.state.target[axis]
        if abs(delta) < 1e-9:
            return True
        return self.jog_axis(axis, delta, "typed value")

    def set_home(self):
        """Set Home does NOT move any motor: it only makes the display values zero here."""
        with self.state.lock:
            actual = list(self.state.actual)
        self.log.log_event("SET HOME (display zeroed at actual " + " ".join(
            f"{a}={v:.3f}" for a, v in zip(AXES, actual)) + ")")
        with self.state.lock:
            self.state.home = actual

    def go_home(self):
        """Move all motors back to the most recent Home (or the zero position if Set Home was never used)."""
        if self.frozen:
            return
        self.log.log_event("HOME selected")
        with self.state.lock:
            deltas = [h - t for h, t in zip(self.state.home, self.state.target)]
        for axis, delta in enumerate(deltas):
            if abs(delta) > 1e-9:
                self.jog_axis(axis, delta, "home")

    # -- algorithms (OptimizationThread) ------------------------------------------------------
    def run_center(self):
        return self._run_algorithm("CENTER", computer_vision_centering.center, "Centering...")

    def run_optimize(self):
        return self._run_algorithm("OPTIMIZE POWER", power_optimization.optimize_power, "Optimizing power...")

    def _run_algorithm(self, name, function, message):
        if self.algorithm_running or self.frozen or self.app_state != "ready":
            return False
        self.log.log_event(f"{name} selected")
        self.algorithm_running = True
        self.busy_message = message
        self._algorithm_thread = threading.Thread(target=self._algorithm_worker, args=(name, function),
                                                  name="OptimizationThread", daemon=True)
        self._algorithm_thread.start()
        return True

    def _algorithm_worker(self, name, function):
        try:
            result = function(self)
            if name == "OPTIMIZE POWER" and isinstance(result, (int, float)):
                self.optimized_power_mw = float(result)  # optimize_power() returns the power it reached
        except Exception as exc:
            log.exception("%s failed", name)
            self.log.log_event(f"{name} FAILED: {exc}")
        finally:
            self.algorithm_running = False
            self.algorithmFinished.emit(name)

    # -- exiting -----------------------------------------------------------------------------
    def request_save_and_run(self):
        self.log.log_event("SAVE AND RUN TEST selected")
        answer = show_message(self.main_window, "Save and Run Test",
                              "Save the log and close the program so the test can run?",
                              ("Save and Run Test", "Cancel"), cancel="Cancel", icon=QMessageBox.Icon.Question)
        if answer == "Save and Run Test":
            self.quit_app(save=True)
        else:
            self.log.log_event("SAVE AND RUN TEST cancelled")

    def request_exit(self):
        """Exit button / ESC. Before Begin it simply closes; afterwards it asks about saving."""
        if self.exiting:
            return
        if not self.session_active:
            self.quit_app(save=False)
            return
        answer = show_message(self.main_window, "Exit",
                              "Save the log and exit?", ("Save and Exit", "Exit Without Saving", "Cancel"),
                              cancel="Cancel", icon=QMessageBox.Icon.Question)
        if answer == "Save and Exit":
            self.quit_app(save=True)
        elif answer == "Exit Without Saving":
            self.quit_app(save=False)

    def quit_app(self, save):
        if self.exiting:
            return
        self.exiting = True # must be set BEFORE quit(): quit() triggers closeEvent, which checks this flag
        self.shutdown(save)
        QApplication.quit()


# ==============================================================================================
# Window chrome
# ==============================================================================================
class WindowButton(QPushButton):
    """Minimize / maximize / close button drawn to match the PDF."""

    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover = False

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.kind == "close":
            color = BROWN if self._hover else RED
        else:
            color = CYAN if self._hover else LIGHT_BLUE
        painter.fillRect(self.rect(), QColor(color))
        pen_width = max(1.5, self.height() * 0.045)
        w, h = self.width(), self.height()
        painter.setPen(QPen(QColor(BLACK), pen_width))
        cx, cy, u = w / 2, h / 2, h * 0.22
        if self.kind == "min":
            painter.drawLine(int(cx - u), int(cy + u * 0.4), int(cx + u), int(cy + u * 0.4))
        elif self.kind == "max":
            painter.drawRoundedRect(int(cx - u), int(cy - u), int(2 * u), int(2 * u), 2, 2)
        else:
            font = painter.font()
            font.setFamilies(FONT_FAMILIES)
            font.setBold(True)
            font.setPixelSize(max(8, int(h * 0.5)))
            painter.setFont(font)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "X")


class TopBar(ScaledCanvas):
    """Tabs on the left, minimize / maximize / exit on the right. Dragging the empty bar moves the window."""

    def __init__(self, window):
        super().__init__(ref_h=TOP_H, y_offset=0, background=NAVY)
        self.window_ref = window
        self.tab_buttons = {}
        x = 2
        for key, text in MainWindow.TABS:
            button = QPushButton(text)
            button.setObjectName("tab")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, k=key: window.show_tab(k))
            self.place(button, x, 8, 186, TOP_H - 8, font_px=27, bold=True)
            self.tab_buttons[key] = button
            x += 192
        self.minimize = WindowButton("min")
        self.maximize = WindowButton("max")
        self.close_button = WindowButton("close")
        self.place(self.minimize, 1708, 0, 90, TOP_H)
        self.place(self.maximize, 1798, 0, 90, TOP_H)
        self.place(self.close_button, 1888, 0, 112, TOP_H)
        self.minimize.clicked.connect(window.showMinimized)
        self.maximize.clicked.connect(window.toggle_fullscreen)
        self.close_button.clicked.connect(window.controller.request_exit)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.window_ref.isFullScreen():
            handle = self.window_ref.windowHandle()
            if handle:
                handle.startSystemMove()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        self.window_ref.toggle_fullscreen()


class StatusBar(ScaledCanvas):
    """Project / date / time on the left, error text in the middle, Ready / Moving / Error on the right."""

    def __init__(self, controller):
        super().__init__(ref_h=STATUS_H, y_offset=REF_STATUS_TOP, background=TEAL)
        self.date = self.place(ElidedLabel("", WHITE), 47, REF_STATUS_TOP, 195, STATUS_H, font_px=25, italic=True)
        self.time = self.place(ElidedLabel("", WHITE), 247, REF_STATUS_TOP, 190, STATUS_H, font_px=25, italic=True)
        self.project = self.place(ElidedLabel("Project:", WHITE), 462, REF_STATUS_TOP, 620, STATUS_H, font_px=25, italic=True)
        self.message = self.place(ElidedLabel("", WHITE, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                                  1090, REF_STATUS_TOP, 494, STATUS_H, font_px=25, italic=True)
        self.status_frame = QFrame()
        self.place(self.status_frame, 1590, REF_STATUS_TOP, 410, STATUS_H)
        self.status = self.place(QLabel("Ready"), 1590, REF_STATUS_TOP, 410, STATUS_H, font_px=25, italic=True)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setStyleSheet(f"color: {WHITE}; background: transparent;")
        self.controller = controller
        controller.appStateChanged.connect(self.set_state)
        controller.projectNameChanged.connect(self._project_changed)
        self.set_state("ready", "")
        self._project_changed(controller.project_name)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.update_clock)
        self.clock.start(500)
        self.update_clock()

    def _project_changed(self, name):
        self.project.setText(f"Project: {name.strip()}")
        self.project.update()

    def update_clock(self):
        now = datetime.now()
        self.date.setText(f"Date: {fmt_date(now)}")
        self.time.setText(f"Time: {fmt_time12(now)}")
        self.date.update()
        self.time.update()

    def set_state(self, state, message):
        self.status_frame.setStyleSheet(f"background: {STATUS_COLORS[state]};")
        self.status.setText(STATUS_TEXT[state])
        self.message.setText(message)
        self.message.update()


class MainWindow(QWidget):
    TABS = [("project", "Project Start"), ("control", "Control"), ("log", "Log"), ("settings", "Settings")]
    BORDER = 5  # resize border (windowed mode only)

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.setWindowTitle("MicroPDV Auto Alignment")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setMinimumSize(960, 540)
        self.setMouseTracking(True)
        self.setAutoFillBackground(True)
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(NAVY))
        self.setPalette(palette)

        self.topbar = TopBar(self)
        self.statusbar = StatusBar(controller)
        self.stack = QStackedWidget()
        self.pages = {
            "project": ProjectStartTab(controller),
            "control": ControlTab(controller),
            "log": LogTab(controller),
            "settings": SettingsTab(controller),
        }
        for page in self.pages.values():
            self.stack.addWidget(page)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.topbar)
        layout.addWidget(self.stack, 1)
        layout.addWidget(self.statusbar)

        self.current = "project"
        self._resize_edges = Qt.Edge(0)
        self.show_tab("project")

        controller.requestTab.connect(self.show_tab)
        controller.sessionStarted.connect(self._session_started)
        controller.limitWarning.connect(self._show_limit_warning)
        self._build_shortcuts()

    # -- tabs --------------------------------------------------------------------------------
    def live_tabs(self):
        if self.controller.session_active:
            return [key for key, _ in self.TABS]
        return ["project", "settings"]

    def show_tab(self, key):
        if key not in self.live_tabs():
            return
        previous = self.pages.get(self.current)
        if previous is not self.pages[key] and hasattr(previous, "on_hide"):
            previous.on_hide()
        self.current = key
        self.stack.setCurrentWidget(self.pages[key])
        for tab_key, button in self.topbar.tab_buttons.items():
            set_prop(button, "live", tab_key == key)
        if hasattr(self.pages[key], "on_show"):
            self.pages[key].on_show()

    def cycle_tab(self, step):
        tabs = self.live_tabs()
        index = tabs.index(self.current) if self.current in tabs else 0
        self.show_tab(tabs[(index + step) % len(tabs)])

    def _session_started(self):
        self.pages["project"].begin_button.setText("Continue")

    # -- shortcuts / keys ----------------------------------------------------------------------
    def _build_shortcuts(self):
        def add(sequence, handler):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(handler)
            return shortcut

        add("Esc", self.controller.request_exit)
        add("Ctrl+Tab", lambda: self.cycle_tab(+1))
        for sequence, name in (("Ctrl+9", "set_home"), ("Ctrl+0", "home"), ("Ctrl+1", "center"), ("Ctrl+2", "optimize"),
                               ("Ctrl+P", "freeze"), ("Ctrl+S", "screenshot"), ("Ctrl+Return", "save"),
                               ("Ctrl+Enter", "save")):
            add(sequence, lambda n=name: self._press_control_button(n))

    def _press_control_button(self, name):
        if self.current == "control" and not QApplication.activeModalWidget():
            self.pages["control"].buttons[name].animateClick()

    def _text_has_focus(self):
        widget = QApplication.focusWidget()
        return isinstance(widget, (QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox)) or (
            isinstance(widget, QComboBox) and widget.isEditable())

    def eventFilter(self, obj, event):
        kind = event.type()
        # Qt reports Ctrl+Shift+Tab as Key_Backtab, which can't be bound reliably via QShortcut
        if (kind in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress) and self.isActiveWindow()
                and event.key() in (Qt.Key.Key_Backtab, Qt.Key.Key_Tab)
                and event.modifiers() & Qt.KeyboardModifier.ControlModifier
                and (event.key() == Qt.Key.Key_Backtab or event.modifiers() & Qt.KeyboardModifier.ShiftModifier)):
            if kind == QEvent.Type.KeyPress and QApplication.activeModalWidget() is None:
                self.cycle_tab(-1)
            event.accept()
            return True
        if kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and self.isActiveWindow():
            if QApplication.activeModalWidget() is None and self.current == "control":
                pressed = kind == QEvent.Type.KeyPress
                if pressed and self._text_has_focus():
                    return False
                if self.pages["control"].handle_key(event, pressed):
                    return True
        elif kind == QEvent.Type.WindowDeactivate and obj is self:
            self.pages["control"].stop_all_holds()
        return False

    def _show_limit_warning(self, text):
        QTimer.singleShot(0, lambda: show_message(self, "Limit Reached", text))

    # -- window behaviour ------------------------------------------------------------------------
    def show_fullscreen(self):
        self.layout().setContentsMargins(0, 0, 0, 0)
        self.showFullScreen()

    def show_windowed(self):
        self.layout().setContentsMargins(self.BORDER, self.BORDER, self.BORDER, self.BORDER)
        self.showNormal()
        screen = QApplication.primaryScreen().availableGeometry()
        size = QSize(int(screen.width() * 0.8), int(screen.height() * 0.8))
        self.resize(size)
        self.move(screen.center() - QPoint(size.width() // 2, size.height() // 2))

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.show_windowed()
        else:
            self.show_fullscreen()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        margins = self.layout().contentsMargins()
        inner_h = max(1, self.height() - margins.top() - margins.bottom())
        self.topbar.setFixedHeight(round(inner_h * TOP_H / 1125))
        self.statusbar.setFixedHeight(round(inner_h * STATUS_H / 1125))

    def closeEvent(self, event):
        if self.controller.exiting:
            event.accept() # the exit / save logic already rn; let the window actually close
            return
        event.ignore()  # every close request goes through the exit / save logic
        self.controller.request_exit()

    # -- resizing the frameless window from its border ---------------------------------------------
    def _edges_at(self, pos):
        if self.isFullScreen():
            return Qt.Edge(0)
        edges = Qt.Edge(0)
        b = self.BORDER + 2
        if pos.x() <= b:
            edges |= Qt.Edge.LeftEdge
        if pos.x() >= self.width() - b:
            edges |= Qt.Edge.RightEdge
        if pos.y() <= b:
            edges |= Qt.Edge.TopEdge
        if pos.y() >= self.height() - b:
            edges |= Qt.Edge.BottomEdge
        return edges

    def mouseMoveEvent(self, event):
        edges = self._edges_at(event.position().toPoint())
        horizontal = bool(edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge))
        vertical = bool(edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge))
        if horizontal and vertical:
            diagonal = (edges & Qt.Edge.LeftEdge and edges & Qt.Edge.TopEdge) or (edges & Qt.Edge.RightEdge and edges & Qt.Edge.BottomEdge)
            self.setCursor(Qt.CursorShape.SizeFDiagCursor if diagonal else Qt.CursorShape.SizeBDiagCursor)
        elif horizontal:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif vertical:
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        edges = self._edges_at(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and edges and self.windowHandle():
            self.windowHandle().startSystemResize(edges)
            return
        super().mousePressEvent(event)


# ==============================================================================================
# Entry point
# ==============================================================================================
def setup_app_logging(settings):
    """Python `logging` for program diagnostics (the test log itself is handled by LogManager)."""
    folder = log_root(settings)
    handlers = [logging.StreamHandler()]
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(folder / "microPDV_app.log", maxBytes=500_000, backupCount=2,
                                                             encoding="utf-8"))
    except OSError:
        pass
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)


def apply_light_theme(app):
    app.setStyle("Fusion")
    palette = QPalette()
    for role, color in ((QPalette.ColorRole.Window, GREY), (QPalette.ColorRole.WindowText, BLACK),
                        (QPalette.ColorRole.Base, WHITE), (QPalette.ColorRole.AlternateBase, WHITE),
                        (QPalette.ColorRole.Text, BLACK), (QPalette.ColorRole.Button, WHITE),
                        (QPalette.ColorRole.ButtonText, BLACK), (QPalette.ColorRole.ToolTipBase, WHITE),
                        (QPalette.ColorRole.ToolTipText, BLACK), (QPalette.ColorRole.Highlight, LIGHT_BLUE),
                        (QPalette.ColorRole.HighlightedText, BLACK)):
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPixelSize(15)
    app.setFont(font)
    app.setStyleSheet(build_stylesheet())


def main():
    app = QApplication(sys.argv)
    apply_light_theme(app)
    settings = SettingsManager()
    setup_app_logging(settings)
    controller = AppController(settings)
    window = MainWindow(controller)
    controller.main_window = window
    app.installEventFilter(window)
    app.aboutToQuit.connect(controller.stop_threads)
    controller.start()
    if settings.get("start_fullscreen"):
        window.show_fullscreen()
    else:
        window.show_windowed()
    return app.exec()
