"""User-level GUI: what each screen looks like and how the screens flow. Reusable widgets live in GUI_utils."""
import sys

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout,
                             QVBoxLayout, QWidget)

import GUI_utils as gu
import Logging_utils as lu
import Settings_utils as su


class LogoScreen(QWidget):
    start_requested = pyqtSignal()
    settings_requested = pyqtSignal()

    def __init__(self, settings):
        super().__init__()
        self.setObjectName("screen")
        self.setWindowTitle(settings["gui"]["app_title"])
        self.resize(*settings["gui"]["logo_screen_size"])
        logo_height = settings["gui"]["logo_height_large"]

        accent = QFrame()
        accent.setObjectName("accent")
        accent.setFixedHeight(10)

        center = QVBoxLayout()
        center.setSpacing(22)
        center.addStretch(2)
        center.addWidget(gu.make_label(settings["gui"]["app_title"], "title", Qt.AlignmentFlag.AlignCenter))
        center.addWidget(gu.make_label("Automated fiber alignment", "subtitle", Qt.AlignmentFlag.AlignCenter))
        center.addSpacing(18)
        center.addWidget(gu.make_logo("logo_lanl", "Los Alamos National Laboratory", logo_height, settings),
                         alignment=Qt.AlignmentFlag.AlignCenter)
        center.addWidget(gu.make_logo("logo_byu", "BYU Capstone", logo_height, settings),
                         alignment=Qt.AlignmentFlag.AlignCenter)
        center.addStretch(3)

        controls = settings["gui"]["controls"]
        bottom = QHBoxLayout()
        bottom.setSpacing(18)
        bottom.addStretch(1)
        if controls["settings_button"]:
            bottom.addWidget(gu.make_button("Settings", "secondary", self.settings_requested.emit))
        bottom.addWidget(gu.make_button("Start", "primary", self.start_requested.emit))
        if controls["verbose_checkbox"]:
            bottom.addWidget(gu.make_verbose_checkbox(settings))
        bottom.addStretch(1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(accent)
        body = QVBoxLayout()
        body.setContentsMargins(40, 10, 40, 36)
        body.addLayout(center, stretch=1)
        body.addLayout(bottom)
        root.addLayout(body, stretch=1)


class ControlScreen(QWidget):
    settings_requested = pyqtSignal()
    explain_requested = pyqtSignal()

    def __init__(self, settings, hardware, actions):
        super().__init__()
        self.actions = actions
        self.setObjectName("screen")
        self.setWindowTitle(settings["gui"]["app_title"])
        self.resize(*settings["gui"]["control_screen_size"])
        self.controls = settings["gui"]["controls"]

        top = QHBoxLayout()
        top.setSpacing(24)
        top.addWidget(self._build_axis_panel(settings, hardware), stretch=6)
        top.addLayout(self._build_camera_column(settings, hardware), stretch=5)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(22)
        root.addLayout(top, stretch=1)
        root.addLayout(self._build_bottom_bar(settings))

        if self.controls["camera_feed"]:
            self.camera_timer = QTimer(self)
            self.camera_timer.timeout.connect(lambda: self.camera_view.show_frame(self.actions.get_camera_frame()))
            self.camera_timer.start(round(1000 / settings["gui"]["camera_refresh_hz"]))

    def _build_axis_panel(self, settings, hardware):
        panel = QFrame()
        panel.setObjectName("panel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(22, 22, 22, 16)
        layout.setSpacing(14)

        theme = settings["gui"]["theme"]
        self.axis_controls = {}
        for key, driver in hardware.axes.items():
            layout.addStretch(1)
            self.axis_controls[key] = gu.AxisControl(driver, self.controls, theme)
            layout.addWidget(self.axis_controls[key])
        layout.addStretch(2)
        layout.addLayout(self._build_column_headers())
        return panel

    def _build_column_headers(self):
        """Captions under the columns; widths mirror AxisControl so they line up."""
        row = QHBoxLayout()
        row.setSpacing(14)
        slide = gu.make_label("SLIDE", "column", Qt.AlignmentFlag.AlignCenter)
        row.addWidget(slide, stretch=1)
        spacer = QWidget()
        spacer.setFixedWidth(gu.READOUT_WIDTH)
        row.addWidget(spacer)
        if self.controls["jog_buttons"]:
            jog = gu.make_label("JOG", "column", Qt.AlignmentFlag.AlignCenter)
            jog.setFixedWidth(gu.JOG_BLOCK_WIDTH)
            row.addWidget(jog)
        slide.setVisible(self.controls["slider"])
        return row

    def _build_camera_column(self, settings, hardware):
        column = QVBoxLayout()
        column.setSpacing(14)
        if self.controls["camera_feed"]:
            resolution = settings["drivers"]["camera"]["resolution"]
            self.camera_view = gu.CameraView(resolution, settings["gui"]["theme"])
            column.addWidget(self.camera_view, stretch=1)
        else:
            column.addStretch(1)
        if self.controls["compressed_logos"]:
            height = settings["gui"]["logo_height_small"]
            logos = QHBoxLayout()
            logos.setSpacing(18)
            logos.addStretch(1)
            logos.addWidget(gu.make_logo("logo_lanl", "LANL", height, settings))
            logos.addWidget(gu.make_logo("logo_byu", "BYU Capstone", height, settings))
            column.addLayout(logos)
        return column

    def _build_bottom_bar(self, settings):
        bar = QHBoxLayout()
        bar.setSpacing(18)
        big = []
        if self.controls["center_button"]:
            big.append(gu.make_button("CENTER", "primary", self._on_center, "Center the fiber using computer vision"))
        if self.controls["align_button"]:
            big.append(gu.make_button("ALIGN", "primary", self._on_align, "Optimize fiber power"))
        for button in big:
            button.setMinimumHeight(84)
            bar.addWidget(button, stretch=3)

        side = QVBoxLayout()
        side.setSpacing(10)
        if self.controls["explain_button"]:
            side.addWidget(gu.make_button("Explain Controls", "secondary", self.explain_requested.emit))
        if self.controls["settings_button"]:
            side.addWidget(gu.make_button("Settings", "secondary", self.settings_requested.emit))
        bar.addLayout(side, stretch=2)

        if self.controls["verbose_checkbox"]:
            bar.addWidget(gu.make_verbose_checkbox(settings), alignment=Qt.AlignmentFlag.AlignBottom)
        return bar

    def _on_center(self):
        lu.say("GUI", "CENTER pressed")
        self.actions.center()

    def _on_align(self):
        lu.say("GUI", "ALIGN pressed")
        self.actions.align()


class PlaceholderScreen(QDialog):
    """Empty screen holding a single line of text, used until the real content exists."""

    def __init__(self, parent, title, text):
        super().__init__(parent)
        self.setObjectName("screen")
        self.setWindowTitle(title)
        self.resize(520, 320)
        layout = QVBoxLayout(self)
        layout.addWidget(gu.make_label(text, "title", Qt.AlignmentFlag.AlignCenter))


class Application:
    """Owns the Qt application and moves between the logo, control, settings and explanation screens."""

    def __init__(self, settings, hardware, actions):
        self.settings = settings
        self.hardware = hardware
        self.actions = actions
        self.qt = QApplication.instance() or QApplication(sys.argv)
        self.qt.setFont(QFont("Segoe UI", 10))
        self.qt.setStyleSheet(gu.build_stylesheet(settings["gui"]["theme"]))
        icon_path = su.resolve_path(settings["paths"]["window_icon"])
        if icon_path.exists():
            self.qt.setWindowIcon(QIcon(str(icon_path)))
        self.logo_screen = None
        self.control_screen = None

    def run(self):
        lu.say("GUI", "Showing logo screen")
        self.logo_screen = LogoScreen(self.settings)
        self.logo_screen.start_requested.connect(self.open_controls)
        self.logo_screen.settings_requested.connect(lambda: self.open_settings(self.logo_screen))
        self.logo_screen.show()
        return self.qt.exec()

    def open_controls(self):
        lu.say("GUI", "Start pressed: opening controls screen")
        self.control_screen = ControlScreen(self.settings, self.hardware, self.actions)
        self.control_screen.settings_requested.connect(lambda: self.open_settings(self.control_screen))
        self.control_screen.explain_requested.connect(self.open_explanation)
        self.control_screen.show()
        self.logo_screen.close()

    def open_settings(self, parent):
        lu.say("GUI", "Opening settings screen")
        PlaceholderScreen(parent, "Settings", "Settings set here").exec()

    def open_explanation(self):
        lu.say("GUI", "Opening explain controls screen")
        PlaceholderScreen(self.control_screen, "Explain Controls", "Explain controls here").exec()
