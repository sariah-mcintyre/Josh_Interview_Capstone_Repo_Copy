"""Safe simulation drivers and clearly marked hardware integration placeholders."""
import random
import threading
import time
from .driver_abstract import MotorDriver, CameraDriver, PowerMeterDriver

class SimulatedMotorController(MotorDriver):
    def __init__(self, limits=None):
        self.positions = {a: 0.0 for a in self.AXES}
        self.limits = limits or {a: [-1e6, 1e6] for a in self.AXES}
        self.connected = False
        self._lock = threading.Lock()
        self._stop = threading.Event()

    def connect(self): self.connected = True; self._stop.clear(); return True
    def disconnect(self): self.connected = False; self._stop.set()
    def handle_errors(self, error): return f"Motor driver: {error}"
    def get_pos(self, axis):
        if axis not in self.AXES: raise ValueError(f"Unknown axis: {axis}")
        with self._lock: return float(self.positions[axis])
    def move(self, axis, target):
        if not self.connected: raise RuntimeError("Motor controller is disconnected")
        if axis not in self.AXES: raise ValueError(f"Unknown axis: {axis}")
        lo, hi = self.limits[axis]
        if not lo <= float(target) <= hi: raise ValueError(f"{axis.upper()} target {target} outside limits [{lo}, {hi}]")
        if self._stop.is_set(): return False
        with self._lock: self.positions[axis] = float(target)
        return True
    def stop(self): self._stop.set(); return True

class SimulatedCamera(CameraDriver):
    def __init__(self, index=0): self.index = index; self.cap = None
    def connect(self):
        try:
            import cv2
            self.cap = cv2.VideoCapture(self.index)
            if not self.cap.isOpened(): self.cap.release(); self.cap = None
            return self.cap is not None
        except ImportError: return False
    def disconnect(self):
        if self.cap is not None: self.cap.release(); self.cap = None
    def get_frame(self):
        if self.cap is None: return None
        ok, frame = self.cap.read()
        return frame if ok else None
    def handle_errors(self, error): return f"Camera driver: {error}"

class SimulatedPowerMeter(PowerMeterDriver):
    """Placeholder power source, in mW; not a real sensor measurement."""
    def __init__(self): self.connected = False; self.power = 2.0
    def connect(self): self.connected = True; return True
    def disconnect(self): self.connected = False
    def get_power(self):
        if self.connected: self.power = max(0.0, self.power + random.uniform(-0.015, 0.015))
        return self.power
    def handle_errors(self, error): return f"Power meter driver: {error}"

class VendorMotorController(SimulatedMotorController):
    """TODO: replace methods with the vendor DLL/API; do not use as real hardware."""
    def connect(self): raise NotImplementedError("Vendor DLL adapter is not configured")

class VendorPowerMeter(SimulatedPowerMeter):
    """TODO: implement the actual power-meter API and units."""
    def connect(self): raise NotImplementedError("Vendor power meter adapter is not configured")
