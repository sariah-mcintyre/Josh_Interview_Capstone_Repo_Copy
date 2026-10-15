"""Settings screen: toggles for on-screen features, process options and driver choices."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QGroupBox, QPushButton, QVBoxLayout, QWidget

CHECKBOXES = [  # (settings key, label)
    ("features.show_camera", "Show camera feed"),
    ("features.show_power", "Show power reading"),
    ("features.show_step_control", "Show step control"),
    ("features.show_jog_buttons", "Show manual move buttons"),
    ("features.show_motor_history", "Show motor position history graph"),
    ("process.hold_to_move", "Hold a key/button to keep moving"),
    ("process.launch_external_software", "Launch third-party software at start"),
    ("logging.verbose_terminal", "Verbose terminal output"),
]

DRIVER_CHOICES = [  # (settings key, label, options)
    ("drivers.motors", "Motors", ["simulated", "kinesis"]),
    ("drivers.camera", "Camera", ["usb", "simulated"]),
    ("drivers.power_meter", "Power meter", ["simulated", "thorlabs"]),
]


class SettingsScreen(QWidget):
    back_requested = Signal()

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.checks = {}
        self.combos = {}

        feature_box = QGroupBox("Features and behaviour (applied immediately)")
        feature_form = QFormLayout(feature_box)
        for key, label in CHECKBOXES:
            check = QCheckBox()
            check.toggled.connect(lambda value, k=key: controller.set_setting(k, value))
            feature_form.addRow(label, check)
            self.checks[key] = check

        driver_box = QGroupBox("Drivers (applied the next time you press START)")
        driver_form = QFormLayout(driver_box)
        for key, label, options in DRIVER_CHOICES:
            combo = QComboBox()
            combo.addItems(options)
            combo.currentTextChanged.connect(lambda text, k=key: controller.set_setting(k, text))
            driver_form.addRow(label, combo)
            self.combos[key] = combo

        back = QPushButton("Back")
        back.clicked.connect(self.back_requested)

        layout = QVBoxLayout(self)
        layout.addWidget(feature_box)
        layout.addWidget(driver_box)
        layout.addStretch()
        layout.addWidget(back)

    def showEvent(self, event):
        super().showEvent(event)
        settings = self.controller.settings
        for key, check in self.checks.items():
            check.blockSignals(True)
            check.setChecked(bool(settings.get(key)))
            check.blockSignals(False)
        for key, combo in self.combos.items():
            combo.blockSignals(True)
            combo.setCurrentText(settings.get(key))
            combo.blockSignals(False)
