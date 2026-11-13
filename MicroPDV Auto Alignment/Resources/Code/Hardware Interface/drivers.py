"""PLACEHOLDER drivers - simulated hardware.

Replace the bodies of these classes with the real motor / camera communication later.
Keep the class names and method signatures (see driver_class.py) so nothing else has to change.
"""
import threading
import time

from driver_class import CameraDriverBase, MotorDriverBase

# PLACEHOLDER: simulated stage speed. A real driver reports the real position instead.
SIM_SPEED_PER_SECOND = 2000.0


class SimMotorDriver(MotorDriverBase):
    """PLACEHOLDER motor: moves toward its target at a fixed speed every time poll_position() is called."""

    def __init__(self, motor_num):
        super().__init__(motor_num)
        self._lock = threading.Lock()
        self._connected = False
        self._position = 0.0
        self._target = 0.0
        self._last_poll = time.perf_counter()
        self.simulate_failure = False  # lets the Settings tab force the Error state for testing

    def connect(self):
        # PLACEHOLDER: open the real port / controller here.
        self._connected = not self.simulate_failure
        return self._connected

    def disconnect(self):
        self._connected = False

    @property
    def is_connected(self):
        return self._connected and not self.simulate_failure

    def move(self, distance):
        if not self.is_connected:
            raise ConnectionError(f"{self.name} is not connected")
        with self._lock:
            self._target += distance

    def stop(self):
        # PLACEHOLDER: send the real controller's stop / halt command here.
        with self._lock:
            self._target = self._position

    def poll_position(self):
        now = time.perf_counter()
        with self._lock:
            step = SIM_SPEED_PER_SECOND * (now - self._last_poll)
            self._last_poll = now
            error = self._target - self._position
            self._position += max(-step, min(step, error))
            return self._position

    @property
    def is_moving(self):
        with self._lock:
            return abs(self._target - self._position) > 1e-9


class SimCameraDriver(CameraDriverBase):
    """PLACEHOLDER camera: never returns a frame, so the camera display stays white."""

    def __init__(self, camera_index=0):
        super().__init__("Camera")
        self.camera_index = camera_index
        self._connected = False
        self.simulate_failure = False

    def connect(self):
        # PLACEHOLDER: open camera `self.camera_index` here.
        self._connected = not self.simulate_failure
        return self._connected

    def disconnect(self):
        self._connected = False

    @property
    def is_connected(self):
        return self._connected and not self.simulate_failure

    def grab_frame(self):
        # PLACEHOLDER: return a numpy array (H x W x 3, uint8) from the real camera.
        return None
