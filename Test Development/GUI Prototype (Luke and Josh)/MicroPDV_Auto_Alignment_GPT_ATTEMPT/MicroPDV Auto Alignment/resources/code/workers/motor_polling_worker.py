"""Background motor/power polling; never touches Qt widgets directly."""
from PySide6.QtCore import QThread, Signal
import time

class MotorPollingWorker(QThread):
    positions_updated = Signal(dict)
    power_updated = Signal(float)
    worker_error = Signal(str)

    def __init__(self, motor_driver, power_driver, interval_ms=250, parent=None):
        super().__init__(parent)
        self.motor_driver, self.power_driver = motor_driver, power_driver
        self.interval_s = max(50, int(interval_ms)) / 1000.0
        self._running = True

    def stop(self): self._running = False

    def run(self):
        while self._running:
            try:
                positions = {axis: self.motor_driver.get_pos(axis) for axis in self.motor_driver.AXES}
                self.positions_updated.emit(positions)
                self.power_updated.emit(float(self.power_driver.get_power()))
            except Exception as exc:
                self.worker_error.emit(str(exc))
            self.msleep(max(50, int(self.interval_s * 1000)))
