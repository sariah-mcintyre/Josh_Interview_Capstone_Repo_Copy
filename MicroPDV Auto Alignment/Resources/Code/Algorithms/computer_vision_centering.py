"""PLACEHOLDER computer-vision centering algorithm.

Runs on the optimization thread (never the GUI thread). `context` is the AppController, which offers
context.camera, context.jog_axis(...), context.log_event(...), context.settings and
context.stop_requested (threading.Event that is set when the program is closing).
"""
from app_utils import interruptible_sleep


def center(context):
    """PLACEHOLDER: grab a camera frame, then just wait (default 3 s) in the Moving state."""
    frame = context.camera.grab_frame()  # PLACEHOLDER: the real algorithm analyses this frame
    # PLACEHOLDER: replace with image analysis + context.jog_axis(...) corrections.
    interruptible_sleep(context.settings.get("placeholder_duration_s"), context.stop_requested)
    context.log_event("CENTER finished")
    return frame is not None
