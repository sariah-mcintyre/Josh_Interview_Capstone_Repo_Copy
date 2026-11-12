"""Project Start tab: logos, title, history of past tests, project and operator names, notes and the
Begin button."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton

from app_utils import BLACK, FONT_FAMILIES, HistoryPanel, ImageLabel, NotesEdit, ScaledCanvas, load_pixmap, make_label


class NameBox(QFrame):
    """White box showing '<caption>  <name>' (e.g. 'Project:'); click the name to edit it."""

    def __init__(self, caption, text, on_change, parent=None):
        super().__init__(parent)
        self.setObjectName("box")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        self.caption = make_label(caption)
        self.edit = QLineEdit(text)
        self.edit.setStyleSheet("background: transparent; border: none; color: #000000; placeholder-text-color: #000000;")
        self.edit.setPlaceholderText("...type name here...")
        self.edit.setMaxLength(60)
        self.edit.textChanged.connect(self._fit)
        self.edit.textChanged.connect(on_change)
        layout.addStretch(1)
        layout.addWidget(self.caption)
        layout.addWidget(self.edit)
        layout.addStretch(1)
        self._fit()

    def _fit(self):
        text = self.edit.text() or self.edit.placeholderText()
        self.edit.setFixedWidth(self.edit.fontMetrics().horizontalAdvance(text) + 14)

    def apply_scale(self, s):
        font = QFont()
        font.setFamilies(FONT_FAMILIES)
        font.setPixelSize(max(7, round(25 * s)))
        font.setBold(True)
        self.caption.setFont(font)
        self.edit.setFont(font)
        self._fit()


class ProjectStartTab(ScaledCanvas):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller

        self.place(ImageLabel(load_pixmap("LANL.png")), 492, 190, 659, 149)
        self.place(ImageLabel(load_pixmap("BYU.png")), 1164, 184, 277, 159)

        self.title = QLabel("MicroPDV Auto Alignment")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setStyleSheet(f"color: {BLACK}; background: transparent;")
        self.place(self.title, 30, 364, 1880, 170, font_px=130, bold=True)

        self.history = HistoryPanel(controller.settings, selectable=False, top_pad=2)
        self.place(self.history, 32, 565, 638, 447)

        self.project_box = NameBox("Project:", controller.project_name, controller.set_project_name)
        self.place(self.project_box, 715, 565, 570, 47)
        self.operator_box = NameBox("Operator:", controller.operator_name, controller.set_operator_name)
        self.place(self.operator_box, 715, 624, 570, 47)

        self.begin_button = QPushButton("Begin")
        self.begin_button.setObjectName("action")
        self.begin_button.setProperty("primary", True)
        self.begin_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.begin_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.begin_button.clicked.connect(controller.begin_or_continue)
        self.place(self.begin_button, 706, 785, 588, 227, font_px=36, bold=True)

        self.notes = NotesEdit(controller)
        self.place(self.notes, 1330, 565, 638, 453, font_px=21, bold=True)

        controller.sessionStarted.connect(lambda: self.begin_button.setText("Continue"))

    def on_rescale(self):
        # Make the title span the same fraction of the window width as in the PDF (1624 / 2000).
        font = self.title.font()
        font.setPixelSize(100)
        width_at_100 = QFontMetrics(font).horizontalAdvance(self.title.text())
        if width_at_100:
            font.setPixelSize(max(10, int(100 * 1624 * self.sx / width_at_100)))
            self.title.setFont(font)

    def on_show(self):
        self.history.refresh()
