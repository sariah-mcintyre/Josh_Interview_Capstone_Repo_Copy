"""Control tab: camera feed, jog keys, live graphs (power, position, orientation), position / orientation
read-outs, jog intervals, notes and the Set Home / Home / Center / Optimize Power / Freeze / Screenshot /
Save and Run Test buttons.

Keyboard: Q W E / A S D jog X Y Z, Z / C jog tip, R / F jog tilt, - + change the linear jog interval,
[ ] change the tip/tilt jog interval, Ctrl+9 Set Home, Ctrl+0 Home, Ctrl+1 Center, Ctrl+2 Optimize Power,
Ctrl+P Freeze / Resume, Ctrl+S Screenshot, Ctrl+Enter Save and Run Test. Press = one interval,
hold = continuous, mouse wheel over a key = jog.
"""
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QFrame, QGraphicsItem, QLabel, QMessageBox, QPushButton

from app_utils import (BLACK, BROWN, FONT_FAMILIES, GREEN, NAVY, NUM_MOTORS, RED, TEAL, WHITE, ImageLabel,
                       NotesEdit, ScaledCanvas, ValueEdit, arrow_pixmaps, fmt_axis, fmt_date, fmt_optimized,
                       fmt_power, fmt_time12, is_linear, load_pixmap, make_label, parse_number, screenshot_path,
                       set_prop, show_message, step_interval)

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
FREEZE_TEXT, RESUME_TEXT = "Freeze (Ctrl P)", "Resume (Ctrl P)"


def fmt_interval(value):
    return f"{value:.1f}" if float(value).is_integer() else f"{value:g}"


def metadata_screenshot(page, lines, fields):
    """`page` (a grabbed QPixmap) with a white strip underneath that spells out `lines`; `fields` are also
    stored as text inside the PNG file, so the details stay with the picture either way."""
    page.setDevicePixelRatio(1.0)  # draw it 1:1, in device pixels (sharp on Retina screens)
    width, height = page.width(), page.height()
    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPixelSize(max(12, round(width / 95)))
    metrics = QFontMetrics(font)
    pad = metrics.height() // 2
    image = QImage(width, height + 2 * pad + metrics.height() * len(lines), QImage.Format.Format_RGB32)
    image.fill(QColor(WHITE))
    painter = QPainter(image)
    painter.drawPixmap(0, 0, page)
    painter.setPen(QPen(QColor(NAVY), max(2, pad // 3)))
    painter.drawLine(0, height, width, height)
    painter.setFont(font)
    painter.setPen(QColor(BLACK))
    for i, line in enumerate(lines):
        text = metrics.elidedText(line, Qt.TextElideMode.ElideRight, width - 2 * pad)
        painter.drawText(pad, height + pad + i * metrics.height() + metrics.ascent(), text)
    painter.end()
    for key, value in fields.items():
        image.setText(key, value)
    return image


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


# ==============================================================================================
# Live graphs
#
# The graphs are redrawn up to `graph_refresh_hz` times a second on the GUI thread, so every per-frame
# cost here is paid by the whole program (key presses, timers, ...). Measured at Retina resolution, these
# choices keep three graphs cheaper than the original two:
#   * the power curve uses a 1 px pen: an antialiased 2 px pen takes ~4x longer to draw on noisy data;
#   * the left / right axes (tick labels and horizontal grid lines) are cached as pictures, and their y range
#     only changes when the data leaves it, so they are normally not re-drawn at all;
#   * axis sizes are fixed and pyqtgraph's automatic SI-prefix labels are off: either one otherwise
#     re-builds the axis labels after every range change and paints each graph twice per frame;
#   * time tick labels are drawn only under the bottom graph, the right axis draws no grid of its own
#     (it would draw every grid line a second time) and the graphs ignore the mouse (pyqtgraph does a lot of
#     Python work on every mouse move over a plot);
#   * hidden graphs are not updated, and nothing is redrawn while the graph is frozen.
# ==============================================================================================
POWER_PEN_WIDTH = 1          # the noisy power line (px)
MOTION_PEN_WIDTH = 2         # position / orientation lines: mostly flat steps, cheap even at 2 px
GRID_ALPHA = 63              # 0.25 * 255, the original grid opacity
MAX_DRAW_POINTS = 2000       # per curve; longer histories are min/max-decimated before drawing
# The y axes are sized to fit a tick value this wide at any window size (values that do not fit are not
# drawn); TICK_TEXT_GAP is pyqtgraph's tick length + text offset (not scaled) plus a little room.
WIDEST_TICK, TICK_TEXT_GAP = "-0.0000", 9
# Reference sizes (multiplied by the window scale)
TIME_AXIS_H, BARE_AXIS_H, CHART_GAP = 36, 3, 6


class SampleBuffer:
    """Graph history: time stamps plus one row of values per sample in preallocated numpy arrays, so adding
    a sample is cheap and a redraw never has to convert Python lists into arrays."""

    def __init__(self, columns, capacity=2048):
        self.t = np.empty(capacity)
        self.v = np.empty((capacity, columns))
        self.n = 0

    def clear(self):
        self.n = 0

    def append(self, t, values, keep_s):
        """Add one sample. When the arrays are full, samples older than `keep_s` seconds are dropped."""
        if self.n == len(self.t):
            first = max(0, int(np.searchsorted(self.t[:self.n], t - keep_s)) - 1)
            kept = self.n - first
            if kept > len(self.t) * 3 // 4:  # long time window: most samples are still needed, so grow
                self.t = np.concatenate([self.t, np.empty_like(self.t)])
                self.v = np.concatenate([self.v, np.empty_like(self.v)])
            else:
                self.t[:kept] = self.t[first:self.n]
                self.v[:kept] = self.v[first:self.n]
                self.n = kept
        self.t[self.n] = t
        self.v[self.n] = values
        self.n += 1

    def until(self, t_end=None):
        """(times, values) views of all samples up to `t_end` seconds (every sample if None)."""
        n = self.n if t_end is None else int(np.searchsorted(self.t[:self.n], t_end, side="right"))
        return self.t[:n], self.v[:n]


def decimate(t, v, max_points):
    """Reduce (t, v) to about `max_points` rows for drawing. Each bucket of samples keeps its minimum and
    maximum, so short spikes stay visible; the newest samples are kept as they are."""
    bucket = -(-2 * len(t) // max_points)  # ceil(2 n / max_points)
    if bucket < 2:
        return t, v
    m = (len(t) - 1) // bucket * bucket  # the newest sample always stays in the exact tail
    tb = t[:m].reshape(-1, bucket)
    vb = v[:m].reshape(-1, bucket, v.shape[1])
    t_out = np.concatenate([np.column_stack([tb[:, 0], tb[:, bucket // 2]]).ravel(), t[m:]])
    v_out = np.concatenate([np.stack([vb.min(axis=1), vb.max(axis=1)], axis=1).reshape(-1, v.shape[1]), v[m:]])
    return t_out, v_out


def sticky_range(current, lo, hi, floor_pad):
    """Y range for data spanning lo..hi. The current range is kept while the data fits comfortably inside
    it and still fills a fair part of it, because every change re-draws both y axes."""
    span = hi - lo
    if current is not None:
        c_lo, c_hi = current
        room = c_hi - c_lo
        if lo >= c_lo + 0.02 * room and hi <= c_hi - 0.02 * room and span + 2 * floor_pad >= 0.4 * room:
            return current
    pad = max(span * 0.15, floor_pad)
    return (lo - pad, hi + pad)


def unit_floor_pad(lo, hi):
    """Position / orientation: at least +/-1 um (uDeg) around flat data, as before."""
    return 1.0 if hi - lo < 2 else 0.0


def power_floor_pad(lo, hi):
    """Power is tiny (e.g. 0.0032 mW): pad by 2 % of the reading instead of by whole units."""
    return max(abs(lo + hi) * 0.01, 1e-6)


class StripChart:
    """One graph of the panel: a PyQtGraph PlotWidget, its curves and its current x / y ranges."""

    def __init__(self, parent, ylabel, first_column, curves, floor_pad, pen_width):
        self.ylabel = ylabel
        self.first = first_column
        self.count = len(curves)
        self.floor_pad = floor_pad
        self.is_bottom = False
        self.x_range = self.y_range = None

        self.widget = pg.PlotWidget(parent=parent, background=WHITE)
        self.widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # display only
        self.widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.item = self.widget.getPlotItem()
        self.item.setMenuEnabled(False)
        self.item.hideButtons()
        self.view = self.item.getViewBox()
        self.view.setMouseEnabled(False, False)
        self.view.disableAutoRange()
        self.item.showAxis("right")  # the same y values again, next to the newest data
        self.item.setLabel("left", ylabel)
        # (the hidden top axis still follows every range change, so it needs this too)
        for name in ("left", "right", "bottom", "top"):
            self.item.getAxis(name).enableAutoSIPrefix(False)
        for name in ("left", "right", "bottom"):
            axis = self.item.getAxis(name)
            axis.setStyle(autoExpandTextSpace=False, tickTextOffset=2)
            axis.setPen(pg.mkPen(NAVY, width=1))
            axis.setTextPen(pg.mkPen(BLACK))
        for name in ("left", "right"):  # re-drawn only when the y range (or the size) changes
            self.item.getAxis(name).setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)
        # The left axis draws the grid, which makes it drop labels that would stick out past the plot's
        # edge; the right axis must do the same or the two sides would show different values.
        self.item.getAxis("right").setStyle(hideOverlappingLabels=True)
        # A key is only useful with several lines (the single power line is named by its axis label).
        self.legend = None
        if len(curves) > 1:
            self.legend = self.item.addLegend(offset=(-8, 4), labelTextColor=BLACK, brush=pg.mkBrush(WHITE),
                                              pen=pg.mkPen(NAVY, width=1), colCount=len(curves))
        self.curves = []
        for name, color in curves:
            curve = pg.PlotCurveItem(pen=pg.mkPen(color, width=pen_width), name=name, antialias=True,
                                     skipFiniteCheck=True)
            self.item.addItem(curve)  # also adds it to the key
            self.curves.append(curve)

    def apply_scale(self, s, font, px):
        for name in ("left", "right", "bottom"):
            self.item.getAxis(name).setTickFont(font)
        metrics = QFontMetrics(font)
        text_width = metrics.horizontalAdvance(WIDEST_TICK) + TICK_TEXT_GAP
        left = self.item.getAxis("left")
        left.setWidth(text_width + metrics.height())  # + the rotated caption ("mW", "micron", "uDeg")
        left.setLabel(self.ylabel, **{"font-size": f"{px}px", "color": BLACK})
        self.item.getAxis("right").setWidth(text_width)
        bottom = self.item.getAxis("bottom")
        bottom.setStyle(showValues=self.is_bottom)  # only the bottom graph shows the time values
        if self.is_bottom:
            bottom.setLabel("Time (s)", **{"font-size": f"{px}px", "color": BLACK})
        else:
            bottom.showLabel(False)
        bottom.setHeight(self.time_axis_height(s))
        if self.legend is not None:
            self.legend.setLabelTextSize(f"{px}px")
            for _, label in self.legend.items:  # existing entries must be re-rendered at the new size
                label.setAttr("size", f"{px}px")
                label.setText(label.text)
            self.legend.updateSize()

    def time_axis_height(self, s):
        return round(TIME_AXIS_H * s) if self.is_bottom else max(1, round(BARE_AXIS_H * s))

    def set_grid(self, alpha):
        self.item.getAxis("bottom").setGrid(alpha)
        self.item.getAxis("left").setGrid(alpha)
        self.item.getAxis("right").setGrid(False)

    def show_data(self, t, v, start, x_range):
        """Plot columns first..first+count of v against t; rows from `start` on lie inside x_range."""
        columns = v[:, self.first:self.first + self.count]
        for i, curve in enumerate(self.curves):
            curve.setData(t, columns[:, i])
        seen = columns[start:]
        lo, hi = float(seen.min()), float(seen.max())
        y_range = sticky_range(self.y_range, lo, hi, self.floor_pad(lo, hi))
        new_x = x_range if x_range != self.x_range else None
        new_y = y_range if y_range != self.y_range else None
        if new_x or new_y:
            self.view.setRange(xRange=new_x, yRange=new_y, padding=0, disableAutoRange=False)
            # pyqtgraph would apply the new range at paint time, which marks the graph dirty again and
            # paints it twice; applying it now keeps it to one paint per frame.
            self.view.updateMatrix()
            self.x_range, self.y_range = x_range, y_range


class GraphPanel(QFrame):
    """Live graphs drawn with PyQtGraph: uPDV power (mW) on top, then position (um) and orientation (uDeg).
    Settings can hide the position / orientation graphs so the power graph fills the whole panel.
    Each sample is [x, y, z, tip, tilt, power]."""

    COLUMNS = 6

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.setObjectName("box")
        self._scale = 1.0
        pg.setConfigOptions(antialias=True)
        self.buffer = SampleBuffer(self.COLUMNS)
        self.power = StripChart(self, "mW", 5, (("power", RED),), power_floor_pad, POWER_PEN_WIDTH)
        self.position = StripChart(self, "micron", 0, (("x", TEAL), ("y", BROWN), ("z", GREEN)), unit_floor_pad,
                                   MOTION_PEN_WIDTH)
        self.orientation = StripChart(self, "uDeg", 3, (("tip", TEAL), ("tilt", BROWN)), unit_floor_pad,
                                      MOTION_PEN_WIDTH)
        self.charts = (self.power, self.position, self.orientation)  # top to bottom
        self.visible_charts = list(self.charts)
        self.apply_grid()
        self.apply_legend()
        self.apply_visibility()

    # -- settings ----------------------------------------------------------------------------
    def apply_grid(self):
        alpha = GRID_ALPHA if self.settings.get("graph_show_grid") else False
        for chart in self.charts:
            chart.set_grid(alpha)

    def apply_legend(self):
        show = bool(self.settings.get("graph_show_legend"))
        for chart in self.charts:
            if chart.legend is not None:
                chart.legend.setVisible(show)

    def apply_visibility(self):
        """All three graphs (power on top), or only the power graph filling the whole panel."""
        show_position = bool(self.settings.get("graph_show_position"))
        self.visible_charts = [self.power] + ([self.position, self.orientation] if show_position else [])
        for chart in (self.position, self.orientation):
            chart.widget.setVisible(show_position)
        for chart in self.charts:
            chart.is_bottom = chart is self.visible_charts[-1]
        self.apply_scale(self._scale)

    # -- geometry ----------------------------------------------------------------------------
    def apply_scale(self, s):
        self._scale = s
        px = max(7, round(13 * s))
        font = QFont()
        font.setFamilies(FONT_FAMILIES)
        font.setPixelSize(px)
        for chart in self.charts:
            chart.apply_scale(s, font, px)
        self._layout_charts()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_charts()

    def _layout_charts(self):
        """Stack the visible graphs; the bottom one is taller by its time axis so all plot areas match."""
        s = self._scale
        area = self.contentsRect().adjusted(4, 4, -4, -2)
        charts = self.visible_charts
        gap = round(CHART_GAP * s)
        extra = charts[-1].time_axis_height(s) - max(1, round(BARE_AXIS_H * s)) if len(charts) > 1 else 0
        each = (area.height() - gap * (len(charts) - 1) - extra) / len(charts)
        y = area.top()
        for i, chart in enumerate(charts):
            height = area.bottom() + 1 - y if i == len(charts) - 1 else round(each)
            chart.widget.setGeometry(area.left(), y, area.width(), max(1, height))
            y += height + gap

    # -- data --------------------------------------------------------------------------------
    def clear(self):
        self.buffer.clear()

    def add_sample(self, t, values):
        self.buffer.append(t, values, keep_s=float(self.settings.get("graph_window_s")) + 5.0)

    def redraw(self, t_end=None):
        """Show the newest graph_window_s seconds (ending at `t_end` while frozen) on the visible graphs."""
        t_all, v_all = self.buffer.until(t_end)
        if not len(t_all):
            return
        window = float(self.settings.get("graph_window_s"))
        t_now = float(t_all[-1])
        x_range = (t_now - window, t_now) if t_now > window else (0.0, window)
        first = max(0, int(np.searchsorted(t_all, x_range[0])) - 1)  # one sample past the left edge
        t, v = t_all[first:], v_all[first:]
        if len(t) > MAX_DRAW_POINTS:
            t, v = decimate(t, v, MAX_DRAW_POINTS)
        else:
            t, v = t.copy(), v.copy()  # the curves keep these; the buffer's rows get reused
        start = int(np.searchsorted(t, x_range[0]))
        for chart in self.visible_charts:
            chart.show_data(t, v, start, x_range)


class ControlTab(ScaledCanvas):
    screenshotDone = pyqtSignal(str, bool)  # path, saved - sent by the thread that writes the file

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.state = controller.state
        self.settings = controller.settings
        self.linear_interval = float(self.settings.get("default_jog_linear_um"))
        self.angular_interval = float(self.settings.get("default_jog_angular_udeg"))
        self._holds = {}          # token -> (QTimer, KeyButton or None, key letter)
        self._graph_t0 = time.time()
        self._frozen_at = None    # graph time (s) when Freeze was pressed; None while live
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
        self.screenshotDone.connect(self._screenshot_done)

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
        # The logos are a thin strip centred over the graphs, so the graph panel has room for three graphs.
        self.place(ImageLabel(load_pixmap("LANL.png")), 1338, 66, 247, 56)
        self.place(ImageLabel(load_pixmap("BYU.png")), 1598, 66, 98, 56)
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
            # just below the jog intervals, between the XYZ picture and the device list (it ends before
            # "Motor 1: Disconnected" starts, even at the smallest window size)
            ("freeze", FREEZE_TEXT, 1240, 634, 260, 47, 24, False, self.controller.toggle_frozen),
            ("screenshot", "Screenshot (Ctrl S)", 1240, 693, 260, 47, 24, False, self.save_screenshot),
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
        self.buttons["freeze"].setToolTip("Stop the motors where they are and pause the graphs (Ctrl P)")
        self.buttons["screenshot"].setToolTip("Save this page as a picture with the test details written under it "
                                              "(Ctrl S)")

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
        elif key in ("graph_show_position", "graph_window_s"):
            if key == "graph_show_position":
                self.graph.apply_visibility()
            self.graph.redraw(self._frozen_at)  # also fills graphs that were hidden, even while frozen

    def reset_graph(self):
        self._graph_t0 = time.time()
        self.graph.clear()

    def sample_graph(self):
        """Graph timer: record one sample, and redraw only when the graph can be seen and is not frozen.
        Sampling goes on while frozen, so Resume shows the latest (re-polled) values straight away."""
        with self.state.lock:
            power = self.state.power_mw
        self.graph.add_sample(time.time() - self._graph_t0, (*self.state.display_values(), power))
        if not self.controller.frozen and self.isVisible():
            self.graph.redraw()

    def _frozen_changed(self, frozen):
        button = self.buttons["freeze"]
        button.setText(RESUME_TEXT if frozen else FREEZE_TEXT)
        set_prop(button, "cyan", frozen)
        if frozen:
            self.stop_all_holds()
            self._frozen_at = time.time() - self._graph_t0
        else:
            self._frozen_at = None
            if self.isVisible():
                self.graph.redraw()  # catch up at once with the samples taken while frozen
        self.apply_state(self.app_state)

    # ==========================================================================================
    # Screenshot
    # ==========================================================================================
    def save_screenshot(self):
        """Save this page as a PNG with the test's details written in a strip underneath (and also stored as
        text fields inside the file), in <log folder>/<Month Year>/Screenshots."""
        controller = self.controller
        if self.isVisible() and not controller.frozen:
            self.graph.redraw()  # the newest samples in the picture
        now = datetime.now()
        project, operator = controller.display_project_name(), controller.display_operator_name()
        notes = controller.notes_text.replace("\r", "").strip()
        x, y, z, tip, tilt, power = self.state.log_values()
        clock = fmt_time12(now, seconds=True)
        optimized = fmt_optimized(controller.optimized_power_mw)
        lines = [
            (f"Project:  {project}          Operator:  {operator}          Date:  {fmt_date(now)}          "
             f"Time:  {clock}"),
            (f"Power:  {fmt_power(power)}          Optimized Power:  {optimized}          Position (um):  "
             f"X = {x:.3f}    Y = {y:.3f}    Z = {z:.3f}          Tip / Tilt (uDeg):  {tip:.1f} / {tilt:.1f}"),
            "Notes:  " + (notes.replace("\n", "  /  ") or "-"),
        ]
        fields = {
            "Title": f"MicroPDV Auto Alignment - {project}", "Author": operator,
            "Description": "\n".join(lines[:2] + [f"Notes: {notes}"]),
            "Creation Time": now.strftime("%Y-%m-%d %H:%M:%S"), "Software": "MicroPDV Auto Alignment",
            "Project": project, "Operator": operator, "Date": fmt_date(now), "Time": clock,
            "Power (mW)": f"{power:.4f}", "Optimized Power": optimized,
            "X (um)": f"{x:.3f}", "Y (um)": f"{y:.3f}", "Z (um)": f"{z:.3f}", "Tip (uDeg)": f"{tip:.1f}",
            "Tilt (uDeg)": f"{tilt:.1f}", "Notes": notes,
        }
        image = metadata_screenshot(self.grab(), lines, fields)
        try:
            path = screenshot_path(self.settings, project, operator, now)
        except OSError:
            show_message(self, "Screenshot Failed", "The screenshot could not be saved.\n"
                         "Check the log folder in Settings.")
            return
        controller.log_event(f"SCREENSHOT taken ({path.name})")
        # Encoding a Retina-size PNG takes ~0.25 s, so it runs on its own thread (Qt lets go of Python's lock
        # while it encodes): the jog keys and graphs keep running. One at a time - each needs its own name.
        self.buttons["screenshot"].setEnabled(False)
        threading.Thread(target=self._write_screenshot, args=(image, str(path)), name="ScreenshotThread").start()

    def _write_screenshot(self, image, path):
        """SCREENSHOT THREAD: write the PNG, then tell the GUI thread."""
        saved = image.save(path, "PNG")
        try:
            self.screenshotDone.emit(path, saved)
        except RuntimeError:  # the window is already gone (the program is closing)
            pass

    def _screenshot_done(self, path, saved):
        self.buttons["screenshot"].setEnabled(True)
        if saved:
            show_message(self, "Screenshot Saved", f"The Control page and the test details were saved to:\n{path}",
                         icon=QMessageBox.Icon.Information)
        else:
            self.controller.log_event(f"SCREENSHOT FAILED ({Path(path).name})")
            show_message(self, "Screenshot Failed", f"The screenshot could not be saved to:\n{path}")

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
        # only these grey the controls out; plain jogging ("Moving") does not
        locked = error or busy or self.controller.frozen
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
        # Switching tabs makes Qt put the keyboard focus in the Notes box, so the jog keys would be typed
        # there. Take the focus back: the keys move the stages until a text box is clicked.
        self.setFocus()

    def on_hide(self):
        self.stop_all_holds()
