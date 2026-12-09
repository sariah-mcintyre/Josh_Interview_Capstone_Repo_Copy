"""
PDV Signal Control R2_PDVController - set each PDV module's signal input and watch its probe signal through
TS&I's PDVController program, so that PDVController's own tuning and safety checks stay in charge.
Details and test results: "PDV Signal Control R2_PDVController README.md". (R1_Serial skips PDVController.)

ONE-TIME SETUP - needs an administrator once per PC (our custom GUI should do this on its first run)
  PDVController's "Broadcast probe values" WebSocket listens on http://*:9988/. Windows lets only an
  administrator open that address unless it has been reserved, once, from a terminal run as administrator:
      netsh http add urlacl url=http://*:9988/ user=Everyone      reserve (done on the lab PC 2026-12-07)
      netsh http show urlacl url=http://*:9988/                     check (no administrator needed)
      netsh http delete urlacl url=http://*:9988/                   undo
  Without it, PDVController must run as administrator, and then so must this script, because Windows does
  not let a normal program operate an elevated program's window. On first run our GUI should check with
  "show" and, if the reservation is missing, ask the user and run "add" elevated, which raises Windows'
  administrator (UAC) prompt:
      ctypes.windll.shell32.ShellExecuteW(None, "runas", "netsh",
                                          "http add urlacl url=http://*:9988/ user=Everyone", None, 0)
  This script warns at start-up if the reservation is missing.

How it works
  PDVController has no command interface (its WebSocket only sends probe readings out), so this script
    - reads each module's probe signal from the WebSocket, which PDVController sends once a second,
    - reads each module's set-point, signal input and attenuation off its tile in PDVController's window,
    - types set-points into the tiles through Windows UI Automation (the interface screen readers use).
  PDVController then tunes the attenuator and runs all of its safety checks, as if a person had typed it.
  It works with PDVController minimized or behind other windows. Windows gives keyboard focus only to a
  window that is not minimized, so for each set-point a minimized PDVController is restored, without
  activating it, for about 0.05 s.

Usage (needs: py -m pip install comtypes websocket-client pyserial)
  py "PDV Signal Control R2_PDVController.py"              use the running PDVController, or start it
  py "PDV Signal Control R2_PDVController.py" --minimize   ... and minimize its window
  Then type "1 -10" (module 1 to -10 dBm), "all -10", "off" (Full Attenuation) or "q" (attenuate and quit).
"""
import argparse
import ctypes
import json
import msvcrt
import os
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import comtypes.client
import serial.tools.list_ports
import websocket

comtypes.client.GetModule("UIAutomationCore.dll")      # builds the UI Automation wrappers (first run only)
from comtypes.gen import UIAutomationClient as UIA      # noqa: E402  (exists only after the line above)

PDVCONTROLLER = Path(r"C:\Program Files (x86)\TSI\PDVController\PDVController.exe")
SETTINGS = Path(r"C:\ProgramData\TSI\PDV\PdvEntity")    # PDVController saves each option as <name>.config
WEBSOCKET_URL = "ws://localhost:9988/"
URL_RESERVATION = "http://*:9988/"
PDV_USB_ID = (0x0483, 0xA228)                           # USB vendor/product ID of the PDV controller
NEEDED_OPTIONS = ("Auto-attenuate on over power", "In-place module editing",
                  "Broadcast probe values (TCP web socket port 9988)")
SETPOINT_RANGE_DBM = (-20.0, 10.0)                      # same limits as R1_Serial
SIGNAL_FLOOR_DBM, PROBE_FLOOR_DBM = -25.0, -30.0        # PDVController shows nothing lower than these
ATTENUATED_DB = 39.5                                    # an attenuator at this or more counts as fully closed
DISPLAY_PERIOD_S = 2.0
PROBE_STALE_S = 3.0                                     # WebSocket readings older than this are not shown
HELP = "<module> <dBm> = set a signal input (e.g. 1 -10) | all <dBm> | off = full attenuation | q = quit"

user32 = ctypes.windll.user32
SW_SHOWNOACTIVATE, SW_SHOWMINNOACTIVE, VK_CONTROL, WM_CLOSE = 4, 7, 0x11, 0x0010
uia = comtypes.client.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
RAW_VIEW = uia.CreateCacheRequest()                    # search every element, hidden ones included
RAW_VIEW.TreeFilter = uia.RawViewCondition

# Closing this window must not leave a laser turned up. Windows runs this handler on its own thread and
# ends the process about 5 s later, so the handler stops the main loop and waits for shutdown().
stop_requested, shutdown_done = threading.Event(), threading.Event()


@ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
def on_console_event(event):
    if event == 0:                     # Ctrl+C: Python raises KeyboardInterrupt as usual
        return 0
    stop_requested.set()
    shutdown_done.wait(4.5)
    return 1


class PdvError(Exception):
    """PDVController is missing, or did not do what it was asked."""


class SetpointMismatch(PdvError):
    """PDVController took a set-point other than the one entered."""


# ---- UI Automation -------------------------------------------------------------------------------------
def find_all(parent, prop, value, scope=UIA.TreeScope_Descendants):
    found = parent.FindAllBuildCache(scope, uia.CreatePropertyCondition(prop, value), RAW_VIEW)
    return [found.GetElement(i) for i in range(found.Length)]


def find(parent, automation_id, scope=UIA.TreeScope_Descendants):
    """The element with this AutomationId (its name in PDVController's code), or None."""
    condition = uia.CreatePropertyCondition(UIA.UIA_AutomationIdPropertyId, automation_id)
    return parent.FindFirstBuildCache(scope, condition, RAW_VIEW) or None


def pattern(element, name):
    """One of an element's control patterns, e.g. pattern(box, "Value").SetValue("-10.0")."""
    found = element.GetCurrentPattern(getattr(UIA, f"UIA_{name}PatternId"))
    return found.QueryInterface(getattr(UIA, f"IUIAutomation{name}Pattern"))


def wait_for(get, timeout=3.0):
    """Call get() until it returns something; PdvError after timeout seconds."""
    deadline = time.monotonic() + timeout
    while not (result := get()):
        if time.monotonic() > deadline:
            raise PdvError("PDVController did not respond in time")
        time.sleep(0.05)
    return result


def main_window():
    return find(uia.GetRootElement(), "MainWindow1", UIA.TreeScope_Children)


def give_focus_back(hwnd):
    if hwnd and hwnd != user32.GetForegroundWindow():
        try:
            uia.ElementFromHandle(hwnd).SetFocus()
        except comtypes.COMError:
            pass


class PdvController:
    """PDVController's main window, operated through UI Automation."""

    def __init__(self, window, started_here):
        self.window = window
        self.hwnd = window.CurrentNativeWindowHandle
        self.started_here = started_here

    @classmethod
    def attach(cls):
        """Use the running PDVController, or start it on the PDV controller's COM port."""
        if window := main_window():
            return cls(window, started_here=False)
        port = next((p.device for p in serial.tools.list_ports.comports() if (p.vid, p.pid) == PDV_USB_ID), None)
        if port is None:
            raise PdvError("PDVController is not running and no PDV controller is plugged in")
        subprocess.Popen([PDVCONTROLLER, "--port", port], cwd=PDVCONTROLLER.parent)
        pdv = cls(wait_for(main_window, timeout=30), started_here=True)
        wait_for(pdv.modules, timeout=30)       # connected once the tiles of the present modules are enabled
        return pdv

    def modules(self):
        """{module number: tile}. PDVController disables the tiles of empty slots."""
        tiles = find_all(self.window, UIA.UIA_ClassNamePropertyId, "SinglePDVController", UIA.TreeScope_Children)
        return {int(find(t, "ModuleNameLabel").CurrentName.split()[-1]): t for t in tiles if t.CurrentIsEnabled}

    def read(self, tile):
        """The tile's set-point, signal input (P1), signal attenuation (A1) and probe signal (P3), as numbers
        (None where PDVController shows dashes). A1 comes from a hidden label that holds the raw number."""
        return (number(pattern(find(tile, "ProbeDBmValueText"), "Value").CurrentValue),
                number(find(tile, "ProbeDBmActualValueText").CurrentName),
                number(find(tile, "A1Text").CurrentName),
                number(find(tile, "SignalValueText").CurrentName))

    def set_signal(self, tile, dbm):
        """Enter a signal set-point. PDVController reads the box when it loses focus, and Windows allows that
        only in a window that is not minimized, so a minimized PDVController is restored, without activating
        it, for the 0.05 s this takes. PDVController rewrites the box once it has taken the value, which
        removes the leading space typed here: that is how we know it took it."""
        box = find(tile, "ProbeDBmValueText")
        value = pattern(box, "Value")
        while user32.GetAsyncKeyState(VK_CONTROL) & 0x8000:    # with Ctrl down, PDVController copies the
            time.sleep(0.05)                                    # set-point to every module
        previous, before, minimized = user32.GetForegroundWindow(), value.CurrentValue, user32.IsIconic(self.hwnd)
        if minimized:
            user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
        try:
            box.SetFocus()
            value.SetValue(f" {dbm:.1f}")
            find(tile, "IsActiveCheckbox").SetFocus()           # focus leaves the box: PDVController reads it
        except comtypes.COMError as err:
            raise PdvError(f"PDVController's window refused the set-point (error {err.hresult & 0xFFFFFFFF:#x})")
        finally:
            if minimized:
                user32.ShowWindow(self.hwnd, SW_SHOWMINNOACTIVE)
            give_focus_back(previous)
            taken = not value.CurrentValue.startswith(" ")
            if not taken:
                value.SetValue(before)                          # leave no unsent value in the box
        if not taken:
            raise PdvError("PDVController did not take the set-point")
        shown = value.CurrentValue
        if number(shown) != round(dbm, 1):
            raise SetpointMismatch(f"PDVController shows a set-point of {shown} instead")

    def full_attenuation(self):
        """Press the Full Attenuation button and wait until every attenuator reads 40 dB. Returns True if they
        do. The button lives in PDVController's side panel and exists only once the panel has been opened;
        this works while PDVController is minimized. PDVController ignores a press within 5 s of its previous
        full attenuation, so if the attenuators don't follow, the button is pressed again after that."""
        for _ in range(2):
            previous = user32.GetForegroundWindow()
            panel = pattern(find(self.window, "ExpanderPanel"), "ExpandCollapse")
            panel.Expand()
            pattern(wait_for(lambda: find(self.window, "FullAttenuation")), "Invoke").Invoke()
            panel.Collapse()
            give_focus_back(previous)
            time.sleep(1.0)                     # let at least one round of fresh readings arrive
            try:
                wait_for(self.all_attenuated, timeout=4.5)
                return True
            except PdvError:
                pass
        return False

    def all_attenuated(self):
        """True if both attenuators of every module read 40 dB (hidden labels A1Text and A2Text hold them)."""
        return all(min(number(find(tile, "A1Text").CurrentName) or 0, number(find(tile, "A2Text").CurrentName) or 0)
                   >= ATTENUATED_DB for tile in self.modules().values())

    def close(self):
        """Close PDVController, which sets both attenuators of every module to 40 dB as it closes. Returns True
        once its window is gone. (UI Automation's Close did not reach a PDVController started by this script
        in testing; the window's own WM_CLOSE message does.)"""
        user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
        try:
            return wait_for(lambda: not user32.IsWindow(self.hwnd), timeout=10)
        except PdvError:
            return False

    def switch_on_options(self):
        """Switch on NEEDED_OPTIONS in PDVController's Options menu. Returns those that were off."""
        def menu_items(parent):
            return {m.CurrentName: m for m in find_all(parent, UIA.UIA_ControlTypePropertyId, UIA.UIA_MenuItemControlTypeId)}

        def open_submenu():                 # its items exist only once the menu is open
            items = menu_items(options)
            return items if all(name in items for name in NEEDED_OPTIONS) else None

        options = menu_items(find(self.window, "MainMenu"))["Options"]
        menu = pattern(options, "ExpandCollapse")
        menu.Expand()
        try:
            items = wait_for(open_submenu)
            switched = [name for name in NEEDED_OPTIONS if pattern(items[name], "Toggle").CurrentToggleState != 1]
            for name in switched:
                pattern(items[name], "Toggle").Toggle()
        finally:
            menu.Collapse()
        return switched

    def messages(self):
        """The first lines of PDVController's notifications and warning dialogs, the latter as 'title: line'.
        Menus, tooltips and drop-down lists are windows too, of class Popup, and are skipped."""
        top_level = find_all(uia.GetRootElement(), UIA.UIA_ProcessIdPropertyId, self.window.CurrentProcessId,
                             UIA.TreeScope_Children)
        owned = find_all(self.window, UIA.UIA_ControlTypePropertyId, UIA.UIA_WindowControlTypeId, UIA.TreeScope_Children)
        texts = []
        for window in top_level + owned:
            if (window.CurrentControlType == UIA.UIA_WindowControlTypeId and window.CurrentClassName != "Popup"
                    and window.CurrentNativeWindowHandle != self.hwnd):
                lines = [t.CurrentName.strip() for t in find_all(window, UIA.UIA_ControlTypePropertyId, UIA.UIA_TextControlTypeId)]
                first = next((line.splitlines()[0] for line in lines if line), "")
                title = "" if window.CurrentName in ("", "NotificationsWindow") else f"{window.CurrentName}: "
                texts.append(title + first)
        return texts


def setting(name, default):
    """A PDVController option as it saved it, e.g. setting("AutoAttenuateOnOverPower", "True")."""
    path = SETTINGS / f"{name}.config"
    return path.read_text().strip() if path.exists() else default


def url_reserved():
    """True if PDVController's WebSocket may listen without administrator rights (see the top of this file)."""
    shown = subprocess.run(["netsh", "http", "show", "urlacl", f"url={URL_RESERVATION}"], capture_output=True, text=True)
    return URL_RESERVATION in shown.stdout


class ProbeFeed:
    """Probe readings from PDVController's WebSocket, e.g. {"1": -30.0, "3": -30.0}, received on a
    background thread. PDVController sends one message a second, keyed by module number."""

    def __init__(self):
        self.latest, self.received_at, self.problem = {}, 0.0, "connecting"
        threading.Thread(target=self._receive, daemon=True).start()

    def _receive(self):
        while True:
            try:
                connection = websocket.create_connection(WEBSOCKET_URL, timeout=5)
                while True:
                    self.latest, self.received_at, self.problem = json.loads(connection.recv()), time.monotonic(), None
            except Exception as err:   # noqa: BLE001 - refused, closed or silent: try again shortly
                self.problem = str(err) or type(err).__name__
                time.sleep(2)

    def status(self):
        return "receiving" if self.problem is None and self.fresh() else f"no data ({self.problem or 'silent'})"

    def fresh(self):
        return time.monotonic() - self.received_at < PROBE_STALE_S

    def probe(self, module):
        return self.latest.get(str(module)) if self.fresh() else None


class SignalControl:
    """The terminal: keyboard, commands and the table."""

    def __init__(self, pdv):
        self.pdv = pdv
        self.probes = ProbeFeed()
        self.events = deque(maxlen=6)
        self.typed = ""
        self.shown_messages = set()
        self.reserved = url_reserved()

    def run(self):
        """Redraw every DISPLAY_PERIOD_S and handle the keyboard in between, until the user quits."""
        if not self.reserved:
            self.log(f"No URL reservation for {URL_RESERVATION}: the WebSocket works only if PDVController "
                     "runs as administrator (see the top of this script)")
        for name in self.pdv.switch_on_options():
            self.log(f"Switched on PDVController option '{name}'")
        next_draw = 0.0
        while not stop_requested.is_set():
            if not self.handle_keys():
                return
            if time.monotonic() >= next_draw:
                if not main_window():
                    raise PdvError("PDVController was closed (it fully attenuates every module as it closes)")
                self.collect_messages()
                self.draw()
                next_draw = time.monotonic() + DISPLAY_PERIOD_S
            time.sleep(0.05)

    def collect_messages(self):
        current = set(self.pdv.messages())
        for text in current - self.shown_messages:
            harmless = self.reserved and "launch app as admin" in text     # it says so whenever it isn't admin
            self.log(f"PDVController: {text}" + (" (not needed: the port is reserved)" if harmless else ""))
        self.shown_messages = current

    def run_command(self, text):
        """Carry out one typed command. Returns False for quit."""
        words = text.lower().split()
        modules = self.pdv.modules()
        if not words:
            pass
        elif words[0] in ("q", "quit", "exit"):
            return False
        elif words in (["off"], ["all", "off"]):
            self.attenuate("Pressed Full Attenuation")
        elif len(words) == 2 and words[1] == "off":
            self.log("PDVController can only attenuate all modules at once: type off")
        elif len(words) == 2 and (words[0] == "all" or words[0] in map(str, modules)):
            chosen = modules if words[0] == "all" else {int(words[0]): modules[int(words[0])]}
            self.set_signal(chosen, words[1])
        elif len(words) == 2:
            self.log(f"No module {words[0]}. Modules: {', '.join(map(str, modules)) or 'none'}")
        else:
            self.log(f"Not understood: '{text}'")
        return True

    def set_signal(self, modules, word):
        try:
            target = float(word)
        except ValueError:
            return self.log(f"Not understood: '{word}' is not a number of dBm")
        low, high = SETPOINT_RANGE_DBM
        if not low <= target <= high:                      # also rejects nan and inf
            return self.log(f"Set-points must be between {low:+.0f} and {high:+.0f} dBm")
        if setting("AutoAttenuateOnOverPower", "True") != "True":
            return self.log("Refused: 'Auto-attenuate on over power' is off in PDVController")
        if setting("PowerUnits", "0") != "0":
            return self.log("Refused: PDVController shows mW; switch its units to dBm")
        if not modules:
            return self.log("No modules to set")
        for module, tile in modules.items():
            try:
                self.pdv.set_signal(tile, target)
                self.log(f"Module {module}: set-point {target:+.1f} dBm taken by PDVController; it is tuning")
            except SetpointMismatch as err:
                return self.attenuate(f"Module {module}: {err}. Pressed Full Attenuation to be safe")
            except PdvError as err:
                return self.log(f"Module {module}: {err}")

    def attenuate(self, what):
        confirmed = self.pdv.full_attenuation()
        self.log(f"{what}: " + ("all attenuators read 40 dB" if confirmed else
                                "WARNING: the attenuators do not all read 40 dB yet - check PDVController"))

    def shutdown(self):
        """Fully attenuate every module: close PDVController if this script started it (it attenuates as it
        closes), otherwise press its Full Attenuation button. Returns a sentence for the user."""
        if not main_window():
            return "PDVController is closed; it fully attenuated every module as it closed."
        try:
            if self.pdv.started_here and self.pdv.close():
                return "Closed PDVController, which fully attenuated every module as it closed."
            if self.pdv.full_attenuation():
                return "Pressed Full Attenuation in PDVController (still running): all attenuators read 40 dB."
            return "WARNING: pressed Full Attenuation, but not all attenuators read 40 dB. Check PDVController."
        except (comtypes.COMError, PdvError) as err:
            return f"WARNING: could not press Full Attenuation ({err}). Press it in PDVController."

    # ---- keyboard and screen ----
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
                line, typed, self.typed = typed, "", ""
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
        auto = setting("AutoAttenuateOnOverPower", "True") == "True"
        lines = [f"PDV Signal Control R2 (through PDVController) | {datetime.now():%H:%M:%S} | "
                 f"refreshes every {DISPLAY_PERIOD_S:.0f} s",
                 f"PDVController {'minimized' if user32.IsIconic(self.pdv.hwnd) else 'open'} | "
                 f"WebSocket {self.probes.status()} | Auto-attenuate on over power {'on' if auto else 'OFF'}",
                 "", f"{'Module':<8}{'Set-point':<12}{'Signal input':<14}{'Attenuation':<13}Probe signal"]
        for module, tile in self.pdv.modules().items():
            setpoint, signal_input, attenuation, tile_probe = self.pdv.read(tile)
            probe = None if tile_probe is None else self.probes.probe(module)   # WebSocket sends 0.0 for none
            lines.append(f"{module:<8}{dbm_text(setpoint):<12}{dbm_text(signal_input, SIGNAL_FLOOR_DBM):<14}"
                         f"{db_text(attenuation):<13}{dbm_text(probe, PROBE_FLOOR_DBM):<13}"
                         f"{watts_text(probe) if probe is not None and probe > PROBE_FLOOR_DBM else ''}")
        lines += ["", "Recent:"] + [f"  {event}" for event in self.events] + ["", HELP]
        sys.stdout.write("\x1b[H\x1b[J" + "\n".join(lines) + "\n> " + self.typed)
        sys.stdout.flush()


def number(text):
    """'-20.0' -> -20.0. PDVController's no-reading dashes ('–.–', 'A1:--.-') -> None."""
    try:
        return float(text)
    except ValueError:
        return None


def dbm_text(value, floor=None):
    """'-20.0 dBm'; a reading at PDVController's display floor as '≤-30.0 dBm'."""
    if value is None:
        return "--"
    return f"{'≤' if floor is not None and value <= floor else ''}{value:+.1f} dBm"


def db_text(value):
    return "--" if value is None else f"{value:.1f} dB"


def watts_text(dbm):
    """dBm as watts with a readable unit, e.g. -30.0 dBm -> '1.0 µW'."""
    if dbm is None:
        return ""
    watts = 10 ** (dbm / 10) / 1000
    for scale, unit in ((1e-3, "mW"), (1e-6, "µW"), (1e-9, "nW")):
        if watts >= scale:
            return f"{watts / scale:.1f} {unit}"
    return f"{watts / 1e-12:.1f} pW"


def main():
    parser = argparse.ArgumentParser(description="Set PDV signal inputs and watch the probe signal through PDVController.")
    parser.add_argument("--minimize", action="store_true", help="minimize PDVController's window")
    args = parser.parse_args()
    os.system("")  # makes the Windows console obey the escape codes that redraw the screen
    ctypes.windll.kernel32.SetConsoleCtrlHandler(on_console_event, True)
    print("Connecting to PDVController ...")
    try:
        app = SignalControl(PdvController.attach())
    except PdvError as err:
        sys.exit(f"Could not connect: {err}")
    if args.minimize:
        pattern(app.pdv.window, "Window").SetWindowVisualState(UIA.WindowVisualState_Minimized)
    reason = ""
    try:
        app.run()
    except KeyboardInterrupt:
        pass
    except (PdvError, comtypes.COMError) as err:
        reason = f"Stopped: {err}\n"
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)   # a second Ctrl+C must not cut the shutdown short
        message = reason + app.shutdown()
        shutdown_done.set()
        try:
            print("\n\n" + message)
        except OSError:                                # the window is already closing
            pass


if __name__ == "__main__":
    main()
