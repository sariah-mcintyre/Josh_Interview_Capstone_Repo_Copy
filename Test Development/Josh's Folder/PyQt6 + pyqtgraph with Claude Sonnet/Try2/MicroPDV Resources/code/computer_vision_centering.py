"""Computer vision alignment and centering. Placeholder for now; camera access comes from drivers.py."""
from __future__ import annotations

import driver_class as dc
import drivers as d
import logging_utils as lu
import settings_utils as su
import thread_utils as tu


class CenteringVision:
    """Finds the fiber in the camera image and (eventually) computes the moves that center it."""

    def __init__(self, settings: su.Settings, drivers: dict[str, dc.Driver]):
        self.log = lu.get_logger()
        self.camera = d.get_driver(drivers, settings.get("vision.camera_driver"), dc.CameraDriver)
        self.motion = {name: drv for name, drv in drivers.items() if isinstance(drv, dc.MotionDriver)}
        self.placeholder_duration_s = float(settings.get("vision.placeholder_duration_s"))

    def get_frame(self):
        """Camera feed hook polled by its own thread. Placeholder: passes the camera's (black) frame through."""
        if self.camera is None or not self.camera.is_connected:
            return None
        return self.camera.grab_frame()

    def center_fiber(self, cancel: tu.CancelToken) -> dict[str, float]:
        """Run the centering routine; returns relative corrections keyed by driver name (none for now)."""
        self.log.placeholder("computer_vision_centering", "Centering fiber with computer vision (no stage motion yet)")
        if cancel.sleep(self.placeholder_duration_s):
            self.log.placeholder("computer_vision_centering", "Centering cancelled")
            return {}
        self.log.placeholder("computer_vision_centering", "Centering finished")
        return {}
