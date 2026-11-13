"""PLACEHOLDER interface to the uPDV software / power meter.

power_optimization.optimize_power() calls read_power_mw() from here. Replace the bodies with the
real software calls later; the poll thread also uses read_power_mw() for the Power display.
"""
import random


class UPDVSoftwareInterface:
    """Placeholder uPDV connection."""

    name = "uPDV"

    def __init__(self):
        self._connected = False
        self.simulate_failure = False  # lets the Settings tab force the Error state for testing

    def connect(self):
        # PLACEHOLDER: start / attach to the uPDV software here.
        self._connected = not self.simulate_failure
        return self._connected

    def disconnect(self):
        self._connected = False

    @property
    def is_connected(self):
        return self._connected and not self.simulate_failure

    def read_power_mw(self):
        """PLACEHOLDER: return the measured optical power in mW."""
        return 0.0032 + random.uniform(-0.0001, 0.0001)
