"""Abstract driver families. A new piece of hardware only has to fill in the few abstract methods below."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class Driver(ABC):
    """Common base for every hardware driver."""

    def __init__(self, name, config=None):
        self.name = name
        self.config = config or {}
        self.connected = False

    @abstractmethod
    def connect(self):
        """Open the connection to the hardware and set self.connected."""

    @abstractmethod
    def disconnect(self):
        """Release the hardware and clear self.connected."""


class MotionDriver(Driver):
    """One controllable axis (stage translation, tip, tilt, ...).

    Implement connect, disconnect, _read_position and _move_hardware.
    Limits, clamping and relative moves are handled here.
    """

    def __init__(self, name, config):
        super().__init__(name, config)
        self.label = config.get("label", name)
        self.units = config.get("units", "")
        self.units_short = config.get("units_short", "")
        self.limits = (config.get("min", float("-inf")), config.get("max", float("inf")))

    @abstractmethod
    def _read_position(self):
        """Return the axis position (in self.units) as reported by the hardware."""

    @abstractmethod
    def _move_hardware(self, target):
        """Command the hardware to an absolute, already-clamped position."""

    def get_position(self):
        return self._read_position()

    def move_to(self, position):
        target = min(max(position, self.limits[0]), self.limits[1])
        self._move_hardware(target)
        return target

    def move_by(self, delta):
        return self.move_to(self.get_position() + delta)


class CameraDriver(Driver):
    """Camera that supplies frames to the GUI and the computer vision code."""

    @abstractmethod
    def grab_frame(self):
        """Return the latest frame as a numpy array (rows, cols[, channels]) or None if unavailable."""


class PowerMeterDriver(Driver):
    """Optical power sensor used by the fiber power optimization."""

    @abstractmethod
    def read_power(self):
        """Return the current optical power reading."""


@dataclass
class Hardware:
    """Everything the program can talk to, built once from Settings.json."""
    axes: dict = field(default_factory=dict)
    camera: CameraDriver = None
    power_meter: PowerMeterDriver = None

    def all_drivers(self):
        drivers = list(self.axes.values())
        return drivers + [d for d in (self.camera, self.power_meter) if d is not None]

    def connect_all(self):
        for driver in self.all_drivers():
            driver.connect()

    def disconnect_all(self):
        for driver in self.all_drivers():
            driver.disconnect()
