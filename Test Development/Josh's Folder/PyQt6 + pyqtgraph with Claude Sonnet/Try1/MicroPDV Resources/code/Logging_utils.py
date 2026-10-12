"""Terminal feedback helpers. Every placeholder reports through here so verbosity is controlled in one place."""
import sys
import time

_verbose = True

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")  # never crash on a console that can't show µ


def set_verbose(enabled):
    global _verbose
    _verbose = bool(enabled)


def is_verbose():
    return _verbose


def _stamp():
    return time.strftime("%H:%M:%S")


def say(source, message):
    """Verbose-only feedback, e.g. say("Drivers", "Translating X by +10 microns")."""
    if _verbose:
        print(f"[{_stamp()}] [{source}] {message}", flush=True)


def always(source, message):
    """Feedback that is shown even when the verbose terminal is off (start-up, errors)."""
    print(f"[{_stamp()}] [{source}] {message}", flush=True)
