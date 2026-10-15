"""Settings dialog for persistent application preferences."""
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QLineEdit, QCheckBox, QSpinBox, QComboBox, QDialogButtonBox)

class SettingsScreen(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent); self.setWindowTitle("Settings"); self.settings = settings
        layout = QVBoxLayout(self); form = QFormLayout()
        self.project = QLineEdit(str(settings.get("project_name", "default")))
        self.verbose = QCheckBox(); self.verbose.setChecked(bool(settings.get("verbose_terminal", True)))
        self.camera = QCheckBox(); self.camera.setChecked(bool(settings.get("camera_enabled", True)))
        self.history = QCheckBox(); self.history.setChecked(bool(settings.get("motor_history_enabled", True)))
        self.hold = QCheckBox(); self.hold.setChecked(bool(settings.get("hold_to_move", True)))
        self.poll = QSpinBox(); self.poll.setRange(50, 5000); self.poll.setValue(int(settings.get("poll_interval_ms", 250)))
        self.mode = QComboBox(); self.mode.addItems(["simulation", "hardware (not configured)"]); self.mode.setCurrentIndex(0)
        form.addRow("Project name", self.project); form.addRow("Verbose terminal", self.verbose); form.addRow("USB camera", self.camera)
        form.addRow("Motor history graph", self.history); form.addRow("Hold key to move", self.hold); form.addRow("Polling interval (ms)", self.poll); form.addRow("Driver mode", self.mode)
        layout.addLayout(form); buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); layout.addWidget(buttons)
    def values(self):
        return {"project_name": self.project.text().strip() or "default", "verbose_terminal": self.verbose.isChecked(), "camera_enabled": self.camera.isChecked(), "motor_history_enabled": self.history.isChecked(), "hold_to_move": self.hold.isChecked(), "poll_interval_ms": self.poll.value()}
