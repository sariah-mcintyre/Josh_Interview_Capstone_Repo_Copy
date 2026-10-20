#!/usr/bin/env python3
"""
Fiber Alignment GUI (tkinter)  --  v6: two-subsystem automatic alignment
=======================================================================
5-axis alignment (X, Y, Z stages + Tip / Tilt goniometers) with a camera view,
manual jog buttons (hold-to-repeat), typed position entry, limit checking,
emergency STOP, home / set-home, reflected-power readout and Max Power readout.

AUTOMATIC ALIGNMENT IS SPLIT INTO TWO SUBSYSTEMS

  1. ALIGN  (coarse alignment, X/Y)
       The camera finds the green dot in the middle of the bowtie and the stages
       move until the dot sits on the laser crosshair (the software first
       self-calibrates by jogging X then Y a little).  The moment ANY reflected
       power is seen (>= POWER_DETECT_MW) ALIGN stops and the POWER OPTIMIZATION
       button unlocks.  If the dot is centred but there is still no power, ALIGN
       spirals outward in X/Y looking for some.

  2. POWER OPTIMIZATION  (fine, all 5 axes - only runs when YOU press the button)
       Uses the search algorithm chosen in the drop-down next to the button
       (currently: Grid Search; more can be added - see self.optimizers).
       It STOPS as soon as the reflected power reaches the "MIN POWER THRESHOLD"
       entered under SET AS HOME.  If the pattern finishes without reaching it,
       the stages are returned to the best position found and you are told.

KEYBOARD CONTROLS (hold a key to keep moving; see KEY_MAP to change them)
  A / D = X - / +      W / S = Y + / -      Q / E = Z - / +
  Z / C = Tip - / +    F / R = Tilt - / +
  Keys are ignored while you are typing in a box (press Enter / Esc or click
  the camera area to leave the box).  Several keys can be held at once.

THIS VERSION RUNS WITH A SIMULATED STAGE + POWER METER + CAMERA so you can try
it without hardware.  See "HARDWARE HOOKS" to plug in real drivers.

Optional (for a real USB camera):  pip install opencv-python pillow
Without them the camera area shows a simulated bowtie + green dot.

Units (internal):  X, Y, Z in micrometres (um)
                   Tip, Tilt in micro-degrees (udeg)
                   Power in milliwatts (mW)
"""

import math
import random
import sys
import time
import tkinter as tk
from tkinter import ttk, messagebox

try:
    import cv2
    from PIL import Image, ImageTk
    HAVE_CAMERA_LIBS = True
except ImportError:
    HAVE_CAMERA_LIBS = False

# ----------------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------------
CAMERA_INDEX = 0           # which USB camera to open
COARSE_MULTIPLIER = 10     # COARSE step = step control value * this; FINE = x1
HOLD_DELAY_MS = 400        # how long a button is held before auto-repeat starts
HOLD_REPEAT_MS = 100       # auto-repeat interval while held
TICK_MS = 30               # GUI / motion update period

# Keyboard jog keys:  key -> (axis, direction).  Edit freely (use lowercase).
KEY_MAP = {
    "a": ("X", -1),    "d": ("X", +1),
    "w": ("Y", +1),    "s": ("Y", -1),
    "q": ("Z", -1),    "e": ("Z", +1),
    "z": ("Tip", -1),  "c": ("Tip", +1),
    "f": ("Tilt", -1), "r": ("Tilt", +1),
}
KEY_HINTS = {v: k for k, v in KEY_MAP.items()}   # (axis, dir) -> key (for labels)

AXES = ("X", "Y", "Z", "Tip", "Tilt")

# Travel limits in base units (um for X/Y/Z, micro-degrees for Tip/Tilt).
# EDIT THESE to match your stages and goniometers.
LIMITS = {
    "X":    (-12_500.0,    12_500.0),      # +/- 12.5 mm
    "Y":    (-12_500.0,    12_500.0),
    "Z":    (-12_500.0,    12_500.0),
    "Tip":  (-10_000_000.0, 10_000_000.0),  # +/- 10 deg
    "Tilt": (-10_000_000.0, 10_000_000.0),
}
BASE_UNIT = {"X": "µm", "Y": "µm", "Z": "µm", "Tip": "µdeg", "Tilt": "µdeg"}

# Step-control unit choices: label -> multiplier into base units
STEP_UNITS = {
    "micro (µm / µdeg)": 1.0,
    "milli (mm / mdeg)": 1_000.0,
    "full (m / deg)":    1_000_000.0,
}

# ---- Vision / alignment settings -------------------------------------------
# Where the laser spot lands in the camera image, as an offset in pixels from
# the image centre.  (0, 0) = centre.  Adjust if your laser is not centred.
LASER_OFFSET_PX = (0, 0)

# Colour range of the green dot in OpenCV HSV (H: 0-179, S/V: 0-255).
# Widen / shift these if the dot isn't detected under your lighting.
GREEN_HSV_LO = (40, 80, 80)
GREEN_HSV_HI = (85, 255, 255)
MIN_TARGET_AREA_PX = 12      # ignore green blobs smaller than this (noise)

CENTER_TOL_PX = 1.0          # done when dot is within this many pixels of laser
VISION_GAIN = 0.8            # fraction of the computed correction applied/step
VISION_MAX_ITERS = 30        # give up if not converged after this many steps
VISION_SETTLE_TICKS = 10     # wait (ticks) after a move for a fresh camera frame
CAL_STEP_UM = 300.0          # size of the self-calibration jog (um)
MAX_VISION_MOVE_UM = 3000.0  # largest single correction move (safety)

# ---- Subsystem 1 (ALIGN): "any power" detection ------------------------------
POWER_DETECT_MW = 1e-4       # reflected power >= this (0.1 uW) counts as "found light"
COARSE_FINISH_ON_FIRST_POWER = True   # True : ALIGN ends the moment light is seen
                                      # False: ALIGN finishes centring on the dot first
SPIRAL_STEP_UM = 150.0       # no light after centring -> spiral out in X/Y by this step
SPIRAL_MAX_RINGS = 12        # give up after this many rings (radius = step * rings)

# ---- Subsystem 2 (POWER OPTIMIZATION) --------------------------------------
POWER_SETTLE_TICKS = 2       # ticks to wait after a move before reading power
DEFAULT_THRESHOLD = "1.9"    # starting value of the MIN POWER THRESHOLD box (sim peak is 2.0 mW)
DEFAULT_THRESHOLD_UNIT = "mW"
POWER_UNITS = {"nW": 1e-6, "µW": 1e-3, "mW": 1.0}      # unit -> mW

# Grid search: scans an (X,Y) grid, then a (Tip,Tilt) grid, then a Z line, each
# centred on the best point so far.  If the best point is on the edge of the grid
# the grid is moved there (same spacing); otherwise the spacing is shrunk.
GRID_HALF_POINTS = 2         # grid is (2*n+1) points per axis  ->  5 x 5
GRID_START = {"X": 100.0, "Y": 100.0, "Z": 200.0,              # first grid spacing
              "Tip": 100_000.0, "Tilt": 100_000.0}             # (base units)
GRID_MIN = {"X": 2.0, "Y": 2.0, "Z": 5.0,                      # finest spacing
            "Tip": 2_000.0, "Tilt": 2_000.0}
GRID_SHRINK = 0.5            # spacing multiplier when the best point is mid-grid
GRID_MAX_PASSES = 40         # hard limit so the search always ends

# ---- Simulation only --------------------------------------------------------
SIM_W, SIM_H = 640, 420      # simulated camera frame size
SIM_PX_PER_UM = 0.1          # simulated: image pixels the dot moves per um
SIM_SPEED = {"X": 5_000.0, "Y": 5_000.0, "Z": 5_000.0,   # units per second
             "Tip": 2_000_000.0, "Tilt": 2_000_000.0}


# ----------------------------------------------------------------------------
# HARDWARE HOOKS  -- replace the simulated bodies with your real drivers
# ----------------------------------------------------------------------------
class Hardware:
    """Simulated stages + power meter.  Swap the internals for real drivers."""

    # simulated position where the laser is exactly on the green dot
    _OPTIMUM = {"X": 1200.0, "Y": -800.0, "Z": 300.0,
                "Tip": 150_000.0, "Tilt": -90_000.0}
    _WIDTH = {"X": 400.0, "Y": 400.0, "Z": 1500.0,
              "Tip": 1_000_000.0, "Tilt": 1_000_000.0}

    def __init__(self):
        self.pos = {a: 0.0 for a in AXES}
        self.target = dict(self.pos)

    # --- motion ------------------------------------------------------------
    def move_to(self, axis, value):
        """Command an absolute move on one axis (non-blocking)."""
        self.target[axis] = value

    def stop_all(self):
        """Halt all motion immediately.  Real hardware: call the controller's
        abort / emergency-stop command here."""
        self.target = dict(self.pos)

    def update(self, dt):
        """Advance the simulation.  With real hardware, just poll positions."""
        for a in AXES:
            diff = self.target[a] - self.pos[a]
            step = SIM_SPEED[a] * dt
            if abs(diff) <= step:
                self.pos[a] = self.target[a]
            else:
                self.pos[a] += math.copysign(step, diff)

    def get_position(self):
        return dict(self.pos)

    def is_moving(self):
        return any(abs(self.target[a] - self.pos[a]) > 1e-9 for a in AXES)

    # --- power meter -------------------------------------------------------
    def read_power_mw(self):
        """Return reflected power in mW."""
        s = sum(((self.pos[a] - self._OPTIMUM[a]) / self._WIDTH[a]) ** 2
                for a in AXES)
        return 2.0 * math.exp(-s) * (1 + random.uniform(-0.0005, 0.0005))

    # --- simulated camera --------------------------------------------------
    def sim_dot_offset_px(self):
        """(dx, dy) in pixels of the green dot relative to the laser spot."""
        dx = SIM_PX_PER_UM * (self.pos["X"] - self._OPTIMUM["X"])
        dy = -SIM_PX_PER_UM * (self.pos["Y"] - self._OPTIMUM["Y"])
        return dx, dy


# ----------------------------------------------------------------------------
# Main GUI
# ----------------------------------------------------------------------------
class AlignmentGUI:
    def __init__(self, root):
        self.root = root
        root.title("Fiber Alignment System")
        root.geometry("1280x860")
        root.minsize(1280, 860)

        self.hw = Hardware()
        self.home = self.hw.get_position()
        self.coarse = False
        self.aligning = False         # True while ANY automatic routine is running
        self.run_mode = None          # "align" | "optimize" | None
        self.coarse_done = False      # True once ALIGN has found reflected power
        self.max_power = 0.0          # largest reflected power seen (mW)
        self._align_gen = None
        # Search algorithms offered in the drop-down: name -> generator method.
        # TO ADD ONE: write  def _opt_xxx(self, threshold_mw)  (a generator that
        # returns (reached_threshold, best_power_mW)) and add it here.
        self.optimizers = {"Grid Search": self._opt_grid_search}
        self._hold_jobs = {}          # repeat timers, one per button/key
        self._keys_down = set()       # keyboard keys currently held
        self._key_release_jobs = {}
        self.jog_buttons = {}         # (axis, dir) -> Button
        self._last_tick = time.time()

        # camera is opened AFTER the window is shown (see _open_camera)
        self.cap = None
        self._photo = None
        self._last_frame = None     # latest raw BGR frame from the camera

        self._build_ui()
        self._on_step_change()
        self._set_coarse(False)
        self._setup_keyboard()
        self.project_var.trace_add("write", self._update_title)
        self._update_title()
        self._refresh_buttons()

        # bring the window to the front briefly so it can't hide behind the IDE
        root.lift()
        root.attributes("-topmost", True)
        root.after(600, lambda: root.attributes("-topmost", False))
        root.after(300, self._open_camera)

        root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._tick()
        self._camera_loop()

    # ------------------------------------------------------------------ UI --
    def _build_ui(self):
        r = self.root
        r.columnconfigure(0, weight=1)
        r.rowconfigure(0, weight=1)
        main = tk.Frame(r, padx=12, pady=12)
        main.grid(sticky="nsew")
        main.bind("<Button-1>", lambda e: self.root.focus_set())
        main.columnconfigure(0, weight=1)
        main.rowconfigure(0, weight=1)

        # ---------- top row: camera | position boxes | status column --------
        top = tk.Frame(main)
        top.grid(row=0, column=0, sticky="nsew")
        top.columnconfigure(0, weight=1)
        top.rowconfigure(0, weight=1)

        # camera view
        cam_frame = tk.Frame(top, bd=2, relief="solid")
        cam_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.canvas = tk.Canvas(cam_frame, width=640, height=420,
                                bg="#202020", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", lambda e: self.root.focus_set())
        self.feed_label = tk.Label(self.canvas, text="CURRENT",
                                   font=("Helvetica", 12, "bold"),
                                   bd=1, relief="solid", padx=8, pady=2)
        self.feed_label.place(relx=0.5, rely=1.0, anchor="s", y=-6)

        # position boxes
        pos_frame = tk.Frame(top)
        pos_frame.grid(row=0, column=1, sticky="n", padx=(0, 12))
        self.pos_vars = {}
        self.pos_spins = {}
        for i, a in enumerate(AXES):
            self.pos_vars[a] = tk.StringVar(value="0.0")
            sp = tk.Spinbox(
                pos_frame, textvariable=self.pos_vars[a], width=14,
                font=("Courier", 14), justify="right",
                from_=-1e12, to=1e12, increment=1.0, format="%.1f",
                command=lambda ax=a: self._submit_axis(ax))
            sp.grid(row=i, column=0, pady=6, ipady=6)
            sp.bind("<Return>", lambda e, ax=a: self._submit_axis(ax))
            sp.bind("<KP_Enter>", lambda e, ax=a: self._submit_axis(ax))
            self.pos_spins[a] = sp
            tk.Label(pos_frame, text=f"{a}\n({BASE_UNIT[a]})",
                     font=("Helvetica", 12, "bold"), width=6
                     ).grid(row=i, column=1, padx=4)
        tk.Button(pos_frame, text="SET AS HOME", font=("Helvetica", 11, "bold"),
                  command=self._set_home).grid(row=len(AXES), column=0,
                                               sticky="ew", pady=(10, 0), ipady=4)

        # project name + minimum power threshold (under SET AS HOME)
        proj_box = tk.LabelFrame(pos_frame, text="PROJECT NAME")
        proj_box.grid(row=len(AXES) + 1, column=0, columnspan=2,
                      sticky="ew", pady=(14, 0))
        self.project_var = tk.StringVar(value="Untitled Project")
        proj_entry = tk.Entry(proj_box, textvariable=self.project_var,
                              width=24, font=("Helvetica", 12))
        proj_entry.pack(fill="x", padx=6, pady=6)
        for k in ("<Return>", "<KP_Enter>"):
            proj_entry.bind(k, lambda e: self.root.focus_set())

        thr_box = tk.LabelFrame(pos_frame, text="MIN POWER THRESHOLD")
        thr_box.grid(row=len(AXES) + 2, column=0, columnspan=2,
                     sticky="ew", pady=(10, 0))
        self.thr_var = tk.StringVar(value=DEFAULT_THRESHOLD)
        thr_entry = tk.Entry(thr_box, textvariable=self.thr_var, width=10,
                             font=("Courier", 13), justify="right")
        thr_entry.grid(row=0, column=0, padx=6, pady=6)
        for k in ("<Return>", "<KP_Enter>"):
            thr_entry.bind(k, lambda e: self.root.focus_set())
        self.thr_unit_var = tk.StringVar(value=DEFAULT_THRESHOLD_UNIT)
        thr_cb = ttk.Combobox(thr_box, textvariable=self.thr_unit_var,
                              values=list(POWER_UNITS), width=5, state="readonly")
        thr_cb.grid(row=0, column=1, padx=(0, 6), pady=6)
        thr_cb.bind("<<ComboboxSelected>>", lambda e: self.root.focus_set())

        # status column: moving light, stop, power
        stat = tk.Frame(top)
        stat.grid(row=0, column=2, sticky="n", padx=(10, 0))
        self.moving_lbl = tk.Label(stat, text="MOVING", width=12,
                                   font=("Helvetica", 20, "bold"),
                                   bd=2, relief="solid", pady=14,
                                   bg="#d0d0d0", fg="#808080")
        self.moving_lbl.pack(pady=(10, 40))

        self.stop_btn = tk.Button(stat, text="STOP", width=8,
                                  font=("Helvetica", 26, "bold"),
                                  bg="#cc0000", fg="white",
                                  activebackground="#ff2222",
                                  activeforeground="white",
                                  command=self._emergency_stop)
        self.stop_btn.pack(pady=(0, 50), ipady=10)

        tk.Label(stat, text="Power", font=("Helvetica", 12)).pack()
        self.power_lbl = tk.Label(stat, text="--- mW", width=16,
                                  font=("Courier", 18, "bold"),
                                  bd=2, relief="solid", pady=6)
        self.power_lbl.pack()

        tk.Label(stat, text="Max Power", font=("Helvetica", 12)
                 ).pack(pady=(16, 0))
        self.maxpower_lbl = tk.Label(stat, text="0.0 nW", width=16,
                                     font=("Courier", 18, "bold"),
                                     bd=2, relief="solid", pady=6)
        self.maxpower_lbl.pack()
        tk.Button(stat, text="Reset max", font=("Helvetica", 10),
                  command=self._reset_max).pack(pady=(4, 0))

        # ---------- step / coarse-fine row ----------------------------------
        row2 = tk.Frame(main)
        row2.grid(row=1, column=0, sticky="w", pady=(14, 0))

        cf = tk.Frame(row2, bd=2, relief="solid")
        cf.grid(row=0, column=0, padx=(60, 30))
        self.coarse_btn = tk.Button(cf, text="COARSE", width=10,
                                    font=("Helvetica", 14),
                                    command=lambda: self._set_coarse(True))
        self.fine_btn = tk.Button(cf, text="FINE", width=10,
                                  font=("Helvetica", 14),
                                  command=lambda: self._set_coarse(False))
        self.coarse_btn.grid(row=0, column=0)
        self.fine_btn.grid(row=0, column=1)

        step_box = tk.LabelFrame(row2, text="STEP CONTROL")
        step_box.grid(row=0, column=1)
        self.step_var = tk.StringVar(value="100")
        step_sp = tk.Spinbox(step_box, textvariable=self.step_var, width=10,
                             from_=0, to=1e9, increment=10,
                             font=("Courier", 12), justify="right",
                             command=self._on_step_change)
        step_sp.grid(row=0, column=0, padx=4, pady=4)
        step_sp.bind("<KeyRelease>", lambda e: self._on_step_change())
        self.unit_var = tk.StringVar(value=list(STEP_UNITS)[0])
        unit_cb = ttk.Combobox(step_box, textvariable=self.unit_var, width=18,
                               values=list(STEP_UNITS), state="readonly")
        unit_cb.grid(row=0, column=1, padx=4, pady=4)
        unit_cb.bind("<<ComboboxSelected>>",
                     lambda e: (self._on_step_change(), self.root.focus_set()))
        self.eff_lbl = tk.Label(row2, text="", font=("Helvetica", 10), fg="#555")
        self.eff_lbl.grid(row=0, column=2, padx=16)

        # ---------- bottom row: jog pad | home + align ----------------------
        bottom = tk.Frame(main)
        bottom.grid(row=2, column=0, sticky="ew", pady=(24, 0))
        bottom.columnconfigure(1, weight=1)

        pad = tk.Frame(bottom)
        pad.grid(row=0, column=0, sticky="w", padx=(20, 0))
        bw, bh = 7, 3
        font = ("Helvetica", 13, "bold")

        def jog(text, axis, sign, r_, c_, w=bw, h=bh):
            key = KEY_HINTS.get((axis, sign))
            label = f"{text}\n[{key.upper()}]" if key else text
            b = tk.Button(pad, text=label, width=w, height=h, font=font)
            b.grid(row=r_, column=c_, padx=3, pady=3)
            self.jog_buttons[(axis, sign)] = b
            self._bind_hold(b, axis, sign)
            return b

        jog("◀ Z−", "Z", -1, 0, 0)
        jog("Y ▲",  "Y", +1, 0, 1)
        jog("Z+ ▶", "Z", +1, 0, 2)
        jog("◀ X",  "X", -1, 1, 0)
        jog("Y ▼",  "Y", -1, 1, 1)
        jog("X ▶",  "X", +1, 1, 2)
        tk.Frame(pad, width=30).grid(row=0, column=3)
        jog("Tilt ▲", "Tilt", +1, 0, 4)
        jog("Tilt ▼", "Tilt", -1, 1, 4)
        jog("↶ Tip", "Tip", -1, 2, 0, h=2)
        jog("Tip ↷", "Tip", +1, 2, 2, h=2)

        right = tk.Frame(bottom)
        right.grid(row=0, column=1, sticky="e")
        self.home_btn = tk.Button(right, text="⌂\nHOME", width=8, height=4,
                                  font=("Helvetica", 14, "bold"),
                                  command=self._go_home)
        self.home_btn.grid(row=0, column=0, padx=(0, 10))
        self.align_btn = tk.Button(right, text="ALIGN", width=11, height=3,
                                   font=("Helvetica", 24, "bold"),
                                   command=self._toggle_align)
        self.align_btn.grid(row=0, column=1, padx=(0, 10))
        self.opt_btn = tk.Button(right, text="POWER\nOPTIMIZATION", width=15,
                                 height=3, font=("Helvetica", 13, "bold"),
                                 state="disabled",
                                 command=self._toggle_optimize)
        self.opt_btn.grid(row=0, column=2, padx=(0, 6))
        algo_box = tk.Frame(right)
        algo_box.grid(row=0, column=3)
        tk.Label(algo_box, text="Search algorithm",
                 font=("Helvetica", 10)).pack(anchor="w")
        self.algo_var = tk.StringVar(value=next(iter(self.optimizers)))
        self.algo_cb = ttk.Combobox(algo_box, textvariable=self.algo_var,
                                    values=list(self.optimizers), width=16,
                                    state="readonly")
        self.algo_cb.pack()
        self.algo_cb.bind("<<ComboboxSelected>>",
                          lambda e: self.root.focus_set())
        self.status_lbl = tk.Label(right, text="Ready", anchor="e",
                                   font=("Helvetica", 11), fg="#555")
        self.status_lbl.grid(row=1, column=0, columnspan=4, sticky="e")

    # --------------------------------------------------------------- camera --
    def _open_camera(self):
        if not HAVE_CAMERA_LIBS:
            print("opencv/pillow not installed -> using simulated camera view")
            return
        print(f"Opening camera index {CAMERA_INDEX} ...")
        if sys.platform.startswith("win"):
            cap = cv2.VideoCapture(CAMERA_INDEX, cv2.CAP_DSHOW)
        else:
            cap = cv2.VideoCapture(CAMERA_INDEX)
        if cap.isOpened():
            try:
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)   # keep frames fresh
            except Exception:
                pass
            self.cap = cap
            print("Camera opened.")
        else:
            cap.release()
            print("Could not open camera -> using simulated camera view")

    def _frame_size(self):
        if self.cap is not None and self._last_frame is not None:
            h, w = self._last_frame.shape[:2]
            return w, h
        return SIM_W, SIM_H

    def _laser_px(self):
        """Pixel (frame coordinates) where the laser spot lands."""
        w, h = self._frame_size()
        return w / 2 + LASER_OFFSET_PX[0], h / 2 + LASER_OFFSET_PX[1]

    @staticmethod
    def _detect_green_dot(frame):
        """Return (x, y) pixel centroid of the largest green blob, or None."""
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, GREEN_HSV_LO, GREEN_HSV_HI)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            return None
        c = max(cnts, key=cv2.contourArea)
        if cv2.contourArea(c) < MIN_TARGET_AREA_PX:
            return None
        m = cv2.moments(c)
        if m["m00"] == 0:
            return None
        return m["m10"] / m["m00"], m["m01"] / m["m00"]

    def get_target_px(self):
        """Pixel position of the green dot in frame coordinates, or None."""
        if self.cap is not None:
            if self._last_frame is None:
                return None
            return self._detect_green_dot(self._last_frame)
        # simulated camera
        lx, ly = self._laser_px()
        dx, dy = self.hw.sim_dot_offset_px()
        x, y = lx + dx, ly + dy
        if 0 <= x <= SIM_W and 0 <= y <= SIM_H:
            return x, y
        return None

    def _camera_loop(self):
        c = self.canvas
        w, h = max(c.winfo_width(), 2), max(c.winfo_height(), 2)
        c.delete("all")

        drawn = False
        if self.cap is not None:
            ok, frame = self.cap.read()
            if ok:
                self._last_frame = frame
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                rgb = cv2.resize(rgb, (w, h))
                self._photo = ImageTk.PhotoImage(Image.fromarray(rgb))
                c.create_image(0, 0, image=self._photo, anchor="nw")
                drawn = True
        if not drawn:
            self._draw_simulated_view(w, h)

        fw, fh = self._frame_size()
        sx, sy = w / fw, h / fh

        # laser crosshair
        lx, ly = self._laser_px()
        cx, cy = lx * sx, ly * sy
        c.create_line(cx - 25, cy, cx + 25, cy, fill="#00ff66")
        c.create_line(cx, cy - 25, cx, cy + 25, fill="#00ff66")
        c.create_oval(cx - 12, cy - 12, cx + 12, cy + 12, outline="#00ff66")

        # detected target marker + offset readout
        tgt = self.get_target_px()
        if tgt is not None:
            tx, ty = tgt[0] * sx, tgt[1] * sy
            c.create_oval(tx - 16, ty - 16, tx + 16, ty + 16,
                          outline="#ffee00", width=2)
            c.create_line(cx, cy, tx, ty, fill="#ffee00", dash=(3, 3))
            c.create_text(8, h - 8, anchor="sw", fill="#ffee00",
                          font=("Courier", 11),
                          text=f"target offset: dx={tgt[0]-lx:+.1f}px "
                               f"dy={tgt[1]-ly:+.1f}px")
        else:
            c.create_text(8, h - 8, anchor="sw", fill="#ff6060",
                          font=("Courier", 11), text="target: NOT FOUND")

        self.root.after(40, self._camera_loop)

    def _draw_simulated_view(self, w, h):
        """Simulated bowtie with a green dot at its centre."""
        c = self.canvas
        sx, sy = w / SIM_W, h / SIM_H
        c.create_rectangle(0, 0, w, h, fill="#202020", outline="")

        lx, ly = self._laser_px()
        dx, dy = self.hw.sim_dot_offset_px()
        tx, ty = (lx + dx) * sx, (ly + dy) * sy
        s = (1 + self.hw.pos["Z"] / 40_000.0) * min(sx, sy)

        for sign in (-1, 1):   # left and right wings of the bowtie
            c.create_polygon(tx + sign * 200 * s, ty - 170 * s,
                             tx + sign * 200 * s, ty + 170 * s,
                             tx + sign * 12 * s, ty,
                             fill="#3a4a5a", outline="#8899aa", width=2)
        r = 9 * s
        c.create_oval(tx - r, ty - r, tx + r, ty + r,
                      fill="#22dd44", outline="#aaffbb")
        c.create_text(w / 2, 14, fill="#888",
                      text="Simulated view (no camera found)"
                           if not self.cap else "Camera read failed")

    # --------------------------------------------------------- step helpers -
    def _step_base(self):
        """Current step size in base units (um / udeg), including COARSE."""
        try:
            v = abs(float(self.step_var.get()))
        except ValueError:
            v = 0.0
        v *= STEP_UNITS[self.unit_var.get()]
        if self.coarse:
            v *= COARSE_MULTIPLIER
        return v

    def _on_step_change(self):
        step = self._step_base()
        for a in AXES:
            self.pos_spins[a].config(increment=step if step > 0 else 1.0)
        mode = "COARSE" if self.coarse else "FINE"
        self.eff_lbl.config(
            text=f"{mode}: {step:,.1f} µm per move (linear)  /  "
                 f"{step:,.1f} µdeg per move (rotation)")

    def _set_coarse(self, coarse):
        self.coarse = coarse
        on, off = "#ffb27a", self.root.cget("bg")
        self.coarse_btn.config(bg=on if coarse else off,
                               relief="sunken" if coarse else "raised")
        self.fine_btn.config(bg=off if coarse else on,
                             relief="raised" if coarse else "sunken")
        self._on_step_change()

    # ------------------------------------------------------- limit checking -
    @staticmethod
    def _in_limits(axis, value):
        lo, hi = LIMITS[axis]
        return lo <= value <= hi

    def _check_limit(self, axis, value):
        lo, hi = LIMITS[axis]
        if value < lo or value > hi:
            messagebox.showwarning(
                "Out of range",
                f"{axis} = {value:,.1f} {BASE_UNIT[axis]} is outside the "
                f"allowed travel.\n\n"
                f"Allowed range: {lo:,.1f} to {hi:,.1f} {BASE_UNIT[axis]}\n\n"
                f"The move was NOT performed.",
                parent=self.root)   # modal; user must press OK
            return False
        return True

    # -------------------------------------------------- manual entry (boxes) -
    def _submit_axis(self, axis):
        if self.aligning:
            self._revert(axis)
            return
        try:
            value = float(self.pos_vars[axis].get())
        except ValueError:
            messagebox.showwarning("Invalid entry",
                                   f"'{self.pos_vars[axis].get()}' is not a number.",
                                   parent=self.root)
            self._revert(axis)
            return
        if not self._check_limit(axis, value):
            self._revert(axis)
            return
        self.hw.move_to(axis, value)
        self.root.focus_set()   # leave the box so it shows live position again

    def _revert(self, axis):
        self.pos_vars[axis].set(f"{self.hw.pos[axis]:.1f}")
        self.root.focus_set()

    # ------------------------------------- jog buttons / keys (hold-repeat) -
    def _bind_hold(self, button, axis, sign):
        def press(e):
            self.root.focus_set()      # take keyboard focus out of any number box
            self._hold_start(axis, sign, "mouse")
        button.bind("<ButtonPress-1>", press)
        button.bind("<ButtonRelease-1>", lambda e: self._hold_stop("mouse"))
        button.bind("<Leave>", lambda e: self._hold_stop("mouse"))  # safety

    def _hold_start(self, axis, sign, src):
        """src identifies who is holding ('mouse' or a key) so several can run."""
        self._hold_stop(src)
        if self._jog(axis, sign, src):
            self._hold_jobs[src] = self.root.after(
                HOLD_DELAY_MS, lambda: self._hold_repeat(axis, sign, src))

    def _hold_repeat(self, axis, sign, src):
        if self._jog(axis, sign, src):
            self._hold_jobs[src] = self.root.after(
                HOLD_REPEAT_MS, lambda: self._hold_repeat(axis, sign, src))
        else:
            self._hold_jobs.pop(src, None)

    def _hold_stop(self, src=None):
        """Stop one holder's repeat, or all of them if src is None."""
        for s_ in ([src] if src is not None else list(self._hold_jobs)):
            job = self._hold_jobs.pop(s_, None)
            if job is not None:
                self.root.after_cancel(job)

    def _jog(self, axis, sign, src):
        """One jog increment.  Returns False if it was refused (stop repeating)."""
        if self.aligning:
            return False
        step = self._step_base()
        if step <= 0:
            return False
        new = self.hw.target[axis] + sign * step
        if not self._in_limits(axis, new):
            self._hold_stop(src)              # cancel repeat before the popup
            self._check_limit(axis, new)      # shows the OK popup
            return False
        self.hw.move_to(axis, new)
        return True

    # ------------------------------------------------------------- keyboard --
    def _setup_keyboard(self):
        r = self.root
        r.bind("<KeyPress>", self._key_press)
        r.bind("<KeyRelease>", self._key_release)
        r.bind("<FocusOut>", self._focus_lost)
        r.bind("<Escape>", lambda e: r.focus_set())   # leave a number box
        r.focus_set()

    def _typing(self):
        """True if the user is typing in a number box (keys must not jog)."""
        try:
            w = self.root.focus_get()
        except KeyError:
            return False
        return isinstance(w, (tk.Entry, tk.Spinbox, ttk.Entry, ttk.Combobox))

    def _key_press(self, e):
        key = e.keysym.lower()
        if key not in KEY_MAP or self._typing():
            return
        # Linux sends release+press pairs while a key auto-repeats: a press
        # soon after a release means the key never really went up.
        job = self._key_release_jobs.pop(key, None)
        if job is not None:
            self.root.after_cancel(job)
        if key in self._keys_down:
            return                      # auto-repeat; our own timer does repeating
        self._keys_down.add(key)
        axis, sign = KEY_MAP[key]
        self._show_pressed(axis, sign, True)
        self._hold_start(axis, sign, key)

    def _key_release(self, e):
        key = e.keysym.lower()
        if key in self._keys_down:
            # short delay so auto-repeat "fake releases" are not treated as real
            self._key_release_jobs[key] = self.root.after(
                40, lambda: self._finish_key(key))

    def _finish_key(self, key):
        self._key_release_jobs.pop(key, None)
        if key in self._keys_down:
            self._keys_down.discard(key)
            self._hold_stop(key)
            axis, sign = KEY_MAP[key]
            self._show_pressed(axis, sign, False)

    def _focus_lost(self, e):
        """Window lost focus (or a popup opened): release all held keys."""
        for key in list(self._keys_down):
            self._finish_key(key)

    def _show_pressed(self, axis, sign, on):
        b = self.jog_buttons.get((axis, sign))
        if b is not None:
            b.config(state="active" if on else "normal")

    # -------------------------------------------------------- home / e-stop --
    def _set_home(self):
        if self.hw.is_moving():
            messagebox.showinfo("Set home",
                                "Wait until motion has finished before setting home.",
                                parent=self.root)
            return
        self.home = self.hw.get_position()
        self.status_lbl.config(text="Home position saved.")

    def _go_home(self):
        if self.aligning:
            return
        for a in AXES:
            if not self._check_limit(a, self.home[a]):
                return
        for a in AXES:
            self.hw.move_to(a, self.home[a])
        self.coarse_done = False          # light is lost once we leave: re-ALIGN
        self._refresh_buttons()
        self.status_lbl.config(text="Moving to home...")

    def _emergency_stop(self):
        self._hold_stop()
        self.hw.stop_all()
        self._end_run("STOPPED by user.")

    # ---------------------------------------------- run control / buttons / power -
    # self.aligning is True while ANY automatic routine runs (jogging and typed
    # moves are blocked meanwhile); self.run_mode says which one.
    def _refresh_buttons(self):
        idle = not self.aligning
        if self.run_mode == "align":
            self.align_btn.config(text="ALIGNING…\n(cancel)", state="normal")
        else:
            self.align_btn.config(text="ALIGN",
                                  state="normal" if idle else "disabled")
        if self.run_mode == "optimize":
            self.opt_btn.config(text="OPTIMIZING…\n(cancel)", state="normal")
        else:
            self.opt_btn.config(
                text="POWER\nOPTIMIZATION",
                state="normal" if (idle and self.coarse_done) else "disabled")
        self.algo_cb.config(state="readonly" if idle else "disabled")

    def _start_run(self, mode, gen, msg):
        self.aligning = True
        self.run_mode = mode
        self._align_gen = gen
        self._refresh_buttons()
        self.status_lbl.config(text=msg)

    def _end_run(self, msg):
        self.aligning = False
        self.run_mode = None
        self._align_gen = None
        self._refresh_buttons()
        self.status_lbl.config(text=msg)

    def _run_fail(self, msg, title="Alignment stopped"):
        self.hw.stop_all()
        self._end_run(f"{title}: {msg.splitlines()[0]}")
        self.root.after(50, lambda: messagebox.showwarning(
            title, msg, parent=self.root))

    def _align_fail(self, msg):
        self._run_fail(msg, "Alignment stopped")

    def _sample_power(self):
        """Read the power meter (mW) and keep the running maximum."""
        p = self.hw.read_power_mw()
        if p > self.max_power:
            self.max_power = p
        return p

    @staticmethod
    def _fmt_power(mw):
        if mw >= 1.0:
            return f"{mw:.3f} mW"
        if mw >= 1e-3:
            return f"{mw * 1e3:.1f} µW"
        return f"{mw * 1e6:.1f} nW"

    def _reset_max(self):
        self.max_power = 0.0

    def _update_title(self, *_):
        name = self.project_var.get().strip()
        self.root.title(f"Fiber Alignment System — {name}" if name
                        else "Fiber Alignment System")

    def _read_threshold_mw(self):
        """MIN POWER THRESHOLD box -> mW, or None if it isn't a valid number."""
        try:
            v = float(self.thr_var.get())
        except ValueError:
            return None
        if not math.isfinite(v) or v <= 0:
            return None
        return v * POWER_UNITS[self.thr_unit_var.get()]

    # ---------------------------------------------------------- button actions -
    def _toggle_align(self):
        if self.run_mode == "align":
            self._emergency_stop()
            self.status_lbl.config(text="Alignment cancelled.")
            return
        if self.aligning:
            return
        self.coarse_done = False
        self.max_power = 0.0              # new run -> fresh Max Power
        self._start_run("align", self._align_routine(),
                        "Coarse alignment: looking for reflected power...")

    def _toggle_optimize(self):
        if self.run_mode == "optimize":
            self._emergency_stop()
            self.status_lbl.config(text="Power optimization cancelled.")
            return
        if self.aligning or not self.coarse_done:
            return
        thr = self._read_threshold_mw()
        if thr is None:
            messagebox.showwarning(
                "Invalid threshold",
                "Enter a number greater than 0 in the MIN POWER THRESHOLD box.",
                parent=self.root)
            return
        if self._sample_power() < POWER_DETECT_MW:
            self.coarse_done = False
            self._refresh_buttons()
            messagebox.showwarning(
                "No reflected power",
                "No reflected power is being detected right now.\n"
                "Press ALIGN first.", parent=self.root)
            return
        fn = self.optimizers[self.algo_var.get()]
        self._start_run("optimize", self._optimize_routine(fn, thr),
                        f"Power optimization ({self.algo_var.get()}) running...")

    # --- small generator helpers (each 'yield' hands control back to the GUI) -
    def _wait_ticks(self, n):
        for _ in range(n):
            yield

    def _goto(self, targets):
        """Command absolute moves and wait until they finish."""
        for a, v in targets.items():
            self.hw.move_to(a, v)
        while self.hw.is_moving():
            yield

    def _measure(self, n=3):
        """Average n detections of the green dot (waits for fresh frames).
        Use as:  p = yield from self._measure()   -> (x, y) or None"""
        pts = []
        yield from self._wait_ticks(VISION_SETTLE_TICKS)
        for _ in range(n):
            t = self.get_target_px()
            if t is not None:
                pts.append(t)
            yield from self._wait_ticks(2)
        if not pts:
            return None
        return (sum(p[0] for p in pts) / len(pts),
                sum(p[1] for p in pts) / len(pts))

    # --- stage 1: vision centering --------------------------------------------
    def _calibrate(self):
        """Jog X then Y a little and watch the dot move in the image.
        Returns the 2x2 matrix converting pixel error -> (dX, dY) in um."""
        base = {"X": self.hw.pos["X"], "Y": self.hw.pos["Y"]}
        p0 = yield from self._measure()
        if p0 is None:
            return None
        cols = {}
        for ax in ("X", "Y"):
            d = CAL_STEP_UM if self._in_limits(ax, base[ax] + CAL_STEP_UM) \
                else -CAL_STEP_UM
            yield from self._goto({ax: base[ax] + d})
            p1 = yield from self._measure()
            yield from self._goto({ax: base[ax]})
            if p1 is None:
                return None
            cols[ax] = ((p1[0] - p0[0]) / d, (p1[1] - p0[1]) / d)  # px per um
        a, c = cols["X"]
        b, d_ = cols["Y"]
        det = a * d_ - b * c
        if abs(det) < 1e-9:
            return None
        return [[d_ / det, -b / det],
                [-c / det, a / det]]

    def _vision_center(self):
        """Move X/Y until the green dot sits on the laser crosshair."""
        self.status_lbl.config(text="Looking for the green target dot...")
        p = yield from self._measure()
        if p is None:
            self._align_fail("Could not find the green dot in the camera image.\n"
                             "Check the camera view, lighting and the "
                             "GREEN_HSV_LO / GREEN_HSV_HI settings.")
            return False

        self.status_lbl.config(text="Calibrating camera against stage motion...")
        inv = yield from self._calibrate()
        if inv is None:
            self._align_fail("Calibration failed: the dot did not move "
                             "measurably (or was lost) when X/Y moved.\n"
                             "Try a larger CAL_STEP_UM or check the camera.")
            return False

        for i in range(VISION_MAX_ITERS):
            p = yield from self._measure()
            if COARSE_FINISH_ON_FIRST_POWER and self._power_found():
                return "power"               # light found -> coarse stage done
            if p is None:
                self._align_fail("Lost sight of the green dot while centering.")
                return False
            lx, ly = self._laser_px()
            ex, ey = lx - p[0], ly - p[1]          # pixels the dot must move
            err = math.hypot(ex, ey)
            self.status_lbl.config(
                text=f"Centering on target: error {err:.1f} px (step {i + 1})")
            if err <= CENTER_TOL_PX:
                return "centered"
            dX = VISION_GAIN * (inv[0][0] * ex + inv[0][1] * ey)
            dY = VISION_GAIN * (inv[1][0] * ex + inv[1][1] * ey)
            mag = math.hypot(dX, dY)
            if mag > MAX_VISION_MOVE_UM:
                dX *= MAX_VISION_MOVE_UM / mag
                dY *= MAX_VISION_MOVE_UM / mag
            nx, ny = self.hw.pos["X"] + dX, self.hw.pos["Y"] + dY
            if not (self._in_limits("X", nx) and self._in_limits("Y", ny)):
                self._align_fail("Centering would move X/Y outside the allowed "
                                 "travel.  Move the test object closer first.")
                return False
            yield from self._goto({"X": nx, "Y": ny})

        self._align_fail(f"Did not converge within {VISION_MAX_ITERS} steps.")
        return False

    # --- subsystem 1: coarse alignment ------------------------------------------
    def _power_found(self):
        """True once ANY reflected power is seen (>= POWER_DETECT_MW)."""
        return self._sample_power() >= POWER_DETECT_MW

    @staticmethod
    def _spiral_offsets(rings):
        """Square spiral (ring by ring) of integer (i, j) offsets, centre excluded."""
        for r in range(1, rings + 1):
            for y in range(-r, r + 1):
                yield r, y
            for x in range(r - 1, -r - 1, -1):
                yield x, r
            for y in range(r - 1, -r - 1, -1):
                yield -r, y
            for x in range(-r + 1, r):
                yield x, -r

    def _coarse_align(self):
        """Returns True once reflected power has been found, False on failure
        (the failure has already been reported to the user)."""
        yield from self._wait_ticks(POWER_SETTLE_TICKS)
        if self._power_found():
            return True                       # light is already coming back
        res = yield from self._vision_center()
        if not res:
            return False
        if res == "power" or self._power_found():
            return True
        found = yield from self._spiral_search()
        return found

    def _spiral_search(self):
        """Centred on the dot but no light yet: spiral outward in X/Y."""
        self.status_lbl.config(
            text="Centred, but no reflected power yet - searching around...")
        ox, oy = self.hw.pos["X"], self.hw.pos["Y"]
        for i, j in self._spiral_offsets(SPIRAL_MAX_RINGS):
            x, y = ox + i * SPIRAL_STEP_UM, oy + j * SPIRAL_STEP_UM
            if not (self._in_limits("X", x) and self._in_limits("Y", y)):
                continue
            yield from self._goto({"X": x, "Y": y})
            yield from self._wait_ticks(POWER_SETTLE_TICKS)
            if self._power_found():
                return True
        yield from self._goto({"X": ox, "Y": oy})
        self._align_fail("Centred on the target but no reflected power was found.\n"
                         "Check that the laser is on and the fibre is connected, "
                         "or lower POWER_DETECT_MW.")
        return False

    def _align_routine(self):
        found = yield from self._coarse_align()
        if not found:
            return
        self.coarse_done = True
        p = self._sample_power()
        self._end_run(f"Coarse alignment complete - reflected power detected "
                      f"({self._fmt_power(p)}). Press POWER OPTIMIZATION.")

    # --- subsystem 2: power optimization ---------------------------------------
    def _optimize_routine(self, search_fn, threshold_mw):
        reached, best = yield from search_fn(threshold_mw)
        thr = self._fmt_power(threshold_mw)
        if reached:
            self._end_run(f"Power optimization complete - threshold reached "
                          f"({self._fmt_power(best)} >= {thr}).")
        else:
            msg = (f"The search finished without reaching the {thr} threshold.\n"
                   f"Best power found: {self._fmt_power(best)}.  The stages were "
                   f"returned to that best position.")
            self._end_run("Search finished, threshold NOT reached - best "
                          f"{self._fmt_power(best)}.")
            self.root.after(50, lambda: messagebox.showinfo(
                "Power optimization finished", msg, parent=self.root))

    def _opt_grid_search(self, threshold_mw):
        """Adaptive grid search.  Returns (reached_threshold, best_power_mW)."""
        steps = dict(GRID_START)
        yield from self._wait_ticks(POWER_SETTLE_TICKS)
        best_p = self._sample_power()
        best_pos = self.hw.get_position()
        if best_p >= threshold_mw:
            return True, best_p
        for pass_no in range(1, GRID_MAX_PASSES + 1):
            for group in (("X", "Y"), ("Tip", "Tilt"), ("Z",)):
                self.status_lbl.config(
                    text=f"Grid search pass {pass_no}: scanning "
                         f"{' / '.join(group)}   best {self._fmt_power(best_p)}"
                         f"  target {self._fmt_power(threshold_mw)}")
                reached, best_p, best_pos, on_edge = yield from self._grid_scan(
                    group, steps, best_pos, best_p, threshold_mw)
                if reached:
                    return True, best_p
                if not on_edge:           # best is inside the grid -> zoom in
                    for a in group:
                        steps[a] = max(steps[a] * GRID_SHRINK, GRID_MIN[a])
            if all(steps[a] <= GRID_MIN[a] for a in AXES):
                break
        yield from self._goto({a: best_pos[a] for a in AXES})
        return False, best_p

    def _grid_scan(self, group, steps, center, best_p, threshold_mw):
        """Scan a grid over `group` axes around `center`.
        Returns (reached, best_power, best_pos, best_is_on_grid_edge)."""
        n = GRID_HALF_POINTS
        rng = list(range(-n, n + 1))
        if len(group) == 1:
            pts = [(i,) for i in rng]
        else:                             # serpentine order = shorter travel
            pts = []
            for k, i in enumerate(rng):
                pts += [(i, j) for j in (rng if k % 2 == 0 else rng[::-1])]
        best_pos = dict(center)
        on_edge = False
        for off in pts:
            if not any(off):
                continue                  # centre was measured already
            target = {a: center[a] + o * steps[a] for a, o in zip(group, off)}
            if not all(self._in_limits(a, v) for a, v in target.items()):
                continue
            yield from self._goto(target)
            yield from self._wait_ticks(POWER_SETTLE_TICKS)
            p = self._sample_power()
            if p > best_p:
                best_p = p
                best_pos = dict(center)
                best_pos.update(target)
                on_edge = any(abs(o) == n for o in off)
            if p >= threshold_mw:         # threshold reached -> stop right here
                return True, p, self.hw.get_position(), on_edge
        yield from self._goto({a: best_pos[a] for a in group})
        return False, best_p, best_pos, on_edge

    # ------------------------------------------------------------ main loop --
    def _tick(self):
        now = time.time()
        dt = now - self._last_tick
        self._last_tick = now

        self.hw.update(dt)
        if self._align_gen is not None:
            try:
                next(self._align_gen)
            except StopIteration:
                pass

        # position boxes: show live position unless the user is editing one
        focus = self.root.focus_get()
        pos = self.hw.get_position()
        for a in AXES:
            if focus is not self.pos_spins[a]:
                self.pos_vars[a].set(f"{pos[a]:.1f}")

        # moving light + camera label
        moving = self.hw.is_moving()
        if moving:
            self.moving_lbl.config(bg="#ffa500", fg="black")
            self.feed_label.config(text="UPDATING…", bg="#ffa500")
        else:
            self.moving_lbl.config(bg="#d0d0d0", fg="#808080")
            self.feed_label.config(text="CURRENT", bg="#7CFC7C")

        # power
        p = self._sample_power()
        self.power_lbl.config(text=self._fmt_power(p))
        self.maxpower_lbl.config(text=self._fmt_power(self.max_power))

        self.root.after(TICK_MS, self._tick)

    # ---------------------------------------------------------------- close --
    def _on_close(self):
        self.hw.stop_all()
        if self.cap is not None:
            self.cap.release()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    AlignmentGUI(root)
    root.mainloop()
