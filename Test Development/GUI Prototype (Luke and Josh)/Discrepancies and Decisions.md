# Discrepancies in prompt.md and decisions made

## Between the text and GUI_visual.png
| # | Discrepancy | Decision |
|---|-------------|----------|
| 1 | Text says "9 buttons" for manual moves; the image has **10** (Q W E / A S D / Z C plus Tilt R and F). | Built all 10 as in the image. |
| 2 | Text asks for **sliders**; the image has none. | No sliders. Step size uses a number box + unit drop-down. |
| 3 | Text asks for a **graph of motor position history**; the image has none. | Added it in the empty area of the right column. It can be hidden in Settings. |
| 4 | Image **STOP** looks greyed out. | STOP always works. It is grey when idle and turns red while moving/aligning. Esc also stops (key not specified in prompt). |
| 5 | Image shows a "CURRENT" badge on the camera that the text never mentions. | Badge shows **STALE (moving)** while motors move, which matches the "feed isn't current" idea of the MOVING light. |
| 6 | Image shows a "target offset" text and an "Alignment complete ... offset" line that the text never mentions. | Kept both. Offset comes from the camera driver (simulated now, placeholder for USB camera). |

## Inside the text
| # | Discrepancy | Decision |
|---|-------------|----------|
| 7 | Key **Z** moves Tip, while **Z** is also an axis (Z axis uses Q/E). | Kept as written. Buttons are labelled with their key. |
| 8 | "Coarse/Fine" and "Step control" both set the step size. | Coarse/Fine load preset steps into the step box. Typing a custom value un-selects both and uses that value for linear *and* rotation axes. |
| 9 | "Servo positions" vs "stage motors and goniometers". | Treated as one 5-axis motor driver. |
| 10 | "Out of scope" limits are not given. | Placeholder limits in `app_settings.json`: x/y/z ±12500 µm, tip/tilt ±5 000 000 µdeg. **Replace with real stage limits.** |
| 11 | "Microdegress" (typo) / units. | Units are µm and µdeg; a "milli" option (mm / mdeg) is in the unit drop-down. |
| 12 | "Hold down the buttons" is an "option". | Setting `process.hold_to_move` (default on): holds work for keys and on-screen buttons. |
| 13 | Left/right/up/down vs +/-. | A/D = X−/X+, W/S = Y+/Y−, as the image labels show. Tip/tilt sign is arbitrary until hardware is tested. |
| 14 | Manual moves during alignment are not defined. | Manual moves are blocked during ALIGN; STOP cancels it. |
| 15 | "Set as home" storage not specified. | Home is saved in `app_settings.json` so it survives restarts. |
| 16 | Settings "which features are active" – which ones? | Camera, power, step control, jog buttons and history graph (Settings screen). Keyboard jogging still works when the buttons are hidden. |
| 17 | "Update functions controlled by a higher-level controller." | `AppController` emits `settings_changed`; `ControlsScreen.apply_settings()` updates the screen. Driver choices apply at the next START. |
| 18 | Logger: "records every input and output ... saves with time/date/project". | One file per session: `saved_data/logs/<project>_<date>_<time>.log`, one short line each; terminal printing is the `verbose_terminal` setting. Polling data is not logged (only moves/finished motion). |
| 19 | Camera "via usb" but there is no hardware yet. | Camera setting `usb` falls back to a simulated view if no camera is found (as in the image). Motors and power meter default to simulated devices. |
| 20 | Prompt tree vs older `Josh-Design-Tree.md` (Driver_Class.py, Drivers.py, GUI.py, Testing.py). | Followed the prompt tree. No Testing file was requested, so none was made. |
| 21 | Prompt tree has no camera thread file. | `services/camera_service.py` is itself a thread. |
| 22 | LANL security review of libraries (older design tree). | Libraries are listed in `dependencies.txt` (PySide6, pyqtgraph, numpy, opencv-python); each needs approval. |

## Placeholders (print statements only)
`KinesisMotorDriver`, `ThorlabsPowerMeterDriver`, `USBCameraDriver.get_offset` (laser detection), `ExternalSoftwareWorker._launch_software`, and `DLL_ERROR_CODES` in `driver_abstract.py`.

## Run
`python "MicroPDV Auto Alignment.py"` (offers to pip install anything missing).


## Claude Chat Output

The application is built in GUI Prototype\MicroPDV Auto Alignment\, following the folder tree in your prompt and the layout in GUI_visual.png. I tested it headless: jogging, typed positions, out-of-range refusal, Set as Home, Home, Align, Stop and the log file all worked. I also launched the real window once to confirm it starts. I haven't tried it with real hardware or a real camera, and I haven't pressed keys in the live window, only simulated them in the headless test.

Run it: python "MicroPDV Auto Alignment.py". It checks dependencies.txt first and offers to pip install anything missing.

What's in it

Simulated hardware: the motors, camera and power meter are simulated, so the app runs with no hardware plugged in. Align takes about 20 seconds in the simulation and ends at about 2.000 mW with the offset near 0.
Real camera: with the camera set to usb, it uses a USB camera if one is found and falls back to the simulated view if not.
Threads: motor polling, the power meter / third-party software and the camera each run in their own thread. Align runs in its own thread too. The GUI only sets flags, and the threads act on them.
Drivers: driver_abstract.py has the abstract classes with connect, disconnect, get_pos and move. It also has handle_errors, which sorts each error and tries to recover (retry on timeout, reconnect on DLL or disconnect errors), plus a safe_call wrapper that applies it. driver_implementations.py has the simulated drivers and the placeholders for the real ones.
Settings: app_settings.json is created on first run. It holds the feature toggles, driver choices, limits, home position, logo paths and colours.
Logger: one file per session in saved_data\logs, named <project>_<date>_<time>.log, with short lines. The verbose terminal output is a setting.
Controls: keyboard keys, hold-to-move (a setting), a pop-up when a move is out of range, and Esc as an extra stop key.
Things to replace or provide

Limits: the travel limits are placeholders (x/y/z ±12500 µm, tip/tilt ±5,000,000 µdeg). Replace them with the real stage values.
Placeholders: the real-hardware drivers only print for now. They are the Kinesis motor driver, the Thorlabs power meter, USB-camera laser detection, launching the third-party software, and DLL_ERROR_CODES.
Logos: the BYU and LANL logo images don't exist yet. Put them at the paths in the settings; text labels show until then.
Prompt discrepancies: I listed 22 and the decision I made on each in Discrepancies and Decisions.md. The main ones:

Button count: the image has 10 jog buttons, not 9.
Sliders: you asked for sliders, but the image has none, so I left them out.
History graph: you asked for one, but the image doesn't show it. I put it in the empty right-hand space and made it hideable.
Coarse/Fine vs Step control: these overlap. Coarse and Fine load preset step sizes into the step box, and typing your own value overrides them.
STOP button: in the image it looks greyed out. I made it always active, grey when idle and red while moving or aligning.
Z key: it moves Tip, even though Z is also an axis name. I kept it as you wrote it.
