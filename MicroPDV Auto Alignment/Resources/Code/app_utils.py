"""Shared utilities: constants/palette, settings, shared state, the test-log (logging thread),
history scanning, dialogs, the application stylesheet and the reusable proportional-layout widgets.
"""
import json
import logging
import queue
import re
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from types import MappingProxyType

from PyQt6.QtCore import QObject, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPalette, QPen, QPixmap, QPolygonF, QTransform
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFrame, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                             QMessageBox, QPlainTextEdit, QPushButton, QStyle, QVBoxLayout, QHBoxLayout, QWidget)

# ----------------------------------------------------------------------------------------------
# Paths
# ----------------------------------------------------------------------------------------------
APP_DIR = Path(__file__).resolve().parents[2]
RESOURCES_DIR = APP_DIR / "Resources"
GUI_VISUALS_DIR = RESOURCES_DIR / "GUI Visuals"
SETTINGS_DIR = RESOURCES_DIR / "Settings"
ACTIVE_SETTINGS_FILE = SETTINGS_DIR / "settings.json"

# ----------------------------------------------------------------------------------------------
# The ONLY colors the program may use
# ----------------------------------------------------------------------------------------------
RED = "#A3082A"
BROWN = "#8C3A00"
GREEN = "#10A170"
TEAL = "#006073"
CYAN = "#1FB3D1"
LIGHT_BLUE = "#BDD6E6"
WHITE = "#FFFFFF"
GREY = "#C7C9C7"
BLACK = "#000000"
NAVY = "#012C52"  # background, live-tab outline, outlines of boxes and buttons ONLY

FONT_FAMILIES = ["Cambria"]


# Reference layout: the PDF pages are 1440x810 pt, measured here on a 2000 x 1125 grid.
REF_W, REF_H = 2000, 1125
TOP_H, STATUS_H = 47, 43
CONTENT_H = REF_H - TOP_H - STATUS_H  # 1035

# ----------------------------------------------------------------------------------------------
# Axes / units
# ----------------------------------------------------------------------------------------------
AXES = ("X", "Y", "Z", "Tip", "Tilt")
AXIS_UNITS = ("um", "um", "um", "uDeg", "uDeg")
AXIS_MOTOR = (1, 2, 3, 4, 5)  # PLACEHOLDER: motor number that drives each axis (motor 6 is spare)
NUM_MOTORS = 6
UDEG_PER_DEG = 1_000_000.0
UM_PER_MM = 1000.0

log = logging.getLogger("microPDV")


def is_linear(axis):
    return axis < 3


# ----------------------------------------------------------------------------------------------
# Time formatting
# ----------------------------------------------------------------------------------------------
def fmt_date(dt):
    return dt.strftime("%m-%d-%y")


def fmt_time12(dt, seconds=False):
    sec = f":{dt.second:02d}" if seconds else ""
    return f"{dt.hour % 12 or 12}:{dt.minute:02d}{sec} {'AM' if dt.hour < 12 else 'PM'}"


def fmt_stamp(ts):
    dt = datetime.fromtimestamp(ts)
    return dt.strftime("%Y-%m-%d %H:%M:%S.") + f"{dt.microsecond // 1000:03d}"


def month_folder_name(dt):
    return dt.strftime("%B %Y")


def interruptible_sleep(seconds, stop_event):
    """Sleep up to `seconds`, returning early (False) if stop_event is set."""
    return not stop_event.wait(max(0.0, float(seconds)))


def fmt_axis(axis, value):
    return f"{value:.2f}" if is_linear(axis) else f"{value:.1f}"


def fmt_pos_summary(values):
    """Position and orientation the way the log header writes them: (X, Y, Z) (Tip, Tilt)."""
    x, y, z, tip, tilt = values[:5]
    return f"({x:.2f}, {y:.2f}, {z:.2f}) ({tip:.0f}, {tilt:.0f})"


def fmt_power(power_mw):
    return f"{power_mw:.4f} mW"


def fmt_optimized(power_mw):
    """The last Optimize Power result, or 'not run'."""
    return "not run" if power_mw is None else fmt_power(power_mw)


# ----------------------------------------------------------------------------------------------
# Settings (settings.json + any number of named profiles next to it)
#
# settings.json always holds the ACTIVE settings and is overwritten on every change, so the defaults
# live here in code (read-only) and are exposed as the built-in, unsaveable "Default" profile.
# All *.json files in the Settings folder are per-machine and ignored by Git.
# ----------------------------------------------------------------------------------------------
DEFAULT_PROFILE = "Default"
DEFAULT_SETTINGS = MappingProxyType({
    "start_fullscreen": True,
    "log_folder": "Logs",
    "log_sample_rate_sps": 4,
    "linear_limit_mm": 4.0,
    "angular_limit_deg": 10.0,
    "default_jog_linear_um": 1.0,
    "default_jog_angular_udeg": 1.0,
    "hold_repeat_delay_ms": 400,
    "hold_repeat_interval_ms": 120,
    "simulate_hardware": True,
    "motor_poll_rate_hz": 20,
    "camera_index": 0,
    "reconnect_interval_s": 3.0,
    "sim_disconnected": "",
    "graph_window_s": 20,
    "graph_refresh_hz": 15,
    "graph_show_position": True,  # False: only the power graph is shown (it then fills the graph panel)
    "graph_show_legend": True,    # the keys that say which line is which axis
    "graph_show_grid": True,
    "placeholder_duration_s": 3.0,
    # what each History line shows (History > Edit View); keys of HISTORY_FIELDS, always shown in that order
    "history_fields": ("Project", "Operator", "Date", "Time", "Final Power", "Optimized Power", "Final POS"),
})


def is_default_profile(name):
    return str(name).strip().casefold() == DEFAULT_PROFILE.casefold()


class SettingsManager(QObject):
    changed = pyqtSignal(str, object)  # key, new value
    profileLoaded = pyqtSignal()

    def __init__(self, path=ACTIVE_SETTINGS_FILE):
        super().__init__()
        self.path = Path(path)
        self.values = dict(DEFAULT_SETTINGS)
        self.profile_name = "settings"
        self._read(self.path)
        self.save()  # writes defaults the first time / adds newly introduced keys

    def _read(self, path):
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if isinstance(data, dict):
            self.values.update({k: v for k, v in data.items() if k in DEFAULT_SETTINGS})
            return True
        return False

    def get(self, key):
        return self.values.get(key, DEFAULT_SETTINGS.get(key))

    def set(self, key, value):
        if self.values.get(key) == value:
            return
        self.values[key] = value
        self.save()
        self.changed.emit(key, value)

    def save(self, path=None):
        target = Path(path) if path else self.path
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(self.values, indent=4), encoding="utf-8")
        except OSError as exc:
            log.error("Could not write settings %s: %s", target, exc)

    def list_profiles(self):
        saved = sorted(p.stem for p in SETTINGS_DIR.glob("*.json")
                       if p.name != ACTIVE_SETTINGS_FILE.name and not is_default_profile(p.stem))
        return [DEFAULT_PROFILE] + saved

    def save_profile(self, name):
        """Save the current settings as a named profile. Returns the saved name, or None if not allowed."""
        name = re.sub(r'[\\/:*?"<>|]+', "-", name).strip()
        if not name or is_default_profile(name) or name.casefold() == ACTIVE_SETTINGS_FILE.stem.casefold():
            return None
        self.save(SETTINGS_DIR / f"{name}.json")
        self.profile_name = name
        return name

    def load_profile(self, name):
        previous = self.values
        if is_default_profile(name):
            name = DEFAULT_PROFILE
            self.values = dict(DEFAULT_SETTINGS)
        else:
            self.values = dict(DEFAULT_SETTINGS)  # keys missing from the profile fall back to the defaults
            if not self._read(SETTINGS_DIR / f"{name}.json"):
                self.values = previous
                return False
        self.profile_name = name
        self.save()  # the loaded profile becomes the active settings.json
        self.profileLoaded.emit()
        for key, value in self.values.items():
            self.changed.emit(key, value)
        return True


def log_root(settings):
    folder = Path(str(settings.get("log_folder")))
    return folder if folder.is_absolute() else APP_DIR / folder


# ----------------------------------------------------------------------------------------------
# Shared state (written by the poll thread, read by the GUI and logging threads)
# ----------------------------------------------------------------------------------------------
class AppState:
    def __init__(self):
        self.lock = threading.RLock()
        self.actual = [0.0] * 5      # real motor positions (um / uDeg) - governs the limits
        self.target = [0.0] * 5      # where the motors were last commanded to go (actual coordinates)
        self.home = [0.0] * 5        # actual position that currently counts as zero on the display
        self.motors_moving = False
        self.devices = {}            # device name -> connected (bool)
        self.power_mw = 0.0
        self.camera_frame = None
        self.last_command_time = 0.0

    def display_values(self):
        with self.lock:
            return [a - h for a, h in zip(self.actual, self.home)]

    def log_values(self):
        """Display values plus the power, read together: [x, y, z, tip, tilt, power]."""
        with self.lock:
            return [a - h for a, h in zip(self.actual, self.home)] + [self.power_mw]

    def actual_values(self):
        with self.lock:
            return list(self.actual)

    def disconnected_devices(self):
        with self.lock:
            return [name for name, ok in self.devices.items() if not ok]


# ----------------------------------------------------------------------------------------------
# Jog interval helpers
# ----------------------------------------------------------------------------------------------
_LADDER = [m * 10.0 ** e for e in range(-3, 8) for m in (1, 2, 5)]


def step_interval(value, direction, minimum=0.001, maximum=10_000_000.0):
    """Move `value` one notch up (+1) or down (-1) a 1-2-5 ladder."""
    if direction > 0:
        value = next((v for v in _LADDER if v > value * (1 + 1e-9)), maximum)
    else:
        value = next((v for v in reversed(_LADDER) if v < value * (1 - 1e-9)), minimum)
    return max(minimum, min(maximum, value))


_NUMBER = re.compile(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?")


def parse_number(text):
    match = _NUMBER.search(text.replace(",", ""))
    return float(match.group()) if match else None


def safe_filename(text, fallback):
    """`text` with the characters Windows / macOS do not allow in file names replaced by '-'."""
    return re.sub(r'[\\/:*?"<>|]+', "-", text).strip() or fallback


# ----------------------------------------------------------------------------------------------
# Test log (runs on its own LOGGING thread)
#
# Below HEADER_RULE a log is a CSV table - one row of column names, then one row per sample or
# command - so that part can be exported to a .csv file as it is. The lines above the rule stay
# "Key: value" metadata (the History lists read them).
# ----------------------------------------------------------------------------------------------
HEADER_RULE = "------------------"
LOG_COLUMNS = "Time,X (um),Y (um),Z (um),Tip (uDeg),Tilt (uDeg),Power (mW),Input"


def csv_field(text):
    """`text` as one CSV field: quoted only when it holds a comma, a quote or a line break."""
    if "," in text or '"' in text or "\n" in text or "\r" in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def format_log_line(ts, values, text=""):
    """One CSV row: time, X, Y, Z, tip, tilt, power and the input (empty for a periodic sample)."""
    x, y, z, tip, tilt, power = values
    return f"{fmt_stamp(ts)},{x:.3f},{y:.3f},{z:.3f},{tip:.1f},{tilt:.1f},{power:.6f},{csv_field(text)}"


def logging_loop(manager):
    """LOGGING THREAD: writes a row (position, orientation, power) at the sample rate, and a row (with the
    accurate time the command was made) every time something is put on the event queue."""
    next_sample = time.time()
    while not manager.stop_event.is_set():
        try:
            ts, values, text = manager.events.get(timeout=max(0.0, next_sample - time.time()))
            manager.append_line(format_log_line(ts, values, text))
            continue
        except queue.Empty:
            pass
        now = time.time()
        if now >= next_sample:
            manager.append_line(format_log_line(now, manager.state.log_values()))
            period = 1.0 / max(0.1, float(manager.settings.get("log_sample_rate_sps")))
            next_sample = max(next_sample + period, now + period / 2)
    while True:
        try:
            ts, values, text = manager.events.get_nowait()
        except queue.Empty:
            break
        manager.append_line(format_log_line(ts, values, text))


class LogManager(QObject):
    lineAdded = pyqtSignal(str)

    def __init__(self, state, settings):
        super().__init__()
        self.state = state
        self.settings = settings
        self.events = queue.Queue()
        self.stop_event = threading.Event()
        self._lines = []
        self._lines_lock = threading.Lock()
        self._thread = None
        self.start_time = None
        self.active = False

    # -- lifecycle -------------------------------------------------------------------------
    def start(self):
        if self.active:
            return
        self.start_time = datetime.now()
        self.stop_event.clear()
        self.active = True
        self.append_line(LOG_COLUMNS)  # first row of the CSV table: the column names
        self._thread = threading.Thread(target=logging_loop, args=(self,), name="LoggingThread", daemon=True)
        self._thread.start()

    def stop(self):
        if not self.active:
            return
        self.stop_event.set()
        self._thread.join(timeout=2.0)
        self.active = False

    # -- writing ---------------------------------------------------------------------------
    def log_event(self, text):
        """Call at the exact moment a command is made; the timestamp, position and power are captured NOW."""
        if self.active:
            self.events.put((time.time(), self.state.log_values(), text))

    def append_line(self, line):
        with self._lines_lock:
            self._lines.append(line)
        self.lineAdded.emit(line)

    def lines(self):
        with self._lines_lock:
            return list(self._lines)

    # -- saving ----------------------------------------------------------------------------
    def save(self, project, operator, notes, optimized_power_mw=None):
        """Write the log into <log folder>/<Month Year>/<Project>_<Operator>_<MM-DD-YY_HHMM>.log and
        return its path. `optimized_power_mw` is the last Optimize Power result (None: not run)."""
        self.stop()
        start = self.start_time or datetime.now()
        folder = log_root(self.settings) / month_folder_name(datetime.now())
        folder.mkdir(parents=True, exist_ok=True)
        stem = (f"{safe_filename(project, 'Untitled Project')}_{safe_filename(operator, 'Unknown Operator')}_"
                f"{start.strftime('%m-%d-%y_%H%M')}")
        path = folder / f"{stem}.log"
        counter = 2
        while path.exists():
            path = folder / f"{stem}_{counter}.log"
            counter += 1
        values = self.state.log_values()  # positions and power, read together
        header = [
            f"Project: {project}",
            f"Operator: {operator}",
            f"Date: {fmt_date(start)}",
            f"Time: {fmt_time12(start)}",
            f"Start: {start.strftime('%Y-%m-%d %H:%M:%S')}",
            f"Final Power: {fmt_power(values[5])}",
            f"Optimized Power: {fmt_optimized(optimized_power_mw)}",
            f"Final POS: {fmt_pos_summary(values)}",
            "Notes: " + notes.replace("\r", "").replace("\n", "\\n"),
            HEADER_RULE,
        ]
        path.write_text("\n".join(header + self.lines()) + "\n", encoding="utf-8")
        log.info("Saved test log %s", path)
        return path


def screenshot_path(settings, project, operator, when):
    """A new file <log folder>/<Month Year>/Screenshots/<Project>_<Operator>_<MM-DD-YY_HHMMSS>.png."""
    folder = log_root(settings) / month_folder_name(when) / "Screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    stem = (f"{safe_filename(project, 'Untitled Project')}_{safe_filename(operator, 'Unknown Operator')}_"
            f"{when.strftime('%m-%d-%y_%H%M%S')}")
    path, counter = folder / f"{stem}.png", 2
    while path.exists():
        path, counter = folder / f"{stem}_{counter}.png", counter + 1
    return path


def read_log_file(path):
    """Return (header dict, body lines) of a saved log."""
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    header = {}
    for i, line in enumerate(lines):
        if line.startswith("-----"):
            return header, lines[i + 1:]  # the body in one go (a line-by-line copy is slow for long logs)
        key, _, value = line.partition(":")
        header[key.strip()] = value.strip()
    return header, []


def list_months(root):
    """Month folders that exist (newest first); the current month is always offered."""
    months = {month_folder_name(datetime.now())}
    if root.is_dir():
        for folder in root.iterdir():
            try:
                datetime.strptime(folder.name, "%B %Y")
            except ValueError:
                continue
            if folder.is_dir():
                months.add(folder.name)
    return sorted(months, key=lambda m: datetime.strptime(m, "%B %Y"), reverse=True)


def read_log_header(path):
    """The 'Key: value' lines above the dotted rule of a saved log. Stops at the rule: logs can be long."""
    header = {}
    with open(path, encoding="utf-8", errors="replace") as file:
        for line in file:
            if line.startswith("-----"):
                break
            key, _, value = line.rstrip("\r\n").partition(":")
            header[key.strip()] = value.strip()
    return header


def read_history(root, month):
    """History entries (newest first) for one month folder: each saved log's path and header."""
    entries = []
    folder = root / month
    for path in folder.glob("*.log") if folder.is_dir() else []:
        try:
            header = read_log_header(path)
        except OSError:
            continue
        entries.append({"path": str(path), "start": header.get("Start", ""), "header": header})
    entries.sort(key=lambda e: e["start"], reverse=True)
    return entries


# The metadata a History line can show, in the order it is shown (History > Edit View picks which).
HISTORY_FIELDS = (
    ("Project", "Project name"),
    ("Operator", "Operator"),
    ("Date", "Date"),
    ("Time", "Time"),
    ("Start", "Start (date and time to the second)"),
    ("Final Power", "Final power"),
    ("Optimized Power", "Optimized power"),
    ("Final POS", "Final position"),
    ("Notes", "Notes"),
)
LABELED_FIELDS = ("Start", "Final Power", "Optimized Power", "Final POS", "Notes")  # shown as 'Key: value'


def history_text(header, fields, path):
    """One History line: the chosen `fields` of a log `header`, in HISTORY_FIELDS order. Fields a log does not
    have (logs saved before they existed) are skipped."""
    parts = []
    for key, _ in HISTORY_FIELDS:
        value = header.get(key) or (Path(path).stem if key == "Project" else "")
        if key in fields and value:
            value = value.replace("\\n", " / ")  # (notes keep their line breaks as \n)
            parts.append(f"{key}: {value}" if key in LABELED_FIELDS else value)
    return " | ".join(parts) or Path(path).stem


def history_tooltip(header):
    """Every piece of metadata of a log, one per line (shown when the mouse rests on its History line)."""
    return "\n".join(f"{key}: {header[key]}".replace("\\n", "\n      ")
                     for key, _ in HISTORY_FIELDS if header.get(key))


# ----------------------------------------------------------------------------------------------
# Dialogs
# ----------------------------------------------------------------------------------------------
CHECK_ICON = "check"  # show_message(icon=CHECK_ICON): a green check mark (Qt has no built-in one)


def check_mark_pixmap(size, ratio=1.0):
    """A white check mark on a green circle, `size` px across (drawn at the screen's pixel ratio, so it is sharp
    on high-resolution screens)."""
    pixmap = QPixmap(round(size * ratio), round(size * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(GREEN))
    painter.drawEllipse(QRectF(1, 1, size - 2, size - 2))
    pen = QPen(QColor(WHITE), max(2.0, size * 0.11))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.drawPolyline(QPolygonF([QPointF(size * 0.28, size * 0.53), QPointF(size * 0.44, size * 0.68),
                                    QPointF(size * 0.73, size * 0.36)]))
    painter.end()
    return pixmap


def show_message(parent, title, text, buttons=("OK",), cancel=None, icon=QMessageBox.Icon.Warning):
    """Modal dialog with custom buttons. Returns the label of the clicked button. `icon` is a QMessageBox icon
    or CHECK_ICON."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    if icon == CHECK_ICON:  # the same size as the style's own message icons
        size = box.style().pixelMetric(QStyle.PixelMetric.PM_MessageBoxIconSize, None, box)
        box.setIconPixmap(check_mark_pixmap(size, box.devicePixelRatioF()))
    else:
        box.setIcon(icon)
    created = {}
    for label in buttons:
        created[label] = box.addButton(label, QMessageBox.ButtonRole.ActionRole)
    box.setDefaultButton(created[buttons[0]])
    if cancel in created:
        box.setEscapeButton(created[cancel])
    box.exec()
    clicked = box.clickedButton()
    return clicked.text() if clicked else (cancel or "")


# ----------------------------------------------------------------------------------------------
# Images
# ----------------------------------------------------------------------------------------------
def load_pixmap(name):
    return QPixmap(str(GUI_VISUALS_DIR / name))


def arrow_pixmaps():
    """The down arrow is cropped to its visible area, then rotated for up / left / right."""
    base = load_pixmap("ARROW.png").copy(186, 60, 240, 296)
    return {
        "down": base,
        "up": base.transformed(QTransform().rotate(180), Qt.TransformationMode.SmoothTransformation),
        "left": base.transformed(QTransform().rotate(90), Qt.TransformationMode.SmoothTransformation),
        "right": base.transformed(QTransform().rotate(-90), Qt.TransformationMode.SmoothTransformation),
    }


def _scrollbar_arrow_files():
    folder = Path(tempfile.gettempdir()) / "micropdv_ui"
    folder.mkdir(exist_ok=True)
    files = {}
    triangles = {"up": [(8, 3), (14, 12), (2, 12)], "down": [(2, 4), (14, 4), (8, 13)],
                 "left": [(3, 8), (12, 2), (12, 14)], "right": [(4, 2), (13, 8), (4, 14)]}
    for name, points in triangles.items():
        pm = QPixmap(16, 16)
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(BLACK))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(QPolygonF([QPointF(*p) for p in points]))
        painter.end()
        path = folder / f"{name}.png"
        pm.save(str(path))
        files[name] = str(path).replace("\\", "/")
    return files


def build_stylesheet():
    arrows = _scrollbar_arrow_files()
    return f"""
    QMessageBox, QDialog {{ background: {GREY}; }}
    QMessageBox QLabel {{ color: {BLACK}; font-size: 15px; }}
    QMessageBox QPushButton {{
        background: {WHITE}; color: {BLACK}; border: 3px solid {NAVY}; border-radius: 9px;
        padding: 6px 22px; min-width: 130px; }}
    QMessageBox QPushButton:hover {{ background: {LIGHT_BLUE}; }}
    QPushButton#action {{ background: {WHITE}; color: {BLACK}; border: 3px solid {NAVY}; border-radius: 9px; }}
    QPushButton#action:hover {{ background: {LIGHT_BLUE}; }}
    QPushButton#action:pressed {{ background: {CYAN}; }}
    QPushButton#action[primary="true"] {{ background: {GREEN}; }}
    QPushButton#action[cyan="true"] {{ background: {CYAN}; }}
    QPushButton#action[primary="true"]:hover {{ background: {GREEN}; border-color: {CYAN}; }}
    QPushButton#action:disabled, QPushButton#action[greyed="true"] {{ background: {GREY}; color: {BLACK}; }}
    QPushButton#action[active="true"] {{ background: {BROWN}; }}
    QPushButton#tab {{ background: {LIGHT_BLUE}; color: {BLACK};
        border: 2px solid {NAVY}; border-bottom: none; border-top-left-radius: 14px; border-top-right-radius: 14px; }}
    QPushButton#tab[live="true"] {{ background: {GREY}; }}
    QFrame#box, QPlainTextEdit#box, QListWidget#box {{ background: {WHITE}; border: 2px solid {NAVY}; color: {BLACK};
        placeholder-text-color: {BLACK}; }}
    QFrame#box[greyed="true"] {{ background: {GREY}; }}
    QLineEdit#jogbox {{ background: {WHITE}; border: 3px solid {NAVY}; color: {BLACK}; selection-background-color: {CYAN}; }}
    QLineEdit#jogbox:disabled {{ background: {GREY}; color: {BLACK}; }}
    QLineEdit#value {{ background: transparent; border: none; color: {BLACK}; }}
    QLineEdit#value:disabled {{ color: {BLACK}; }}
    QLineEdit#field, QComboBox#field, QSpinBox#field, QDoubleSpinBox#field {{ background: {WHITE}; border: 2px solid {NAVY}; border-radius: 5px;
        color: {BLACK}; padding: 2px 8px; selection-background-color: {CYAN}; }}
    QComboBox#field::drop-down {{ border: none; width: 26px; }}
    QComboBox#field::down-arrow {{ image: url("{arrows['down']}"); width: 12px; height: 12px; }}
    QComboBox QAbstractItemView {{ background: {WHITE}; color: {BLACK}; border: 2px solid {NAVY};
        selection-background-color: {LIGHT_BLUE}; selection-color: {BLACK}; }}
    QListWidget#box {{ border: none; outline: none; }}
    QListWidget#box::item:hover {{ background: {LIGHT_BLUE}; }}
    QListWidget#box::item:selected {{ background: {CYAN}; color: {BLACK}; }}
    QScrollBar:vertical {{ background: {WHITE}; width: 22px; margin: 18px 0 18px 0; border: none; }}
    QScrollBar::handle:vertical {{ background: {CYAN}; min-height: 40px; border-radius: 7px; margin: 0 3px; }}
    QScrollBar::add-line:vertical {{ height: 18px; subcontrol-position: bottom; subcontrol-origin: margin; background: {WHITE}; }}
    QScrollBar::sub-line:vertical {{ height: 18px; subcontrol-position: top; subcontrol-origin: margin; background: {WHITE}; }}
    QScrollBar::up-arrow:vertical {{ image: url("{arrows['up']}"); width: 12px; height: 12px; }}
    QScrollBar::down-arrow:vertical {{ image: url("{arrows['down']}"); width: 12px; height: 12px; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: {WHITE}; }}
    QScrollBar:horizontal {{ height: 0px; }}
    QScrollBar#sideways:horizontal {{ background: {WHITE}; height: 22px; margin: 0 18px 0 18px; border: none; }}
    QScrollBar#sideways::handle:horizontal {{ background: {CYAN}; min-width: 40px; border-radius: 7px; margin: 3px 0; }}
    QScrollBar#sideways::add-line:horizontal {{ width: 18px; subcontrol-position: right; subcontrol-origin: margin; background: {WHITE}; }}
    QScrollBar#sideways::sub-line:horizontal {{ width: 18px; subcontrol-position: left; subcontrol-origin: margin; background: {WHITE}; }}
    QScrollBar#sideways::left-arrow:horizontal {{ image: url("{arrows['left']}"); width: 12px; height: 12px; }}
    QScrollBar#sideways::right-arrow:horizontal {{ image: url("{arrows['right']}"); width: 12px; height: 12px; }}
    QScrollBar#sideways::add-page:horizontal, QScrollBar#sideways::sub-page:horizontal {{ background: {WHITE}; }}
    QScrollArea {{ background: transparent; border: none; }}
    QToolTip {{ background: {WHITE}; color: {BLACK}; border: 1px solid {NAVY}; }}
    """


def set_prop(widget, name, value):
    """Set a dynamic property and re-apply the stylesheet so the visual state updates."""
    if widget.property(name) != value:
        font = widget.font()  # re-polishing would otherwise reset the font we scaled
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.setFont(font)
        widget.update()


# ----------------------------------------------------------------------------------------------
# Proportional layout widgets
# ----------------------------------------------------------------------------------------------
class ScaledCanvas(QWidget):
    """Places children by reference coordinates (the 2000 x 1125 PDF grid) so every button, box, graph
    and picture keeps the PDF's proportions at any window size. Pass PDF y values; `y_offset` is the
    top of this canvas on the PDF page."""

    def __init__(self, ref_w=REF_W, ref_h=CONTENT_H, y_offset=TOP_H, background=GREY, parent=None):
        super().__init__(parent)
        self.ref_w, self.ref_h, self.y_offset = ref_w, ref_h, y_offset
        self.sx = self.sy = self.scale = 1.0
        self._items = []
        self.setAutoFillBackground(True)
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(background))
        self.setPalette(palette)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # clicking empty space removes focus from text boxes

    def place(self, widget, x, y, w, h, font_px=None, bold=None, italic=None):
        widget.setParent(self)
        item = (widget, x, y - self.y_offset, w, h, font_px, bold, italic)
        self._items.append(item)
        self._apply(item)
        widget.show()
        return widget

    def _apply(self, item):
        widget, x, y, w, h, font_px, bold, italic = item
        left, top = round(x * self.sx), round(y * self.sy)
        widget.setGeometry(left, top, round((x + w) * self.sx) - left, round((y + h) * self.sy) - top)
        if font_px is not None:
            font = widget.font()
            font.setFamilies(FONT_FAMILIES)
            font.setPixelSize(max(7, round(font_px * self.scale)))
            if bold is not None:
                font.setBold(bold)
            if italic is not None:
                font.setItalic(italic)
            widget.setFont(font)
            if getattr(widget, "shrink_to_fit", False):  # long button captions: shrink until they fit
                while font.pixelSize() > 7 and QFontMetrics(font).horizontalAdvance(widget.text()) > widget.width() - 20:
                    font.setPixelSize(font.pixelSize() - 1)
                widget.setFont(font)
        if hasattr(widget, "apply_scale"):
            widget.apply_scale(self.scale)

    def resizeEvent(self, event):
        self.sx = max(self.width(), 1) / self.ref_w
        self.sy = max(self.height(), 1) / self.ref_h
        self.scale = min(self.sx, self.sy)
        for item in self._items:
            self._apply(item)
        self.on_rescale()
        super().resizeEvent(event)

    def on_rescale(self):
        """Hook for subclasses (e.g. to resize graph fonts)."""


class ImageLabel(QWidget):
    """Draws a pixmap scaled (smoothly) to fit its rectangle, keeping the aspect ratio."""

    def __init__(self, pixmap, align=Qt.AlignmentFlag.AlignCenter, parent=None):
        super().__init__(parent)
        self._pixmap = pixmap
        self._align = align
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        if self._pixmap.isNull():
            return
        target = self._pixmap.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        x = (self.width() - target.width()) // 2
        y = (self.height() - target.height()) // 2
        if self._align & Qt.AlignmentFlag.AlignLeft:
            x = 0
        if self._align & Qt.AlignmentFlag.AlignRight:
            x = self.width() - target.width()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(x, y, target.width(), target.height(), self._pixmap)


class ElidedLabel(QLabel):
    """Label that shows '...' instead of overflowing its rectangle."""

    def __init__(self, text="", color=WHITE, alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, parent=None):
        super().__init__(text, parent)
        self._color = color
        self._alignment = alignment

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(QColor(self._color))
        painter.setFont(self.font())
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        painter.drawText(self.rect(), int(self._alignment), text)


class ToggleSwitch(QCheckBox):
    """On/off pill switch used on the Settings tab."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(60, 30)

    def apply_scale(self, s):
        self.setFixedSize(round(60 * s), round(30 * s))

    def hitButton(self, pos):
        """Make the WHOLE pill clickable, (Qt's default is only the tiny checkbox-indicator area on the left)."""
        return self.rect().contains(pos)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1.5, 1.5, self.width() - 3, self.height() - 3)
        painter.setPen(QPen(QColor(NAVY), 2))
        painter.setBrush(QColor(GREEN if self.isChecked() else GREY))
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        d = rect.height() - 6
        x = rect.right() - d - 3 if self.isChecked() else rect.left() + 3
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(WHITE))
        painter.drawEllipse(QRectF(x, rect.top() + 3, d, d))


class ValueEdit(QLineEdit):
    """Editable italic/underlined number. Mouse wheel over it emits scrolled(+1 / -1)."""

    scrolled = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("value")
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def wheelEvent(self, event):
        if self.isEnabled() and event.angleDelta().y():
            self.scrolled.emit(1 if event.angleDelta().y() > 0 else -1)
        event.accept()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.editingFinished.emit()
            self.clearFocus()
            return
        super().keyPressEvent(event)


def make_label(text, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, color=BLACK):
    label = QLabel(text)
    label.setAlignment(align)
    label.setStyleSheet(f"color: {color}; background: transparent;")
    return label


class NotesEdit(QPlainTextEdit):
    """Notes box. The Project Start and Control tabs each have one; the controller keeps their text in sync."""

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.setObjectName("box")
        self.setPlaceholderText("Notes: ...type here...")
        self.setPlainText(controller.notes_text)
        self.textChanged.connect(self._edited)
        controller.notesChanged.connect(self._set_from_controller)

    def _edited(self):
        self.controller.set_notes(self.toPlainText())

    def _set_from_controller(self, text):
        if self.toPlainText() != text:
            self.blockSignals(True)
            self.setPlainText(text)
            self.blockSignals(False)


# ----------------------------------------------------------------------------------------------
# History panel (Project Start and Log tabs)
# ----------------------------------------------------------------------------------------------
class HistoryViewDialog(QDialog):
    """History > Edit View: a check box for each piece of metadata a History line can show."""

    def __init__(self, selected, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit History View")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(9)
        layout.addWidget(make_label("Show in each History line:"))
        self.boxes = {}
        for key, label in HISTORY_FIELDS:
            box = QCheckBox(label)
            box.setChecked(key in selected)
            box.toggled.connect(self._update_ok)
            layout.addWidget(box)
            self.boxes[key] = box
        layout.addSpacing(8)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.ok = self._button("OK", self.accept)
        buttons.addWidget(self.ok)
        buttons.addWidget(self._button("Cancel", self.reject))
        layout.addLayout(buttons)
        self._update_ok()

    def _button(self, text, handler):
        button = QPushButton(text)
        button.setObjectName("action")
        button.setMinimumSize(110, 36)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(handler)
        return button

    def _update_ok(self):
        self.ok.setEnabled(any(box.isChecked() for box in self.boxes.values()))  # a line needs something

    def selected(self):
        return [key for key, _ in HISTORY_FIELDS if self.boxes[key].isChecked()]


class HistoryPanel(QFrame):
    """Month drop-down + scrolling list of past tests. Edit View chooses what each line shows (by default
    Project | Operator | Date | Time | Final Power | Optimized Power | Final POS); the choice is a setting,
    so every History list follows it. Lines are never cut short: when one is wider than the box, a scroll bar
    along the bottom scrolls the list sideways."""

    entrySelected = pyqtSignal(str)  # path of the clicked log

    def __init__(self, settings, selectable=False, top_pad=0, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.top_pad = top_pad
        self._scale = 1.0
        self._entries = []  # this month's logs (path + header), read once per refresh
        self.setObjectName("box")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)
        row = QHBoxLayout()
        self.title = make_label("History:")
        self.edit_view = QPushButton("Edit View")
        self.edit_view.setObjectName("action")
        self.edit_view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.edit_view.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_view.setToolTip("Choose which details each History line shows")
        self.edit_view.clicked.connect(self._edit_view)
        self.month = QComboBox()
        self.month.setObjectName("field")
        self.month.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        row.addWidget(self.title)
        row.addSpacing(12)
        row.addWidget(self.edit_view)
        row.addStretch(1)
        row.addWidget(self.month)
        layout.addLayout(row)
        self.list = QListWidget()
        self.list.setObjectName("box")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)  # only when a line is too long
        self.list.setHorizontalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.horizontalScrollBar().setObjectName("sideways")  # styled (other sideways bars stay hidden)
        self.list.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection if selectable
                                   else QListWidget.SelectionMode.NoSelection)
        layout.addWidget(self.list, 1)
        self._selectable = selectable
        self.month.currentTextChanged.connect(lambda _: self._fill())
        self.list.itemClicked.connect(self._clicked)
        settings.changed.connect(self._setting_changed)
        self.refresh()

    def apply_scale(self, s):
        self._scale = s
        self.layout().setContentsMargins(round(6 * s), round((6 + self.top_pad) * s), round(6 * s), round(6 * s))
        self.title.setFont(self._font(22, bold=True))
        self.edit_view.setFont(self._font(16, bold=True))
        self.edit_view.setFixedSize(round(120 * s), round(32 * s))
        self.month.setFont(self._font(17))
        self.month.setFixedWidth(round(210 * s))
        self.list.setFont(self._font(15, bold=True, italic=True))
        self.list.horizontalScrollBar().setSingleStep(max(4, round(40 * s)))  # per arrow click
        self._size_items()

    def _size_items(self):
        """Every line as wide as the longest one (or the box, if wider), so the hover / selection colour
        spans the line however far the list is scrolled sideways."""
        count = self.list.count()
        if count:
            advance = QFontMetrics(self.list.font()).horizontalAdvance
            width = max(advance(self.list.item(i).text()) for i in range(count)) + round(24 * self._scale)
            size = QSize(width, round(39.5 * self._scale))
            for i in range(count):
                self.list.item(i).setSizeHint(size)

    def _font(self, px, bold=False, italic=False):
        font = QFont()
        font.setFamilies(FONT_FAMILIES)
        font.setPixelSize(max(7, round(px * self._scale)))
        font.setBold(bold)
        font.setItalic(italic)
        return font

    def refresh(self):
        root = log_root(self.settings)
        months = list_months(root)
        current = self.month.currentText()
        self.month.blockSignals(True)
        self.month.clear()
        self.month.addItems(months)
        self.month.setCurrentText(current if current in months else months[0])
        self.month.blockSignals(False)
        self._fill()

    def _fill(self):
        """Read this month's log headers, then show them."""
        self._entries = read_history(log_root(self.settings), self.month.currentText())
        self._render()

    def _render(self):
        """Build the lines from the headers already read, showing the fields Edit View has chosen."""
        fields = set(self.settings.get("history_fields"))
        self.list.clear()
        for entry in self._entries or [None]:
            if entry is None:
                item = QListWidgetItem("No saved tests for this month.")
                item.setFlags(Qt.ItemFlag.NoItemFlags)
            else:
                item = QListWidgetItem(history_text(entry["header"], fields, entry["path"]))
                item.setData(Qt.ItemDataRole.UserRole, entry["path"])
                item.setToolTip(history_tooltip(entry["header"]))  # everything, whatever the view
            self.list.addItem(item)
        self._size_items()

    def _edit_view(self):
        dialog = HistoryViewDialog(self.settings.get("history_fields"), self.window())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.settings.set("history_fields", dialog.selected())  # every History list re-renders

    def _setting_changed(self, key, _value):
        if key == "history_fields":
            self._render()

    def _clicked(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        if self._selectable and path:
            self.entrySelected.emit(path)

    def clear_selection(self):
        self.list.clearSelection()
        