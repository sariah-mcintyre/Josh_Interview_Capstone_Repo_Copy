# MicroPDV Auto Alignment

A simple, modular desktop GUI starter for a five-axis fiber alignment system. It runs in **simulation mode by default**; no real motors are moved until hardware drivers are implemented and explicitly configured.

## Run

1. Install Python 3.10+.
2. In this folder, run `python -m pip install -r dependencies.txt`.
3. Run `python "MicroPDV Auto Alignment.py"`.

A USB camera is attempted automatically. If none is found, the camera panel displays a placeholder. Axis movement, power readings, alignment, and external-software integration are safe placeholders/simulation until connected to vendor APIs.

## Structure

- `resources/code/app_controller.py`: coordinates application services and window lifecycle.
- `main_window.py`: main controls layout and UI event wiring.
- `drivers/driver_abstract.py`: abstract interfaces for motors, camera, and power meter.
- `drivers/driver_implementations.py`: simulated implementations and integration placeholders.
- `workers/`: non-blocking background polling and external software workers.
- `services/`: camera and alignment orchestration.
- `settings/`: persistent UI/process/driver settings.
- `saved_data/logs/`: date/project-specific event logs.

## Important safety note

The Stop button requests an orderly software stop. It is **not** a certified emergency stop and cannot guarantee that hardware halts if a vendor DLL, driver, OS, or connection is unresponsive. Retain a hardware E-stop and use vendor-defined safe motion limits. Configure verified travel/rotation limits before connecting real hardware.

## Initial design decisions / prompt discrepancies

1. **Five axes vs. “9 buttons”:** the reference image has nine manual-move buttons, but the described axes are X, Y, Z, Tip, and Tilt. The GUI uses the pictured nine-button arrangement, with Z-, Y+, Z+, X-, Y-, X+, Tip-, Tilt-, Tip+ and separate Tilt+/Tilt- buttons in the adjacent column, matching the visible reference more closely than a literal count of nine. All keyboard mappings are implemented as specified.
2. **“Microdegrees” and rotation:** the reference image labels Tip/Tilt in microdegrees, which is unusual for typical goniometer APIs. The app preserves user-facing `µdeg` labels; the real driver adapter must convert to the vendor's native units.
3. **Power feedback:** no power-meter model/API was specified. A simulated value is shown; replace `SimulatedPowerMeter` with the real adapter.
4. **Alignment algorithm:** maximizing reflected power needs a defined search strategy, safe bounds, step sizes, settling time, and a stable power reading. The current alignment service is a placeholder and deliberately does not move real hardware.
5. **Third-party software / DLLs:** no vendor names, DLL paths, function signatures, or error codes were provided. The worker and `handle_errors` interface are placeholders for the real integration.
6. **Camera:** the application attempts USB camera index 0. Camera selection and vendor-specific settings can be added when the camera model is known.
7. **Position limits:** conservative example limits are stored in JSON and are not hardware-verified. Confirm them against the actual stages/goniometers before enabling hardware.
8. **Stop behavior:** software stop is best-effort only; it is not a safety-rated emergency stop.
9. **Keyboard hold:** manual keys repeat while held when “Hold to move” is enabled; otherwise each press issues one step. Keyboard shortcuts are active only while the main window is focused.
10. **Settings and logs:** settings persist in `resources/settings/app_settings.json`. Logs are written by date and project name to `resources/saved_data/logs/`; verbose terminal output is configurable.
