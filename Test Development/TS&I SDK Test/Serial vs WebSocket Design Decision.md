# Serial vs WebSocket: Design Decision

*Team 35, 2026-12-09. Recommended, not yet implemented. Facts about PDVController come from its installed code (version 5.10.0).*

## Decision

Send set-points and read the probe signal over the PDV controller's **serial** protocol, from the same program that drives the motors (the [R1_Serial](<PDV Signal Control R1_Serial README.md>) approach). Don't use PDVController's WebSocket or Windows UI Automation for the motor-control loop.

With this firmware, neither path gets more than about 2 fresh probe readings a second per module (measured below). Serial gets each one as soon as it exists, without smoothing. Going faster needs a firmware change from TS&I or a separate detector (see [Getting faster probe readings](#getting-faster-probe-readings)).

## Requirements
- Probe readings as often as the hardware allows, for high-frequency motor adjustments.
- Accurate readings: fresh measurements, not repeated or smoothed values.
- No UI Automation.
- The safety checks that protect the receivers keep working.

## How each item on a module tile can be read or set

PDVController shows each module as a tile: the probe signal, the reference and signal inputs, a set-point box for each, and an attenuator bar under each box.

**Readings**

| Tile reading | Serial (direct to controller) | WebSocket (PDVController) | UI Automation (PDVController) |
|---|---|---|---|
| Probe signal (P3), the big number | `P3?` | Yes: at most once a second, 1 decimal, median of the last 5 readings (about 2 s behind), clamped to −30…+33 dBm | Tile text |
| Ref input (P2) | `P2?` | No | Tile text |
| Signal input (P1) | `P1?` | No | Tile text |
| Ref attenuation (A2), left green bar | `A2?` | No | Hidden label |
| Signal attenuation (A1), right green bar | `A1?` | No | Hidden label |

**Inputs**

| Tile input | Serial | WebSocket | UI Automation |
|---|---|---|---|
| Ref set-point (left box) | `Q<slot>2 -20.0`, then lock with `B<slot>2 +dd.d` | No (it can't receive) | Type into the box |
| Signal set-point (right box) | `Q<slot>1 -20.0`, then lock with `B<slot>1 +dd.d` | No | Type into the box |

- Each serial query returns all modules at once, with 2 decimals and no filtering.
- UI Automation sees the same smoothed, 1-decimal values that PDVController displays.
- Over serial, `B` alone also sets an attenuator directly.
- The checkbox (module active) exists only inside PDVController.
- TCP straight to the controller (port 4050) uses the same commands as serial, but this PC can't reach the controller's network.

## Why not the WebSocket
- **It can't be combined with serial.** The WebSocket only runs while PDVController is connected to the controller, and only one program can hold the COM port. Two programs on one controller would also lose commands silently. So the choice is PDVController (WebSocket plus UI Automation) or serial, not a mix.
- **It's slow and smoothed:**
  - It sends only the probe signal.
  - It sends at most once a second. In practice that's about every 1.4 s: PDVController broadcasts only at the end of a polling round (about 0.72 s), and skips any round less than 1 s after its last broadcast.
  - Each value is what PDVController displays: the median of the last 5 readings (about 2 s behind a real change), one decimal, clamped to −30…+33 dBm, and 0.0 when there's no reading.
- **It needs administrator rights** or a one-time URL reservation.
- **Its one advantage:** another program can watch probe values while PDVController stays in charge, with its window and safety checks. That suits monitoring, not control.

## Can PDVController be made faster?
- **WebSocket:** no. The 1 s limit is in PDVController's code, with no setting. Only TS&I could change it.
- **PDVController's own polling:** yes, through its `--config` file:
  - `Interface.IdleDelayMs` is the wait between queries, 100 ms by default.
  - `Interface.RefreshCommands` lists the channels it polls.

  The faster values would still reach another program only through UI Automation, smoothed and rounded to 0.1 dB. Polling fewer channels would also leave PDVController's safety checks without the readings they need.

## How fast serial can go

Measured on 2026-12-09 by polling `P3?` with PDVController closed (read-only; modules in slots 1 and 3):
- **Polling:** back to back, the controller answered 23.5 times a second with no errors. Replies took about 1, 30 or 66 ms, 43 ms on average. One `P3?` returns every module's probe signal.
- **Fresh readings:** the firmware refreshes P3 only about every 0.49 s. Between refreshes, every reply repeats the last value. This held for both modules, both back to back and at PDVController's 100 ms spacing.
- **So serial gives about 2 new probe readings a second per module,** unsmoothed and with 2 decimals. Polling fast still helps: back to back, each new value is seen within about 0.05 s of the firmware producing it.
- **No other reading refreshes faster.** A second test the same day polled each reading back to back:
  - P1 refreshes on the same cycle as P3, about every 0.48 s.
  - D1 (carrier detect, raw ADC counts) refreshes only about every 0.96 s, and read just 1–2 counts.
- **The firmware seems to measure the slots in turn.** Slot 3 refreshes about 0.1 s after slot 1 each cycle. It probably steps through all 8 slots, including the empty ones. Only TS&I can say whether that can be made faster.
- **For comparison:** PDVController reads P3 about every 0.72 s, so it misses some refreshes. The WebSocket passes on a smoothed value about every 1.4 s.
- **R1_Serial today** reads P3 only about every 0.7 s. It waits 100 ms between commands (only 16-slot controllers need that) and reads the five channels in turn. On our 8-slot controller it can drop the wait and poll P3 more often than the other channels.

## Getting faster probe readings

The serial link isn't the limit: the controller answers about 20 polls a second. The firmware's measurement cycle is the limit, so faster feedback needs one of these:

1. **A faster firmware mode from TS&I,** for example measuring only the occupied slots, or one slot continuously. If the firmware does step through all 8 slots, our two modules might refresh up to 4× faster. That's a guess TS&I would have to confirm.
2. **A separate fast detector for the motor loop.** Split a small fraction of the probe's return light to a photodiode read by a data-acquisition card, which can run at kilohertz rates. TS&I's readings stay in use for the safety checks and absolute power. The cost is a little less light reaching the PDV receiver.
3. **A motor loop designed around 2 Hz:** move, then wait for the next fresh reading (about 0.5 s). Polling fast still shows each new value within about 0.05 s of its arrival, so the program knows exactly when a reading is fresh.

## Safety with serial
- PDVController isn't running, so the program must run the safety checks itself. R1_Serial already has a counterpart for each of PDVController's checks, with a stricter receiver limit (see its README).
- The checks need P1, P2, A1 and A2 as well.
  - P1 refreshes on P3's cycle (measured), and P2, A1 and A2 probably do too (not measured).
  - So reading each of them about twice a second is enough. That's more often than PDVController reads them, and it leaves about 15 polls a second for P3.
- Use raw readings for motor control, and smoothed readings (median of 5, as PDVController does) for the safety checks.

## Consequences
- **One program owns COM8.** The motor-control loop and the PDV code should run in the same program. PDVController must be closed, in every Windows session, while it runs.
- **R2_PDVController** stays useful alongside PDVController's window, but not for the control loop.
- **Next steps:**
  1. Ask TS&I whether the firmware can refresh the probe reading more often than about every 0.49 s, for example by measuring only the occupied slots.
  2. Decide whether the motor loop can work with about 2 readings a second, or needs a separate fast detector.
  3. Change R1_Serial's polling as described above.
  4. Run R1_Serial's first set-point test with a laser on (the steps are in its README).
