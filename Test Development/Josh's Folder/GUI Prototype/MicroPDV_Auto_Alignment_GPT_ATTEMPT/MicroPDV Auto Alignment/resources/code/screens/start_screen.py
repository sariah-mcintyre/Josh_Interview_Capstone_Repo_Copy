"""Simple start screen, available for future project selection workflows."""
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton
from PySide6.QtCore import Qt

class StartScreen(QWidget):
    def __init__(self, open_controls, parent=None):
        super().__init__(parent); layout = QVBoxLayout(self)
        title = QLabel("MicroPDV Auto Alignment"); title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size:26px;font-weight:bold;color:#002E5D")
        button = QPushButton("Open Controls"); button.clicked.connect(open_controls)
        layout.addStretch(); layout.addWidget(title); layout.addWidget(button); layout.addStretch()
