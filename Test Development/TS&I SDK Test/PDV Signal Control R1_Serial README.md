# PDV Signal Control R1_Serial

Sets each PDV module's signal input and shows its probe signal by talking straight to the TS&I PDV controller over its USB serial port. It is one of two ways to control the PDV from Python. The other, [R2_PDVController](<PDV Signal Control R2_PDVController README.md>), works through TS&I's PDVController program, so that PDVController's own safety checks stay in charge.

*Team 35, 2026-12-07. Protocol background: `TS&I ref docs/Summary.md`.*

## Status

The connection test passed and the script works on the real PDV. In read-only mode it found the controller and all three modules and showed live readings. **Setting a signal input has been tested on the real controller only with the lasers off.** With a laser on, it has only been tested on a simulator.

The controller on COM8 reports 3 modules, in slots 1, 3 and 8. So far the only writes sent to it are "set to 40 dB" commands and, with the lasers off, the set-point `Q11 -20.0` (see [What's tested](#whats-tested-and-what-isnt)).

## The script

[PDV Signal Control R1_Serial.py](<PDV Signal Control R1_Serial.py>)
```
py "PDV Signal Control R1_Serial.py"              # find the controller and control it
py "PDV Signal Control R1_Serial.py" --read-only  # watch only; never writes to the PDV
py "PDV Signal Control R1_Serial.py" --port COM8  # use a given port
```
It needs `py -m pip install pyserial` and no administrator rights. Close PDVController first, in every Windows session on the PC, because only one program can hold COM8.

Commands:
- `1 -10` sets module 1's signal input to −10 dBm.
- `all -10` sets every module.
- `1 off` or `off` sets full attenuation.
- `q` quits.

Set-points are limited to −20 to +10 dBm, in 0.1 dB steps.

**How it works**
1. It finds the controller by its USB ID, so nothing is sent to COM7 (NKT) or COM3. Then it asks which slots hold modules.
2. It sets both attenuators on every module to 40 dB (fully attenuated), as PDVController does when it connects.
3. It reads every module's powers and attenuation about every 0.7 s, which the safety checks need, and redraws the table every 2 s.
4. A set-point tells the firmware to turn the attenuator until the signal input matches. The script locks the attenuator where it is once the reading, rounded to 0.1 dB, equals the set-point or stays within 0.1 dB of it for 2 s. The laser is too weak for the set-point if the reading gets no 0.1 dB closer in 6 s, or never leaves the −25 dBm floor in 30 s; then that module goes to full attenuation. These rules and the command format (`Q11 -05.0`, `B11 +05.3`) are PDVController's own.
5. If a safety check trips, every module goes to full attenuation. Quitting with `q`, Ctrl+C or by closing the window does the same.

The two signal-input values you asked about are the **Set-point** column (what you asked for) and the **Signal input** column (P1, measured after the attenuator). **Probe signal** is P3, shown in dBm and in watts.

## Safety checks

PDVController isn't running while this script holds the port, so the script runs its own copy of each of PDVController's checks every round. Any trip sends every module to full attenuation, starting with the module that tripped.

| Check | Trips when | Compared with PDVController 5.10 |
|---|---|---|
| Laser input | P + A, the laser power arriving at a module, is above 26.5 dBm | Same limit, but PDVController skips it while tuning |
| Set-point overpower | The signal input is more than 2 dB above its set-point after the lock | Same |
| Overshoot while tuning | The signal input passes its set-point by more than 5 dB while the firmware is still tuning | Ours only: PDVController has no check while tuning |
| Instability | After the lock, the signal input is more than 2 dB from its set-point and has drifted further on 5 rounds | Same |
| Laser off | The signal input stays below −25 dBm for 12 rounds with the attenuator open | PDVController waits 13 readings and skips it while tuning |
| Receiver overpower | mW(P2) + mW(P3) is above 5.6 mW (7.5 dBm, TS&I software manual) | PDVController uses mW(P3) + mW(P2 − 10 dB) above 7 mW, so this script trips first |

The attenuators protect the PDV receivers, not people (TS&I software manual 1.2). Treat the probe output with the same care as the laser itself.

## What's tested and what isn't
- **Simulator: 44 of 44 checks pass.**
  - The simulator copies the replies measured from the real controller, and accepts only PDVController's number format.
  - The checks cover: setting and locking a set-point, including values under 10 that need zero-padding; every safety trip; too little laser power; a module that ignores the set-point; unplugging the controller; a controller that stops answering; closing the window; bad commands; and 16-slot formatting.
- **Real PDV, read-only:** it found the controller and all three modules, showed live readings and refreshed every 2 s.
- **Real PDV, set-point with the lasers off (2026-12-07):**
  - `1 -20` sent `Q11 -20.0`. The firmware accepted it and opened the attenuator from 40 to 34 dB in 4 s.
  - With no light, the laser-off check tripped 8.8 s later and set every module to full attenuation.
  - `q` set full attenuation again and read back 40 dB on every attenuator.
- **Not yet run with a laser on:** reaching and locking a set-point on hardware.

For a first live run, with the lasers on:
1. Type `1 -20`, the lowest allowed set-point, and wait for "locked".
2. Check that Signal input reads about −20 dBm and Probe signal rises.
3. Type `1 off`.

If the firmware misreads the set-point command, the script trips within a few seconds.

## Safety review

Rereading the README against the first version of this script and its test results led to these fixes:
- **No protection while a set-point is being reached.** PDVController skips its overpower check until the firmware finishes adjusting. The set-point format wasn't confirmed at the time, so this script also trips during that phase if the reading goes 5 dB over the set-point.
- **Closing the window.** The first version ended without attenuating. This one catches the close and attenuates first; in the simulator that took 0.9 s, inside the roughly 5 s Windows allows.
- **A second Ctrl+C** could cut the exit attenuation short. The script now ignores it during shutdown.
- **A persistent overpower** made the first version re-attenuate and log a new trip every cycle. Now it's reported once, and the script still attenuates whenever a module is turned up.
- **Smaller fixes:**
  - `q` works while reconnecting.
  - Errors tell "port in use" apart from "unplugged".
  - Exit messages no longer claim an attenuation that didn't happen.

Comparing the script with PDVController's own code (version 5.10.0) led to three more changes:
- **Command format.** `Q` and `B` values are now written the way PDVController writes them: a sign, two digits and one decimal (`Q11 -05.0`, `B11 +05.3`).
  - The script used to send `-5.0` and `+5.3`, which the firmware might misread.
  - Values of 10 or more, such as the `-20.0` and `+40.0` sent on hardware, were already the same in both formats.
- **Converging and giving up.** The script now compares the reading rounded to 0.1 dB, as PDVController does. It also uses PDVController's "not enough power" rules (6 s without progress, 30 s at the floor) in place of its old 60 s wait with the attenuator wide open.
- **Instability check added,** so that each of PDVController's checks has a counterpart here.

## Where the README and the hardware disagree

These are also in Summary.md, section 7.
- **Writes get no reply on this controller**, though the README expects one. The script confirms attenuation by reading the attenuators back.
- **Reply formats differ from the README:**
  - Reading replies start with a line-feed character the README doesn't mention.
  - The serial-number reply has no terminator.
  - The model reply is padded with 35 carriage returns. Code that stops reading at the first one leaves the rest to corrupt the next reply.
- **The receiver power limits disagree.** The README says 7 mW and the TS&I manual says 5.6 mW (7.5 dBm).
  - PDVController 5.10 trips at 7 mW.
  - When it trips, it fully attenuates every module, provided *Auto-attenuate on over power* is on (the default). We first read the README as saying it only warns.
  - This script trips at 5.6 mW.
- **The README says serial commands get a CR appended**, but this controller needs no terminator.
- **The manual is explicit** that the attenuators protect the receivers, not people.

## Serial, TCP and PDVController
- **Serial (this script):** the controller's text protocol over USB.
- **TCP:** the same text protocol over Ethernet, straight to the controller (PDVController's default port is 4050). Our controller is on USB, so this isn't used. The controller reports the IP address 192.168.122.230, but this PC isn't on that subnet. A TCP version of this script would bypass PDVController just as this one does, so it would also need these safety checks.
- **Through PDVController:** see [R2_PDVController](<PDV Signal Control R2_PDVController README.md>). PDVController's WebSocket (port 9988) only sends probe readings out, so R2 operates PDVController's window to enter set-points.

The simulator and the test scripts used here are not in the repository.
