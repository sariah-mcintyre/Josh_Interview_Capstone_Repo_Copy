"""Camera feed display with the 'CURRENT / STALE' badge and the target-offset text."""
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget


class CameraWidget(QWidget):
    def __init__(self, colors):
        super().__init__()
        self.colors = colors
        self.image = None
        self.offset_text = ""
        self.stale = False
        self.setMinimumSize(400, 250)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_frame(self, image):
        self.image = image
        self.update()

    def set_offset_text(self, text):
        self.offset_text = text
        self.update()

    def set_stale(self, stale):
        """Stale = motors are moving, so the picture does not show the final position yet."""
        if stale != self.stale:
            self.stale = stale
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self.colors["camera_bg"]))
        if self.image:
            scaled = self.image.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            p.drawImage((self.width() - scaled.width()) // 2, (self.height() - scaled.height()) // 2, scaled)
        else:
            p.setPen(QColor("#888888"))
            p.drawText(self.rect(), Qt.AlignCenter, "No camera image")

        mono = QFont("Courier New", 10, QFont.Bold)
        p.setFont(mono)
        p.setPen(QColor(self.colors["offset_text"]))
        p.drawText(12, self.height() - 12, self.offset_text)

        text = "STALE (moving)" if self.stale else "CURRENT"
        color = self.colors["badge_stale" if self.stale else "badge_current"]
        p.setFont(QFont("Helvetica", 10, QFont.Bold))
        width = QFontMetrics(p.font()).horizontalAdvance(text) + 20
        badge = QRect((self.width() - width) // 2, self.height() - 26, width, 22)
        p.fillRect(badge, QColor(color))
        p.setPen(QColor("#000000"))
        p.drawRect(badge)
        p.drawText(badge, Qt.AlignCenter, text)
