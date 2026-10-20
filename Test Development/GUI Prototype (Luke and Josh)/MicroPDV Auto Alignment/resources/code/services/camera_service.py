"""Camera thread: grabs frames and sends them to the GUI as QImages."""
import threading

import cv2
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage


class CameraService(QThread):
    frame_ready = Signal(QImage)
    offset_changed = Signal(object)  # (dx, dy) in pixels, or None
    error = Signal(str)

    def __init__(self, camera, fps=20):
        super().__init__()
        self.camera = camera
        self.interval = 1 / max(fps, 1)
        self._quit = threading.Event()

    def shutdown(self):
        self._quit.set()
        self.wait(2000)

    def run(self):
        failing = False
        while not self._quit.is_set():
            frame = self.camera.safe_call(self.camera.get_frame)
            if frame is None:
                if not failing:
                    self.error.emit("Lost the camera feed.")
                failing = True
            else:
                failing = False
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                h, w, _ = rgb.shape
                self.frame_ready.emit(QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy())
                self.offset_changed.emit(self.camera.get_offset())
            self._quit.wait(self.interval)
