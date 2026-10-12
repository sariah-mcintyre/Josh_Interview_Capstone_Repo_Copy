"""Reusable GUI building blocks (PyQt6 + pyqtgraph): theme, assets, buttons, sliders and the camera view."""
from __future__ import annotations

import os
import re
import sys
import traceback
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QGuiApplication, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTextOption,
)
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy, QSlider, QVBoxLayout,
    QWidget,
)

os.environ["PYQTGRAPH_QT_LIB"] = "PyQt6"
import pyqtgraph as pg  # noqa: E402  (must come after the PyQt6 imports above)

import logging_utils as lu  # noqa: E402
import settings_utils as su  # noqa: E402

_TOKEN = re.compile(r"@(\w+)@")
_RGBA = re.compile(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*(\d+)\s*)?\)", re.IGNORECASE)
JOG_LAYOUT = (("coarse", -1), ("fine", -1), ("fine", 1), ("coarse", 1))  # left-to-right order of the jog buttons


# ---- theme ---------------------------------------------------------------------------------------

def parse_color(value: str) -> QColor:
    """Parse '#RRGGBB' or 'rgba(r, g, b, a)' (alpha 0-255) into a QColor."""
    match = _RGBA.fullmatch(value.strip())
    if match:
        red, green, blue, alpha = match.groups()
        return QColor(int(red), int(green), int(blue), int(alpha) if alpha is not None else 255)
    color = QColor(value)
    if not color.isValid():
        raise ValueError(f"Unrecognised colour '{value}'")
    return color


def role_color(settings: su.Settings, role: str) -> QColor:
    return parse_color(settings.color(role))


def build_stylesheet(settings: su.Settings) -> str:
    """Fill the @tokens@ in the stylesheet template (GUI Visuals/style.qss) from settings.json."""
    template = settings.resolve_path(settings.get("visuals.stylesheet")).read_text(encoding="utf-8")
    tokens: dict[str, str] = dict(settings.theme_colors())
    tokens.update({f"font_{key}": str(value) for key, value in settings.get("fonts").items() if key.startswith("size_")})
    tokens["check_icon"] = settings.resolve_path(settings.get("visuals.checkmark")).as_posix()

    def fill(match: re.Match) -> str:
        name = match.group(1)
        if name not in tokens:
            raise KeyError(f"Stylesheet token '@{name}@' is not defined in settings.json")
        return tokens[name]

    return _TOKEN.sub(fill, template)


def mono_font(settings: su.Settings) -> QFont:
    font = QFont()
    font.setFamilies(settings.get("fonts.mono_families"))
    return font


def create_application(settings: su.Settings) -> QApplication:
    """Create (or reuse) the QApplication and apply the theme."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(settings.get("app.name"))
    app.setOrganizationName(settings.get("app.organization"))
    ensure_placeholder_visuals(settings)
    app.setStyle("Fusion")
    font = QFont()
    font.setFamilies(settings.get("fonts.families"))
    font.setPointSizeF(float(settings.get("fonts.size_base")))
    app.setFont(font)
    app.setStyleSheet(build_stylesheet(settings))
    app.setWindowIcon(QIcon(str(settings.resolve_path(settings.get("visuals.app_icon")))))
    return app


def install_exception_hook(logger: lu.VerboseLogger | None = None) -> None:
    """Report exceptions raised inside Qt slots to the terminal instead of letting PyQt abort the program."""
    log = logger or lu.get_logger()

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.error("Unhandled exception:\n" + "".join(traceback.format_exception(exc_type, exc, tb)).rstrip())

    sys.excepthook = hook


def fit_to_screen(widget: QWidget, size, min_size, fraction: float) -> None:
    """Size and center a window, never larger than ``fraction`` of the available screen."""
    available = QGuiApplication.primaryScreen().availableGeometry()
    max_width, max_height = int(available.width() * fraction), int(available.height() * fraction)
    widget.setMinimumSize(min(min_size[0], max_width), min(min_size[1], max_height))
    widget.resize(min(size[0], max_width), min(size[1], max_height))
    frame = widget.frameGeometry()
    frame.moveCenter(available.center())
    widget.move(frame.topLeft())


def repolish(widget: QWidget) -> None:
    """Re-apply the stylesheet after a dynamic property changed."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


# ---- placeholder visuals (generated only when the real files are missing) -------------------------------

def _canvas(size) -> tuple[QImage, QPainter]:
    image = QImage(int(size[0]), int(size[1]), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    return image, painter


def _draw_text(painter: QPainter, rect: QRectF, text: str, pixel_size: float, color: QColor, families, bold=False) -> None:
    font = QFont()
    font.setFamilies(families)
    font.setPixelSize(int(pixel_size))
    font.setBold(bold)
    option = QTextOption(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    option.setWrapMode(QTextOption.WrapMode.NoWrap)
    painter.setFont(font)
    painter.setPen(color)
    painter.drawText(rect, text, option)


def _draw_crosshair(painter: QPainter, center: QPointF, radius: float, ring: QColor, inner: QColor) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(ring, radius * 0.11))
    painter.drawEllipse(center, radius, radius)
    painter.setPen(QPen(inner, radius * 0.07))
    painter.drawEllipse(center, radius * 0.6, radius * 0.6)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        painter.drawLine(QPointF(center.x() + dx * radius * 0.7, center.y() + dy * radius * 0.7),
                         QPointF(center.x() + dx * radius * 1.25, center.y() + dy * radius * 1.25))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(inner)
    painter.drawEllipse(center, radius * 0.13, radius * 0.13)


def _paint_logo(path: Path, spec: dict, settings: su.Settings) -> None:
    image, painter = _canvas(spec["size"])
    width, height = image.width(), image.height()
    border, text, muted = (role_color(settings, role) for role in ("border", "text", "text_muted"))
    families = settings.get("fonts.families")
    unit = height / 360.0

    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(border, 5 * unit))
    painter.drawRoundedRect(QRectF(5 * unit, 5 * unit, width - 10 * unit, height - 10 * unit), 40 * unit, 40 * unit)
    _draw_crosshair(painter, QPointF(190 * unit, height / 2), 100 * unit, border, text)
    left, text_width = 340 * unit, width - 400 * unit
    _draw_text(painter, QRectF(left, 40 * unit, text_width, 150 * unit), spec["title"], 120 * unit, text, families, bold=True)
    _draw_text(painter, QRectF(left, 190 * unit, text_width, 70 * unit), spec["subtitle"], 52 * unit, border, families)
    _draw_text(painter, QRectF(left, 262 * unit, text_width, 50 * unit), "LOGO PLACEHOLDER", 30 * unit, muted, families)
    painter.end()
    image.save(str(path))


def _paint_icon(path: Path, spec: dict, settings: su.Settings) -> None:
    image, painter = _canvas(spec["size"])
    size = image.width()
    border, text, background = (role_color(settings, role) for role in ("border", "text", "background"))
    painter.setBrush(background)
    painter.setPen(QPen(border, size * 0.035))
    painter.drawRoundedRect(QRectF(size * 0.03, size * 0.03, size * 0.94, size * 0.94), size * 0.22, size * 0.22)
    _draw_crosshair(painter, QPointF(size / 2, size / 2), size * 0.27, border, text)
    painter.end()
    image.save(str(path))


def _paint_checkmark(path: Path, spec: dict, settings: su.Settings) -> None:
    image, painter = _canvas(spec["size"])
    size = image.width()
    pen = QPen(role_color(settings, "text_on_accent"), size * 0.15)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    check = QPainterPath(QPointF(size * 0.22, size * 0.54))
    check.lineTo(QPointF(size * 0.42, size * 0.74))
    check.lineTo(QPointF(size * 0.79, size * 0.28))
    painter.drawPath(check)
    painter.end()
    image.save(str(path))


_PAINTERS = {"logo": _paint_logo, "icon": _paint_icon, "checkmark": _paint_checkmark}


def ensure_placeholder_visuals(settings: su.Settings) -> list[Path]:
    """Generate any visual listed under "placeholder_visuals" whose file is missing; returns what was created."""
    created = []
    for key, spec in settings.get("placeholder_visuals").items():
        path = settings.resolve_path(settings.get(f"visuals.{key}"))
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            _PAINTERS[spec["kind"]](path, spec, settings)
            created.append(path)
    return created


def make_logo_label(settings: su.Settings, key: str, height: int) -> QLabel:
    """A label showing one of the logo files from settings.json, scaled to ``height`` pixels."""
    label = QLabel()
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    pixmap = QPixmap(str(settings.resolve_path(settings.get(f"visuals.{key}"))))
    if pixmap.isNull():
        label.setObjectName("Subtitle")
        label.setText(key.replace("_", " ").title())
        return label
    ratio = QGuiApplication.primaryScreen().devicePixelRatio()
    scaled = pixmap.scaledToHeight(int(height * ratio), Qt.TransformationMode.SmoothTransformation)
    scaled.setDevicePixelRatio(ratio)
    label.setPixmap(scaled)
    return label


# ---- small widgets ---------------------------------------------------------------------------------

def make_button(text: str, variant: str = "outline", scale: str = "normal", tooltip: str | None = None,
                min_size: tuple[int, int] | None = None) -> QPushButton:
    """variant: outline | primary | start | danger.  scale: normal | large."""
    button = QPushButton(text)
    button.setProperty("variant", variant)
    button.setProperty("scale", scale)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        button.setToolTip(tooltip)
    if min_size:
        button.setMinimumSize(*min_size)
    return button


def make_jog_icon(direction: int, double: bool, color: QColor, disabled_color: QColor, size: int) -> QIcon:
    """Draw the single/double arrow used on the jog buttons (no dependency on font glyphs)."""
    scale = 2
    icon = QIcon()
    spans = ((0.14, 0.50), (0.50, 0.86)) if double else ((0.28, 0.72),)
    for mode, tint in ((QIcon.Mode.Normal, color), (QIcon.Mode.Disabled, disabled_color)):
        pixmap = QPixmap(size * scale, size * scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        pixmap.setDevicePixelRatio(scale)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(tint)
        for start, tip in spans:
            if direction < 0:
                start, tip = 1 - start, 1 - tip
            painter.drawPolygon(QPolygonF([QPointF(start * size, 0.22 * size), QPointF(start * size, 0.78 * size),
                                           QPointF(tip * size, 0.5 * size)]))
        painter.end()
        icon.addPixmap(pixmap, mode)
    return icon


def confirm(parent: QWidget | None, title: str, text: str) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QMessageBox.Icon.Question)
    yes = box.addButton("Yes", QMessageBox.ButtonRole.YesRole)
    no = box.addButton("No", QMessageBox.ButtonRole.NoRole)
    box.setDefaultButton(no)
    box.exec()
    return box.clickedButton() is yes


class HoverFrame(QFrame):
    """Frame that tells the stylesheet when the mouse is over it ('hovered' property) so it can highlight."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setProperty("hovered", "false")

    @property
    def is_hovered(self) -> bool:
        return self.property("hovered") == "true"

    def enterEvent(self, event) -> None:
        self._set_hovered(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._set_hovered(False)
        super().leaveEvent(event)

    def _set_hovered(self, hovered: bool) -> None:
        self.setProperty("hovered", "true" if hovered else "false")
        repolish(self)


class AxisSlider(QSlider):
    def __init__(self, orientation: Qt.Orientation, wheel_enabled: bool = True, parent: QWidget | None = None):
        super().__init__(orientation, parent)
        self.wheel_enabled = wheel_enabled

    def wheelEvent(self, event) -> None:
        if self.wheel_enabled:
            super().wheelEvent(event)
        else:
            event.ignore()


class StatusLabel(QLabel):
    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("Status")
        self.setProperty("level", "info")

    def set_status(self, message: str, level: str = "info") -> None:
        self.setText(message)
        self.setProperty("level", level)
        repolish(self)


class VerboseCheckBox(QCheckBox):
    """The 'Verbose Terminal' check box; every instance stays in sync with the controller."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Verbose Terminal", parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def bind(self, controller) -> None:
        self.setChecked(controller.verbose)
        self.toggled.connect(controller.set_verbose)
        controller.verbose_changed.connect(self._follow)

    def _follow(self, enabled: bool) -> None:
        if self.isChecked() != enabled:
            self.blockSignals(True)
            self.setChecked(enabled)
            self.blockSignals(False)


# ---- control-screen features ---------------------------------------------------------------------------

class ControlFeature(QWidget):
    """Base for a panel on the control screen. Subclass, implement ``bind``, and the screen can host it."""

    def bind(self, controller) -> None:
        """Connect this feature's signals/slots to the AppController."""
        raise NotImplementedError

    def set_busy(self, busy: bool) -> None:
        """Called while an automated routine (center/align/connect) owns the hardware."""


class AxisControl(ControlFeature):
    """One row of the control screen: slider | axis name + cur_pos | four jog buttons."""

    target_requested = pyqtSignal(str, float)   # axis id, absolute target
    jog_requested = pyqtSignal(str, float)      # axis id, relative step
    SELF_SOURCES = ("slider", "poll")           # position updates that must not move the slider

    def __init__(self, spec: su.AxisSpec, settings: su.Settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.spec = spec
        layout_cfg = settings.get("gui.layout")
        self.setMaximumHeight(layout_cfg["axis_row_max_height"])
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(layout_cfg["axis_cell_spacing"])
        row.addWidget(self._build_slider_cell(settings, layout_cfg), 1)
        row.addWidget(self._build_readout_cell(settings, layout_cfg))
        row.addWidget(self._build_jog_cell(settings, layout_cfg))

    def _build_slider_cell(self, settings: su.Settings, layout_cfg: dict) -> HoverFrame:
        spec = self.spec
        self.slider_frame = HoverFrame()
        self.slider_frame.setObjectName("SliderFrame")
        self.slider_frame.setMinimumHeight(layout_cfg["slider_frame_height"])
        inner = QHBoxLayout(self.slider_frame)
        padding = layout_cfg["slider_frame_padding"]
        inner.setContentsMargins(padding, 0, padding, 0)

        self.slider = AxisSlider(Qt.Orientation.Horizontal, settings.get("gui.behavior.slider_wheel_enabled"))
        self.slider.setTracking(settings.get("gui.behavior.slider_tracking"))
        self.slider.setRange(*spec.tick_range)
        self.slider.setMinimumHeight(layout_cfg["slider_min_height"])
        self.slider.setSingleStep(max(1, round(spec.fine_step / spec.resolution)))
        self.slider.setPageStep(max(1, round(spec.coarse_step / spec.resolution)))
        self.slider.setValue(spec.to_tick(spec.home))
        self.slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.slider.setToolTip(f"{spec.label}: drag or scroll ({spec.format(spec.minimum)} to {spec.format(spec.maximum)})")
        self.slider.valueChanged.connect(self._on_slider_changed)
        inner.addWidget(self.slider)
        return self.slider_frame

    def _build_readout_cell(self, settings: su.Settings, layout_cfg: dict) -> QWidget:
        cell = QWidget()
        cell.setFixedWidth(layout_cfg["readout_column_width"])
        column = QVBoxLayout(cell)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        self.name_label = QLabel(self.spec.label)
        self.name_label.setObjectName("AxisName")
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pos_label = QLabel(self.spec.format(self.spec.home))
        self.pos_label.setObjectName("CurPos")
        self.pos_label.setFont(mono_font(settings))
        self.pos_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pos_label.setToolTip(f"Current position of {self.spec.label}")
        column.addStretch(1)
        column.addWidget(self.name_label)
        column.addWidget(self.pos_label)
        column.addStretch(1)
        return cell

    def _build_jog_cell(self, settings: su.Settings, layout_cfg: dict) -> QWidget:
        spec = self.spec
        cell = QWidget()
        cell.setFixedWidth(jog_cell_width(layout_cfg))
        row = QHBoxLayout(cell)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(layout_cfg["jog_button_spacing"])
        color, disabled = role_color(settings, "text"), role_color(settings, "disabled_text")
        self.jog_buttons: list[QPushButton] = []
        for kind, direction in JOG_LAYOUT:
            delta = direction * (spec.coarse_step if kind == "coarse" else spec.fine_step)
            button = QPushButton()
            button.setObjectName("JogButton")
            button.setFixedSize(layout_cfg["jog_button_width"], layout_cfg["jog_button_height"])
            button.setIcon(make_jog_icon(direction, kind == "coarse", color, disabled, layout_cfg["jog_icon_size"]))
            button.setIconSize(QSize(layout_cfg["jog_icon_size"], layout_cfg["jog_icon_size"]))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(f"Jog {spec.label} {delta:+g} {spec.units}")
            button.clicked.connect(lambda _checked=False, step=delta: self.jog_requested.emit(spec.id, step))
            row.addWidget(button)
            self.jog_buttons.append(button)
        return cell

    def bind(self, controller) -> None:
        self.target_requested.connect(controller.request_move)
        self.jog_requested.connect(controller.request_jog)
        controller.position_changed.connect(self._on_position_changed)

    def set_busy(self, busy: bool) -> None:
        self.slider.setEnabled(not busy)
        for button in self.jog_buttons:
            button.setEnabled(not busy)

    def set_position(self, value: float, source: str = "poll") -> None:
        """Show a new position; the slider follows unless the update came from the slider itself."""
        self.pos_label.setText(self.spec.format(value))
        if source in self.SELF_SOURCES or self.slider.isSliderDown():
            return
        tick = self.spec.to_tick(value)
        if tick != self.slider.value():
            self.slider.blockSignals(True)
            self.slider.setValue(tick)
            self.slider.blockSignals(False)

    def _on_slider_changed(self, tick: int) -> None:
        self.target_requested.emit(self.spec.id, self.spec.from_tick(tick))

    def _on_position_changed(self, axis_id: str, value: float, source: str) -> None:
        if axis_id == self.spec.id:
            self.set_position(value, source)


def jog_cell_width(layout_cfg: dict) -> int:
    count = len(JOG_LAYOUT)
    return count * layout_cfg["jog_button_width"] + (count - 1) * layout_cfg["jog_button_spacing"]


def axis_caption_row(settings: su.Settings) -> QWidget:
    """The 'Slide' and 'Jog' captions, aligned under the columns of the axis rows."""
    layout_cfg = settings.get("gui.layout")
    row = QWidget()
    row.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(layout_cfg["axis_cell_spacing"])
    slide = QLabel("Slide")
    slide.setObjectName("Caption")
    slide.setAlignment(Qt.AlignmentFlag.AlignCenter)
    jog = QLabel("Jog")
    jog.setObjectName("Caption")
    jog.setAlignment(Qt.AlignmentFlag.AlignCenter)
    jog.setFixedWidth(jog_cell_width(layout_cfg))
    layout.addWidget(slide, 1)
    layout.addSpacing(layout_cfg["readout_column_width"])
    layout.addWidget(jog)
    return row


class CameraView(ControlFeature):
    """Live camera display (pyqtgraph). Black until the camera placeholder produces real frames."""

    def __init__(self, settings: su.Settings, parent: QWidget | None = None):
        super().__init__(parent)
        cfg = settings.get("gui.camera")
        width, height = cfg["placeholder_size"]
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        frame = QFrame()
        frame.setObjectName("CameraFrame")
        inner = QVBoxLayout(frame)
        inner.setContentsMargins(3, 3, 3, 3)

        self.graphics = pg.GraphicsView(background=settings.color("camera_background"))
        self.graphics.setFrameShape(QFrame.Shape.NoFrame)
        self.viewbox = pg.ViewBox(lockAspect=True, enableMouse=False, enableMenu=False, invertY=True)
        self.graphics.setCentralItem(self.viewbox)
        self.image_item = pg.ImageItem(axisOrder="row-major")
        self.viewbox.addItem(self.image_item)
        self.caption_item = None
        if cfg["show_caption"]:
            self.caption_item = pg.TextItem(cfg["caption"], color=role_color(settings, "text_muted"), anchor=(0, 0))
            self.viewbox.addItem(self.caption_item)
        inner.addWidget(self.graphics)
        outer.addWidget(frame)

        self._last_frame = None
        self._shape: tuple[int, int] | None = None
        self.update_frame(np.zeros((height, width), dtype=np.uint8))

    def bind(self, controller) -> None:
        controller.frame_ready.connect(self.update_frame)

    def update_frame(self, frame) -> None:
        if frame is None or frame is self._last_frame:
            return
        self._last_frame = frame
        self.image_item.setImage(frame, autoLevels=False, levels=(0, 255))
        if frame.shape[:2] != self._shape:
            self._shape = frame.shape[:2]
            height, width = self._shape
            self.viewbox.setRange(xRange=(0, width), yRange=(0, height), padding=0)
            if self.caption_item is not None:
                self.caption_item.setPos(width * 0.015, height * 0.02)
