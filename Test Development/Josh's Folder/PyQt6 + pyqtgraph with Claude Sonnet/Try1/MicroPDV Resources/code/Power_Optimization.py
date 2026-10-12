"""Fiber power optimization (placeholders; will interface with third party software)."""
import Logging_utils as lu


def connect_third_party_software():
    lu.say("Power_Optimization", "Connecting to third party optimization software (placeholder)")


def read_power(hardware):
    return hardware.power_meter.read_power()


def optimize_power(hardware, settings):
    lu.say("Power_Optimization", "Optimizing power (placeholder)")
