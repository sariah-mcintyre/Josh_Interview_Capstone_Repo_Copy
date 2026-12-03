"""Log tab: history of saved tests (with month drop-down) and a live / historical log viewer.

The viewer shows the log as a table - one column per field, one row per entry, rows with a command or
event tinted - while the log file itself stays plain CSV (see app_utils.py). The Input column is as wide as
its longest text, so when that is wider than the table a scroll bar along the bottom scrolls it sideways.
Kept cheap: the table only parses the rows it actually draws and paints its cells directly (Qt's general
cell painter takes about twice as long), new live rows are added in batches (at most every BATCH_MS, the
log's default sample period), the Input column's width comes from the rows that have an input (commands and
events - a sample row is skipped without parsing it), and the live table keeps filling while a saved log is
open, so going back to the current log is instant.
"""
import csv
import math
import re

from PyQt6.QtCore import QAbstractTableModel, QEvent, QModelIndex, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QFont, QFontMetrics, QFontMetricsF
from PyQt6.QtWidgets import (QAbstractItemView, QFrame, QHeaderView, QPushButton, QStyle, QStyledItemDelegate,
                             QTableView, QVBoxLayout)

from app_utils import (BLACK, CYAN, FONT_FAMILIES, GREY, LIGHT_BLUE, LOG_COLUMNS, NAVY, WHITE, ElidedLabel,
                       HistoryPanel, ImageLabel, ScaledCanvas, fmt_date, fmt_optimized, fmt_pos_summary, fmt_power,
                       fmt_time12, load_pixmap, read_log_file, set_prop)

COLUMNS = LOG_COLUMNS.split(",")  # Time, X (um), Y (um), Z (um), Tip (uDeg), Tilt (uDeg), Power (mW), Input
INPUT = len(COLUMNS) - 1
# The widest value each column must fit; the Input column gets the rest of the width.
WIDEST = ("2026-12-31 23:59:59.999", "-4000.000", "-4000.000", "-4000.000", "-10000000.0", "-10000000.0",
          "00.000000")
BATCH_MS = 250
# Lines written before the logs became CSV: "<time> | POS X=.. Y=.. Z=.. um | TIP=.. TILT=.. uDeg | INPUT=.."
OLD_LINE = re.compile(r"(\S+ \S+) \| POS X=(\S+) Y=(\S+) Z=(\S+) um \| TIP=(\S+) TILT=(\S+) uDeg \| INPUT=(.*)")
OLD_NO_INPUT = "INPUT=—"  # how an older sample row (no input) ends; a CSV sample row ends with ','
ALIGN_TEXT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
ALIGN_NUMBER = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
TABLE_STYLE = f"""
    QTableView {{ background: {WHITE}; color: {BLACK}; border: none; gridline-color: {GREY};
        selection-background-color: {CYAN}; selection-color: {BLACK}; }}
    QHeaderView::section {{ background: {GREY}; color: {BLACK}; border: none; border-right: 1px solid {WHITE};
        border-bottom: 2px solid {NAVY}; padding: 0px 4px; }}
"""


def parse_row(line):
    """One log line as the table's fields: CSV rows, the older ' | ' lines, or anything else as text."""
    if " | POS " in line:
        old = OLD_LINE.fullmatch(line)
        if old:
            t, x, y, z, tip, tilt, text = old.groups()
            return [t, x, y, z, tip, tilt, "", "" if text == "—" else text]
    row = line.split(",") if '"' not in line else next(csv.reader([line]), [])  # (only quotes need the reader)
    return row if len(row) == len(COLUMNS) else [""] * INPUT + [line]


class LogTableModel(QAbstractTableModel):
    """The rows of one log. Keeps the raw lines; a row is parsed the first time it is drawn."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lines = []
        self._rows = {}  # row number -> parsed fields, for the rows that have been drawn
        self._event_brush = QBrush(QColor(LIGHT_BLUE))
        self.inputs = []  # the Input texts (rows that have one), which size the Input column

    @staticmethod
    def _keep(lines):
        return [line for line in lines if line and line != LOG_COLUMNS]  # the names are the table header

    @staticmethod
    def _input_texts(kept):
        """The Input text of each kept line that has one (commands and events - a small share of a log).
        Sample rows are skipped by their last character, without being parsed (a CSV Input text with a comma
        in it is quoted)."""
        candidates = [line for line in kept if line[-1] != "," and line[-7:] != OLD_NO_INPUT]
        return [text for text in (parse_row(line)[INPUT] for line in candidates) if text]

    def set_lines(self, lines):
        self.beginResetModel()
        self._lines = self._keep(lines)
        self._rows = {}
        self.inputs = self._input_texts(self._lines)  # (a new list, so the view measures it again)
        self.endResetModel()

    def append_lines(self, lines):
        lines = self._keep(lines)
        if lines:
            first = len(self._lines)
            self.beginInsertRows(QModelIndex(), first, first + len(lines) - 1)
            self._lines.extend(lines)
            self.inputs.extend(self._input_texts(lines))
            self.endInsertRows()

    def row_fields(self, i):
        row = self._rows.get(i)
        if row is None:
            row = self._rows[i] = parse_row(self._lines[i])
        return row

    # -- QAbstractTableModel -------------------------------------------------------------------
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._lines)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        # (the cells are drawn by LogCellDelegate; this serves tooltips, copying and accessibility)
        if role == Qt.ItemDataRole.DisplayRole:
            return self.row_fields(index.row())[index.column()]
        if role == Qt.ItemDataRole.BackgroundRole:  # rows where something happened stand out
            return self._event_brush if self.row_fields(index.row())[INPUT] else None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return ALIGN_NUMBER if 0 < index.column() < INPUT else ALIGN_TEXT
        if role == Qt.ItemDataRole.ToolTipRole and index.column() == INPUT:
            return self.row_fields(index.row())[INPUT] or None  # the whole text when the cell cuts it short
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return COLUMNS[section]
            if role == Qt.ItemDataRole.TextAlignmentRole and section == INPUT:
                return ALIGN_TEXT  # Input can be wider than the table: its name stays at the left, in view
        return None


class LogCellDelegate(QStyledItemDelegate):
    """Paints a log cell directly: tint for command / event rows, cyan when selected, numbers right-aligned,
    Input text cut short with '...' only if its column is ever narrower than the text."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._event = QColor(LIGHT_BLUE)
        self._selected = QColor(CYAN)
        self._text = QColor(BLACK)
        self._metrics = None
        self._pad = 6

    def set_font(self, font, pad):
        self._metrics = QFontMetrics(font)
        self._pad = pad

    def paint(self, painter, option, index):
        fields = index.model().row_fields(index.row())
        rect = option.rect
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(rect, self._selected)
        elif fields[INPUT]:
            painter.fillRect(rect, self._event)
        column = index.column()
        text = fields[column]
        if text:
            box = rect.adjusted(self._pad, 0, -self._pad, 0)
            if column == INPUT:
                metrics = self._metrics or QFontMetrics(option.font)
                text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, box.width())
            # The view's font is the one the columns were sized with; the style sheet can leave the
            # viewport (whose font the painter starts with) on an older size.
            painter.setFont(option.font)
            painter.setPen(self._text)
            painter.drawText(box, ALIGN_NUMBER if 0 < column < INPUT else ALIGN_TEXT, text)


class LogView(QFrame):
    """White log display: the log's metadata pinned at the top (it never scrolls away), a dotted line, then a
    table of the log rows, which scrolls sideways when an Input text is wider than the table."""

    GAP = " " * 10  # between the fields on one metadata line

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("box")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 8, 6, 6)
        layout.setSpacing(4)
        # Project / Operator, Date / Time / Start, Power / Optimized Power / POS, Notes - cut short with '...' if
        # too long (the same order as the log header and the History lines)
        self.meta = [ElidedLabel("", BLACK) for _ in range(4)]
        self.rule = QFrame()
        self.rule.setFixedHeight(4)
        self.rule.setStyleSheet(f"QFrame {{ border: none; border-top: 2px dotted {NAVY}; background: transparent; }}")
        self.table = QTableView()
        self.table.setStyleSheet(TABLE_STYLE)
        self.delegate = LogCellDelegate(self.table)
        self.table.setItemDelegate(self.delegate)
        rows = self.table.verticalHeader()
        rows.hide()
        rows.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)  # one row height: no measuring every row
        columns = self.table.horizontalHeader()
        columns.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        columns.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        columns.setHighlightSections(False)
        columns.setSectionsClickable(False)
        columns.sectionResized.connect(self._column_resized)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setTabKeyNavigation(False)  # Ctrl+Tab keeps switching tabs
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.setCornerButtonEnabled(False)
        # Sideways scrolling (by pixel: Input can be wider than the whole table); the bar shows only when needed
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.horizontalScrollBar().setObjectName("sideways")  # styled (other sideways bars stay hidden)
        self.table.viewport().installEventFilter(self)  # its width decides how much room Input has
        self._widths = []
        self._metrics = None  # of the cell font
        self._advances = {}  # character -> its width in the cell font
        self._input_pad = self._input_min = 0
        self._measured, self._measured_count = None, 0  # the shown log's Input texts, and how many are measured
        self._widest, self._widest_px = "", 0.0  # the widest of them, and its width
        for label in self.meta:
            layout.addWidget(label)
        layout.addSpacing(2)
        layout.addWidget(self.rule)
        layout.addWidget(self.table, 1)
        self.set_metadata({"Project": ""})

    def set_metadata(self, info, final=True):
        """Show a log's metadata. `info` maps the log-header keys (Project, Operator, Date, Time, Start, Notes,
        Final POS, Final Power, Optimized Power) to text; missing keys are left out (older logs lack some).
        `final` False is the current log, whose position and power are the values right now."""
        def line(*keys):
            return self.GAP.join(f"{label}:  {info[key]}" for key, label in keys if info.get(key) is not None)
        pos, power = ("Final POS", "Final Power") if final else ("Current POS", "Current Power")
        notes = info.get("Notes", "")  # line breaks are stored as \n
        texts = [line(("Project", "Project"), ("Operator", "Operator")),
                 line(("Date", "Date"), ("Time", "Time"), ("Start", "Start")),
                 line(("Final Power", power), ("Optimized Power", "Optimized Power"), ("Final POS", pos)),
                 "Notes:  " + notes.replace("\\n", "  /  ")]
        for label, text in zip(self.meta, texts):
            if label.text() != text:
                label.setText(text)
        self.meta[3].setToolTip(notes.replace("\\n", "\n"))  # the whole notes when the line cuts them short

    def show_model(self, model):
        """Show one log (the live one or a saved one) with its newest rows in view, scrolled to the left."""
        shown = self.table.model()
        if shown is not model:
            if shown is not None:
                shown.rowsInserted.disconnect(self._fit_input)
            old = self.table.selectionModel()
            self.table.setModel(model)
            if old is not None:
                old.deleteLater()  # a view does not delete the selection model it replaces
            model.rowsInserted.connect(self._fit_input)  # a new row's Input may be the longest yet
            self._apply_widths()  # a new model resets the column widths
        self._fit_input()
        self.table.horizontalScrollBar().setValue(0)
        self.table.scrollToBottom()

    def _apply_widths(self):
        header = self.table.horizontalHeader()
        if header.count() > INPUT:
            header.setSectionResizeMode(INPUT, QHeaderView.ResizeMode.Fixed)  # sized by _fit_input, not dragged
        for column, width in enumerate(self._widths):
            self.table.setColumnWidth(column, width)

    def _text_width(self, text):
        """`text`'s width in the cell font, added up from its characters' widths: about 1 us, where measuring
        the whole text takes about 30 us (kerning only makes the real text a touch narrower)."""
        advances = self._advances
        try:
            return sum(map(advances.__getitem__, text))
        except KeyError:  # characters not seen yet in this font
            for char in set(text).difference(advances):
                advances[char] = self._metrics.horizontalAdvance(char)
            return sum(map(advances.__getitem__, text))

    def _fit_input(self, *_):
        """Input gets the rest of the table's width - or more when one of its texts is longer, which brings up
        the scroll bar along the bottom. Only texts not measured yet are measured."""
        model = self.table.model()
        if model is None or self._metrics is None:
            return
        inputs = model.inputs
        if self._measured is not inputs:  # another log, or this one reloaded
            self._measured, self._measured_count, self._widest, self._widest_px = inputs, 0, "", 0.0
        if len(inputs) > self._measured_count:
            for text in set(inputs[self._measured_count:]):  # (repeated commands are measured once)
                width = self._text_width(text)
                if width > self._widest_px:
                    self._widest, self._widest_px = text, width
            self._measured_count = len(inputs)
        header = self.table.horizontalHeader()
        rest = self.table.viewport().width() - sum(map(header.sectionSize, range(INPUT)))
        width = max(rest, self._input_min, math.ceil(self._widest_px) + self._input_pad if self._widest else 0)
        if header.count() > INPUT and header.sectionSize(INPUT) != width:
            header.resizeSection(INPUT, width)

    def _column_resized(self, column, _old, _new):
        if column != INPUT:
            self._fit_input()  # a column dragged wider or narrower: Input takes up the difference

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and watched is self.table.viewport():
            self._fit_input()  # the window, or the up / down scroll bar coming or going
        return False

    def apply_scale(self, s):
        title = QFont()
        title.setFamilies(FONT_FAMILIES)
        title.setBold(True)
        title.setPixelSize(max(7, round(20 * s)))
        details = QFont(title)
        details.setBold(False)
        details.setPixelSize(max(7, round(18 * s)))
        for i, label in enumerate(self.meta):
            label.setFont(title if i == 0 else details)
            label.setFixedHeight(QFontMetrics(label.font()).height() + 2)
        cells = QFont(title)
        cells.setBold(False)
        cells.setPixelSize(max(7, round(17 * s)))
        names = QFont(cells)
        names.setBold(True)
        self.table.setFont(cells)
        self.table.horizontalHeader().setFont(names)
        cell_pad = max(2, round(6 * s))
        self.delegate.set_font(cells, cell_pad)
        cell_metrics, name_metrics = QFontMetrics(cells), QFontMetrics(names)
        pad = round(20 * s)
        self._widths = [max(cell_metrics.horizontalAdvance(value), name_metrics.horizontalAdvance(name)) + pad
                        for name, value in zip(COLUMNS, WIDEST)]
        # Input: its widest text (only that one is measured again in the new font size), the cell's padding on
        # both sides, the grid line and a little room at the end
        self._metrics, self._advances = QFontMetricsF(cells), {}
        self._widest_px = self._text_width(self._widest) if self._widest else 0.0
        self._input_pad = 2 * cell_pad + 1 + round(12 * s)
        self._input_min = name_metrics.horizontalAdvance(COLUMNS[INPUT]) + pad
        self.table.horizontalScrollBar().setSingleStep(max(4, round(40 * s)))  # per arrow click
        self._apply_widths()
        self._fit_input()
        self.table.verticalHeader().setDefaultSectionSize(cell_metrics.height() + round(10 * s))
        self.table.horizontalHeader().setFixedHeight(name_metrics.height() + round(14 * s))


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

        # The live table fills from the log as it is written, even while a saved log is being shown.
        self.live_model = LogTableModel(self)
        self.saved_model = LogTableModel(self)
        self.live_model.append_lines(controller.log.lines())
        self._pending = []
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.timeout.connect(self._flush)
        self._follow = True  # keep the newest row in view until the viewer scrolls up to read
        self.view.table.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.view.table.verticalScrollBar().rangeChanged.connect(self._range_changed)

        controller.log.lineAdded.connect(self._on_line)
        for signal in (controller.projectNameChanged, controller.operatorChanged, controller.notesChanged,
                       controller.sessionStarted):
            signal.connect(self._live_metadata_changed)
        self.show_current_log()

    # -- slots (bound methods, so cross-thread signals are delivered on the GUI thread) -------
    def _on_line(self, line):
        self._pending.append(line)
        if not self._flush_timer.isActive():
            self._flush_timer.start(BATCH_MS)

    def _flush(self):
        lines, self._pending = self._pending, []
        self.live_model.append_lines(lines)
        if self.live and self._follow:
            self.view.table.scrollToBottom()
        if self.live and self.isVisible():
            self._live_metadata_changed()  # current position / power, refreshed with the rows

    def _scrolled(self, value):
        self._follow = value >= self.view.table.verticalScrollBar().maximum()

    def _range_changed(self, *_):
        if self._follow:  # e.g. the sideways scroll bar came up over the last row: keep the newest row in view
            self.view.table.scrollToBottom()

    def _live_metadata(self):
        """The current log's metadata as it would be written if the test were saved now."""
        controller = self.controller
        start = controller.log.start_time  # None until Begin
        values = controller.state.log_values()
        return {"Project": controller.project_name, "Operator": controller.operator_name,
                "Date": fmt_date(start) if start else "-", "Time": fmt_time12(start) if start else "-",
                "Start": start.strftime("%Y-%m-%d %H:%M:%S") if start else "-",
                "Notes": controller.notes_text.replace("\r", "").replace("\n", "\\n"),
                "Final POS": fmt_pos_summary(values), "Final Power": fmt_power(values[5]),
                "Optimized Power": fmt_optimized(controller.optimized_power_mw)}

    def _live_metadata_changed(self, *_):
        if self.live:
            self.view.set_metadata(self._live_metadata(), final=False)

    def show_current_log(self):
        self.live = True
        set_prop(self.current_button, "cyan", True)
        self.history.clear_selection()
        self._live_metadata_changed()
        self._follow = True
        self.view.show_model(self.live_model)

    def show_saved_log(self, path):
        self.live = False
        set_prop(self.current_button, "cyan", False)
        header, body = read_log_file(path)
        self.view.set_metadata(header)
        self._follow = True
        self.saved_model.set_lines(body)
        self.view.show_model(self.saved_model)

    def on_show(self):
        self.history.refresh()
        self._live_metadata_changed()
        if self.live and self._follow:
            self.view.table.scrollToBottom()
