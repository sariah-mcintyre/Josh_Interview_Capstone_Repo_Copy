# MicroPDV Auto Alignment

MicroPDV Auto Alignment is a desktop application for aligning a fiber to a micro photonic Doppler velocimetry (PDV) probe by controlling X/Y/Z/tip/tilt stages, a camera, and fiber power optimization. This skeleton provides the complete PyQt6 + pyqtgraph interface, while the hardware, vision, and power-optimization steps are placeholders that report what they would do to the terminal.

## Installation and use

1. Install Python 3.10 or newer.
2. Open a terminal in this folder (the one containing `MicroPDV Auto Alignment.py`).
3. Install the libraries: `pip install -r requirements.txt`
4. Start the application: `python "MicroPDV Auto Alignment.py"`
5. Click **Start** on the logo screen to open the controls. Verbose terminal feedback can be switched on or off with the **Verbose Terminal** check box.

Optional: `python "MicroPDV Auto Alignment.py" --test` runs the command-line tests without opening a window.
