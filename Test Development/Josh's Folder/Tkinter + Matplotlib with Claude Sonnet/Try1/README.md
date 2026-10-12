# MicroPDV Auto Alignment

MicroPDV Auto Alignment is a Tkinter + Matplotlib desktop application for aligning a fiber to a micro-PDV probe, with slider and jog control of the X, Y, Z, tip and tilt axes, a camera feed, and one-click Center and Align routines. This is a skeleton code base: every hardware, vision and power-optimization function is a placeholder that prints what it would do to the terminal.

## Install and run

1. Install Python 3.9 or newer (Tkinter ships with the standard Windows and macOS installers; on Linux also run `sudo apt install python3-tk`).
2. Open a terminal in this folder (the one containing `MicroPDV Auto Alignment.py` and `MicroPDV Resources`).
3. Install the libraries: `pip install -r requirements.txt`
4. Start the program: `python "MicroPDV Auto Alignment.py"`
5. Press **Start** on the logo screen, and watch the terminal for feedback (switch it on or off with the **Verbose Terminal** checkbox).

Optional: `python "MicroPDV Auto Alignment.py" --test` runs the command-line tests. Colors, axes, drivers and GUI features are configured in `MicroPDV Resources/Settings/settings.json`.
