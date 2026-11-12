"""Settings tab: scrolling list of settings stored in settings.json (plus named, loadable profiles).
The built-in "Default" profile (DEFAULT_SETTINGS) is read-only; settings.json and saved profiles are not tracked by Git.

To add a setting: add its default to DEFAULT_SETTINGS in app_utils.py and one row to SECTIONS below.
"""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (QComboBox, QDoubleSpinBox, QGridLayout, QInputDialog, QLabel, QLineEdit, QPushButton,
                             QScrollArea, QWidget)

from app_utils import (BLACK, FONT_FAMILIES, NAVY, TEAL, ImageLabel, ScaledCanvas, ToggleSwitch, is_default_profile,
                       load_pixmap, show_message)

# (key, label, type, options). Types: toggle | number | choice | text.
SECTIONS = [
    ("General", [
        ("start_fullscreen", "Start in full screen (next start)", "toggle", {}),
    ]),
    ("Logging", [
        ("log_sample_rate_sps", "Log sample rate (samples / second)", "choice", {"choices": [1, 2, 4, 10, 20]}),
        ("log_folder", "Log folder (relative to the program folder, or a full path)", "text", {}),
    ]),
    ("Motion", [
        ("linear_limit_mm", "Linear travel limit, +/- (mm)", "number", {"min": 0.001, "max": 50, "decimals": 3}),
        ("angular_limit_deg", "Tip / tilt limit, +/- (deg)", "number", {"min": 0.001, "max": 90, "decimals": 3}),
        ("default_jog_linear_um", "Default linear jog interval (um)", "number", {"min": 0.001, "max": 1000, "decimals": 3}),
        ("default_jog_angular_udeg", "Default tip / tilt jog interval (uDeg)", "number", {"min": 0.001, "max": 1_000_000, "decimals": 3}),
        ("hold_repeat_delay_ms", "Key hold: delay before repeating (ms)", "number", {"min": 50, "max": 2000, "decimals": 0}),
        ("hold_repeat_interval_ms", "Key hold: time between repeats (ms)", "number", {"min": 20, "max": 1000, "decimals": 0}),
    ]),
    ("Hardware", [
        ("simulate_hardware", "Use simulated hardware (placeholder drivers)", "toggle", {}),
        ("motor_poll_rate_hz", "Motor poll rate (Hz)", "number", {"min": 1, "max": 200, "decimals": 0}),
        ("camera_index", "Camera index", "number", {"min": 0, "max": 9, "decimals": 0}),
        ("reconnect_interval_s", "Retry a lost connection every (s)", "number", {"min": 0.5, "max": 60, "decimals": 1}),
        ("sim_disconnected", "Simulate disconnected devices (e.g. 3,4,camera,updv)", "text", {}),
    ]),
    ("Graph", [
        ("graph_window_s", "Time window shown (s)", "number", {"min": 5, "max": 600, "decimals": 0}),
        ("graph_refresh_hz", "Graph refresh rate (Hz)", "number", {"min": 1, "max": 60, "decimals": 0}),
        ("graph_show_position", "Show position / orientation graphs (off = power graph only)", "toggle", {}),
        ("graph_show_legend", "Show graph keys (which line is which axis)", "toggle", {}),
        ("graph_show_grid", "Show grid lines", "toggle", {}),
    ]),
    ("Algorithms", [
        ("placeholder_duration_s", "Placeholder Center / Optimize duration (s)", "number", {"min": 0, "max": 60, "decimals": 1}),
    ]),
]


class NoWheelSpin(QDoubleSpinBox):
    """Spin box that only reacts to the wheel while focused (so scrolling the page does not edit values)."""

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.setObjectName("field")

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class NoWheelCombo(QComboBox):
    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setObjectName("field")

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class SettingsTab(ScaledCanvas):
    def __init__(self, controller):
        super().__init__()
        self.settings = controller.settings
        self._editors = {}   # key -> (widget, type, options)
        self._labels = []
        self._headers = []
        self._widgets = []

        self.place(ImageLabel(load_pixmap("LANL.png")), 1036, 72, 659, 149)
        self.place(ImageLabel(load_pixmap("BYU.png")), 1707, 66, 278, 158)

        title = QLabel("Settings")
        title.setStyleSheet(f"color: {BLACK}; background: transparent;")
        self.place(title, 40, 66, 500, 80, font_px=56, bold=True)

        caption = QLabel("Profile:")
        caption.setStyleSheet(f"color: {BLACK}; background: transparent;")
        self.place(caption, 40, 160, 120, 50, font_px=24, bold=True)
        self.profile_combo = QComboBox()
        self.profile_combo.setObjectName("field")
        self.profile_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.place(self.profile_combo, 165, 160, 330, 50, font_px=22)
        for text, x, w, handler in (("Load", 515, 110, self._load_profile), ("Save", 640, 110, self._save_profile),
                                    ("Save As...", 765, 150, self._save_profile_as)):
            button = QPushButton(text)
            button.setObjectName("action")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(handler)
            self.place(button, x, 160, w, 50, font_px=22, bold=True)
        self.profile_status = QLabel("")
        self.profile_status.setStyleSheet(f"color: {TEAL}; background: transparent;")
        self.place(self.profile_status, 40, 212, 880, 30, font_px=18, italic=True)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.content.setStyleSheet(f"QLabel {{ color: {BLACK}; }}")
        self.grid = QGridLayout(self.content)
        self.grid.setHorizontalSpacing(24)
        self.grid.setVerticalSpacing(10)
        self.scroll.setWidget(self.content)
        self.place(self.scroll, 20, 250, 1960, 812)
        self._build_rows()

        self.settings.profileLoaded.connect(self.reload_values)
        self.refresh_profiles()

    # -- rows ------------------------------------------------------------------------------
    def _build_rows(self):
        row = 0
        for title, items in SECTIONS:
            header = QLabel(title)
            header.setStyleSheet(f"color: {TEAL}; border-bottom: 2px solid {NAVY}; background: transparent;")
            self.grid.addWidget(header, row, 0, 1, 2)
            self._headers.append(header)
            row += 1
            for key, label_text, kind, options in items:
                label = QLabel(label_text)
                label.setStyleSheet(f"color: {BLACK}; background: transparent;")
                editor = self._make_editor(key, kind, options)
                self.grid.addWidget(label, row, 0)
                self.grid.addWidget(editor, row, 1, Qt.AlignmentFlag.AlignLeft)
                self._labels.append(label)
                self._widgets.append(editor)
                self._editors[key] = (editor, kind, options)
                row += 1
            row += 1
        self.grid.setColumnStretch(2, 1)
        self.grid.setRowStretch(row, 1)
        self.reload_values()

    def _make_editor(self, key, kind, options):
        if kind == "toggle":
            editor = ToggleSwitch()
            editor.toggled.connect(lambda value, k=key: self.settings.set(k, bool(value)))
        elif kind == "choice":
            editor = NoWheelCombo()
            editor.addItems([str(c) for c in options["choices"]])
            editor.currentTextChanged.connect(lambda text, k=key: self.settings.set(k, int(text)) if text else None)
        elif kind == "text":
            editor = QLineEdit()
            editor.setObjectName("field")
            editor.editingFinished.connect(lambda k=key, e=editor: self.settings.set(k, e.text()))
        else:
            editor = NoWheelSpin()
            editor.setRange(options["min"], options["max"])
            editor.setDecimals(options["decimals"])
            editor.setAlignment(Qt.AlignmentFlag.AlignRight)
            editor.editingFinished.connect(lambda k=key, e=editor, d=options["decimals"]: self.settings.set(
                k, round(e.value(), d) if d else int(e.value())))
        return editor

    def reload_values(self):
        """Show the current settings in every editor (without writing them back)."""
        for key, (editor, kind, options) in self._editors.items():
            value = self.settings.get(key)
            editor.blockSignals(True)
            if kind == "toggle":
                editor.setChecked(bool(value))
            elif kind == "choice":
                editor.setCurrentText(str(value))
            elif kind == "text":
                editor.setText(str(value))
            else:
                editor.setValue(float(value))
            editor.blockSignals(False)
            editor.update()
        self.profile_status.setText(f"Active settings profile: {self.settings.profile_name}")

    # -- profiles --------------------------------------------------------------------------
    def refresh_profiles(self, select=None):
        self.profile_combo.clear()
        names = self.settings.list_profiles()
        self.profile_combo.addItems(names)
        if select in names:
            self.profile_combo.setCurrentText(select)

    def _load_profile(self):
        name = self.profile_combo.currentText()
        if not name or not self.settings.load_profile(name):
            show_message(self, "Load Profile", f"Could not read the profile '{name}'.")

    def _save_profile(self):
        name = self.profile_combo.currentText()
        if not name or is_default_profile(name):
            self._save_profile_as()
            return
        saved = self.settings.save_profile(name)
        if saved:
            self.profile_status.setText(f"Saved the current settings to profile: {saved}")

    def _save_profile_as(self):
        name, ok = QInputDialog.getText(self, "Save Settings Profile", "Profile name:")
        if not ok or not name.strip():
            return
        saved = self.settings.save_profile(name)
        if saved is None:
            show_message(self, "Save Profile",
                         f"'{name.strip()}' is reserved. The Default profile is read-only; choose another name.")
            return
        self.refresh_profiles(select=saved)
        self.profile_status.setText(f"Saved the current settings to profile: {saved}")

    # -- scaling ---------------------------------------------------------------------------
    def on_rescale(self):
        s = self.scale
        font = QFont()
        font.setFamilies(FONT_FAMILIES)
        font.setPixelSize(max(7, round(22 * s)))
        self.content.setFont(font)
        header_font = QFont(font)
        header_font.setPixelSize(max(8, round(30 * s)))
        header_font.setBold(True)
        for header in self._headers:
            header.setFont(header_font)
        for label in self._labels:
            label.setMinimumWidth(round(760 * s))
        for editor in self._widgets:
            if isinstance(editor, ToggleSwitch):
                editor.apply_scale(s)
            else:
                editor.setFixedSize(round(260 * s), round(40 * s))
        self.grid.setContentsMargins(round(30 * s), round(10 * s), round(30 * s), round(20 * s))

    def on_show(self):
        self.refresh_profiles(self.profile_combo.currentText())
        self.reload_values()
