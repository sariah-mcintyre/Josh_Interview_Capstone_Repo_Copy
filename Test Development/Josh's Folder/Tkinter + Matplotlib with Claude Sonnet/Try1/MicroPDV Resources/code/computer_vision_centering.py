"""Computer vision and centering algorithms (placeholders for now).

The camera interface comes from the camera driver (see drivers.py / driver_class.py);
this module only decides how to move the stage from what the camera sees.
"""
from __future__ import annotations

import driver_class as dc
import thread_utils as tu


class CenteringProcess:
    """Centers the fiber in the camera view by driving the stage from camera frames."""

    def __init__(self, settings, drivers: dict[str, dc.Driver], reporter):
        config = settings.get("processes.centering")
        self.camera = dc.require_driver(drivers, config["camera_driver"], "camera")
        self.stage = dc.require_driver(drivers, config["motion_driver"], "motion")
        self.tolerance_px = config["tolerance_px"]
        self.max_iterations = config["max_iterations"]
        self.placeholder_duration_s = config["placeholder_duration_s"]
        self.reporter = reporter

    def detect_fiber(self, frame):
        """Locate the fiber in a frame and return its (x, y) pixel position. Placeholder."""
        self.reporter.report("Detecting fiber in camera frame", "CV")
        return None

    def compute_offset(self, fiber_xy, frame_shape):
        """Return the (dx, dy) pixel offset from the fiber to the frame center. Placeholder."""
        self.reporter.report("Computing offset from frame center", "CV")
        return (0.0, 0.0)

    def run(self, cancel_event=None) -> dict:
        """Run the centering routine until within tolerance, out of iterations, or cancelled."""
        self.reporter.report(
            f"Centering fiber using camera '{self.camera.name}' and stage '{self.stage.name}' "
            f"(placeholder: tolerance {self.tolerance_px} px, up to {self.max_iterations} iterations)",
            "CV",
        )
        completed = tu.sleep_cancellable(self.placeholder_duration_s, cancel_event)
        self.reporter.report("Centering complete" if completed else "Centering cancelled", "CV")
        return {"completed": completed}
