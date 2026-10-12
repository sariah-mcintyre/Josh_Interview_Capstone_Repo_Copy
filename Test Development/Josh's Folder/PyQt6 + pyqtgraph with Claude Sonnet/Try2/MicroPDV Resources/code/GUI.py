"""The screens (logo, control, settings, explain) and the top-level GUI flow. Building blocks live in GUI_utils.py."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

import GUI_utils as gu
import logging_utils as lu
import settings_utils as su


def _screen_frame(window: QWidget, layout_cfg: dict) -> QVBoxLayout:
    """Give a window the navy background and the accent-colored outline; returns the layout to fill."""
    window.setObjectName("Screen")
    window.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    outer = QVBoxLayout(window)
    margin = layout_cfg["screen_margin"]
    outer.setContentsMargins(margin, margin, margin, margin)
    frame = QFrame()
    frame.setObjectName("ScreenFrame")
    outer.addWidget(frame)
    inner = QVBoxLayout(frame)
    padding = layout_cfg["frame_padding"]
    inner.setContentsMargins(padding, padding, padding, padding)
    inner.setSpacing(layout_cfg["section_spacing"])
    return inner


class LogoScreen(QWidget):
    """First screen: both logos, Settings, Start and the Verbose Terminal check box."""

    start_requested = pyqtSignal()
    settings_requested = pyqtSignal()

    def __init__(self, settings: su.Settings, controller):
        super().__init__()
        layout_cfg, logos = settings.get("gui.layout"), settings.get("gui.logos")
        screen_cfg = settings.get("gui.logo_screen")
        self.setWindowTitle(settings.get("app.name"))
        gu.fit_to_screen(self, screen_cfg["size"], screen_cfg["min_size"], settings.get("gui.screen_fraction_limit"))
        column = _screen_frame(self, layout_cfg)

        column.addStretch(2)
        column.addWidget(gu.make_logo_label(settings, "lanl_logo", logos["splash_height"]))
        column.addWidget(gu.make_logo_label(settings, "byu_capstone_logo", logos["splash_height"]))
        title = QLabel(settings.get("app.name"))
        title.setObjectName("Title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        version = QLabel(f"Version {settings.get('app.version')}")
        version.setObjectName("Subtitle")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(title)
        column.addWidget(version)
        column.addStretch(3)

        buttons = QHBoxLayout()
        buttons.setSpacing(layout_cfg["button_row_spacing"])
        buttons.addStretch(1)
        self.settings_button = self.verbose_check = None
        if settings.feature_enabled("settings"):
            self.settings_button = gu.make_button("Settings", min_size=(layout_cfg["side_button_min_width"], 56))
            self.settings_button.clicked.connect(lambda _checked=False: self.settings_requested.emit())
            buttons.addWidget(self.settings_button)
        self.start_button = gu.make_button(
            "Start", "start", "large", min_size=(layout_cfg["big_button_min_width"], layout_cfg["big_button_min_height"]))
        self.start_button.clicked.connect(lambda _checked=False: self.start_requested.emit())
        buttons.addWidget(self.start_button)
        if settings.feature_enabled("verbose_terminal"):
            self.verbose_check = gu.VerboseCheckBox()
            self.verbose_check.bind(controller)
            buttons.addWidget(self.verbose_check)
        buttons.addStretch(1)
        column.addLayout(buttons)


class ControlScreen(QWidget):
    """Main screen: slide + jog controls for every axis, camera feed, and the action buttons."""

    explain_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    power_off_requested = pyqtSignal()
    closed = pyqtSignal()

    def __init__(self, settings: su.Settings, controller):
        super().__init__()
        self.settings, self.controller = settings, controller
        self.layout_cfg = settings.get("gui.layout")
        screen_cfg = settings.get("gui.control_screen")
        self.features: list[gu.ControlFeature] = []
        self.action_buttons = []
        self.axis_controls: dict[str, gu.AxisControl] = {}
        self.camera_view = self.status = self.verbose_check = None
        self.center_button = self.align_button = self.test_button = None
        self.explain_button = self.settings_button = self.power_button = None

        self.setWindowTitle(settings.get("app.name"))
        gu.fit_to_screen(self, screen_cfg["size"], screen_cfg["min_size"], settings.get("gui.screen_fraction_limit"))
        column = _screen_frame(self, self.layout_cfg)

        top = QHBoxLayout()
        top.setSpacing(self.layout_cfg["section_spacing"])
        top.addWidget(self._build_axis_panel(), 5)
        side = self._build_side_column()
        if side is not None:
            top.addLayout(side, 4)
        column.addLayout(top, 1)
        footer = self._build_footer()
        if footer is not None:
            column.addLayout(footer)
        column.addLayout(self._build_action_row())

        for feature in self.features:
            feature.bind(controller)
        controller.busy_changed.connect(self._on_busy)
        if self.status is not None:
            controller.status_changed.connect(self.status.set_status)

    def _build_axis_panel(self) -> QWidget:
        panel = QWidget()
        column = QVBoxLayout(panel)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(self.layout_cfg["axis_row_spacing"])
        for spec in self.controller.axis_specs:
            control = gu.AxisControl(spec, self.settings)
            self.axis_controls[spec.id] = control
            self.features.append(control)
            column.addWidget(control, 1)
        column.addWidget(gu.axis_caption_row(self.settings))
        return panel

    def _build_side_column(self) -> QVBoxLayout | None:
        has_camera = self.settings.feature_enabled("camera_feed")
        has_test = self.settings.feature_enabled("test_connections")
        if not (has_camera or has_test):
            return None
        column = QVBoxLayout()
        column.setSpacing(self.layout_cfg["section_spacing"])
        if has_camera:
            self.camera_view = gu.CameraView(self.settings)
            self.features.append(self.camera_view)
            column.addWidget(self.camera_view, 1)
        else:
            column.addStretch(1)
        if has_test:
            self.test_button = gu.make_button("Test Connections", min_size=(self.layout_cfg["side_button_min_width"], 52))
            self.test_button.clicked.connect(lambda _checked=False: self.controller.test_connections())
            self.action_buttons.append(self.test_button)
            column.addWidget(self.test_button, 0, Qt.AlignmentFlag.AlignRight)
        return column

    def _build_footer(self) -> QHBoxLayout | None:
        show_logos = self.settings.feature_enabled("compact_logos")
        show_status = self.settings.feature_enabled("status_line")
        if not (show_logos or show_status):
            return None
        row = QHBoxLayout()
        row.setSpacing(self.layout_cfg["section_spacing"])
        if show_logos:
            height = self.settings.get("gui.logos.compact_height")
            row.addWidget(gu.make_logo_label(self.settings, "lanl_logo", height))
            row.addWidget(gu.make_logo_label(self.settings, "byu_capstone_logo", height))
        row.addStretch(1)
        if show_status:
            self.status = gu.StatusLabel(self.settings.get("gui.idle_message"))
            row.addWidget(self.status)
        return row

    def _build_action_row(self) -> QHBoxLayout:
        cfg = self.layout_cfg
        big = (cfg["big_button_min_width"], cfg["big_button_min_height"])
        row = QHBoxLayout()
        row.setSpacing(cfg["button_row_spacing"])
        if self.settings.feature_enabled("center"):
            self.center_button = gu.make_button("CENTER", "primary", "large", "Center the fiber using the camera", big)
            self.center_button.clicked.connect(lambda _checked=False: self.controller.center())
            self.action_buttons.append(self.center_button)
            row.addWidget(self.center_button, 2)
        if self.settings.feature_enabled("align"):
            self.align_button = gu.make_button("ALIGN", "primary", "large", "Optimize coupled fiber power", big)
            self.align_button.clicked.connect(lambda _checked=False: self.controller.align())
            self.action_buttons.append(self.align_button)
            row.addWidget(self.align_button, 2)

        side = QVBoxLayout()
        side.setSpacing(cfg["button_row_spacing"] // 2)
        if self.settings.feature_enabled("explain_controls"):
            self.explain_button = gu.make_button("Explain Controls", min_size=(cfg["side_button_min_width"], 38))
            self.explain_button.clicked.connect(lambda _checked=False: self.explain_requested.emit())
            side.addWidget(self.explain_button)
        if self.settings.feature_enabled("settings"):
            self.settings_button = gu.make_button("Settings", min_size=(cfg["side_button_min_width"], 38))
            self.settings_button.clicked.connect(lambda _checked=False: self.settings_requested.emit())
            side.addWidget(self.settings_button)
        row.addLayout(side)

        if self.settings.feature_enabled("verbose_terminal"):
            self.verbose_check = gu.VerboseCheckBox()
            self.verbose_check.bind(self.controller)
            row.addWidget(self.verbose_check)
        row.addStretch(1)
        if self.settings.feature_enabled("power_off"):
            self.power_button = gu.make_button("Power Off", "danger", "large", "Power down the hardware and quit",
                                               (cfg["power_button_min_width"], cfg["big_button_min_height"]))
            self.power_button.clicked.connect(lambda _checked=False: self.power_off_requested.emit())
            row.addWidget(self.power_button)
        return row

    def _on_busy(self, busy: bool, task: str) -> None:
        for feature in self.features:
            feature.set_busy(busy)
        for button in self.action_buttons:
            button.setEnabled(not busy)
        if busy and self.status is not None:
            message = self.settings.get("gui.busy_messages").get(task, f"{task}...")
            self.status.set_status(message, "info")

    def closeEvent(self, event) -> None:
        self.closed.emit()
        super().closeEvent(event)


class PlaceholderScreen(QDialog):
    """An otherwise empty window showing one line of text (Settings and Explain Controls for now)."""

    def __init__(self, settings: su.Settings, key: str):
        super().__init__()
        cfg = settings.get(f"gui.screens.{key}")
        self.setWindowTitle(cfg["title"])
        gu.fit_to_screen(self, cfg["size"], cfg["min_size"], settings.get("gui.screen_fraction_limit"))
        column = _screen_frame(self, settings.get("gui.layout"))
        self.text_label = QLabel(cfg["text"])
        self.text_label.setObjectName("PlaceholderText")
        self.text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(self.text_label, 1)


class MicroPDVGui:
    """Owns the QApplication and decides which screen is shown when."""

    def __init__(self, settings: su.Settings, controller):
        self.settings, self.controller = settings, controller
        self.log = lu.get_logger()
        self.app = gu.create_application(settings)
        gu.install_exception_hook(self.log)
        self.app.aboutToQuit.connect(lambda: self.controller.shutdown())

        self.settings_screen = PlaceholderScreen(settings, "settings")
        self.explain_screen = PlaceholderScreen(settings, "explain_controls")
        self.logo = LogoScreen(settings, controller)
        self.control: ControlScreen | None = None
        self.logo.start_requested.connect(self.open_controls)
        self.logo.settings_requested.connect(self.show_settings)

    def run(self) -> int:
        self.logo.show()
        return self.app.exec()

    def open_controls(self) -> None:
        """Start button: close the logo screen and open the control screen."""
        self.log.input("Start button pressed - opening the control screen")
        self.logo.start_button.setEnabled(False)
        self.control = ControlScreen(self.settings, self.controller)
        self.control.explain_requested.connect(self.show_explain)
        self.control.settings_requested.connect(self.show_settings)
        self.control.power_off_requested.connect(self.power_off)
        self.control.closed.connect(self._on_control_closed)
        self.controller.start()
        self.control.show()
        self.logo.close()

    def show_settings(self) -> None:
        self.log.input("Settings button pressed - opening the settings screen")
        self._show(self.settings_screen)

    def show_explain(self) -> None:
        self.log.input("Explain Controls button pressed - opening the explanation screen")
        self._show(self.explain_screen)

    def power_off(self) -> None:
        self.log.input("Power Off button pressed")
        if self.settings.get("gui.behavior.confirm_power_off") and not gu.confirm(
                self.control, "Power Off", "Power off the hardware and quit?"):
            self.log.input("Power Off cancelled")
            return
        self.controller.power_off()
        self.app.quit()

    def _on_control_closed(self) -> None:
        for screen in (self.settings_screen, self.explain_screen):
            screen.close()
        self.controller.shutdown()

    @staticmethod
    def _show(screen: QWidget) -> None:
        screen.show()
        screen.raise_()
        screen.activateWindow()
