"""Driver implementations: simulated devices (work with no hardware) and placeholders for real ones."""
import math
import threading
import time

import cv2
import numpy as np

from drivers.driver_abstract import (
    AXES, CameraDriver, DriverError, MotorDriver, PowerMeterDriver,
)

# The simulated optics are best aligned at this position.
SIM_OPTIMUM = {"x": 1200.0, "y": -800.0, "z": 300.0, "tip": 150000.0, "tilt": -100000.0}
SIM_SIGMA = {"x": 500.0, "y": 500.0, "z": 500.0, "tip": 50000.0, "tilt": 50000.0}
SIM_MAX_POWER_MW = 2.0
SIM_SPEED = {"x": 20000.0, "y": 20000.0, "z": 20000.0, "tip": 2000000.0, "tilt": 2000000.0}  # per second
SIM_PX_PER_UM = 0.1


# ---------------------------------------------------------------- motors
class SimulatedMotorDriver(MotorDriver):
    def __init__(self, log=print, max_retries=3):
        super().__init__("sim-motors", log, max_retries)
        self._lock = threading.Lock()
        self._pos = {a: 0.0 for a in AXES}
        self._target = dict(self._pos)
        self._last_time = time.monotonic()

    def connect(self):
        self.log("[sim-motors] connected")
        self.connected = True
        return True

    def disconnect(self):
        self.log("[sim-motors] disconnected")
        self.connected = False

    def _advance(self):
        now = time.monotonic()
        dt, self._last_time = now - self._last_time, now
        for a in AXES:
            max_move = SIM_SPEED[a] * dt
            error = self._target[a] - self._pos[a]
            self._pos[a] += max(-max_move, min(max_move, error))

    def get_pos(self):
        with self._lock:
            self._advance()
            return dict(self._pos)

    def move(self, target):
        if not self.connected:
            raise DriverError("not connected")
        with self._lock:
            self._advance()
            self._target.update(target)

    def stop(self):
        with self._lock:
            self._advance()
            self._target = dict(self._pos)

    def is_moving(self):
        with self._lock:
            self._advance()
            return any(abs(self._target[a] - self._pos[a]) > 1e-9 for a in AXES)


class KinesisMotorDriver(MotorDriver):
    """PLACEHOLDER for the real stage/goniometer DLL (e.g. via ctypes). Only prints for now."""

    def __init__(self, log=print, max_retries=3):
        super().__init__("kinesis", log, max_retries)
        self._pos = {a: 0.0 for a in AXES}

    def connect(self):
        self.log("[kinesis] placeholder: load DLL, open serial numbers, enable channels")
        self.connected = True
        return True

    def disconnect(self):
        self.log("[kinesis] placeholder: stop polling, close devices")
        self.connected = False

    def get_pos(self):
        self.log("[kinesis] placeholder: read encoder positions")
        return dict(self._pos)

    def move(self, target):
        self.log(f"[kinesis] placeholder: move to {target}")
        self._pos.update(target)

    def stop(self):
        self.log("[kinesis] placeholder: stop all axes")

    def is_moving(self):
        return False


# ---------------------------------------------------------------- camera
class SimulatedCameraDriver(CameraDriver):
    """Draws an hourglass target and a laser spot whose offset depends on the motor position."""
    WIDTH, HEIGHT = 984, 600

    def __init__(self, log=print, max_retries=3):
        super().__init__("sim-camera", log, max_retries)
        self.position_source = None  # set by the app controller: function returning motor positions
        w, h = self.WIDTH, self.HEIGHT
        base = np.full((h, w, 3), 34, np.uint8)
        top = np.array([[w * 0.25, h * 0.04], [w * 0.75, h * 0.04], [w * 0.5, h * 0.45]], np.int32)
        bottom = np.array([[w * 0.25, h * 0.96], [w * 0.75, h * 0.96], [w * 0.5, h * 0.55]], np.int32)
        for triangle in (top, bottom):
            cv2.fillPoly(base, [triangle], (84, 68, 60))
            cv2.polylines(base, [triangle], True, (190, 180, 170), 2)
        cv2.putText(base, "Simulated view (no camera found)", (w // 2 - 150, 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (150, 150, 150), 1)
        self._base = base

    def connect(self):
        self.log("[sim-camera] connected")
        self.connected = True
        return True

    def disconnect(self):
        self.connected = False

    def get_offset(self):
        if not self.position_source:
            return 0.0, 0.0
        pos = self.position_source()
        dx = (pos["x"] - SIM_OPTIMUM["x"]) * SIM_PX_PER_UM
        dy = -(pos["y"] - SIM_OPTIMUM["y"]) * SIM_PX_PER_UM
        return dx, dy

    def get_frame(self):
        frame = self._base.copy()
        dx, dy = self.get_offset()
        cx, cy = int(self.WIDTH / 2 + dx), int(self.HEIGHT / 2 + dy)
        cv2.circle(frame, (cx, cy), 14, (60, 240, 120), -1)
        cv2.circle(frame, (cx, cy), 14, (60, 255, 255), 2)
        cv2.line(frame, (cx - 22, cy), (cx + 22, cy), (60, 220, 60), 1)
        cv2.line(frame, (cx, cy - 22), (cx, cy + 22), (60, 220, 60), 1)
        return frame


class USBCameraDriver(CameraDriver):
    def __init__(self, index=0, log=print, max_retries=3):
        super().__init__("usb-camera", log, max_retries)
        self.index = index
        self.capture = None

    def connect(self):
        self.capture = cv2.VideoCapture(self.index)
        self.connected = bool(self.capture.isOpened())
        self.log(f"[usb-camera] index {self.index}: {'connected' if self.connected else 'not found'}")
        return self.connected

    def disconnect(self):
        if self.capture:
            self.capture.release()
        self.connected = False

    def get_frame(self):
        ok, frame = self.capture.read() if self.capture else (False, None)
        if not ok:
            raise DriverError("camera not connected / no frame")
        return frame

    # PLACEHOLDER: add laser-spot detection here and return (dx, dy) in pixels.
    def get_offset(self):
        return None


# ---------------------------------------------------------------- power meter
class SimulatedPowerMeterDriver(PowerMeterDriver):
    """Power falls off like a gaussian as the motors move away from SIM_OPTIMUM."""

    def __init__(self, log=print, max_retries=3):
        super().__init__("sim-power", log, max_retries)
        self.position_source = None  # set by the app controller

    def connect(self):
        self.log("[sim-power] connected")
        self.connected = True
        return True

    def disconnect(self):
        self.connected = False

    def get_power(self):
        if not self.position_source:
            return 0.0
        pos = self.position_source()
        distance = sum(((pos[a] - SIM_OPTIMUM[a]) / SIM_SIGMA[a]) ** 2 for a in AXES)
        return SIM_MAX_POWER_MW * math.exp(-distance)


class ThorlabsPowerMeterDriver(PowerMeterDriver):
    """PLACEHOLDER for the real power meter (vendor DLL or third-party software)."""

    def __init__(self, log=print, max_retries=3):
        super().__init__("thorlabs-power", log, max_retries)

    def connect(self):
        self.log("[thorlabs-power] placeholder: open power meter")
        self.connected = True
        return True

    def disconnect(self):
        self.log("[thorlabs-power] placeholder: close power meter")
        self.connected = False

    def get_power(self):
        self.log("[thorlabs-power] placeholder: read power")
        return 0.0


# ---------------------------------------------------------------- factory
def create_driver(kind, choice, log=print, max_retries=3, camera_index=0):
    """kind: 'motors' | 'camera' | 'power_meter'; choice comes from the settings."""
    if kind == "motors":
        classes = {"simulated": SimulatedMotorDriver, "kinesis": KinesisMotorDriver}
    elif kind == "camera":
        if choice == "usb":
            return USBCameraDriver(camera_index, log, max_retries)
        classes = {"simulated": SimulatedCameraDriver}
    elif kind == "power_meter":
        classes = {"simulated": SimulatedPowerMeterDriver, "thorlabs": ThorlabsPowerMeterDriver}
    else:
        raise ValueError(f"unknown driver kind: {kind}")
    if choice not in classes:
        raise ValueError(f"unknown {kind} driver: {choice}")
    return classes[choice](log, max_retries)
