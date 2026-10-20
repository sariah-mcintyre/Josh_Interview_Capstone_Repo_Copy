"""Rolling graph of the motor position history. Each axis is shown as % of its travel range."""
import time
from collections import deque

from PySide6 import QtCore  # noqa: F401  (import PySide6 first so pyqtgraph uses it)
import pyqtgraph as pg

from drivers.driver_abstract import AXES, AXIS_NAMES


class MotorHistoryWidget(pg.PlotWidget):
    def __init__(self, limits, colors, seconds=30):
        super().__init__(background=colors["plot_bg"])
        self.seconds = seconds
        self.half_range = {a: max(abs(limits[a][0]), abs(limits[a][1])) or 1.0 for a in AXES}
        self.times = deque()
        self.values = {a: deque() for a in AXES}
        self.start_time = time.monotonic()

        self.setMinimumHeight(160)
        self.setMouseEnabled(False, False)
        self.setMenuEnabled(False)
        self.setLabel("left", "% of travel")
        self.setLabel("bottom", "time (s)")
        self.setYRange(-100, 100)
        self.addLegend(offset=(5, 5))
        self.curves = {
            a: self.plot(pen=pg.mkPen(colors["plot_lines"][i % len(colors["plot_lines"])], width=2),
                         name=AXIS_NAMES[a])
            for i, a in enumerate(AXES)
        }

    def add_sample(self, positions):
        now = time.monotonic() - self.start_time
        self.times.append(now)
        for a in AXES:
            self.values[a].append(100.0 * positions[a] / self.half_range[a])
        while self.times and now - self.times[0] > self.seconds:
            self.times.popleft()
            for a in AXES:
                self.values[a].popleft()
        if self.isVisible():
            for a in AXES:
                self.curves[a].setData(list(self.times), list(self.values[a]))

    def clear_history(self):
        self.times.clear()
        for a in AXES:
            self.values[a].clear()
        self.start_time = time.monotonic()
