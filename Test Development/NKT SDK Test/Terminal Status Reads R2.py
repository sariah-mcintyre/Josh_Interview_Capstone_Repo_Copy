"""
Terminal Status Reads R2 - NKT Koheras BASIK status monitor.

Every 2 s prints the same columns as the NKT CONTROL module table ("status read example.png")
for every BASIK laser found on the NKT USB port(s). Lasers that stop answering are retried
continuously until they come back.

Safe to stop at any time (Ctrl+C or closing the terminal): the script only READS registers,
it never writes anything to a laser.

Registers: NKT SDK Instruction Manual sec. 6.7 and SDK register file 33.txt.
Colours:   NKT CONTROL Instruction Manual sec. 3.2.1.
"PLACE HOLDER" = CONTROL shows the column, but no NKT document says which register drives it.
"""
import os
import sys
import time
import winreg
from datetime import datetime

SDK_PATH = os.environ.get("NKTP_SDK_PATH", r"C:\Users\Public\Documents\NKT Photonics\SDK")
sys.path.insert(0, os.path.join(SDK_PATH, "Examples", "DLL_Example_Python"))
import NKTP_DLL as nkt  # NKT's Python wrapper for NKTPDLL.dll

PERIOD_S = 2                    # seconds between status reads
RESCAN_S = 10                   # minimum seconds between bus scans while a laser is missing
ADDRESSES = range(1, 161)       # SDK manual: module addresses are 1-160
LASER_TYPES = (0x33, 0x36)      # BASIK K1x2 and BASIK MIKRO K0x2 (same registers)
PORT_READY = 10                 # NKTPDLL port status "open and ready"
PLACEHOLDER = "PLACE HOLDER"
EMISSION = {0: "grey", 1: "red"}  # CONTROL manual: emission indicator grey = off, red = on

HEADERS = ["Module", "Reference WL", "Actual WL", "WL offset setpoint", "Actual WL offset",
           "Power", "Status", "Power input (mW)", "Power setpoint", "Actual power",
           "Power setpoint", "Actual power", "Emission", "Interlock", "Error code",
           "Module Serial", "FW Version", "Module Temp", "User Text"]


def nkt_ports():
    """COM ports run by the Silicon Labs CP210x driver (the USB chip in NKT products).
    Other serial devices (e.g. motor controllers) are never touched."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
            entries = [winreg.EnumValue(key, i) for i in range(winreg.QueryInfoKey(key)[1])]
    except OSError:
        return []
    return [port for driver, port, _ in entries if "Silabser" in driver]


def find_lasers():
    """(Re)open each NKT port and ask every address for its module type (SDK manual 2.2
    "Address scan"). Return [(port, address), ...] of every BASIK found.
    The DLL's own auto-scan is NOT used: after it, reading a laser that stops answering
    blocks forever instead of failing, which would freeze this monitor."""
    found = []
    for port in nkt_ports():
        nkt.closePorts(port)                # start clean (openPorts fails on an open port)
        if nkt.openPorts(port, 0, 0) != 0:  # 0, 0 = just open: no auto-scan, no background polling
            continue
        for address in ADDRESSES:
            result, kind = nkt.deviceGetTypeV2(port, address)
            if result == 0 and kind in LASER_TYPES:
                found.append((port, address))
    return found


def read_row(port, address):
    """Read one laser and return its table row. Raises ConnectionError if it does not answer."""
    if nkt.getPortStatus(port)[1] != PORT_READY:  # e.g. USB cable unplugged
        raise ConnectionError("port closed")

    def reg(read, register, index=-1):
        result, value = read(port, address, register, index)
        if result != 0:
            raise ConnectionError(nkt.RegisterResultTypes(result))
        return value.decode("ascii", "replace") if isinstance(value, bytes) else value

    ref_wl = reg(nkt.registerReadU32, 0x32)     # standard wavelength, 0.1 pm units
    wl_offset = reg(nkt.registerReadS32, 0x72)  # measured wavelength offset, 0.1 pm units
    status = reg(nkt.registerReadU16, 0x66)     # status bits
    error = reg(nkt.registerReadU8, 0x67)       # error code, 0 = no error
    return [
        f"{address}:",
        f"{ref_wl / 1e4:.4f} nm",
        f"{(ref_wl + wl_offset) / 1e4:.4f} nm",
        f"{reg(nkt.registerReadS16, 0x2A) / 10:.1f} pm",
        f"{wl_offset / 10:.1f} pm",
        PLACEHOLDER,                            # Power: no NKT document describes this indicator
        PLACEHOLDER,                            # Status: CONTROL reads an undocumented LED register
        "",                                     # Power input: BASIK has none (blank in CONTROL too)
        f"{reg(nkt.registerReadU16, 0x22) / 100:.2f} mW",
        f"{reg(nkt.registerReadU16, 0x17) / 100:.2f} mW",
        f"{reg(nkt.registerReadS16, 0xA0) / 100:.2f} dBm",
        f"{reg(nkt.registerReadS16, 0x90) / 100:.2f} dBm",
        EMISSION.get(reg(nkt.registerReadU8, 0x30), PLACEHOLDER),
        "red" if status & 0b10 else "green",    # bit 1 "Interlock off"; CONTROL: red = interlock low
        str(error) if error else "",
        reg(nkt.registerReadAscii, 0x65),
        reg(nkt.registerReadAscii, 0x64, 2),    # firmware text starts at byte 2
        f"{reg(nkt.registerReadS16, 0x1C) / 10:.1f} °C",
        reg(nkt.registerReadAscii, 0x8D),
    ]


def show(rows, lost):
    print(f"\n{datetime.now():%H:%M:%S}")
    if rows:
        table = [HEADERS] + rows
        widths = [max(len(row[i]) for row in table) for i in range(len(HEADERS))]
        for row in table:
            print("  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip())
    for line in lost:
        print(line)
    if not rows and not lost:
        print("No lasers found - retrying")


def main():
    lasers = []  # every (port, address) found so far; lost ones keep being retried
    need_scan, last_scan = True, float("-inf")
    while True:
        if need_scan and time.monotonic() - last_scan >= RESCAN_S:
            print("\nScanning NKT ports for lasers ...")
            lasers = sorted(set(lasers) | set(find_lasers()))
            last_scan = time.monotonic()
        start = time.monotonic()
        rows, lost = [], []
        for port, address in lasers:
            try:
                rows.append(read_row(port, address))
            except ConnectionError as err:
                lost.append(f"Module {address} on {port}: no response ({err}) - reconnecting")
        need_scan = bool(lost) or not lasers
        show(rows, lost)
        time.sleep(max(0.0, PERIOD_S - (time.monotonic() - start)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        nkt.closePorts("")  # release the COM port(s); nothing was ever written to the lasers
