"""computer_vision_centering.py (cvc) - camera based centering and alignment (PLACEHOLDER).

The real algorithms will locate the fiber in a camera frame and translate the stage until
it is centered. Camera access comes in as a callable (built from a CameraDriver in
drivers.py) so the vision code stays independent of the camera hardware.
"""
from __future__ import annotations

from typing import Callable

import numpy as np

import thread_utils as tu


class CenteringVision:
    def __init__(self, settings, logger):
        self.settings = settings
        self.log = logger
        self.options = settings.get("process.centering")

    def locate_fiber(self, frame: np.ndarray) -> tuple[float, float]:
        """Return the (x, y) offset of the fiber from the frame center, in microns."""
        self.log.placeholder("CenteringVision.locate_fiber", f"Locating the fiber in a {frame.shape[1]}x{frame.shape[0]} frame")
        return 0.0, 0.0

    def center(self, get_frame: Callable[[], np.ndarray], move_by: Callable[[str, float], None]) -> bool:
        """Center the fiber in the camera view.

        get_frame()          -> newest camera frame
        move_by(axis, delta) -> relative stage move (blocking)
        Returns True once the fiber is within tolerance.
        """
        self.log.placeholder(
            "CenteringVision.center",
            f"Computer vision centering (tolerance {self.options['tolerance_microns']} microns, "
            f"up to {self.options['max_iterations']} iterations)",
        )
        offset_x, offset_y = self.locate_fiber(get_frame())
        self.log.placeholder(
            "CenteringVision.center",
            f"Fiber offset X {offset_x:+g}, Y {offset_y:+g} microns - would translate X and Y to remove it",
        )
        tu.simulate_work(self.settings.get("process.placeholder_task_delay_s"))
        self.log.placeholder("CenteringVision.center", "Centering complete")
        return True
