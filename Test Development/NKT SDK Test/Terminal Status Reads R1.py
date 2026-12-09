
import sys
sys.path.insert(
    0,
    r"C:\Users\Public\Documents\NKT Photonics\SDK\Examples\DLL_Example_Python"
)

from NKTP_DLL import *
import time
from datetime import datetime

PORT = "COM7"
MODULE_TYPE = 0x33
# RegisterResultTypes: CRC, timeout, COM, closed/missing port or device errors.
CONNECTION_ERROR_CODES = {5, 6, 7, 10, 12, 13, 14}
CONNECTION_FAILURE_LIMIT = 3
RECONNECT_DELAY = 2

# Register addresses
REG_WL_OFFSET = 0x72
REG_POWER = 0x22
REG_STATUS = 0x66
REG_ACTUAL_POWER = 0x17
REG_EMISSION = 0x30
REG_INTERLOCK = 0x32

# Provisional color guesses; verify these codes against NKT documentation.
STATUS_COLORS = {
    0x0000: "Green",
    0x0001: "Orange",
    0x0002: "Red",
}
INTERLOCK_COLORS = {
    0x0000: "N/A",
}


def read(function, address, register):
    result, value = function(PORT, address, register, -1)
    if result in CONNECTION_ERROR_CODES:
        raise ConnectionError(
            f"Register 0x{register:02X} read failed: {RegisterResultTypes(result)}"
        )
    if result != 0:
        return None
    return value


def format_code(value, colors):
    if value is None:
        return "ERR"

    color = colors.get(value, "Unknown")
    return f"{color} (0x{value:04X})"


def discover_modules():
    open_result = openPorts(PORT, 1, 1)
    if open_result != 0:
        raise ConnectionError(
            f"Could not open {PORT}: {PortResultTypes(open_result)}"
        )

    result, devices = deviceGetAllTypes(PORT)
    if result != 0:
        raise ConnectionError(
            f"Could not scan {PORT}: {DeviceResultTypes(result)}"
        )

    modules = []
    for address, module_type in enumerate(devices):
        if module_type == MODULE_TYPE:
            modules.append(address)

    if not modules:
        raise ConnectionError(f"No BASIK modules found on {PORT}.")

    return modules


def connect_with_retry():
    while True:
        open_ports = {
            port.strip()
            for port in getOpenPorts().split(",")
            if port.strip()
        }
        if PORT in open_ports:
            close_result = closePorts(PORT)
            if close_result != 0:
                print(
                    f"Could not close {PORT}: "
                    f"{PortResultTypes(close_result)}"
                )

        try:
            return discover_modules()
        except ConnectionError as error:
            print(f"{error} Retrying in {RECONNECT_DELAY} seconds.")
            time.sleep(RECONNECT_DELAY)


def monitor(modules):
    consecutive_failures = 0

    while True:
        print("\n" + "=" * 131)
        print(datetime.now().strftime("%H:%M:%S"))
        print(
            f"{'Laser':<7}"
            f"{'WL Offset (pm)':<18}"
            f"{'Power (mW)':<15}"
            f"{'Status':<20}"
            f"{'Actual Power (mW)':<20}"
            f"{'Emission':<12}"
            f"{'Interlock':<20}"
        )
        print("-" * 131)

        connection_lost = False
        for i, address in enumerate(modules, 1):
            try:
                wl = read(registerReadS32, address, REG_WL_OFFSET)
                power = read(registerReadU16, address, REG_POWER)
                status = read(registerReadU16, address, REG_STATUS)
                actual = read(registerReadU16, address, REG_ACTUAL_POWER)
                emission = read(registerReadU8, address, REG_EMISSION)
                interlock = read(registerReadU16, address, REG_INTERLOCK)

                def fmt(value, scale=1):
                    return "ERR" if value is None else f"{value / scale:.2f}"

                status_text = format_code(status, STATUS_COLORS)
                emission_text = (
                    "ERR" if emission is None
                    else "ON" if emission else "OFF"
                )
                interlock_text = format_code(interlock, INTERLOCK_COLORS)

                print(
                    f"{i:<7}"
                    f"{fmt(wl, 10):<18}"
                    f"{fmt(power, 100):<15}"
                    f"{status_text:<20}"
                    f"{fmt(actual, 100):<20}"
                    f"{emission_text:<12}"
                    f"{interlock_text:<20}"
                )

            except ConnectionError as error:
                print(f"Connection error: {error}")
                connection_lost = True
                break
            except Exception as e:
                print(f"Laser {i}: {e}")

        if connection_lost:
            consecutive_failures += 1
            if consecutive_failures >= CONNECTION_FAILURE_LIMIT:
                print("Connection failed repeatedly; reconnecting.")
                modules = connect_with_retry()
                print(f"Reconnected. Found BASIK lasers: {modules}")
                consecutive_failures = 0
        else:
            consecutive_failures = 0

        time.sleep(1)


try:
    modules = connect_with_retry()
    print(f"Found {len(modules)} BASIK lasers: {modules}")

    monitor(modules)

except KeyboardInterrupt:
    print("\nMonitoring stopped.")

finally:
    closePorts(PORT)
