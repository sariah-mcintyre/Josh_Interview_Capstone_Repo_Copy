"""Start screen: logos, project name, and Start / Settings / Quit buttons."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget


class StartScreen(QWidget):
    start_requested = Signal(str)   # project name
    settings_requested = Signal()
    quit_requested = Signal()

    def __init__(self, controller):
        super().__init__()
        settings = controller.settings

        logos = QHBoxLayout()
        logos.addWidget(self._logo(settings.resolve_path("paths.byu_logo"), "BYU Capstone logo"))
        logos.addStretch()
        logos.addWidget(self._logo(settings.resolve_path("paths.lanl_logo"), "LANL logo"))

        title = QLabel("MicroPDV Auto Alignment")
        title.setFont(QFont("Helvetica", 28, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)

        self.project_edit = QLineEdit(settings.get("project_name"))
        self.project_edit.setPlaceholderText("Project name")
        self.project_edit.setMaximumWidth(360)
        self.project_edit.returnPressed.connect(self._start)

        start = QPushButton("START")
        start.setMinimumHeight(60)
        start.setFont(QFont("Helvetica", 18, QFont.Bold))
        start.clicked.connect(self._start)
        settings_button = QPushButton("Settings")
        settings_button.clicked.connect(self.settings_requested)
        quit_button = QPushButton("Quit")
        quit_button.clicked.connect(self.quit_requested)

        center = QVBoxLayout()
        center.setAlignment(Qt.AlignHCenter)
        center.addWidget(QLabel("Project name (used in the log file name):"), alignment=Qt.AlignHCenter)
        center.addWidget(self.project_edit, alignment=Qt.AlignHCenter)
        for button in (start, settings_button, quit_button):
            button.setMinimumWidth(360)
            center.addWidget(button, alignment=Qt.AlignHCenter)

        layout = QVBoxLayout(self)
        layout.addLayout(logos)
        layout.addStretch()
        layout.addWidget(title)
        layout.addSpacing(20)
        layout.addLayout(center)
        layout.addStretch()

    @staticmethod
    def _logo(path, fallback_text):
        label = QLabel(fallback_text)  # shown until the real logo file is added to resources
        label.setAlignment(Qt.AlignCenter)
        pixmap = QPixmap(str(path))
        if not pixmap.isNull():
            label.setPixmap(pixmap.scaledToHeight(80, Qt.SmoothTransformation))
        return label

    def _start(self):
        self.start_requested.emit(self.project_edit.text())
