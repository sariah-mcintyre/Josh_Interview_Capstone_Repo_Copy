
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

# Register addresses
REG_WL_OFFSET = 0x72
REG_POWER = 0x22
REG_STATUS = 0x66
REG_ACTUAL_POWER = 0x17
REG_EMISSION = 0x30
REG_INTERLOCK = 0x32


def read(function, address, register):
    result, value = function(PORT, address, register, -1)
    if result != 0:
        return None
    return value


def discover_modules():
    openPorts(getAllPorts(), 1, 1)
    modules = []

    result, devices = deviceGetAllTypes(PORT)

    for address, module_type in enumerate(devices):
        if module_type == MODULE_TYPE:
            modules.append(address)

    return modules


def monitor(modules):
    while True:
        print("\n" + "=" * 115)
        print(datetime.now().strftime("%H:%M:%S"))
        print(
            f"{'Laser':<7}"
            f"{'WL Offset (pm)':<18}"
            f"{'Power (mW)':<15}"
            f"{'Status':<12}"
            f"{'Actual Power (mW)':<20}"
            f"{'Emission':<12}"
            f"{'Interlock':<12}"
        )
        print("-" * 115)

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

                status_text = "ERR" if status is None else f"0x{status:04X}"
                emission_text = (
                    "ERR" if emission is None
                    else "ON" if emission else "OFF"
                )
                interlock_text = (
                    "ERR" if interlock is None
                    else f"0x{interlock:04X}"
                )

                print(
                    f"{i:<7}"
                    f"{fmt(wl, 10):<18}"
                    f"{fmt(power, 100):<15}"
                    f"{status_text:<12}"
                    f"{fmt(actual, 100):<20}"
                    f"{emission_text:<12}"
                    f"{interlock_text:<12}"
                )

            except Exception as e:
                print(f"Laser {i}: {e}")

        time.sleep(1)


try:
    modules = discover_modules()
    print(f"Found {len(modules)} BASIK lasers: {modules}")

    if modules:
        monitor(modules)

except KeyboardInterrupt:
    print("\nMonitoring stopped.")

finally:
    closePorts("")
