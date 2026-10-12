"""GUI_utils.py (gu) - reusable visual building blocks and styling helpers for GUI.py.

Everything visual (colors, fonts, sizes, button roles, logos) is read from settings.json,
so changing the look of the application never requires touching code.

Design note: the widgets here are plain Qt/pyqtgraph subclasses. A separate abstract
base class for "controls" was deliberately not added because the controls share no
behaviour beyond what Qt already provides; which controls exist is decided by the
"gui.controls" section of settings.json (enabled / disabled).
"""
from __future__ import annotations

import os
import sys
from string import Template

# pyqtgraph must bind to the same Qt library as the rest of the GUI, so PySide6 is
# imported first and pyqtgraph is told explicitly which binding to use.
os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"

import PySide6  # noqa: E402,F401
import pyqtgraph as pg  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QStyle,
    QStyleOptionButton, QVBoxLayout, QWidget,
)

if pg.Qt.QT_LIB != "PySide6":
    raise RuntimeError(f"pyqtgraph is using {pg.Qt.QT_LIB} instead of PySide6")


# --------------------------------------------------------------------------- styling
_STYLESHEET = Template("""
QWidget#Screen { background-color: $background; }
QWidget { color: $text; font-family: $font_ui; font-size: ${font_base}px; }
QToolTip { background-color: $tooltip_background; color: $tooltip_text; border: 1px solid $border; padding: 4px 8px; }

QFrame#ScreenFrame { background: transparent; border: ${border_width}px solid $border; border-radius: ${border_radius_large}px; }

QLabel { background: transparent; border: none; }
QLabel#Title { font-size: ${font_title}px; font-weight: 700; }
QLabel#Subtitle { font-size: ${font_subtitle}px; color: $text_secondary; }
QLabel#Caption { font-size: ${font_caption}px; font-weight: 600; color: $text_secondary; }
QLabel#AxisLabel { font-size: ${font_axis_label}px; font-weight: 700; }
QLabel#CurPos { font-family: $font_mono; font-size: ${font_readout}px; background-color: $inset;
                border: 1px solid $border; border-radius: 4px; padding: 3px 6px; }
QLabel#StatusText { font-family: $font_mono; font-size: ${font_status}px; color: $text_secondary; }
QLabel#InfoMessage { font-size: ${font_message}px; font-weight: 600; }

QFrame#CameraPanel { background-color: $camera_background; border: ${border_width}px solid $border;
                     border-radius: ${border_radius}px; }
QFrame#HoverFrame { background: transparent; border: 1px solid $border_subtle; border-radius: ${border_radius}px; }
QFrame#HoverFrame[hovered="true"] { background-color: $hover_highlight; border: 1px solid $hover_highlight_border; }

QSlider { background: transparent; min-height: ${slider_box}px; }
QSlider::groove:horizontal { height: ${slider_groove}px; background-color: $inset; border: 1px solid $border;
                             border-radius: ${slider_groove_radius}px; }
QSlider::handle:horizontal { background-color: $slider_handle_fill; border: ${border_width}px solid $border;
                             width: ${slider_handle}px; height: ${slider_handle}px;
                             margin: ${slider_handle_margin}px 0; border-radius: ${slider_handle_radius}px; }
QSlider::handle:horizontal:hover { background-color: $slider_handle_hover; }
QSlider::handle:horizontal:pressed { background-color: $slider_handle_pressed; }
QSlider::groove:horizontal:disabled { border-color: $text_disabled; }
QSlider::handle:horizontal:disabled { background-color: $text_disabled; border-color: $text_disabled; }

QPushButton { background-color: $background; color: $text; border: ${border_width}px solid $border;
              border-radius: ${border_radius}px; padding: 6px 18px; font-size: ${font_button_normal}px;
              font-weight: 600; outline: none; }
QPushButton[sizeClass="medium"] { font-size: ${font_button_medium}px; font-weight: 700; }
QPushButton[sizeClass="large"] { font-size: ${font_button_large}px; font-weight: 700; }
$button_role_rules
QPushButton[role]:disabled { background-color: $inset; color: $text_disabled; border-color: $text_disabled; }

QCheckBox { spacing: 12px; font-size: ${font_button_normal}px; font-weight: 600; background: transparent; }
QCheckBox::indicator { width: ${checkbox_indicator}px; height: ${checkbox_indicator}px;
                       border: ${border_width}px solid $border; border-radius: 5px; background-color: $checkbox_fill; }
QCheckBox::indicator:hover { border-color: $border_hover; }
QCheckBox::indicator:checked { background-color: $checkbox_checked; }
""")


def _font_stack(names: list[str]) -> str:
    return ", ".join(f'"{name}"' for name in names)


def _button_role_rules(settings) -> str:
    rules = []
    for role, spec in settings.get("visuals.colors.button_roles").items():
        c = {key: settings.color(value) for key, value in spec.items()}
        rules.append(
            f'QPushButton[role="{role}"] {{ background-color: {c["fill"]}; color: {c["text"]}; border-color: {c["border"]}; }}\n'
            f'QPushButton[role="{role}"]:hover {{ background-color: {c["hover_fill"]}; color: {c["hover_text"]}; border-color: {c["hover_border"]}; }}\n'
            f'QPushButton[role="{role}"]:pressed {{ background-color: {c["pressed_fill"]}; color: {c["pressed_text"]}; }}'
        )
    return "\n".join(rules)


def build_stylesheet(settings) -> str:
    """Create the application style sheet from the visuals section of settings.json."""
    sizes = settings.get("visuals.sizes")
    groove_box = sizes["slider_groove"] + 2  # groove plus its 1px border on both sides
    handle_box = sizes["slider_handle"] + 2 * sizes["border_width"]
    mapping = {role: settings.color(role) for role in settings.get("visuals.colors.roles")}
    mapping.update(sizes)
    mapping.update(
        font_ui=_font_stack(settings.get("visuals.fonts.ui")),
        font_mono=_font_stack(settings.get("visuals.fonts.mono")),
        slider_box=handle_box,
        slider_groove_radius=groove_box // 2,
        slider_handle_radius=sizes["slider_handle"] // 2,  # Qt ignores a radius larger than half the content box
        slider_handle_margin=-((handle_box - groove_box) // 2),
        button_role_rules=_button_role_rules(settings),
    )
    return _STYLESHEET.substitute(mapping)


def create_application(settings) -> QApplication:
    """Create (or reuse) the QApplication with the project style and icon."""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(settings.get("app.name"))
    app.setStyle("Fusion")  # a neutral base so the style sheet looks the same on every platform
    app.setStyleSheet(build_stylesheet(settings))
    app.setWindowIcon(QIcon(app_icon_pixmap(settings)))
    return app


# --------------------------------------------------------------------------- logos and icons
def make_placeholder_logo(settings, lines: list[str], width: int, height: int) -> QPixmap:
    """Draw a simple text badge used whenever a real logo file is missing."""
    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

    border = max(2, height // 40)
    inset = border / 2
    fill = QColor(settings.color("hover_highlight"))
    fill.setAlpha(90)
    painter.setBrush(fill)
    painter.setPen(QPen(QColor(settings.color("border")), border))
    painter.drawRoundedRect(QRectF(inset, inset, width - border, height - border), height * 0.14, height * 0.14)

    font = QFont()
    font.setFamilies(settings.get("visuals.fonts.ui"))
    font.setBold(True)
    size = int(height / (len(lines) + 1.4))
    longest = max(lines, key=len)
    font.setPixelSize(size)
    while size > 6 and QFontMetrics(font).horizontalAdvance(longest) > width * 0.84:
        size -= 2
        font.setPixelSize(size)
    painter.setFont(font)
    painter.setPen(QColor(settings.color("text")))
    painter.drawText(QRectF(0, 0, width, height), Qt.AlignmentFlag.AlignCenter, "\n".join(lines))
    painter.end()
    return pixmap


def _load_or_placeholder(settings, filename: str, lines: list[str], size: list[int]) -> QPixmap:
    pixmap = QPixmap(str(settings.visual_path(filename)))
    if pixmap.isNull():
        pixmap = make_placeholder_logo(settings, lines, size[0], size[1])
    return pixmap


def logo_pixmap(settings, key: str, height: int) -> QPixmap:
    """Load a logo from GUI Visuals (placeholder badge if missing), scaled to `height` pixels."""
    spec = settings.get(f"visuals.logos.{key}")
    pixmap = _load_or_placeholder(settings, spec["file"], spec["placeholder_text"], spec["placeholder_size"])
    screen = QGuiApplication.primaryScreen()
    ratio = max(1.0, screen.devicePixelRatio()) if screen else 1.0
    scaled = pixmap.scaledToHeight(int(height * ratio), Qt.TransformationMode.SmoothTransformation)
    scaled.setDevicePixelRatio(ratio)
    return scaled


def app_icon_pixmap(settings) -> QPixmap:
    spec = settings.get("visuals.app_icon_placeholder")
    return _load_or_placeholder(settings, settings.get("visuals.app_icon"), spec["text"], spec["size"])


def make_logo_label(settings, key: str, height: int) -> QLabel:
    label = QLabel()
    label.setPixmap(logo_pixmap(settings, key, height))
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setObjectName(f"Logo_{key}")
    return label


# --------------------------------------------------------------------------- generic widgets
class Screen(QWidget):
    """Top-level window: navy background with an accent-colored border around the content."""

    def __init__(self, settings, spec: dict):
        super().__init__()
        sizes = settings.get("visuals.sizes")
        self.setObjectName("Screen")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowTitle(spec["title"])
        self.resize(spec["width"], spec["height"])
        self.setMinimumSize(spec["min_width"], spec["min_height"])

        outer = QVBoxLayout(self)
        outer.setContentsMargins(*[sizes["screen_margin"]] * 4)
        self.frame = QFrame()
        self.frame.setObjectName("ScreenFrame")
        outer.addWidget(self.frame)
        self.body = QVBoxLayout(self.frame)
        self.body.setContentsMargins(*[sizes["frame_padding"]] * 4)
        self.body.setSpacing(sizes["spacing"])


def center_on(widget: QWidget, anchor: QWidget) -> None:
    frame = widget.frameGeometry()
    frame.moveCenter(anchor.frameGeometry().center())
    widget.move(frame.topLeft())


def make_button(settings, name: str) -> QPushButton | None:
    """Build the button described by gui.controls.<name>, or None when it is disabled."""
    if not settings.control_enabled(name):
        return None
    spec = settings.control(name)
    sizes = settings.get("visuals.sizes")
    size_class = spec.get("size_class", "normal")
    button = QPushButton(spec["text"])
    button.setObjectName(name)
    button.setProperty("role", spec.get("role", "neutral"))
    button.setProperty("sizeClass", size_class)
    button.setToolTip(spec.get("tooltip", ""))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setMinimumHeight(sizes[f"button_height_{size_class}"])
    if "min_width" in spec:
        button.setMinimumWidth(spec["min_width"])
    if size_class == "large":
        button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
    return button


class AccentCheckBox(QCheckBox):
    """Check box with a drawn check mark (style sheets cannot draw one without an image file)."""

    def __init__(self, text: str, mark_color: str, parent=None):
        super().__init__(text, parent)
        self._mark_color = QColor(mark_color)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.isChecked():
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        rect = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(self._mark_color, rect.width() * 0.13)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        painter.drawPolyline([QPointF(x + w * 0.25, y + h * 0.52), QPointF(x + w * 0.43, y + h * 0.70),
                              QPointF(x + w * 0.76, y + h * 0.30)])


def make_checkbox(settings, name: str) -> AccentCheckBox | None:
    if not settings.control_enabled(name):
        return None
    spec = settings.control(name)
    checkbox = AccentCheckBox(spec["text"], settings.color("check_mark"))
    checkbox.setObjectName(name)
    checkbox.setToolTip(spec.get("tooltip", ""))
    return checkbox


def set_checked_silently(checkbox: QCheckBox | None, checked: bool) -> None:
    """Change a check box without emitting toggled (used to keep two check boxes in sync)."""
    if checkbox is not None:
        checkbox.blockSignals(True)
        checkbox.setChecked(checked)
        checkbox.blockSignals(False)
        checkbox.update()


def make_caption(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Caption")
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


# --------------------------------------------------------------------------- axis controls
class HoverFrame(QFrame):
    """Frame whose whole area is highlighted (via the style sheet) while the mouse is over it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("HoverFrame")
        self.setProperty("hovered", False)

    @property
    def hovered(self) -> bool:
        return bool(self.property("hovered"))

    def enterEvent(self, event) -> None:
        self._set_hovered(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._set_hovered(False)
        super().leaveEvent(event)

    def _set_hovered(self, hovered: bool) -> None:
        if self.hovered == hovered:
            return
        self.setProperty("hovered", hovered)
        self.style().unpolish(self)
        self.style().polish(self)


class AxisSlider(HoverFrame):
    """Slider for one axis inside a hover-highlighted frame.

    previewed(axis_id, value): while dragging (live readout)
    committed(axis_id, value): when released, or shortly after a keyboard / wheel change
    """

    previewed = Signal(str, float)
    committed = Signal(str, float)

    def __init__(self, axis: dict, commit_delay_ms: int, height: int, parent=None):
        super().__init__(parent)
        self.axis_id = axis["id"]
        self._minimum = float(axis["min"])
        self._step = float(axis["slider_step"])
        ticks = round((float(axis["max"]) - self._minimum) / self._step)
        self._syncing = False
        self._last_tick = 0

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, ticks)
        self.slider.setPageStep(max(1, ticks // 20))
        self.slider.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 16, 0)
        layout.addWidget(self.slider)
        self.setMinimumHeight(height)

        self._commit_timer = QTimer(self)
        self._commit_timer.setSingleShot(True)
        self._commit_timer.setInterval(commit_delay_ms)
        self._commit_timer.timeout.connect(self._commit)
        self.slider.valueChanged.connect(self._on_value_changed)
        self.slider.sliderReleased.connect(self._commit)
        self.set_value(float(axis.get("start", 0.0)))

    @property
    def value(self) -> float:
        return self._minimum + self.slider.value() * self._step

    @property
    def is_dragging(self) -> bool:
        return self.slider.isSliderDown()

    def set_value(self, value: float) -> None:
        """Move the handle without emitting previewed / committed."""
        tick = min(max(round((value - self._minimum) / self._step), 0), self.slider.maximum())
        self._syncing = True
        self.slider.setValue(tick)
        self._syncing = False
        self._last_tick = tick

    def _on_value_changed(self, _tick: int) -> None:
        if self._syncing:
            return
        self.previewed.emit(self.axis_id, self.value)
        if not self.slider.isSliderDown():
            self._commit_timer.start()

    def _commit(self) -> None:
        self._commit_timer.stop()
        tick = self.slider.value()
        if tick == self._last_tick:
            return
        self._last_tick = tick
        self.committed.emit(self.axis_id, self.value)


class AxisReadout(QWidget):
    """Axis name with its cur_pos value box underneath."""

    def __init__(self, axis: dict, width: int, parent=None):
        super().__init__(parent)
        self._decimals = axis["decimals"]
        self._unit_symbol = axis["unit_symbol"]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.name_label = QLabel(axis["label"])
        self.name_label.setObjectName("AxisLabel")
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.value_label = QLabel()
        self.value_label.setObjectName("CurPos")
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.name_label)
        layout.addWidget(self.value_label)
        self.setFixedWidth(width)
        self.set_value(float(axis.get("start", 0.0)))

    def set_value(self, value: float) -> None:
        value = round(value, self._decimals) + 0.0  # + 0.0 turns -0.0 into 0.0
        self.value_label.setText(f"{value:+.{self._decimals}f} {self._unit_symbol}")


class JogButton(QPushButton):
    """Square button with a painted single / double arrow that jogs one axis by a fixed amount."""

    jog_requested = Signal(str, float)

    _GLYPHS = {"left": (-1, 1), "double_left": (-1, 2), "right": (1, 1), "double_right": (1, 2)}

    def __init__(self, axis_id: str, delta: float, glyph: str, size: int, color: str, disabled_color: str,
                 tooltip: str = "", parent=None):
        super().__init__(parent)
        self.axis_id = axis_id
        self.delta = delta
        self._direction, self._count = self._GLYPHS[glyph]
        self._color = QColor(color)
        self._disabled_color = QColor(disabled_color)
        self.setProperty("role", "neutral")
        self.setFixedSize(size, size)
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda: self.jog_requested.emit(self.axis_id, self.delta))

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        unit = min(self.width(), self.height())
        tri_w, tri_h = unit * 0.20, unit * 0.36
        total_w = tri_w * self._count
        left = (self.width() - total_w) / 2
        middle = self.height() / 2

        path = QPainterPath()
        for i in range(self._count):
            x0 = left + i * tri_w
            if self._direction < 0:
                points = [QPointF(x0 + tri_w, middle - tri_h / 2), QPointF(x0, middle), QPointF(x0 + tri_w, middle + tri_h / 2)]
            else:
                points = [QPointF(x0, middle - tri_h / 2), QPointF(x0 + tri_w, middle), QPointF(x0, middle + tri_h / 2)]
            path.moveTo(points[0])
            path.lineTo(points[1])
            path.lineTo(points[2])
            path.closeSubpath()

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color if self.isEnabled() else self._disabled_color)
        painter.drawPath(path)


# --------------------------------------------------------------------------- camera
class CameraView(pg.GraphicsLayoutWidget):
    """pyqtgraph image view that shows camera frames with the aspect ratio preserved."""

    def __init__(self, background: str, parent=None):
        super().__init__(parent)
        self.setBackground(background)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.ci.layout.setContentsMargins(0, 0, 0, 0)
        self._view = self.ci.addViewBox(lockAspect=True, enableMouse=False, enableMenu=False, invertY=True)
        self._view.setDefaultPadding(0.0)
        self._image = pg.ImageItem(axisOrder="row-major")
        self._view.addItem(self._image)
        self._frame_shape: tuple[int, int] | None = None

    def show_frame(self, frame) -> None:
        self._image.setImage(frame, autoLevels=False, levels=(0, 255))
        if frame.shape[:2] != self._frame_shape:
            self._frame_shape = frame.shape[:2]
            height, width = self._frame_shape
            self._view.setRange(xRange=(0, width), yRange=(0, height), padding=0)
