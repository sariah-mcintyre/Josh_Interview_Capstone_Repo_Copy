"""GUI building blocks: stylesheet, hover slider, per-axis control, camera view, logos and shared widgets."""
from string import Template

import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap, QPolygonF
from PyQt6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QPushButton,
                             QSlider, QVBoxLayout, QWidget)

import Logging_utils as lu
import Settings_utils as su

READOUT_WIDTH = 108
JOG_BUTTON_SIZE = (40, 34)
JOG_SPACING = 4
JOG_BLOCK_WIDTH = 4 * JOG_BUTTON_SIZE[0] + 3 * JOG_SPACING

_STYLESHEET = Template("""
QWidget { color: $text; font-family: "Segoe UI"; font-size: 14px; }
QWidget#screen, QDialog { background-color: $background; }
QLabel { background: transparent; }
QToolTip { background: $panel; color: $text; border: 1px solid $highlight; padding: 4px; }

QFrame#panel { background: $panel; border: 1px solid $border; border-radius: 12px; }
QFrame#accent { background: $navy; border: none; }

QLabel[role="title"] { font-size: 30px; font-weight: 700; }
QLabel[role="subtitle"] { color: $text_muted; font-size: 15px; }
QLabel[role="column"] { color: $text_muted; font-size: 13px; font-weight: 700; }
QLabel[role="axis"] { font-size: 15px; font-weight: 700; }
QLabel[role="readout"] { background: $background; border: 1px solid $border; border-radius: 6px;
                         padding: 3px 6px; font-family: Consolas, monospace; font-size: 13px; }
QLabel[role="logo_placeholder"] { border: 1px dashed $medium_gray; border-radius: 8px;
                                  color: $text_muted; padding: 6px 18px; font-weight: 600; }

QPushButton { background: $navy; border: 1px solid $royal; border-radius: 8px; padding: 8px 18px; font-weight: 600; }
QPushButton:hover { background: $royal; border-color: $highlight; }
QPushButton:pressed { background: $background; }
QPushButton[role="primary"] { background: $royal; font-size: 22px; font-weight: 700; padding: 12px 34px; }
QPushButton[role="primary"]:hover { background: $highlight; border-color: $highlight; color: $background; }
QPushButton[role="primary"]:pressed { background: $navy; color: $text; }
QPushButton[role="secondary"] { background: transparent; border: 1px solid $medium_gray; }
QPushButton[role="secondary"]:hover { background: $panel; border-color: $highlight; }
QPushButton[role="jog"] { background: $border; border: 1px solid $border; padding: 0; }
QPushButton[role="jog"]:hover { background: $royal; border-color: $highlight; }

QCheckBox { spacing: 10px; font-size: 14px; }
QCheckBox::indicator { width: 18px; height: 18px; border: 2px solid $medium_gray; border-radius: 4px; background: $background; }
QCheckBox::indicator:hover { border-color: $highlight; }
QCheckBox::indicator:checked { background: $highlight; border-color: $highlight; }

QSlider::groove:horizontal { height: 6px; background: $border; border-radius: 3px; }
QSlider::sub-page:horizontal { background: $royal; border-radius: 3px; }
QSlider::handle:horizontal { background: $white; width: 14px; height: 14px; margin: -6px 0;
                             border: 2px solid $royal; border-radius: 9px; }
QSlider[hovered="true"]::groove:horizontal { background: $medium_gray; }
QSlider[hovered="true"]::sub-page:horizontal { background: $highlight; }
QSlider[hovered="true"]::handle:horizontal { background: $highlight; border-color: $white; }

QGraphicsView#cameraView { border: 1px solid $border; border-radius: 8px; }
""")


def build_stylesheet(theme):
    return _STYLESHEET.substitute(theme)


def set_role(widget, role):
    widget.setProperty("role", role)
    return widget


def make_label(text, role=None, alignment=None):
    label = QLabel(text)
    if role:
        set_role(label, role)
    if alignment is not None:
        label.setAlignment(alignment)
    return label


def make_button(text, role=None, on_click=None, tooltip=None):
    button = QPushButton(text)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if role:
        set_role(button, role)
    if on_click:
        button.clicked.connect(lambda _checked=False: on_click())
    if tooltip:
        button.setToolTip(tooltip)
    return button


def make_verbose_checkbox(settings):
    """Checkbox bound to the terminal verbosity, shared by the logo and control screens."""
    checkbox = QCheckBox("Verbose Terminal")
    checkbox.setChecked(lu.is_verbose())
    checkbox.setCursor(Qt.CursorShape.PointingHandCursor)

    def on_toggled(enabled):
        if enabled:
            lu.set_verbose(True)
            lu.say("GUI", "Verbose terminal ON")
        else:
            lu.say("GUI", "Verbose terminal OFF")
            lu.set_verbose(False)
        settings["terminal"]["verbose"] = enabled

    checkbox.toggled.connect(on_toggled)
    return checkbox


def make_logo(path_key, fallback_text, height, settings):
    """Logo image from the path in Settings.json, or a labelled placeholder if the file is missing."""
    relative = settings["paths"][path_key]
    pixmap = QPixmap(str(su.resolve_path(relative)))
    if pixmap.isNull():
        lu.say("GUI", f"Logo '{relative}' not found, showing placeholder")
        label = make_label(fallback_text, "logo_placeholder", Qt.AlignmentFlag.AlignCenter)
        label.setMinimumHeight(height)
        label.setToolTip(f"Add the image at: MicroPDV Resources/{relative}")
        font = label.font()
        font.setPixelSize(max(11, height // 4))
        label.setFont(font)
        return label
    label = QLabel()
    label.setPixmap(pixmap.scaledToHeight(height, Qt.TransformationMode.SmoothTransformation))
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


def make_arrow_icon(direction, double, color):
    """Draw a (double) triangle arrow; direction is -1 for left, +1 for right."""
    size = 64
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    count, width, height, gap = (2, 22, 34, 2) if double else (1, 34, 40, 0)
    left = (size - (count * width + (count - 1) * gap)) / 2
    mid = size / 2
    for i in range(count):
        x = left + i * (width + gap)
        if direction > 0:
            points = [QPointF(x, mid - height / 2), QPointF(x + width, mid), QPointF(x, mid + height / 2)]
        else:
            points = [QPointF(x + width, mid - height / 2), QPointF(x, mid), QPointF(x + width, mid + height / 2)]
        painter.drawPolygon(QPolygonF(points))
    painter.end()
    return QIcon(pixmap)


class HoverSlider(QSlider):
    """Horizontal slider that lights up (via the stylesheet) while the mouse is over it."""

    def __init__(self, minimum, maximum, single_step, page_step):
        super().__init__(Qt.Orientation.Horizontal)
        self.setRange(minimum, maximum)
        self.setSingleStep(single_step)
        self.setPageStep(page_step)
        self.setProperty("hovered", False)

    def _set_hovered(self, hovered):
        self.setProperty("hovered", hovered)
        self.style().unpolish(self)
        self.style().polish(self)

    def enterEvent(self, event):
        self._set_hovered(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._set_hovered(False)
        super().leaveEvent(event)


class AxisControl(QWidget):
    """One row: slider | axis name + cur_pos | jog buttons. Parts are switched on/off from Settings.json."""

    def __init__(self, driver, controls, theme):
        super().__init__()
        self.driver = driver
        self.slider = None
        self.readout = None
        self.jog_steps = (-driver.config["jog_coarse"], -driver.config["jog_fine"],
                          driver.config["jog_fine"], driver.config["jog_coarse"])

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        if controls["slider"]:
            self.slider = HoverSlider(int(driver.limits[0]), int(driver.limits[1]),
                                      driver.config["jog_fine"], driver.config["jog_coarse"])
            self.slider.setToolTip(f"{driver.label}: drag or scroll to move")
            self.slider.valueChanged.connect(self._on_slider_changed)
            self.slider.sliderReleased.connect(self._commit_slider)
            layout.addWidget(self.slider, stretch=1)
        else:
            layout.addStretch(1)

        layout.addWidget(self._build_name_column(controls))

        if controls["jog_buttons"]:
            layout.addWidget(self._build_jog_block(theme["white"]))

        self.refresh()

    def _build_name_column(self, controls):
        column = QWidget()
        column.setFixedWidth(READOUT_WIDTH)
        rows = QVBoxLayout(column)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(3)
        rows.addWidget(make_label(self.driver.label, "axis", Qt.AlignmentFlag.AlignCenter))
        if controls["position_readout"]:
            self.readout = make_label("", "readout", Qt.AlignmentFlag.AlignCenter)
            rows.addWidget(self.readout)
        return column

    def _build_jog_block(self, icon_color):
        block = QWidget()
        block.setFixedWidth(JOG_BLOCK_WIDTH)
        box = QHBoxLayout(block)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(JOG_SPACING)
        icons = ((-1, True), (-1, False), (1, False), (1, True))
        for (direction, double), step in zip(icons, self.jog_steps):
            button = make_button("", "jog", lambda s=step: self.jog(s),
                                 f"Jog {self.driver.label} {step:+g} {self.driver.units_short}")
            button.setIcon(make_arrow_icon(direction, double, icon_color))
            button.setIconSize(QSize(22, 22))
            button.setFixedSize(*JOG_BUTTON_SIZE)
            box.addWidget(button)
        return block

    def refresh(self):
        position = self.driver.get_position()
        if self.slider is not None:
            self.slider.blockSignals(True)
            self.slider.setValue(round(position))
            self.slider.blockSignals(False)
        self._show_position(position)

    def _show_position(self, position):
        if self.readout is not None:
            self.readout.setText(f"{position:g} {self.driver.units_short}")

    def jog(self, step):
        lu.say("GUI", f"Jog {self.driver.label} {step:+g} {self.driver.units_short}")
        self.driver.move_by(step)
        self.refresh()

    def _on_slider_changed(self, value):
        if self.slider.isSliderDown():
            self._show_position(value)
        else:
            self._commit_slider()

    def _commit_slider(self):
        target = self.slider.value()
        if target != round(self.driver.get_position()):
            lu.say("GUI", f"Slider {self.driver.label} set to {target} {self.driver.units_short}")
            self.driver.move_to(target)
        self.refresh()


class CameraView(pg.GraphicsLayoutWidget):
    """pyqtgraph camera display. Shows black with a caption until a frame arrives."""

    def __init__(self, resolution, theme):
        super().__init__()
        width, height = resolution
        self.setObjectName("cameraView")
        self.setBackground("k")
        self._blank = np.zeros((height, width), dtype=np.uint8)
        self._showing_blank = False

        view = self.addViewBox(lockAspect=True, enableMouse=False, enableMenu=False, invertY=True)
        view.setRange(QRectF(0, 0, width, height), padding=0)
        self.image = pg.ImageItem(axisOrder="row-major")
        view.addItem(self.image)
        self.caption = pg.TextItem("CAMERA FEED", color=theme["text_muted"], anchor=(0.5, 0.5))
        self.caption.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        self.caption.setPos(width / 2, height / 2)
        view.addItem(self.caption)
        self.show_frame(None)

    def show_frame(self, frame):
        if frame is None:
            if not self._showing_blank:
                self.image.setImage(self._blank, levels=(0, 255))
                self.caption.setVisible(True)
                self._showing_blank = True
            return
        self._showing_blank = False
        self.caption.setVisible(False)
        self.image.setImage(frame)
