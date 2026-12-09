"""
PDV Signal Control R1_Serial - set each PDV module's signal input and watch its probe signal, by talking
straight to the TS&I PDV controller over its USB serial port with the commands in TS&I's README
("PDV Firmware Protocol"). Details and test results: "PDV Signal Control R1_Serial README.md".
(R2_PDVController does the same job through TS&I's PDVController program instead.)

PDVController's safety checks do not run here, so this script has its own copies of them (see Safety
below), with a stricter receiver limit. Only one program can hold the serial port, so PDVController
must be closed - in every Windows session - while this runs. No administrator rights are needed.

How it works
  1. Finds the controller by its USB ID (nothing is sent to any other port) and asks which slots
     hold a module (C?, about 2 s).
  2. Sets both attenuators of every module to full attenuation (40 dB), as PDVController does
     when it connects.
  3. Reads P1, P2, P3, A1 and A2 for every module, round after round (about 0.7 s per round, like
     PDVController), and redraws the table every 2 s. Values shown are medians of the last few
     readings, as PDVController shows them.
  4. "<module> <dBm>" sets that module's signal input the way PDVController does: the firmware turns
     the attenuator until the signal input reads that power (Q command); once it is within 0.1 dB for
     2 s, the attenuator is locked where it is (B command), which ends the firmware's control loop.
     If the signal input stops getting closer, the laser is too weak and the module is fully
     attenuated. The reference attenuator stays at full attenuation.
  5. Safety checks run every round. If one trips, every module is set to full attenuation.
  6. Quitting - q, Ctrl+C or closing the window - sets every module to full attenuation again.

Columns
  Set-point     the signal input you asked for
  Signal input  P1: the signal power measured after the attenuator
  Attenuation   A1: the signal attenuator (40 dB = fully attenuated)
  Probe signal  P3: the light coming back from the probe, in dBm and in watts

Usage (needs: py -m pip install pyserial)
  py "PDV Signal Control R1_Serial.py"              find the controller automatically
  py "PDV Signal Control R1_Serial.py" --port COM8  use a given port
  py "PDV Signal Control R1_Serial.py" --read-only  only read; never write anything to the PDV

The attenuators protect the PDV receivers, not people (TS&I software manual 1.2). Treat the probe
output with the same care as the laser itself.
"""
import argparse
import ctypes
import os
import signal
import statistics
import sys
import threading
import time
from collections import deque
from datetime import datetime

import msvcrt
import serial
import serial.tools.list_ports

# Controller and protocol: TS&I README, plus what we measured on our controller on 2026-12-07
PDV_USB_ID = (0x0483, 0xA228)          # USB vendor/product ID of our controller ("PDV Controller")
BAUD = 115200                          # README: 115200 baud, 8N1
CHANNELS = ("P1", "P2", "P3", "A1", "A2")  # README: what PDVController reads every round
COMMAND_GAP_S = 0.10                   # README: 100 ms between commands (16-slot units need it)
REPLY_TIMEOUT_S = 1.5                  # README: serial receive timeout
PRESENCE_TIMEOUT_S = 5.0               # README: 5 s for C?; ours always takes about 1.8 s
FULL_ATTENUATION_DB = 40.0
ATTENUATED_DB = 39.5                   # an attenuator reading this or more counts as fully closed

# Set-points and display
SETPOINT_RANGE_DBM = (-20.0, 10.0)     # the low end is kept clear of the -25 dBm laser-off check
SMOOTHING = {"P1": 5, "P2": 5, "P3": 5, "A1": 3, "A2": 3}  # README: median-filter windows
DISPLAY_PERIOD_S = 2.0
RECONNECT_PERIOD_S = 3.0

# Set-point loop (README: Closed-Loop Auto-Tune; values as in PDVController 5.10)
CONVERGED_BAND_DB = 0.101              # converged once the signal input stays this close ...
CONVERGED_HOLD_S = 2.0                 # ... for this long
STALL_PROGRESS_DB = 0.1                # not enough laser power: no closer by this much ...
STALL_TIMEOUT_S = 6.0                  # ... in this long
FLOOR_TIMEOUT_S = 30.0                 # no signal at all this long after a set-point: give up

# Safety (README: Overpower Guard and Safety Logic; TS&I software manual section 3)
INPUT_LIMIT_DBM = 26.5                 # laser power arriving at a module (P + A)
SETPOINT_MARGIN_DB = 2.0               # signal input this far above its set-point = overpower
INSTABILITY_ROUNDS = 4                 # over 2 dB off the set-point and drifting further more often: unstable
TUNING_OVERSHOOT_DB = 5.0              # ours, not TS&I's: the same check, looser, while tuning
RECEIVER_LIMIT_DBM = 7.5               # manual: 7.5 dBm; README: 7 mW (8.5 dBm). We use the lower.
LASER_OFF_DBM = -25.0                  # signal input below this ...
LASER_OFF_ROUNDS = 12                  # ... for this many rounds, attenuator open: laser off
FAILED_READS_BEFORE_RECONNECT = 3
ATTENUATION_CONFIRM_S = 5.0            # send full attenuation again if A1/A2 don't show it by then

HELP = ("<module> <dBm> = set a signal input (e.g. 1 -10) | all <dBm> | <module> off | "
        "off = all off | q = quit")

# Closing the window (or Ctrl+Break) must not leave a laser turned up with nothing watching it.
# Windows runs this handler on a thread of its own and ends the process about 5 s later, so the
# handler asks the main loop to stop, then waits until shutdown() has set full attenuation.
stop_requested = threading.Event()
shutdown_done = threading.Event()


@ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
def on_console_event(event):
    if event == 0:                     # Ctrl+C: let Python raise KeyboardInterrupt as usual
        return 0
    stop_requested.set()
    shutdown_done.wait(4.5)
    return 1


def mw(dbm):
    return 10 ** (dbm / 10)


class LinkError(Exception):
    """The controller stopped answering, or its port went away."""


class PdvLink:
    """The serial conversation with the controller. Every command goes out in one write
    (README: commands batched into one write are silently lost), 100 ms after the previous one."""

    def __init__(self, port_name):
        self.port_name = port_name
        self.port = serial.Serial()
        self.port.port = port_name
        self.port.baudrate = BAUD
        self.port.timeout = 0.02
        self.port.dtr = self.port.rts = False  # control lines low, as PDVController's .NET port has them
        self.port.open()
        self.capacity = 0          # number of slots in the controller (from C?)
        self.width = 1             # digits in a module number: 1 below 10 slots, otherwise 2
        self.terminator = b""      # sent after every command: nothing below 10 slots, otherwise CR
        self.last_io = 0.0
        self.failed_reads = 0

    def close(self):
        try:
            self.port.close()
        except serial.SerialException:
            pass

    # ---- the commands this script uses ----
    def detect(self):
        """Ask which slots hold a module (C?, always sent bare). Sets the command format from the
        number of slots and returns the occupied slot numbers, counting from 1."""
        reply = self.query("C?", timeout=PRESENCE_TIMEOUT_S)
        bits = reply.strip().decode("ascii", "replace")
        if not bits or set(bits) - {"0", "1"}:
            raise LinkError(f"no valid answer to C? (got {reply!r})")
        self.capacity = len(bits)
        self.width = 1 if self.capacity < 10 else 2
        self.terminator = b"" if self.capacity < 10 else b"\r"
        return [slot for slot, bit in enumerate(bits, start=1) if bit == "1"]

    def serial_number(self, slot):
        reply = self.query(f"S{self.address(slot)}?", until=None)   # 26 bytes, no terminator
        return reply.replace(b"\x00", b"").decode("ascii", "replace").strip() or "?"

    def read_channel(self, channel):
        """One reading per slot, e.g. read_channel("P3") -> [-52.37, None, ...] (None = empty
        slot), or None if no valid reply came. Reply: LF, 8 bytes per slot (a number padded with
        NULs), CR. Raises LinkError after several failed reads in a row."""
        for _ in range(2):                                   # README: a lost poll is retried once
            body = self.query(channel + "?").strip(b"\r\n")
            if len(body) == 8 * self.capacity:
                self.failed_reads = 0
                return [number(body[i:i + 8]) for i in range(0, len(body), 8)]
        self.failed_reads += 1
        if self.failed_reads >= FAILED_READS_BEFORE_RECONNECT:
            raise LinkError("the controller stopped answering")
        return None

    def set_attenuation(self, slot, channel, db):
        """B: set an attenuator (channel 1 = signal, 2 = reference), e.g. "B11 +05.3", in
        PDVController's format. Also ends that module's firmware control loop (README)."""
        db = min(max(db, 0.0), FULL_ATTENUATION_DB)
        self.send(f"B{self.address(slot)}{channel} +{db:04.1f}")

    def set_target(self, slot, dbm):
        """Q: the firmware turns the signal attenuator until the signal input reads dbm, e.g.
        "Q11 -05.0", in PDVController's format."""
        self.send(f"Q{self.address(slot)}1 {'-' if dbm < 0 else '+'}{abs(dbm):04.1f}")

    # ---- plumbing ----
    def address(self, slot):
        return f"{slot:0{self.width}d}"

    def query(self, command, timeout=None, until=b"\r"):
        """Send a query and return the reply (b"" if none came). Stops at `until`; with
        until=None, stops once the line has been quiet for 0.15 s."""
        self.send(command)
        timeout = timeout or REPLY_TIMEOUT_S
        reply = bytearray()
        start = last = time.monotonic()
        while True:
            try:
                chunk = self.port.read(256)
            except serial.SerialException as err:
                raise LinkError(f"port error: {err}") from err
            now = time.monotonic()
            if chunk:
                reply += chunk
                last = now
                if until and reply.endswith(until):
                    break
            elif reply and now - last > 0.15:
                break
            elif not reply and now - start > timeout:
                break
        self.last_io = time.monotonic()
        return bytes(reply)

    def send(self, command):
        """Send one command, 100 ms after the previous one. Our firmware sends nothing back for
        B or Q (measured)."""
        wait = self.last_io + COMMAND_GAP_S - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            self.port.reset_input_buffer()       # drop anything that arrived late
            self.port.write(command.encode("ascii") + self.terminator)
        except serial.SerialException as err:
            raise LinkError(f"port error: {err}") from err
        self.last_io = time.monotonic()


def number(field):
    text = field.replace(b"\x00", b"").strip()
    try:
        return float(text) if text else None
    except ValueError:
        return None


class Module:
    """One PDV module: its recent readings, its signal set-point, and what we are doing with it.

    state: "attenuating" (full attenuation sent, not yet seen in A1/A2), "attenuated",
           "tuning" (Q sent; the firmware is turning the attenuator), "set" (attenuator locked
           at the set-point), "read only", or "lost" (no connection)."""

    def __init__(self, slot, serial_no):
        self.slot = slot
        self.serial_no = serial_no
        self.readings = {ch: deque(maxlen=n) for ch, n in SMOOTHING.items()}
        self.target = None          # signal set-point, dBm
        self.state = "attenuated"
        self.since = time.monotonic()
        self.in_band_since = None   # tuning: when P1 came within CONVERGED_BAND_DB of the target
        self.best_error = None      # tuning: P1's closest approach to the target so far ...
        self.progress_at = None     # ... and when it last got STALL_PROGRESS_DB closer
        self.locked_at = None       # set: where the attenuator was locked
        self.low_rounds = 0         # rounds in a row that look like the laser is off
        self.drift_rounds = 0       # set: rounds on which P1 drifted further from the set-point ...
        self.last_error = 0.0       # ... and its last distance from it

    def set_state(self, state):
        self.state = state
        self.since = time.monotonic()

    def add(self, channel, value):
        if value is not None:
            self.readings[channel].append(value)

    def value(self, channel):
        """Median of the recent readings (None until one has arrived)."""
        recent = self.readings[channel]
        return statistics.median(recent) if recent else None

    def last(self, channel):
        recent = self.readings[channel]
        return recent[-1] if recent else None

    def armed(self):
        """README: the safety checks start once all five readings have arrived."""
        return all(self.readings[ch] for ch in CHANNELS)

    def forget_readings(self):
        """After a change we caused, readings from before it must not count."""
        for recent in self.readings.values():
            recent.clear()


class SignalControl:
    """Everything the script does: connection, set-points, safety checks, keyboard and screen."""

    def __init__(self, port_name, read_only):
        self.port_name = port_name          # None = find the controller by its USB ID
        self.read_only = read_only
        self.link = None
        self.ever_connected = False
        self.modules = []
        self.events = deque(maxlen=6)       # recent messages, shown under the table
        self.typed = ""                     # the command being typed
        self.problems = set()               # (slot, check) that failed in the last round

    # ---- connection ---------------------------------------------------------------------
    def connect(self):
        port = self.port_name or find_controller()
        if not port:
            ports = ", ".join(p.device for p in serial.tools.list_ports.comports()) or "none"
            raise LinkError(f"no PDV controller found by its USB ID (ports here: {ports}). "
                            "Try --port COMx.")
        try:
            link = PdvLink(port)
        except serial.SerialException as err:
            hint = ("another program has it open. Is PDVController running, in any Windows session?"
                    if "denied" in str(err).lower() else "is the controller plugged in and switched on?")
            raise LinkError(f"cannot open {port}: {hint}") from err
        try:
            slots = link.detect()
            modules = [Module(slot, link.serial_number(slot)) for slot in slots]
        except LinkError:
            link.close()
            raise
        self.link, self.modules, self.ever_connected = link, modules, True
        self.problems = set()
        if self.read_only:
            for m in modules:
                m.set_state("read only")
        else:
            self.attenuate(modules)
        found = f"modules in slots {', '.join(map(str, slots))}" if slots else "no modules found"
        self.log(f"Connected on {port}: {found}"
                 + ("" if self.read_only or not slots else "; all set to full attenuation"))

    def reconnect(self, error):
        """Try to reconnect every few seconds. Returns False if the user quits meanwhile."""
        if self.link:
            self.link.close()
        self.link = None
        for m in self.modules:
            m.target = None
            m.forget_readings()
            m.set_state("lost")
        self.log(f"Connection lost ({error}). Retrying every {RECONNECT_PERIOD_S:.0f} s; q to quit.")
        while True:
            self.draw()
            retry_at = time.monotonic() + RECONNECT_PERIOD_S
            while time.monotonic() < retry_at:
                if not self.handle_keys() or stop_requested.is_set():
                    return False
                time.sleep(0.05)
            try:
                self.connect()                  # connecting sets full attenuation again
                return True
            except LinkError as err:
                self.log(f"Reconnect failed: {err}")

    def shutdown(self):
        """Set every module to full attenuation (unless read-only), check A1/A2, close the port.
        Returns a sentence for the user."""
        try:
            if self.read_only or not self.ever_connected:
                return "Nothing was written to the PDV."
            if self.link is None:
                return ("WARNING: the connection was lost, so the attenuators could not be reset. "
                        "Reconnect (this script or PDVController) to set full attenuation.")
            self.attenuate(self.modules)
            for _ in range(3):
                if self.all_attenuated_now():
                    return "All modules set to full attenuation (A1 and A2 read back 40 dB)."
                time.sleep(0.3)
            return ("WARNING: full attenuation was sent, but A1/A2 did not confirm it. "
                    "Use Full Attenuation in PDVController.")
        except LinkError as err:
            return f"WARNING: could not set full attenuation ({err})."
        finally:
            if self.link:
                self.link.close()
            shutdown_done.set()

    def all_attenuated_now(self):
        a1, a2 = self.link.read_channel("A1"), self.link.read_channel("A2")
        return bool(a1 and a2) and all(
            min(a1[m.slot - 1] or 0.0, a2[m.slot - 1] or 0.0) >= ATTENUATED_DB for m in self.modules)

    # ---- each round -----------------------------------------------------------------------
    def read(self, channel):
        values = self.link.read_channel(channel)
        if values:
            for m in self.modules:
                m.add(channel, values[m.slot - 1])

    def after_round(self):
        """Once all five channels have been read: follow set-points, check attenuation, safety."""
        now = time.monotonic()
        for m in self.modules:
            if m.state == "attenuating":
                self.confirm_attenuation(m, now)
            elif m.state == "tuning":
                self.follow_tuning(m, now)
        self.check_safety()

    def confirm_attenuation(self, m, now):
        a1, a2 = m.last("A1"), m.last("A2")
        if a1 is not None and a2 is not None and min(a1, a2) >= ATTENUATED_DB:
            m.set_state("attenuated")
        elif now - m.since > ATTENUATION_CONFIRM_S:
            self.log(f"Module {m.slot}: attenuators not at {FULL_ATTENUATION_DB:.0f} dB yet; "
                     "sending again")
            self.attenuate([m])

    def follow_tuning(self, m, now):
        """As PDVController does it: converged once P1, rounded to 0.1 dB, equals the target or stays
        within 0.1 dB of it for 2 s; then lock the attenuator where it is (B), which ends the
        firmware's control loop. Gives up (full attenuation) if P1, once off the floor, gets no
        0.1 dB closer in 6 s, or never leaves the floor in 30 s."""
        p1, a1 = m.value("P1"), m.last("A1")
        if p1 is None or a1 is None:
            return
        error = abs(round(p1, 1) - m.target)
        if error <= CONVERGED_BAND_DB:
            if m.in_band_since is None:
                m.in_band_since = now
            if error == 0 or now - m.in_band_since >= CONVERGED_HOLD_S:
                self.link.set_attenuation(m.slot, 1, a1)
                m.locked_at = a1
                m.set_state("set")
                self.log(f"Module {m.slot}: reached {m.target:+.1f} dBm; attenuator locked at {a1:.1f} dB")
            return
        m.in_band_since = None
        if p1 <= LASER_OFF_DBM:                    # still at the floor
            given_up = now - m.since >= FLOOR_TIMEOUT_S
        elif m.best_error is None or error < m.best_error - STALL_PROGRESS_DB:
            m.best_error, m.progress_at, given_up = error, now, False
        else:
            given_up = now - m.progress_at >= STALL_TIMEOUT_S
        if given_up:
            self.log(f"Module {m.slot}: not enough laser power for {m.target:+.1f} dBm; "
                     "set to full attenuation")
            self.attenuate([m])

    def check_safety(self):
        """Run the safety checks. If one fails while any module is tuning or set, set every
        module to full attenuation, the failing one first. Otherwise just report it, once."""
        problems = {}
        for m in self.modules:
            for check, text in self.find_problems(m):
                problems[(m.slot, check)] = (m, text)
        new = [key for key in problems if key not in self.problems]
        self.problems = set(problems)
        if not problems:
            return
        if self.read_only or not any(m.state in ("tuning", "set") for m in self.modules):
            note = "read-only, nothing done" if self.read_only else "already fully attenuated"
            for key in new:
                m, text = problems[key]
                self.log(f"WARNING ({note}): module {m.slot}: {text}")
            return
        culprit, text = next(iter(problems.values()))
        self.attenuate([culprit] + [m for m in self.modules if m is not culprit])
        self.log(f"SAFETY: module {culprit.slot}: {text}. All modules set to full attenuation.")

    def find_problems(self, m):
        """(check, description) for every safety check this module fails right now."""
        if not m.armed():
            return []
        p1, p2, p3, a1, a2 = (m.value(ch) for ch in CHANNELS)
        m.low_rounds = m.low_rounds + 1 if p1 < LASER_OFF_DBM and a1 < ATTENUATED_DB else 0
        error = abs(p1 - m.target) if m.state == "set" and p1 > LASER_OFF_DBM else 0.0
        if error > SETPOINT_MARGIN_DB:
            m.drift_rounds += error > m.last_error
            m.last_error = error
        else:
            m.drift_rounds, m.last_error = 0, 0.0
        found = []
        laser_in = max(p1 + a1, p2 + a2)
        if laser_in > INPUT_LIMIT_DBM:
            found.append(("input", f"laser input {laser_in:.1f} dBm is above {INPUT_LIMIT_DBM} dBm"))
        if m.state == "set" and p1 > m.target + SETPOINT_MARGIN_DB:
            found.append(("set-point", f"signal input {p1:+.2f} dBm is over {SETPOINT_MARGIN_DB:.0f} dB "
                                       f"above its {m.target:+.1f} dBm set-point"))
        if m.drift_rounds > INSTABILITY_ROUNDS:
            found.append(("instability", f"signal input {p1:+.2f} dBm keeps drifting from its "
                                         f"{m.target:+.1f} dBm set-point (laser unstable?)"))
        if m.state == "tuning" and p1 > m.target + TUNING_OVERSHOOT_DB:
            found.append(("overshoot", f"signal input {p1:+.2f} dBm overshot its {m.target:+.1f} dBm "
                                       f"set-point by over {TUNING_OVERSHOOT_DB:.0f} dB while tuning"))
        receiver = mw(p2) + mw(p3)
        if receiver > mw(RECEIVER_LIMIT_DBM):
            found.append(("receiver", f"receiver power {receiver:.2f} mW is above "
                                      f"{mw(RECEIVER_LIMIT_DBM):.2f} mW"))
        if m.low_rounds >= LASER_OFF_ROUNDS:
            found.append(("laser off", f"signal input below {LASER_OFF_DBM:.0f} dBm for "
                                       f"{LASER_OFF_ROUNDS} rounds with the attenuator open (laser off?)"))
        return found

    # ---- commands ---------------------------------------------------------------------------
    def attenuate(self, modules):
        """Full attenuation on both channels of each module, in the order given. Ends set-points."""
        if self.read_only:
            return
        for m in modules:
            self.link.set_attenuation(m.slot, 1, FULL_ATTENUATION_DB)
            self.link.set_attenuation(m.slot, 2, FULL_ATTENUATION_DB)
            m.target = None
            m.low_rounds = 0
            m.forget_readings()
            m.set_state("attenuating")

    def set_signal(self, m, target):
        self.link.set_target(m.slot, target)
        m.target = target
        m.in_band_since = m.best_error = m.progress_at = None
        m.low_rounds = m.drift_rounds = 0
        m.last_error = 0.0
        m.forget_readings()
        m.set_state("tuning")

    def run_command(self, text):
        """Carry out one typed command. Returns False for quit."""
        words = text.lower().split()
        if not words:
            return True
        if words[0] in ("q", "quit", "exit"):
            return False
        if self.read_only:
            self.log("Read-only: restart without --read-only to change anything.")
        elif self.link is None:
            self.log("Not connected. Wait for the reconnect, or q to quit.")
        elif words in (["off"], ["all", "off"]):
            self.attenuate(self.modules)
            self.log("All modules set to full attenuation.")
        elif len(words) == 2 and words[0] == "all":
            self.command_setpoint(self.modules, words[1])
        elif len(words) == 2:
            module = next((m for m in self.modules if str(m.slot) == words[0]), None)
            if module is None:
                self.log(f"No module in slot {words[0]}. Modules: "
                         f"{', '.join(str(m.slot) for m in self.modules) or 'none'}.")
            elif words[1] == "off":
                self.attenuate([module])
                self.log(f"Module {module.slot}: set to full attenuation.")
            else:
                self.command_setpoint([module], words[1])
        else:
            self.log(f"Not understood: '{text}'.")
        return True

    def command_setpoint(self, modules, word):
        try:
            target = round(float(word), 1)             # PDVController takes 0.1 dB steps too
        except ValueError:
            self.log(f"Not understood: '{word}' is not a number of dBm.")
            return
        low, high = SETPOINT_RANGE_DBM
        if not low <= target <= high:                  # also rejects nan and inf
            self.log(f"Set-points must be between {low:+.0f} and {high:+.0f} dBm.")
            return
        if not modules:
            self.log("No modules to set.")
            return
        for m in modules:
            self.set_signal(m, target)
        which = "all modules" if len(modules) > 1 else f"module {modules[0].slot}"
        self.log(f"Signal set-point {target:+.1f} dBm sent to {which}; tuning")

    # ---- keyboard and screen ------------------------------------------------------------------
    def handle_keys(self):
        """Take whatever has been typed, without waiting. Returns False when the user quits."""
        typed = self.typed
        while msvcrt.kbhit():
            key = msvcrt.getwch()
            if key in ("\x00", "\xe0"):          # arrow or function key: skip its second code too
                msvcrt.getwch()
            elif key == "\x03":                  # Ctrl+C arriving as a key
                raise KeyboardInterrupt
            elif key == "\r":
                line, typed = typed, ""
                self.typed = ""
                if not self.run_command(line):
                    return False
                self.draw()
            elif key == "\b":
                typed = typed[:-1]
            elif key == "\x1b":                  # Esc clears the line
                typed = ""
            elif key.isprintable():
                typed += key
        if typed != self.typed:
            self.typed = typed
            sys.stdout.write("\r\x1b[2K> " + typed)
            sys.stdout.flush()
        return True

    def log(self, text):
        self.events.append(f"{datetime.now():%H:%M:%S}  {text}")

    def draw(self):
        """Redraw the whole screen (cursor home, clear) and put the half-typed command back."""
        if self.link:
            where = f"{self.link.port_name} | {self.link.capacity}-slot controller"
        else:
            where = "NOT CONNECTED"
        lines = [f"PDV Signal Control R1 (serial) | {where} | {datetime.now():%H:%M:%S} | "
                 f"refreshes every {DISPLAY_PERIOD_S:.0f} s"]
        if self.read_only:
            lines.append("READ-ONLY: nothing is written to the PDV.")
        lines += ["", f"{'Module':<8}{'Serial':<15}{'Set-point':<11}{'Signal input':<14}"
                      f"{'Attenuation':<13}{'Probe signal':<22}State"]
        for m in self.modules:
            p3 = m.value("P3")
            lines.append(f"{m.slot:<8}{m.serial_no:<15}{dbm_text(m.target, 1):<11}"
                         f"{dbm_text(m.value('P1')):<14}{db_text(m.value('A1')):<13}"
                         f"{dbm_text(p3):<11}{watts_text(p3):<11}{self.status_text(m)}")
        lines += ["", "Recent:"] + [f"  {event}" for event in self.events]
        lines += ["", "q = quit" if self.read_only else HELP]
        sys.stdout.write("\x1b[H\x1b[J" + "\n".join(lines) + "\n> " + self.typed)
        sys.stdout.flush()

    def status_text(self, m):
        if m.state == "tuning":
            return f"tuning ({time.monotonic() - m.since:.0f} s)"
        if m.state == "set":
            return f"set (attenuator locked at {m.locked_at:.1f} dB)"
        if m.state == "attenuated":
            return "fully attenuated"
        if m.state == "attenuating":
            return "attenuating..."
        return m.state


def dbm_text(value, decimals=2):
    return "--" if value is None else f"{value:+.{decimals}f} dBm"


def db_text(value):
    return "--" if value is None else f"{value:.2f} dB"


def watts_text(dbm):
    """dBm as watts with a readable unit, e.g. -52.37 dBm -> '5.8 nW'."""
    if dbm is None:
        return ""
    watts = mw(dbm) / 1000
    for scale, unit in ((1e-3, "mW"), (1e-6, "µW"), (1e-9, "nW")):
        if watts >= scale:
            return f"{watts / scale:.1f} {unit}"
    return f"{watts / 1e-12:.1f} pW"


def find_controller():
    """The COM port with the PDV controller's USB ID. Nothing is sent to any port."""
    for port in serial.tools.list_ports.comports():
        if (port.vid, port.pid) == PDV_USB_ID:
            return port.device
    return None


def run(app):
    """Read the five channels round after round, check the keyboard between reads, and redraw
    the screen every DISPLAY_PERIOD_S. Returns when the user quits or the window is closing."""
    next_draw = 0.0
    while True:
        try:
            for channel in CHANNELS:
                app.read(channel)
                if not app.handle_keys() or stop_requested.is_set():
                    return
            app.after_round()
        except LinkError as err:
            if not app.reconnect(err):
                return
            next_draw = 0.0
        if time.monotonic() >= next_draw:
            app.draw()
            next_draw = time.monotonic() + DISPLAY_PERIOD_S


def main():
    parser = argparse.ArgumentParser(description="Set PDV signal inputs and watch the probe signal.")
    parser.add_argument("--port", help="serial port, e.g. COM8 (default: find it by its USB ID)")
    parser.add_argument("--read-only", action="store_true",
                        help="only read; never write anything to the PDV")
    args = parser.parse_args()
    os.system("")  # makes the Windows console obey the escape codes that redraw the screen
    ctypes.windll.kernel32.SetConsoleCtrlHandler(on_console_event, True)
    app = SignalControl(args.port, args.read_only)
    print("Connecting to the PDV controller ...")
    try:
        app.connect()
        run(app)
    except LinkError as err:
        print(f"\nCould not connect: {err}")
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)   # a second Ctrl+C must not cut this short
        message = app.shutdown()
        try:
            print("\n\n" + message)
        except OSError:                                # the window is already closing
            pass


if __name__ == "__main__":
    main()
