# PDV Signal Control R2_PDVController

Sets each PDV module's signal input and shows its probe signal through TS&I's PDVController program, so that PDVController's own tuning and safety checks stay in charge. The other way, [R1_Serial](<PDV Signal Control R1_Serial README.md>), talks to the controller directly and runs its own copies of those checks.

*Team 35, 2026-12-07. Facts about PDVController below come from its installed code, version 5.10.0.*

## Why it works this way

The TS&I engineers suggested using PDVController's WebSocket. Its code shows that the WebSocket only **sends** readings: every second it sends each module's probe value, e.g. `{ "1": -30.0, "3": -30.0, "8": -30.0 }`, and it has no way to receive a command. PDVController offers no other control interface either. So R2 does three things:
- It reads every module's probe signal from the WebSocket.
- It reads each module's set-point, signal input and attenuation from the module's tile in PDVController's window.
- It types set-points into the tiles and presses Full Attenuation through **Windows UI Automation**, the interface Windows provides for screen readers and automated testing.

PDVController then tunes the attenuator and runs all of its safety checks, just as if a person had typed the set-point.

## One-time setup (administrator, once per PC)

PDVController's WebSocket listens on `http://*:9988/`. Windows lets only an administrator open that address, unless it has been reserved once. On the lab PC this was done on 2026-12-07:
```
netsh http add urlacl url=http://*:9988/ user=Everyone      reserve (in a terminal run as administrator)
netsh http show urlacl url=http://*:9988/                     check (no administrator needed)
netsh http delete urlacl url=http://*:9988/                   undo
```
Without the reservation PDVController has to run as administrator. R2 would then have to as well, because Windows doesn't let a normal program operate an elevated program's window.

**For our custom GUI:** on first run, check with `show`. If the reservation is missing, ask the user, then run `add` elevated. That brings up Windows' administrator (UAC) prompt:
```python
ctypes.windll.shell32.ShellExecuteW(None, "runas", "netsh",
                                    "http add urlacl url=http://*:9988/ user=Everyone", None, 0)
```
Whenever PDVController isn't running as administrator, it shows "Attempting to listen on port 9988... Must launch app as admin." With the reservation in place you can ignore this, and R2 labels it so.

## The script

[PDV Signal Control R2_PDVController.py](<PDV Signal Control R2_PDVController.py>)
```
py "PDV Signal Control R2_PDVController.py"              # use the running PDVController, or start it
py "PDV Signal Control R2_PDVController.py" --minimize   # ... and minimize its window
```
It needs `py -m pip install comtypes websocket-client pyserial`.

Commands:
- `1 -10` sets module 1's signal input to −10 dBm.
- `all -10` sets every module.
- `off` presses PDVController's Full Attenuation button. PDVController attenuates all modules at once; it has no off for a single module.
- `q` quits, and so do Ctrl+C and closing the window.
  - If R2 started PDVController, it closes it. PDVController sets every attenuator to 40 dB as it closes.
  - Otherwise R2 presses Full Attenuation and leaves PDVController running.

Set-points are limited to −20 to +10 dBm, as in R1_Serial. R2 also refuses a set-point if *Auto-attenuate on over power* is off, or if PDVController shows mW instead of dBm.

**How it works**
1. R2 uses the running PDVController. If none is running, it starts one on the controller's COM port, which it finds by USB ID.
2. It switches on the options it relies on in PDVController's Options menu. PDVController saves them.
   - *Auto-attenuate on over power*: PDVController's safety action. It's on by default.
   - *In-place module editing*: makes the set-point boxes editable.
   - *Broadcast probe values*: turns on the WebSocket.
3. It redraws the table every 2 s and lists PDVController's notifications and warning dialogs under it.
4. To enter a set-point, it types the value into the tile's set-point box and moves the focus away, which is when PDVController reads the box. It then reads the box back to check that PDVController took the value.

Columns:
- **Set-point**
- **Signal input** (P1). PDVController shows nothing below −25 dBm, so such readings appear as "≤−25.0".
- **Attenuation** (A1)
- **Probe signal** (P3), from the WebSocket. Its floor is −30 dBm.

## Running PDVController in the background

PDVController can run minimized, so our custom GUI can keep it out of sight:
- Reading the tiles, the WebSocket, Full Attenuation and the Options menu all work while PDVController is minimized.
- Entering a set-point needs keyboard focus in PDVController's window, and Windows doesn't give focus to a minimized window. So for each set-point R2:
  1. restores the window **without activating it**;
  2. enters the set-point;
  3. minimizes the window again;
  4. gives the focus back to the window that had it.

  The window flashes for about 0.05 s, and keyboard focus is away from the user's window for that moment.
- It also works with PDVController behind other windows or off-screen.

## PDVController's safety features

You remembered "a power limit meaning the module won't input more than 10 dBm". That 10 dBm is PDVController's maximum **reference** set-point on modules with a 50/50 combiner.
- Our three modules have the 90/10 low-power combiner (`N?` answers 0).
- On these modules PDVController allows signal set-points up to +27 dBm and reference set-points up to +17 dBm.
- The receiver is protected by a separate check on the power actually reaching it: *Receiver overpower* in the table.

| Feature | When | Action |
|---|---|---|
| Set-point limits | Signal −25 to +27 dBm on low-power combiners (+33 on high-power). Reference up to +17 dBm (90/10) or +10 dBm (50/50). 0.1 dB steps. | A higher value is cut to the limit |
| Receiver overpower | Power at the receiver is above 7 mW. That power is mW(P3) + mW(P2 − 10 dB) on 90/10 modules, and mW(P3 − 3 dB) + mW(P2 − 3 dB) on 50/50. | Warning "Maximum power reached at the receiver input". Every module is fully attenuated if *Auto-attenuate on over power* is on. |
| Laser input overpower | P + A is above 26.5 dBm (40 dBm on high-power modules). Not checked during tuning or for 3 s after it. | Every module fully attenuated |
| Set-point overpower | An input is more than 2 dB above its set-point, outside tuning. Only with *Auto-attenuate on over power* on. | Every module fully attenuated |
| Instability | An input is more than 2 dB from its set-point and drifts further on 5 readings (reference: 4), outside tuning | Every module fully attenuated |
| Power off | An input stays below −25 dBm with its attenuator open for 13 readings, outside tuning | Every module fully attenuated |
| Not enough power | While tuning, any of: no 0.1 dB of progress in 6 s; still at the −25 dBm floor after 30 s; attenuator wide open for 60 s (reference: 30 s) | That module fully attenuated, plus an "Insufficient Power" dialog |
| Connect and close | Every time | Every attenuator set to 40 dB |

Our earlier summary, based on the README, said PDVController only warns about receiver overpower. Its code shows that it also attenuates.

## What's tested

Tested on the lab PC on 2026-12-07, with the lasers off and only −20 dBm set-points:
- **Ways of running:** with PDVController already running and with R2 starting it; with the window normal, behind other windows, off-screen and minimized.
- **Set-points:**
  - `1 -20` made PDVController send `Q11 -20.0`, as its comms log shows.
  - `all -20` sent the set-point to all three modules.
  - In each case A1 fell as the firmware began tuning.
- **Off:** `off` made PDVController send `B +40.0` to all six attenuators. R2 confirmed this by reading A1 and A2 back.
- **Not enough power:** with no light, PDVController gave up after 30 s and attenuated module 1. It showed "PDV Controller — Insufficient Power: Desired power level exceeds input power.", and R2 listed that dialog.
- **Bad commands:** an unknown module, a non-number, an out-of-range set-point and a single-module off each get a clear message.
- **Quitting:**
  - With PDVController left running, R2 pressed Full Attenuation and read 40 dB on every attenuator.
  - With PDVController started by R2, R2 closed it. R1_Serial in read-only mode then read 40 dB on every attenuator.
- **Not yet run with a laser on.**

## Limitations
- **Full Attenuation is ignored for 5 s after the previous one.** PDVController does this on purpose (a debounce). R2 checks the attenuators, and presses again after the 5 s if needed.
- **Don't hold Ctrl while R2 enters a set-point.** With Ctrl down, PDVController copies a set-point to every module. R2 waits for Ctrl to be released.
- **Closing PDVController.** In testing, UI Automation's Close didn't reach a PDVController that R2 had started. R2 therefore sends the window's own close message (WM_CLOSE) and waits until the window is gone.
- **The WebSocket sends 0.0 for a module with no reading,** and clamps values to −30 to +33 dBm. R2 uses the tile's reading to tell "no reading" apart from 0.0 dBm.
- **Running as administrator.** If PDVController runs as administrator, R2 has to as well.
- **Control names.** R2 finds PDVController's controls by their names (UI Automation IDs such as `ProbeDBmValueText`), so an update to PDVController could rename them and break R2.
- **Saved options.** R2 switched on *In-place module editing* and *Broadcast probe values* on the lab PC, and PDVController keeps them switched on.

## Why "PDVController" and not "TCP"

R2 talks to PDVController: through its window, plus its WebSocket, which runs over TCP. In TS&I's README, "TCP" means something different: a direct Ethernet connection to the controller, using the same text protocol as serial. That bypasses PDVController and its safety checks, just as R1_Serial does. Naming R2 after PDVController keeps the two apart.
