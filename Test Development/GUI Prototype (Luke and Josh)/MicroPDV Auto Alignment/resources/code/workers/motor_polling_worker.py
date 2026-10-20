"""Background thread that polls motor positions and carries out move/stop requests.

The GUI never calls the motor driver directly. It sets flags (request_move / request_stop)
and this thread reacts to them.
"""
import threading

from PySide6.QtCore import QThread, Signal


class MotorPollingWorker(QThread):
    positions_updated = Signal(dict)
    moving_changed = Signal(bool)
    error = Signal(str)

    def __init__(self, motors, interval_ms=40):
        super().__init__()
        self.motors = motors
        self.interval = interval_ms / 1000
        self._quit = threading.Event()
        self._wake = threading.Event()      # wakes the loop early when a flag is set
        self.move_flag = threading.Event()
        self.stop_flag = threading.Event()
        self._lock = threading.Lock()
        self._target = {}
        self._busy = False                  # True from the moment a move is requested until motion ends

    # ---- called from the GUI / other threads: just set flags ----
    def request_move(self, target):
        with self._lock:
            self._target = dict(target)
            self._busy = True
            self.move_flag.set()
        self._wake.set()

    def request_stop(self):
        self.stop_flag.set()
        self._wake.set()

    def is_busy(self):
        return self._busy

    def shutdown(self):
        self._quit.set()
        self._wake.set()
        self.wait(2000)

    # ---- worker thread ----
    def run(self):
        last_busy = None
        failing = False
        while not self._quit.is_set():
            if self.stop_flag.is_set():
                self.stop_flag.clear()
                with self._lock:
                    self.move_flag.clear()
                self.motors.safe_call(self.motors.stop)
            elif self.move_flag.is_set():
                with self._lock:
                    target = dict(self._target)
                    self.move_flag.clear()
                self.motors.safe_call(self.motors.move, target)

            pos = self.motors.safe_call(self.motors.get_pos)
            moving = self.motors.safe_call(self.motors.is_moving)
            if pos is None or moving is None:
                if not failing:
                    self.error.emit("Lost communication with the motors.")
                failing = True
                with self._lock:
                    self._busy = False
            else:
                failing = False
                self.positions_updated.emit(pos)
                with self._lock:
                    if not self.move_flag.is_set():
                        self._busy = moving

            if self._busy != last_busy:
                last_busy = self._busy
                self.moving_changed.emit(last_busy)

            self._wake.wait(self.interval)
            self._wake.clear()
