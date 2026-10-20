"""Main GUI, styled after the supplied reference and BYU palette."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QGridLayout, QGroupBox, QLabel, QPushButton, QDoubleSpinBox, QComboBox, QCheckBox, QSlider, QMessageBox, QDialog, QFormLayout, QLineEdit)
from widgets.camera_widget import CameraWidget
from widgets.motor_history_widget import MotorHistoryWidget
from screens.settings_screen import SettingsScreen

AXES = ("x", "y", "z", "tip", "tilt")
KEY_MAP = {"A": ("x", -1), "D": ("x", 1), "W": ("y", 1), "S": ("y", -1), "E": ("z", 1), "Q": ("z", -1), "C": ("tip", 1), "Z": ("tip", -1), "R": ("tilt", 1), "F": ("tilt", -1)}

class MainWindow(QMainWindow):
    def __init__(self, controller):
        super().__init__(); self.controller = controller; self.settings = controller.settings.settings
        self.setWindowTitle("MicroPDV Auto Alignment"); self.resize(1500, 900); self.setMinimumSize(1050, 680)
        self.inputs = {}; self.current = {a: 0.0 for a in AXES}; self.home = dict(self.current); self._held = set()
        self._build_ui(); self._apply_theme()
        self.hold_timer = QTimer(self); self.hold_timer.setInterval(100); self.hold_timer.timeout.connect(self._repeat_held_keys)
        self.camera_timer = QTimer(self); self.camera_timer.timeout.connect(self.refresh_camera); self.camera_timer.start(50)

    def _build_ui(self):
        root = QWidget(); self.setCentralWidget(root); outer = QVBoxLayout(root); outer.setContentsMargins(12, 12, 12, 12)
        top = QHBoxLayout(); outer.addLayout(top, 7)
        self.camera = CameraWidget(); top.addWidget(self.camera, 5)
        side = QWidget(); side_layout = QVBoxLayout(side); top.addWidget(side, 1)
        for axis, unit in (("x", "µm"), ("y", "µm"), ("z", "µm"), ("tip", "µdeg"), ("tilt", "µdeg")):
            row = QHBoxLayout(); label = QLabel(f"{axis.upper()}\n({unit})"); label.setMinimumWidth(45)
            spin = QDoubleSpinBox(); spin.setRange(-1e9, 1e9); spin.setDecimals(3); spin.setKeyboardTracking(False); spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.UpDownArrows)
            spin.editingFinished.connect(lambda a=axis: self.submit_position(a)); self.inputs[axis] = spin
            row.addWidget(spin, 1); row.addWidget(label); side_layout.addLayout(row)
        self.set_home_button = QPushButton("SET AS HOME"); self.set_home_button.clicked.connect(self.set_home); side_layout.addWidget(self.set_home_button)
        self.moving = QLabel("IDLE"); self.moving.setAlignment(Qt.AlignmentFlag.AlignCenter); self.moving.setMinimumHeight(42); self.moving.setStyleSheet("font-size:18px;font-weight:bold;border:2px solid #002E5D;")
        side_layout.addWidget(self.moving)
        self.stop_button = QPushButton("STOP"); self.stop_button.setMinimumHeight(48); self.stop_button.clicked.connect(self.stop_motion); side_layout.addWidget(self.stop_button)
        side_layout.addStretch(); side_layout.addWidget(QLabel("Reflected Power"))
        self.power_label = QLabel("-- mW"); self.power_label.setAlignment(Qt.AlignmentFlag.AlignCenter); self.power_label.setStyleSheet("font-size:20px;font-weight:bold;border:2px solid #141414;padding:8px;"); side_layout.addWidget(self.power_label)
        self.history = MotorHistoryWidget(); outer.addWidget(self.history, 2)
        controls = QHBoxLayout(); outer.addLayout(controls, 2)
        move_panel = QVBoxLayout(); controls.addLayout(move_panel, 2)
        mode_row = QHBoxLayout(); self.coarse = QPushButton("COARSE"); self.fine = QPushButton("FINE"); self.coarse.setCheckable(True); self.fine.setCheckable(True); self.coarse.setChecked(True)
        self.coarse.clicked.connect(lambda: self._set_mode(True)); self.fine.clicked.connect(lambda: self._set_mode(False)); mode_row.addWidget(self.coarse); mode_row.addWidget(self.fine); move_panel.addLayout(mode_row)
        step_row = QHBoxLayout(); step_row.addWidget(QLabel("STEP CONTROL")); self.step = QDoubleSpinBox(); self.step.setRange(0.001, 1e6); self.step.setValue(float(self.settings.get("step_size", 100.0))); self.step.setDecimals(3); step_row.addWidget(self.step)
        self.unit = QComboBox(); self.unit.addItems(["µm / µdeg", "mm / mdeg", "custom native units"]); self.unit.setCurrentText(self.settings.get("step_unit", "µm / µdeg")); step_row.addWidget(self.unit); move_panel.addLayout(step_row)
        self.hold = QCheckBox("Hold key to move"); self.hold.setChecked(bool(self.settings.get("hold_to_move", True))); move_panel.addWidget(self.hold)
        pad = QGridLayout(); move_panel.addLayout(pad)
        buttons = [("Z−\n[Q]", "Q", 0, 0), ("Y ▲\n[W]", "W", 0, 1), ("Z+\n[E]", "E", 0, 2), ("Tilt ▲\n[R]", "R", 0, 3), ("X ◀\n[A]", "A", 1, 0), ("Y ▼\n[S]", "S", 1, 1), ("X ▶\n[D]", "D", 1, 2), ("Tilt ▼\n[F]", "F", 1, 3), ("Tip ↶\n[Z]", "Z", 2, 0), ("Tip ↷\n[C]", "C", 2, 2)]
        for text, key, r, c in buttons:
            button = QPushButton(text); button.setMinimumSize(72, 44); button.clicked.connect(lambda checked=False, k=key: self.move_key(k)); pad.addWidget(button, r, c)
        right = QVBoxLayout(); controls.addLayout(right, 1)
        home_btn = QPushButton("⌂\nHOME"); home_btn.setMinimumSize(90, 65); home_btn.clicked.connect(self.go_home); right.addWidget(home_btn)
        self.align_button = QPushButton("ALIGN"); self.align_button.setMinimumSize(220, 100); self.align_button.setStyleSheet("font-size:28px;font-weight:bold;"); self.align_button.clicked.connect(self.start_alignment); right.addWidget(self.align_button)
        self.align_status = QLabel("Alignment not run"); self.align_status.setWordWrap(True); right.addWidget(self.align_status)
        self.settings_button = QPushButton("Settings"); self.settings_button.clicked.connect(self.open_settings); right.addWidget(self.settings_button); right.addStretch()
        self.statusBar().showMessage("Simulation mode — no real hardware connected")

    def _apply_theme(self):
        self.setStyleSheet("QMainWindow,QWidget{background:#FFFFFF;color:#141414;} QGroupBox{border:1px solid #666666;margin-top:8px;} QPushButton{background:#F4F4F4;border:1px solid #999;padding:6px;} QPushButton:hover{border:1px solid #0047BA;} QPushButton:checked{background:#002E5D;color:white;} QDoubleSpinBox,QComboBox,QLineEdit{background:white;border:1px solid #aaa;padding:4px;} QStatusBar{background:#002E5D;color:white;}")

    def keyPressEvent(self, event):
        key = event.text().upper()
        if key in KEY_MAP and not event.isAutoRepeat():
            if self.hold.isChecked():
                self._held.add(key)
                if not self.hold_timer.isActive(): self.hold_timer.start()
            self.move_key(key)
            event.accept(); return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        key = event.text().upper()
        if key in self._held and not event.isAutoRepeat():
            self._held.discard(key)
            if not self._held: self.hold_timer.stop()
            event.accept(); return
        super().keyReleaseEvent(event)

    def _repeat_held_keys(self):
        if not self.hold.isChecked(): self._held.clear(); self.hold_timer.stop(); return
        for key in tuple(self._held): self.move_key(key)

    def _set_mode(self, coarse):
        self.coarse.setChecked(coarse); self.fine.setChecked(not coarse)
        if coarse: self.step.setValue(max(self.step.value(), 100.0))
        else: self.step.setValue(min(self.step.value(), 1.0))

    def _step_amount(self, axis):
        amount = self.step.value()
        if self.unit.currentText() == "mm / mdeg": amount *= 1000.0
        if self.unit.currentText() == "custom native units": return amount
        return amount

    def move_key(self, key):
        if key not in KEY_MAP: return
        axis, direction = KEY_MAP[key]; target = self.current[axis] + direction * self._step_amount(axis)
        self._move_to(axis, target, f"Manual {axis.upper()} {direction:+d}")

    def submit_position(self, axis): self._move_to(axis, self.inputs[axis].value(), f"Set {axis.upper()} position")

    def _move_to(self, axis, target, source):
        limits = self.settings.get("limits", {}).get(axis, [-1e9, 1e9]); lo, hi = limits
        if not lo <= target <= hi:
            QMessageBox.warning(self, "Position out of range", f"{axis.upper()} target {target:g} is outside the configured range [{lo:g}, {hi:g}].")
            self.controller.logger.log(f"Rejected move {axis}={target:g}; outside limits", "warning"); return
        try:
            self.moving.setText("MOVING"); self.moving.setStyleSheet("background:#FFB700;color:#141414;font-size:18px;font-weight:bold;border:2px solid #8C3A00;")
            ok = self.controller.motor_driver.move(axis, target)
            if ok:
                self.current[axis] = float(target); self.inputs[axis].setValue(float(target))
                self.controller.logger.log(f"{source}: {axis}={target:g}")
            self._update_moving_state()
        except Exception as exc:
            self._update_moving_state(); self.controller.logger.log(self.controller.motor_driver.handle_errors(exc), "error")
            QMessageBox.critical(self, "Motion error", self.controller.motor_driver.handle_errors(exc))

    def _update_moving_state(self):
        self.moving.setText("IDLE"); self.moving.setStyleSheet("background:#FFFFFF;color:#002E5D;font-size:18px;font-weight:bold;border:2px solid #002E5D;")

    def stop_motion(self):
        self.controller.motor_driver.stop(); self.moving.setText("STOP REQUESTED"); self.controller.logger.log("User requested software stop", "warning")

    def set_home(self):
        self.home = dict(self.current); self.controller.logger.log(f"Home positions set: {self.home}"); self.statusBar().showMessage("Home positions saved for this session", 3000)

    def go_home(self):
        for axis in AXES: self._move_to(axis, self.home[axis], "Go home")

    def start_alignment(self):
        self.align_button.setEnabled(False); worker = self.controller.alignment_service.create_worker(); self.controller.alignment_worker = worker
        worker.status.connect(self.align_status.setText); worker.finished_result.connect(self._alignment_finished); worker.start()
        self.controller.logger.log("User started alignment")

    def _alignment_finished(self, ok, message):
        self.align_button.setEnabled(True); self.align_status.setText(message); self.controller.logger.log(message, "info" if ok else "warning")

    def update_positions(self, positions):
        for axis, value in positions.items():
            self.current[axis] = value
            if not self.inputs[axis].hasFocus(): self.inputs[axis].setValue(value)
        if self.settings.get("motor_history_enabled", True): self.history.add_positions(positions)

    def update_power(self, power): self.power_label.setText(f"{power:.3f} mW")

    def refresh_camera(self):
        if self.settings.get("camera_enabled", True): self.camera.set_frame(self.controller.camera_service.get_frame())

    def open_settings(self):
        dialog = SettingsScreen(self.settings, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            for key, value in dialog.values().items(): self.controller.settings.update(key, value)
            self.settings = self.controller.settings.settings; self.hold.setChecked(self.settings["hold_to_move"])
            self.controller.logger.log("Application settings updated")
            QMessageBox.information(self, "Settings", "Settings saved. Restart the app to apply polling interval or camera changes.")

    def closeEvent(self, event):
        self.camera_timer.stop(); self.hold_timer.stop(); self.controller.shutdown(); event.accept()
