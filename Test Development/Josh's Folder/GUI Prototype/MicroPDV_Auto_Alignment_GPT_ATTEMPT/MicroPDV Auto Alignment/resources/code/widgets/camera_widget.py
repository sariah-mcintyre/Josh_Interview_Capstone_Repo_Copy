"""USB camera display with a no-camera placeholder."""
from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtCore import Qt

class CameraWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent); self.label = QLabel("No camera found\nSimulated camera view")
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter); self.label.setMinimumSize(480, 320)
        self.label.setStyleSheet("background:#141414;color:#b8c5d2;border:1px solid #666666;font-size:16px;")
        layout = QVBoxLayout(self); layout.setContentsMargins(0, 0, 0, 0); layout.addWidget(self.label)
    def set_frame(self, frame):
        if frame is None: return
        try:
            import cv2
            h, w, channels = frame.shape
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = QImage(rgb.data, w, h, channels*w, QImage.Format.Format_RGB888).copy()
            self.label.setPixmap(QPixmap.fromImage(image).scaled(self.label.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        except Exception: pass
