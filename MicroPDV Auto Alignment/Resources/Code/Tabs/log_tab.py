"""Log tab: history of saved tests (with month drop-down) and a live / historical log viewer."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QFrame, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from app_utils import (BLACK, FONT_FAMILIES, HEADER_RULE, HistoryPanel, ImageLabel, ScaledCanvas, load_pixmap,
                       read_log_file, set_prop)


class LogView(QFrame):
    """White log display. The 'Project: ...' title is pinned and never scrolls away."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("box")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 8, 6, 6)
        layout.setSpacing(0)
        self.header = QLabel()
        self.header.setStyleSheet(f"color: {BLACK}; background: transparent;")
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setStyleSheet("QPlainTextEdit { border: none; background: #FFFFFF; color: #000000; }")
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.text.setMaximumBlockCount(100_000)
        layout.addWidget(self.header)
        layout.addWidget(self.text, 1)
        self.set_header("", "")

    def set_header(self, project, operator=None):
        """Pinned title. `operator` None (logs saved before the Operator box existed) leaves it out."""
        title = f"Project:  {project}" + ("" if operator is None else f"          Operator:  {operator}")
        self.header.setText(f"{title}\n{HEADER_RULE}")

    def set_lines(self, lines):
        self.text.setPlainText("\n".join(lines))
        bar = self.text.verticalScrollBar()
        bar.setValue(bar.maximum())

    def append_line(self, line):
        self.text.appendPlainText(line)

    def apply_scale(self, s):
        font = QFont()
        font.setFamilies(FONT_FAMILIES)
        font.setBold(True)
        font.setPixelSize(max(7, round(20 * s)))
        self.header.setFont(font)
        font.setPixelSize(max(7, round(19.5 * s)))
        self.text.setFont(font)


class LogTab(ScaledCanvas):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.live = True

        self.current_button = QPushButton("Current Log")
        self.current_button.setObjectName("action")
        self.current_button.setProperty("cyan", True)
        self.current_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.current_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.current_button.clicked.connect(self.show_current_log)
        self.place(self.current_button, 25, 73, 645, 67, font_px=36, bold=True)

        self.place(ImageLabel(load_pixmap("LANL.png")), 1036, 72, 659, 149)
        self.place(ImageLabel(load_pixmap("BYU.png")), 1707, 66, 278, 158)

        self.history = HistoryPanel(controller.settings, selectable=True, top_pad=34)
        self.history.entrySelected.connect(self.show_saved_log)
        self.place(self.history, 33, 148, 637, 907)

        self.view = LogView()
        self.place(self.view, 683, 243, 1301, 812)

        controller.log.lineAdded.connect(self._on_line)
        controller.projectNameChanged.connect(self._on_names)
        controller.operatorChanged.connect(self._on_names)
        self.show_current_log()

    # -- slots (bound methods, so cross-thread signals are delivered on the GUI thread) -------
    def _on_line(self, line):
        if self.live:
            self.view.append_line(line)

    def _on_names(self, _name):
        if self.live:
            self.view.set_header(self.controller.project_name, self.controller.operator_name)

    def show_current_log(self):
        self.live = True
        set_prop(self.current_button, "cyan", True)
        self.history.clear_selection()
        self.view.set_header(self.controller.project_name, self.controller.operator_name)
        self.view.set_lines(self.controller.log.lines())

    def show_saved_log(self, path):
        self.live = False
        set_prop(self.current_button, "cyan", False)
        header, body = read_log_file(path)
        self.view.set_header(header.get("Project", ""), header.get("Operator"))
        self.view.set_lines(body)

    def on_show(self):
        self.history.refresh()
