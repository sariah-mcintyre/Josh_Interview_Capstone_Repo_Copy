"""Control tab: camera feed, jog keys, live graph, position / orientation read-outs, jog intervals,
notes and the Set Home / Home / Center / Optimize Power / Freeze / Save and Run Test buttons.

Keyboard: Q W E / A S D jog X Y Z, Z / C jog tip, R / F jog tilt, - + change the linear jog interval,
[ ] change the tip/tilt jog interval, Ctrl+9 Set Home, Ctrl+0 Home, Ctrl+1 Center, Ctrl+2 Optimize Power,
Ctrl+P Freeze / Resume, Ctrl+Enter Save and Run Test. Press = one interval, hold = continuous, mouse wheel over a key = jog.
"""
import time
from collections import deque

import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QFont, QFontMetrics, QImage, QPixmap
from PyQt6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout

from app_utils import (BLACK, BROWN, FONT_FAMILIES, GREEN, NAVY, NUM_MOTORS, RED, TEAL, WHITE, ImageLabel,
                       NotesEdit, ScaledCanvas, ValueEdit, arrow_pixmaps, fmt_axis, is_linear, load_pixmap,
                       make_label, parse_number, set_prop, step_interval)

K = Qt.Key
# letter -> (x, y, Qt key, axis index, sign). Axis index: 0 X, 1 Y, 2 Z, 3 Tip, 4 Tilt
KEY_LAYOUT = {
    "Q": (96, 787, K.Key_Q, 2, -1), "W": (190, 787, K.Key_W, 1, +1), "E": (283, 787, K.Key_E, 2, +1),
    "A": (96, 883, K.Key_A, 0, -1), "S": (190, 883, K.Key_S, 1, -1), "D": (283, 883, K.Key_D, 0, +1),
    "R": (403, 780, K.Key_R, 4, +1), "F": (403, 892, K.Key_F, 4, -1),
    "Z": (120, 989, K.Key_Z, 3, -1), "C": (266, 989, K.Key_C, 3, +1),
}
KEY_BINDINGS = {binding[2]: (binding[3], binding[4], letter) for letter, binding in KEY_LAYOUT.items()}

# small captions around the keys: text, centre x, centre y
KEY_CAPTIONS = [("-Z", 136, 771), ("+Y", 229, 771), ("+Z", 322, 771), ("-X", 82, 921), ("+X", 380, 921),
                ("-Y", 230, 976), ("Tilt", 443, 876), ("Tip", 233, 1028)]

DEVICE_NAMES = [f"Motor {n}" for n in range(1, NUM_MOTORS + 1)] + ["uPDV", "Camera"]


def fmt_interval(value):
    return f"{value:.1f}" if float(value).is_integer() else f"{value:g}"


class KeyButton(QPushButton):
    """A jog key. Mouse wheel over it jogs (wheel up is ALWAYS the positive direction of its axis)."""

    scrolled = pyqtSignal(int)

    def __init__(self, letter):
        super().__init__(letter)
        self.setObjectName("action")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def wheelEvent(self, event):
        if self.isEnabled() and event.angleDelta().y():
            self.scrolled.emit(1 if event.angleDelta().y() > 0 else -1)
        event.accept()


class JogBox(ValueEdit):
    """Jog interval box ('1.0 um'). Wheel changes it one notch; typing a number sets it."""

    def __init__(self):
        super().__init__()
        self.setObjectName("jogbox")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)


class CameraView(QLabel):
    """White camera display; shows frames from the camera driver when it provides them."""

    def __init__(self):
        super().__init__()
        self.setStyleSheet(f"background: {WHITE}; border: 4px solid {NAVY};")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._last = None

    def set_frame(self, frame):
        if frame is None or frame is self._last:
            return
        self._last = frame
        height, width = frame.shape[:2]
        image = QImage(np.ascontiguousarray(frame).data, width, height, 3 * width, QImage.Format.Format_RGB888)
        self.setPixmap(QPixmap.fromImage(image).scaled(self.contentsRect().size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                       Qt.TransformationMode.SmoothTransformation))


class GraphPanel(QFrame):
    """Real-time position (um), orientation (uDeg) and uPDV power (mW) graphs, drawn with PyQtGraph.

    Each sample is [x, y, z, tip, tilt, power]."""

    POS_CURVES = (("x", TEAL), ("y", BROWN), ("z", GREEN))
    ANG_CURVES = (("tip", TEAL), ("tilt", BROWN))
    POWER_CURVES = (("power", RED),)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.setObjectName("box")
        pg.setConfigOptions(antialias=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 2)
        layout.setSpacing(0)
        self.pos_plot = self._make_plot("micron", False, len(self.POS_CURVES))
        self.ang_plot = self._make_plot("uDeg", False, len(self.ANG_CURVES))
        self.power_plot = self._make_plot("mW", True, 0)  # one curve: the axis label is enough, no legend
        # (plot, y-axis label, first data column, curve specs)
        self.plots = [(self.pos_plot, "micron", 0, self.POS_CURVES), (self.ang_plot, "uDeg", 3, self.ANG_CURVES),
                      (self.power_plot, "mW", 5, self.POWER_CURVES)]
        self.curves = []
        for plot, _, first, specs in self.plots:
            layout.addWidget(plot, 1)
            self.curves.append([plot.plot(pen=pg.mkPen(c, width=2), name=n) for n, c in specs])
        self.times = deque()
        self.values = deque()
        self.apply_grid()
        self.apply_legend()

    def _make_plot(self, ylabel, show_time, curve_count):
        plot = pg.PlotWidget(background=WHITE)
        item = plot.getPlotItem()
        item.setMouseEnabled(False, False)
        item.setMenuEnabled(False)
        item.hideButtons()
        item.setLabel("left", ylabel)
        item.showAxis("right")  # same tick values on the right, next to the newest data
        item.getAxis("right").setStyle(showValues=True)
        if show_time:
            item.setLabel("bottom", "Time (s)")
        for name in ("left", "right", "bottom"):
            axis = item.getAxis(name)
            axis.setPen(pg.mkPen(NAVY, width=1))
            axis.setTextPen(pg.mkPen(BLACK))
            axis.enableAutoSIPrefix(False)  # keep real values (0.0032 mW), not a "(x0.001)" axis label
        if curve_count:
            item.addLegend(offset=(-8, 4), labelTextColor=BLACK, brush=pg.mkBrush(WHITE),
                           pen=pg.mkPen(NAVY, width=1), colCount=curve_count)  # side by side keeps it short
        return plot

    def apply_grid(self):
        show = bool(self.settings.get("graph_show_grid"))
        for plot, *_ in self.plots:
            plot.getPlotItem().showGrid(x=show, y=show, alpha=0.25)

    def apply_legend(self):
        show = bool(self.settings.get("graph_show_legend"))
        for plot, *_ in self.plots:
            legend = plot.getPlotItem().legend
            if legend is not None:
                legend.setVisible(show)

    def apply_scale(self, s):
        px = max(7, round(13 * s))
        font = QFont()
        font.setFamilies(FONT_FAMILIES)
        font.setPixelSize(px)
        for plot, label, _, _ in self.plots:
            item = plot.getPlotItem()
            for name in ("left", "right", "bottom"):
                axis = item.getAxis(name)
                axis.setTickFont(font)
                axis.setStyle(tickTextOffset=2)
            # Same widths on all plots keep the time axes aligned; wide enough for power ticks like "0.00315"
            item.getAxis("left").setWidth(round(66 * s))
            item.getAxis("right").setWidth(round(62 * s))
            item.getAxis("left").setLabel(label, **{"font-size": f"{px}px", "color": BLACK})
            if plot is self.power_plot:
                item.getAxis("bottom").setLabel("Time (s)", **{"font-size": f"{px}px", "color": BLACK})
            legend = item.legend
            if legend is None:
                continue
            legend.setLabelTextSize(f"{px}px")
            for _, entry in legend.items:  # existing legend entries must be re-rendered at the new size
                entry.setAttr("size", f"{px}px")
                entry.setText(entry.text)
            legend.updateSize()

    def add_sample(self, t, values):
        self.times.append(t)
        self.values.append(values)
        horizon = t - float(self.settings.get("graph_window_s")) * 2
        while self.times and self.times[0] < horizon:
            self.times.popleft()
            self.values.popleft()

    @staticmethod
    def _padding(plot_is_power, lo, hi):
        span = hi - lo
        if plot_is_power:  # power is tiny (e.g. 0.0032 mW): pad relative to its size, not by 1 unit
            return span * 0.15 if span > 0 else max(abs(hi) * 0.1, 1e-4)
        return max(span * 0.15, 1.0 if span < 2 else 0.0)

    def redraw(self):
        if not self.times:
            return
        window = float(self.settings.get("graph_window_s"))
        t_now = self.times[-1]
        t = np.fromiter(self.times, float)
        data = np.array(self.values, dtype=float)
        low, high = (t_now - window, t_now) if t_now > window else (0.0, window)
        visible = t >= low
        for (plot, _, first, specs), curves in zip(self.plots, self.curves):
            for i, curve in enumerate(curves):
                curve.setData(t, data[:, first + i])
            seen = data[visible][:, first:first + len(specs)]
            lo, hi = float(seen.min()), float(seen.max())
            pad = self._padding(plot is self.power_plot, lo, hi)
            plot.setXRange(low, high, padding=0)
            plot.setYRange(lo - pad, hi + pad, padding=0)


class ControlTab(ScaledCanvas):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.state = controller.state
        self.settings = controller.settings
        self.linear_interval = float(self.settings.get("default_jog_linear_um"))
        self.angular_interval = float(self.settings.get("default_jog_angular_udeg"))
        self._holds = {}          # token -> (QTimer, KeyButton or None, key letter)
        self._graph_t0 = time.time()
        self.key_buttons = {}
        self.app_state = "ready"

        self._build_camera_and_branding()
        self._build_readouts()
        self._build_keys()
        self._build_bottom_controls()

        controller.appStateChanged.connect(self.apply_state)
        controller.limitWarning.connect(self.stop_all_holds)
        controller.sessionStarted.connect(self.reset_graph)
        controller.frozenChanged.connect(self._frozen_changed)

        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self.refresh_readouts)
        self.refresh_timer.start(50)
        self.graph_timer = QTimer(self)
        self.graph_timer.timeout.connect(self.sample_graph)
        self.graph_timer.start(self._graph_period())
        controller.settings.changed.connect(self._setting_changed)
        self._refresh_intervals()
        self.apply_state("ready", "")

    # ==========================================================================================
    # Construction (coordinates are PDF page positions on the 2000 x 1125 grid)
    # ==========================================================================================
    def _build_camera_and_branding(self):
        self.camera = CameraView()
        self.place(self.camera, 21, 66, 1015, 671)
        # Logos shrunk to a thin strip (centred over the graph) so the graph panel has room for a third
        # (power) plot while each plot keeps about the same height as before.
        self.place(ImageLabel(load_pixmap("LANL.png")), 1337, 66, 247, 56)
        self.place(ImageLabel(load_pixmap("BYU.png")), 1598, 66, 99, 56)
        self.graph = GraphPanel(self.settings)
        self.place(self.graph, 1051, 132, 933, 378)

    def _frame(self, x, y, w, h):
        frame = QFrame()
        frame.setObjectName("box")
        self.place(frame, x, y, w, h)
        return frame

    def _build_readouts(self):
        # Position / orientation box
        self.position_frame = self._frame(1051, 521, 933, 46)
        self.place(make_label("Position (um):"), 1077, 521, 150, 46, font_px=22, bold=True)
        self.axis_edits = []
        layout = [("X =", 1228, 1268), ("Y =", 1342, 1381), ("Z =", 1455, 1494)]
        self._axis_captions = []
        for axis, (caption, cx, ex) in enumerate(layout):
            self._axis_captions.append(self.place(make_label(caption), cx, 521, 40, 46, font_px=22, bold=True))
            self.axis_edits.append(self._value_edit(axis, ex, 68))
        self._axis_captions.append(self.place(make_label("Tip/Tilt (uDeg):"), 1647, 521, 160, 46, font_px=22, bold=True))
        self.axis_edits.append(self._value_edit(3, 1808, 76))
        self._axis_captions.append(self.place(make_label("/", Qt.AlignmentFlag.AlignCenter), 1884, 521, 14, 46, font_px=22, bold=True))
        self.axis_edits.append(self._value_edit(4, 1900, 76))

        # Jog intervals + power
        self.place(make_label("Jog Intervals:"), 1155, 575, 140, 47, font_px=21)
        self.place(make_label("-", Qt.AlignmentFlag.AlignCenter), 1303, 575, 16, 47, font_px=22, bold=True)
        self.place(make_label("+", Qt.AlignmentFlag.AlignCenter), 1405, 575, 16, 47, font_px=22, bold=True)
        self.place(make_label("[", Qt.AlignmentFlag.AlignCenter), 1445, 575, 16, 47, font_px=22, bold=True)
        self.place(make_label("]", Qt.AlignmentFlag.AlignCenter), 1566, 575, 16, 47, font_px=22, bold=True)
        self.linear_box = JogBox()
        self.angular_box = JogBox()
        self.place(self.linear_box, 1322, 575, 83, 47, font_px=20)
        self.place(self.angular_box, 1462, 575, 102, 47, font_px=20)
        for box in (self.linear_box, self.angular_box):
            box.base_px = 20
            box.textChanged.connect(lambda _text, b=box: self._fit_font(b))
        self.linear_box.scrolled.connect(lambda d: self._step_interval(True, d))
        self.angular_box.scrolled.connect(lambda d: self._step_interval(False, d))
        self.linear_box.editingFinished.connect(lambda: self._commit_interval(True))
        self.angular_box.editingFinished.connect(lambda: self._commit_interval(False))

        self._frame(1591, 575, 393, 47)
        self.power_label = self.place(make_label("Power:  0.0000 mW", Qt.AlignmentFlag.AlignCenter), 1591, 575, 393, 47,
                                      font_px=23, bold=True)

        self.place(ImageLabel(load_pixmap("XYZ.png")), 1049, 574, 184, 206)

        # Device connection status (two right-aligned / left-aligned columns)
        self.device_labels = {}
        for index, name in enumerate(DEVICE_NAMES):
            column, row = divmod(index, 4)
            y = 657 + row * 27 - 13
            if column == 0:
                label = make_label(f"{name}: Connected", Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.place(label, 1450, y, 300, 26, font_px=21)
            else:
                label = make_label(f"{name}: Connected", Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                self.place(label, 1766, y, 218, 26, font_px=21)
            self.device_labels[name] = label

    def _value_edit(self, axis, x, width):
        edit = ValueEdit()
        font_px = 22
        font = edit.font()
        font.setUnderline(True)
        font.setItalic(True)
        edit.setFont(font)
        self.place(edit, x, 523, width, 42, font_px=font_px, bold=True, italic=True)
        edit.editingFinished.connect(lambda a=axis, e=edit: self._commit_axis(a, e))
        edit.scrolled.connect(lambda d, a=axis: self._jog(a, d, "scroll"))
        edit.base_px = font_px
        edit.textChanged.connect(lambda _text, e=edit: self._fit_font(e))
        return edit
    
    def _fit_font(self, edit):
        """Shrink the box's font until the whole number fits inside it (never below 8 px)."""
        font = edit.font()
        size = max(8, round(edit.base_px * self.scale))
        font.setPixelSize(size)
        room = edit.width() - 14  # border + left/right text margins
        while size > 8 and QFontMetrics(font).horizontalAdvance(edit.text()) > room:
            size -= 1
            font.setPixelSize(size)
        edit.setFont(font)

    def _build_keys(self):
        arrows = arrow_pixmaps()
        # Arrows are created before the keys so they sit partly BEHIND the R / F / Z / C keys.
        self.place(ImageLabel(arrows["up"]), 421, 740, 45, 55)
        self.place(ImageLabel(arrows["down"]), 421, 959, 45, 55)
        self.place(ImageLabel(arrows["left"]), 80, 1006, 55, 45)
        self.place(ImageLabel(arrows["right"]), 331, 1006, 55, 45)
        for text, cx, cy in KEY_CAPTIONS:
            self.place(make_label(text, Qt.AlignmentFlag.AlignCenter), cx - 30, cy - 12, 60, 24, font_px=18, bold=True)
        for letter, (x, y, _, axis, sign) in KEY_LAYOUT.items():
            button = KeyButton(letter)
            self.place(button, x, y, 81, 80, font_px=34, bold=True)
            button.pressed.connect(lambda l=letter: self._mouse_press(l))
            button.released.connect(lambda l=letter: self._mouse_release(l))
            button.scrolled.connect(lambda d, a=axis: self._jog(a, d, "scroll"))
            self.key_buttons[letter] = button

    def _build_bottom_controls(self):
        self.notes = NotesEdit(self.controller)
        self.place(self.notes, 513, 775, 1069, 135, font_px=21, bold=True)

        specs = [
            ("save", "Save and Run Test (Ctrl Enter)", 514, 925, 668, 132, 36, True, self.controller.request_save_and_run),
            ("center", "Center (Ctrl 1)", 1190, 925, 392, 132, 36, False, self.controller.run_center),
            ("optimize", "Optimize Power (Ctrl 2)", 1591, 925, 393, 132, 36, False, self.controller.run_optimize),
            ("set_home", "Set Home (Ctrl 9)", 1591, 775, 393, 65, 34, False, self.controller.set_home),
            ("home", "Home (Ctrl 0)", 1591, 851, 393, 64, 34, False, self.controller.go_home),
            ("freeze", "Freeze (Ctrl P)", 1250, 650, 230, 58, 26, False, self.controller.toggle_frozen),
        ]
        self.buttons = {}
        for name, text, x, y, w, h, font_px, primary, handler in specs:
            button = QPushButton(text)
            button.setObjectName("action")
            button.setProperty("primary", primary)
            button.shrink_to_fit = True
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, fn=handler: fn())
            self.place(button, x, y, w, h, font_px=font_px, bold=True)
            self.buttons[name] = button

    # ==========================================================================================
    # Jogging
    # ==========================================================================================
    def _interval_for(self, axis):
        return self.linear_interval if is_linear(axis) else self.angular_interval

    def _jog(self, axis, sign, source):
        """One jog of one interval; `sign` is the direction of the axis (+1 / -1)."""
        if not self._can_jog(None):
            return False
        return self.controller.jog_axis(axis, sign * self._interval_for(axis), source)

    def _can_jog(self, token):
        """Jogging is allowed in the Ready state; an already-held key may keep repeating while Moving."""
        return self.app_state != "error" and not self.controller.algorithm_running and not self.controller.frozen

    def _mouse_press(self, letter):
        _, _, _, axis, sign = KEY_LAYOUT[letter]
        self.start_hold(f"mouse:{letter}", axis, sign, letter)

    def _mouse_release(self, letter):
        self.stop_hold(f"mouse:{letter}")

    def start_hold(self, token, axis, sign, letter):
        if token in self._holds or not self._can_jog(token):
            return
        button = self.key_buttons[letter]
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self._repeat(token, axis, sign, letter))
        self._holds[token] = (timer, button, letter)
        self.controller.jog_hold_count = len(self._holds)
        set_prop(button, "active", True)
        if self.controller.jog_axis(axis, sign * self._interval_for(axis), f"key {letter}"):
            timer.start(int(self.settings.get("hold_repeat_delay_ms")))
        else:
            self.stop_hold(token)

    def _repeat(self, token, axis, sign, letter):
        if token not in self._holds:
            return
        if self.controller.jog_axis(axis, sign * self._interval_for(axis), f"key {letter} (hold)"):
            self._holds[token][0].start(int(self.settings.get("hold_repeat_interval_ms")))
        else:
            self.stop_hold(token)

    def stop_hold(self, token):
        entry = self._holds.pop(token, None)
        if entry:
            timer, button, letter = entry
            timer.stop()
            timer.deleteLater()
            if not any(l == letter for _, _, l in self._holds.values()):
                set_prop(button, "active", False)
        self.controller.jog_hold_count = len(self._holds)

    def stop_all_holds(self, *_):
        for token in list(self._holds):
            self.stop_hold(token)

    def handle_key(self, event, pressed):
        """Called by the main window for key events while this tab is live. Returns True if consumed."""
        key = event.key()
        if not pressed:
            if key in KEY_BINDINGS and not event.isAutoRepeat():
                self.stop_hold(f"key:{key}")
                return key in KEY_BINDINGS
            return False
        modifiers = event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
                                         | Qt.KeyboardModifier.MetaModifier)
        if modifiers:
            return False
        if key in KEY_BINDINGS:
            if not event.isAutoRepeat():  # holding is handled by our own timers, not the OS auto-repeat
                axis, sign, letter = KEY_BINDINGS[key]
                self.start_hold(f"key:{key}", axis, sign, letter)
            return True
        if key in (K.Key_Minus, K.Key_Underscore):
            self._step_interval(True, -1)
        elif key in (K.Key_Plus, K.Key_Equal):
            self._step_interval(True, +1)
        elif key in (K.Key_BracketLeft, K.Key_BraceLeft):
            self._step_interval(False, -1)
        elif key in (K.Key_BracketRight, K.Key_BraceRight):
            self._step_interval(False, +1)
        else:
            return False
        return True

    # ==========================================================================================
    # Jog interval boxes
    # ==========================================================================================
    def _step_interval(self, linear, direction):
        if self.app_state == "error":
            return
        if linear:
            self.linear_interval = step_interval(self.linear_interval, direction, 0.001, 1000)
        else:
            self.angular_interval = step_interval(self.angular_interval, direction, 0.001, 1_000_000)
        self._refresh_intervals()

    def _commit_interval(self, linear):
        box = self.linear_box if linear else self.angular_box
        value = parse_number(box.text())
        if value and value > 0:
            if linear:
                self.linear_interval = min(value, 10_000)
            else:
                self.angular_interval = min(value, 10_000_000)
        self._refresh_intervals()

    def _refresh_intervals(self):
        self.linear_box.setText(f"{fmt_interval(self.linear_interval)} um")
        self.angular_box.setText(f"{fmt_interval(self.angular_interval)} uDeg")

    # ==========================================================================================
    # Position / orientation read-outs
    # ==========================================================================================
    def _commit_axis(self, axis, edit):
        if not edit.isModified():
            return
        edit.setModified(False)
        value = parse_number(edit.text())
        accepted = value is not None and self._can_jog(None) and self.controller.set_axis_display(axis, value)
        if not accepted:
            self._show_axis(axis)

    def _show_axis(self, axis):
        edit = self.axis_edits[axis]
        edit.setText(fmt_axis(axis, self.state.display_values()[axis]))
        edit.setModified(False)
        edit.setCursorPosition(0)

    def refresh_readouts(self):
        values = self.state.display_values()
        for axis, edit in enumerate(self.axis_edits):
            if not edit.hasFocus():
                text = fmt_axis(axis, values[axis])
                if edit.text() != text:
                    edit.setText(text)
                    edit.setModified(False)
                    edit.setCursorPosition(0)
        with self.state.lock:
            power = self.state.power_mw
            devices = dict(self.state.devices)
            frame = self.state.camera_frame
        self.power_label.setText(f"Power:  {power:.4f} mW")
        for name, label in self.device_labels.items():
            label.setText(f"{name}: {'Connected' if devices.get(name, False) else 'Disconnected'}")
        self.camera.set_frame(frame)

    # ==========================================================================================
    # Graph
    # ==========================================================================================
    def _graph_period(self):
        return max(10, int(1000 / max(1, float(self.settings.get("graph_refresh_hz")))))

    def _setting_changed(self, key, value):
        if key == "graph_refresh_hz":
            self.graph_timer.setInterval(self._graph_period())
        elif key == "graph_show_grid":
            self.graph.apply_grid()
        elif key == "graph_show_legend":
            self.graph.apply_legend()

    def reset_graph(self):
        self._graph_t0 = time.time()
        self.graph.times.clear()
        self.graph.values.clear()

    def sample_graph(self):
        # Sampling continues while frozen so Resume immediately shows the latest (re-polled) data.
        with self.state.lock:
            power = self.state.power_mw
        self.graph.add_sample(time.time() - self._graph_t0, [*self.state.display_values(), power])
        if self.isVisible() and not self.controller.frozen:
            self.graph.redraw()

    def _frozen_changed(self, frozen):
        if frozen:
            self.stop_all_holds()
        button = self.buttons["freeze"]
        button.setText("Resume (Ctrl P)" if frozen else "Freeze (Ctrl P)")
        set_prop(button, "cyan", frozen)
        self.apply_state(self.app_state)
        if not frozen and self.isVisible():
            self.graph.redraw()

    def on_rescale(self):
        for edit in (*self.axis_edits, self.linear_box, self.angular_box):
            self._fit_font(edit)

    # ==========================================================================================
    # Ready / Moving / Error look (PDF pages 2, 3 and 4)
    # ==========================================================================================
    def apply_state(self, state, message=""):
        self.app_state = state
        error = state == "error"
        busy = self.controller.algorithm_running  # Center / Optimize Power is running
        frozen = self.controller.frozen
        locked = error or busy or frozen  # only these grey the controls out; plain jogging ("Moving") does not
        if error:
            self.stop_all_holds()
        for button in self.key_buttons.values():
            button.setEnabled(not locked)
        for name in ("set_home", "home", "center", "optimize"):
            self.buttons[name].setEnabled(not locked)
        self.buttons["save"].setEnabled(not error)
        self.buttons["freeze"].setEnabled(not busy)
        for box in (self.linear_box, self.angular_box):
            box.setEnabled(not error)
        for edit in self.axis_edits:
            edit.setEnabled(not locked)
        set_prop(self.position_frame, "greyed", locked)

    def on_show(self):
        pass

    def on_hide(self):
        self.stop_all_holds()
