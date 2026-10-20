"""Main controls screen: camera, jog buttons, step control, position boxes, align/home/stop."""
from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QButtonGroup, QComboBox, QDoubleSpinBox, QGridLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from drivers.driver_abstract import AXES, AXIS_NAMES, AXIS_UNITS
from widgets.camera_widget import CameraWidget
from widgets.motor_history_widget import MotorHistoryWidget

# key -> (axis, direction)
KEY_MAP = {
    Qt.Key_A: ("x", -1), Qt.Key_D: ("x", 1),
    Qt.Key_W: ("y", 1), Qt.Key_S: ("y", -1),
    Qt.Key_E: ("z", 1), Qt.Key_Q: ("z", -1),
    Qt.Key_C: ("tip", 1), Qt.Key_Z: ("tip", -1),
    Qt.Key_R: ("tilt", 1), Qt.Key_F: ("tilt", -1),
}

# (axis, direction, button text, grid row, grid column)
JOG_BUTTONS = [
    ("z", -1, "◀ Z–\n[Q]", 0, 0), ("y", 1, "Y ▲\n[W]", 0, 1), ("z", 1, "Z+ ▶\n[E]", 0, 2),
    ("x", -1, "◀ X\n[A]", 1, 0), ("y", -1, "Y ▼\n[S]", 1, 1), ("x", 1, "X ▶\n[D]", 1, 2),
    ("tip", -1, "↰ Tip\n[Z]", 2, 0), ("tip", 1, "Tip ↱\n[C]", 2, 2),
    ("tilt", 1, "Tilt ▲\n[R]", 0, 4), ("tilt", -1, "Tilt ▼\n[F]", 1, 4),
]

MONO = QFont("Courier New", 11)


class PositionBox(QDoubleSpinBox):
    """Shows the current position. Type a number and press Enter to submit a move."""
    submitted = Signal(float)

    def __init__(self):
        super().__init__()
        self.setRange(-1e9, 1e9)  # real limits are checked by the controller (so we can show a pop-up)
        self.setDecimals(1)
        self.setKeyboardTracking(False)
        self.setAlignment(Qt.AlignRight)
        self.setFont(MONO)
        self.current = 0.0

    def show_position(self, value):
        self.current = value
        if not self.hasFocus():  # never overwrite what the user is typing
            self.setValue(value)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.interpretText()
            self.submitted.emit(self.value())
            self.clearFocus()
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        QTimer.singleShot(0, self.selectAll)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.setValue(self.current)


class ControlsScreen(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.settings = controller.settings
        self.colors = self.settings.get("colors")
        self.step_mode = "fine"
        self.jog_buttons = {}
        self.axis_boxes = {}

        self._build_ui()
        self._connect_signals()
        self.apply_settings()
        self._select_mode("fine")

    # ------------------------------------------------------------ layout
    def _build_ui(self):
        self.camera = CameraWidget(self.colors)
        self.history = MotorHistoryWidget(
            self.settings.get("limits"), self.colors, self.settings.get("process.history_seconds"))

        root = QGridLayout(self)
        root.setColumnStretch(0, 3)
        root.setColumnStretch(1, 1)
        root.setRowStretch(0, 1)
        root.addWidget(self.camera, 0, 0)
        root.addWidget(self._build_right_panel(), 0, 1)
        root.addWidget(self._build_step_row(), 1, 0)
        root.addWidget(self._build_jog_panel(), 2, 0)
        root.addWidget(self._build_action_panel(), 1, 1, 2, 1)

    def _build_right_panel(self):
        panel = QWidget()
        panel.setMinimumWidth(400)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        grid = QGridLayout()

        for row, axis in enumerate(AXES):
            box = PositionBox()
            box.submitted.connect(lambda value, a=axis: self._on_box_submitted(a, value))
            label = QLabel(f"{AXIS_NAMES[axis]}\n({AXIS_UNITS[axis]})")
            label.setAlignment(Qt.AlignCenter)
            label.setStyleSheet("font-weight: bold; font-size: 11px;")
            grid.addWidget(box, row, 0)
            grid.addWidget(label, row, 1)
            self.axis_boxes[axis] = box

        self.moving_label = QLabel("MOVING")
        self.moving_label.setAlignment(Qt.AlignCenter)
        self.moving_label.setMinimumSize(130, 56)
        self.stop_button = QPushButton("STOP")
        self.stop_button.setMinimumSize(130, 56)
        self.stop_button.setFocusPolicy(Qt.NoFocus)
        self.stop_button.clicked.connect(self.controller.stop)

        self.power_box = QWidget()
        power_layout = QVBoxLayout(self.power_box)
        power_layout.setContentsMargins(0, 0, 0, 0)
        power_title = QLabel("Power")
        power_title.setAlignment(Qt.AlignCenter)
        self.power_label = QLabel("0.000 mW")
        self.power_label.setAlignment(Qt.AlignCenter)
        self.power_label.setFont(QFont("Courier New", 13, QFont.Bold))
        self.power_label.setStyleSheet("border: 2px solid black; padding: 4px; background: white;")
        power_layout.addWidget(power_title)
        power_layout.addWidget(self.power_label)

        self.set_home_button = QPushButton("SET AS HOME")
        self.set_home_button.setFocusPolicy(Qt.NoFocus)
        self.set_home_button.clicked.connect(self.controller.set_home)

        grid.addWidget(self.moving_label, 0, 2, 2, 1)
        grid.addWidget(self.stop_button, 2, 2, 2, 1)
        grid.addWidget(self.power_box, 4, 2, 2, 1)
        grid.addWidget(self.set_home_button, 5, 0, 1, 2)
        layout.addLayout(grid)
        layout.addWidget(self.history, 1)
        return panel

    def _build_step_row(self):
        self.step_row = QWidget()
        layout = QHBoxLayout(self.step_row)

        self.coarse_button = QPushButton("COARSE")
        self.fine_button = QPushButton("FINE")
        self.mode_group = QButtonGroup(self)
        for mode, button in (("coarse", self.coarse_button), ("fine", self.fine_button)):
            button.setCheckable(True)
            button.setFocusPolicy(Qt.NoFocus)
            self.mode_group.addButton(button)
            button.clicked.connect(lambda _=False, m=mode: self._select_mode(m))

        group = QGroupBox("STEP CONTROL")
        group_layout = QHBoxLayout(group)
        self.step_box = QDoubleSpinBox()
        self.step_box.setRange(0.001, 1e7)
        self.step_box.setDecimals(1)
        self.step_box.setKeyboardTracking(False)
        self.step_box.valueChanged.connect(self._on_custom_step)
        self.unit_combo = QComboBox()
        self.unit_combo.addItem("micro (µm / µdeg)", 1.0)
        self.unit_combo.addItem("milli (mm / mdeg)", 1000.0)
        self.unit_combo.currentIndexChanged.connect(self._on_custom_step)
        group_layout.addWidget(self.step_box)
        group_layout.addWidget(self.unit_combo)

        self.step_info = QLabel()
        self.step_info.setStyleSheet("font-size: 10px;")

        layout.addWidget(self.coarse_button)
        layout.addWidget(self.fine_button)
        layout.addWidget(group)
        layout.addWidget(self.step_info)
        layout.addStretch()
        return self.step_row

    def _build_jog_panel(self):
        self.jog_panel = QWidget()
        grid = QGridLayout(self.jog_panel)
        grid.setColumnMinimumWidth(3, 20)
        for axis, direction, text, row, col in JOG_BUTTONS:
            button = QPushButton(text)
            button.setFixedSize(95, 55)
            button.setFocusPolicy(Qt.NoFocus)
            button.setStyleSheet("font-weight: bold;")
            button.clicked.connect(lambda _=False, a=axis, d=direction: self._on_jog_button(a, d))
            grid.addWidget(button, row, col)
            self.jog_buttons[(axis, direction)] = button
        grid.setRowStretch(3, 1)
        return self.jog_panel

    def _build_action_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        row = QHBoxLayout()
        self.home_button = QPushButton("⌂\nHOME")
        self.home_button.setMinimumSize(100, 80)
        self.home_button.setFocusPolicy(Qt.NoFocus)
        self.home_button.clicked.connect(self.controller.go_home)
        self.align_button = QPushButton("ALIGN")
        self.align_button.setMinimumHeight(110)
        self.align_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.align_button.setFont(QFont("Helvetica", 24, QFont.Bold))
        self.align_button.setFocusPolicy(Qt.NoFocus)
        self.align_button.clicked.connect(self.controller.align)
        row.addWidget(self.home_button)
        row.addWidget(self.align_button, 1)
        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignRight)
        self.status_label.setStyleSheet("font-size: 10px;")
        layout.addStretch()
        layout.addLayout(row)
        layout.addWidget(self.status_label)
        return panel

    def _connect_signals(self):
        c = self.controller
        c.positions_changed.connect(self._on_positions)
        c.moving_changed.connect(self._on_moving)
        c.power_changed.connect(lambda p: self.power_label.setText(f"{p:.3f} mW"))
        c.frame_ready.connect(self.camera.set_frame)
        c.offset_text_changed.connect(self.camera.set_offset_text)
        c.alignment_changed.connect(self._on_alignment_changed)
        c.status_message.connect(self.status_label.setText)
        c.limit_violation.connect(self._show_limit_popup)
        c.settings_changed.connect(self.apply_settings)
        self._set_moving_style(False)

    # ------------------------------------------------------------ settings -> screen
    def apply_settings(self):
        features = self.settings.get("features")
        self.camera.setVisible(features["show_camera"])
        self.power_box.setVisible(features["show_power"])
        self.step_row.setVisible(features["show_step_control"])
        self.jog_panel.setVisible(features["show_jog_buttons"])
        self.history.setVisible(features["show_motor_history"])

        hold = self.settings.get("process.hold_to_move")
        for button in self.jog_buttons.values():
            button.setAutoRepeat(hold)
            button.setAutoRepeatDelay(300)
            button.setAutoRepeatInterval(100)

    def on_session_started(self):
        self.history.clear_history()
        self.apply_settings()

    # ------------------------------------------------------------ controller -> screen
    def _on_positions(self, pos):
        for axis in AXES:
            self.axis_boxes[axis].show_position(pos[axis])
        self.history.add_sample(pos)

    def _on_moving(self, moving):
        self._set_moving_style(moving)
        self.camera.set_stale(moving)

    def _set_moving_style(self, moving):
        c = self.colors
        bg, fg = (c["moving_active_bg"], c["moving_active_text"]) if moving else (c["moving_idle_bg"], c["moving_idle_text"])
        self.moving_label.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 2px solid #555; font-size: 20px; font-weight: bold;")
        bg, fg = (c["stop_active_bg"], c["stop_active_text"]) if moving else (c["stop_idle_bg"], c["stop_idle_text"])
        self.stop_button.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 1px solid #888; font-size: 20px; font-weight: bold;")

    def _on_alignment_changed(self, aligning):
        for widget in (self.jog_panel, self.set_home_button, self.home_button, *self.axis_boxes.values()):
            widget.setEnabled(not aligning)
        self.align_button.setEnabled(not aligning)
        self.align_button.setText("ALIGNING…" if aligning else "ALIGN")
        self._set_moving_style(aligning or self.controller.moving)

    def _show_limit_popup(self, message):
        QMessageBox.warning(self, "Out of range", message, QMessageBox.Ok)

    # ------------------------------------------------------------ user actions
    def _on_box_submitted(self, axis, value):
        self.controller.move_axis_to(axis, value)

    def _on_jog_button(self, axis, direction):
        self.controller.jog(axis, direction)

    def _select_mode(self, mode):
        self.step_mode = mode
        self.coarse_button.setChecked(mode == "coarse")
        self.fine_button.setChecked(mode == "fine")
        steps = self.settings.get(f"steps.{mode}")
        self.unit_combo.blockSignals(True)
        self.unit_combo.setCurrentIndex(0)
        self.unit_combo.blockSignals(False)
        self.step_box.blockSignals(True)
        self.step_box.setValue(steps["linear"])
        self.step_box.blockSignals(False)
        self.controller.set_step(steps["linear"], steps["rotation"])
        self.step_info.setText(
            f"{mode.upper()}: {steps['linear']:g} µm per move (linear)  /  {steps['rotation']:g} µdeg per move (rotation)")

    def _on_custom_step(self, *_):
        """The user typed their own step: it applies to both linear and rotation axes."""
        self.step_mode = "custom"
        self.mode_group.setExclusive(False)
        self.coarse_button.setChecked(False)
        self.fine_button.setChecked(False)
        self.mode_group.setExclusive(True)
        multiplier = self.unit_combo.currentData()
        step = self.step_box.value() * multiplier
        self.controller.set_step(step, step)
        self.step_info.setText(f"CUSTOM: {step:g} µm / {step:g} µdeg per move")

    # ------------------------------------------------------------ keyboard
    def showEvent(self, event):
        super().showEvent(event)
        QApplication.instance().installEventFilter(self)

    def hideEvent(self, event):
        super().hideEvent(event)
        QApplication.instance().removeEventFilter(self)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind not in (QEvent.KeyPress, QEvent.KeyRelease) or not self.window().isActiveWindow():
            return False
        if event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            return False
        if isinstance(QApplication.focusWidget(), (QAbstractSpinBox, QLineEdit, QComboBox)):
            return False  # the user is typing in a box

        if event.key() == Qt.Key_Escape and kind == QEvent.KeyPress:
            self.controller.stop()
            return True
        if event.key() not in KEY_MAP:
            return False

        axis, direction = KEY_MAP[event.key()]
        button = self.jog_buttons[(axis, direction)]
        if kind == QEvent.KeyRelease:
            if not event.isAutoRepeat():
                button.setDown(False)
            return True
        if event.isAutoRepeat() and not self.settings.get("process.hold_to_move"):
            return True
        button.setDown(True)
        self.controller.jog(axis, direction)
        return True
