"""Computer vision centering and alignment (placeholders)."""
import Logging_utils as lu


def get_camera_frame(camera):
    """Frame source for the GUI camera feed. Does nothing for now (returns None = no signal)."""
    return camera.grab_frame()


def detect_fiber(frame):
    lu.say("Computer_Vision_Centering", "Detecting fiber in frame (placeholder)")
    return None


def center_fiber(hardware, settings):
    lu.say("Computer_Vision_Centering", "Centering fiber with computer vision (placeholder)")
