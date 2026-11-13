"""PLACEHOLDER power optimization algorithm.

Runs on the optimization thread (never the GUI thread). `context` is the AppController, which offers
context.software_interface (uPDV), context.jog_axis(...), context.log_event(...), context.settings and
context.stop_requested (threading.Event that is set when the program is closing).
"""
from app_utils import interruptible_sleep


def optimize_power(context):
    """PLACEHOLDER: read the power through software_interface.py, then wait (default 3 s) in the Moving state."""
    start_power = context.software_interface.read_power_mw()  # PLACEHOLDER call into software_interface.py
    # PLACEHOLDER: replace with a search that calls context.jog_axis(...) and re-reads the power.
    interruptible_sleep(context.settings.get("placeholder_duration_s"), context.stop_requested)
    end_power = context.software_interface.read_power_mw()
    context.log_event(f"OPTIMIZE POWER finished ({start_power:.4f} mW -> {end_power:.4f} mW)")
    return end_power
