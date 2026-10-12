# MicroPDV Auto Alignment

MicroPDV Auto Alignment is a desktop application, built with PySide6 and pyqtgraph, for aligning a fiber probe for micro photonic Doppler velocimetry (PDV) measurements. It offers slide and jog control of the X, Y, Z, tip and tilt stages with a live camera view, plus hooks for computer-vision centering and fiber power optimization (all hardware actions are currently placeholders that report to the terminal).

## Install

1. Install Python 3.10 or newer and confirm `python --version` works in a terminal.
2. Open a terminal in this folder (the one containing `MicroPDV Auto Alignment.py` and `MicroPDV Resources`).
3. Optional but recommended: create a virtual environment with `python -m venv .venv` and activate it (`.venv\Scripts\activate` on Windows, `source .venv/bin/activate` on macOS/Linux).
4. Install the dependencies: `pip install -r requirements.txt`

## Run

1. From the same folder run: `python "MicroPDV Auto Alignment.py"` (keep the terminal visible, it shows the verbose feedback).
2. Click **Start** on the logo screen, then use the sliders, jog buttons, **CENTER** and **ALIGN**. Untick **Verbose Terminal** to silence the terminal feedback.

Optional: `python "MicroPDV Auto Alignment.py" --test` runs the command line self-tests (no window opens).
