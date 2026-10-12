"""Concrete drivers. Today these are placeholders that print to the terminal; replace the bodies with real hardware calls."""
import Driver_Class as dc
import Logging_utils as lu


class PlaceholderAxis(dc.MotionDriver):
    def __init__(self, name, config):
        super().__init__(name, config)
        self._position = config.get("start", 0)
        self.motion_phrase = config.get("motion_phrase", f"Moving {self.label} by")

    def connect(self):
        self.connected = True
        lu.say("Drivers", f"Connecting axis {self.label} (placeholder)")

    def disconnect(self):
        self.connected = False
        lu.say("Drivers", f"Disconnecting axis {self.label} (placeholder)")

    def _read_position(self):
        return self._position

    def _move_hardware(self, target):
        delta = target - self._position
        lu.say("Drivers", f"{self.motion_phrase} {delta:+g} {self.units}")
        self._position = target


class PlaceholderCamera(dc.CameraDriver):
    def connect(self):
        self.connected = True
        lu.say("Drivers", "Connecting camera (placeholder)")

    def disconnect(self):
        self.connected = False
        lu.say("Drivers", "Disconnecting camera (placeholder)")

    def grab_frame(self):
        return None  # no hardware yet; polled continuously so it stays silent


class PlaceholderPowerMeter(dc.PowerMeterDriver):
    def connect(self):
        self.connected = True
        lu.say("Drivers", "Connecting power meter (placeholder)")

    def disconnect(self):
        self.connected = False
        lu.say("Drivers", "Disconnecting power meter (placeholder)")

    def read_power(self):
        lu.say("Drivers", "Reading power (placeholder)")
        return 0.0


# Settings.json refers to drivers by these names, so new hardware only needs a class and a line here.
DRIVER_REGISTRY = {
    "PlaceholderAxis": PlaceholderAxis,
    "PlaceholderCamera": PlaceholderCamera,
    "PlaceholderPowerMeter": PlaceholderPowerMeter,
}


def _build(type_name, name, config):
    try:
        return DRIVER_REGISTRY[type_name](name, config)
    except KeyError:
        raise ValueError(f"Unknown driver '{type_name}' for '{name}'. Known: {sorted(DRIVER_REGISTRY)}") from None


def build_hardware(settings):
    """Instantiate every enabled driver described in Settings.json."""
    axes = {a["key"]: _build(a["driver"], a["key"], a) for a in settings["axes"] if a.get("enabled", True)}
    cam_cfg = settings["drivers"]["camera"]
    pm_cfg = settings["drivers"]["power_meter"]
    return dc.Hardware(
        axes=axes,
        camera=_build(cam_cfg["type"], "camera", cam_cfg),
        power_meter=_build(pm_cfg["type"], "power_meter", pm_cfg),
    )
