# MicroPDV Auto Alignment — GUI Skeleton

## Run
1. Install Python 3.10+ (recommended) and dependencies: `pip install -r requirements.txt`
2. Run `python "MicroPDV Auto Alignment.py"`.

## GUI behavior
- Start screen: LANL logo area, BYU Capstone logo placeholder, Settings, Start, and Verbose Terminal (checked by default).
- Controls screen: X/Y/Z/Tip/Tilt sliders, current-position displays, four jog buttons per axis, black camera-feed placeholder, Center, Align, Explain Controls, Settings, and Verbose Terminal.
- Slider and jog changes update each axis's `cur_pos` and log placeholder feedback. No hardware motion occurs. Center and Align call placeholder services.
- Settings and Explain Controls open the requested placeholder screens.
- Hover highlighting and control visibility are configurable in `MicroPDV Resources/Settings/Settings.json`.

## Structure
The executable remains beside `MicroPDV Resources/`. Python modules live in `MicroPDV Resources/code/`; settings, visuals, and saved data have separate folders. Hardware and algorithm modules remain placeholders for later implementation.

## Logos
Approved image assets have not yet been supplied as standalone files. The GUI therefore uses text placeholders; put the approved LANL ultramarine logo at `MicroPDV Resources/GUI Visuals/logos/lanl_ultramarine.png` to display it.
