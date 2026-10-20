"""Compact history plot for all five axis positions."""
from collections import deque
from PySide6.QtWidgets import QWidget, QVBoxLayout
import pyqtgraph as pg

class MotorHistoryWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent); self.history = {a: deque(maxlen=250) for a in ("x", "y", "z", "tip", "tilt")}; self.counter = 0
        layout = QVBoxLayout(self); self.plot = pg.PlotWidget(title="Motor Position History")
        self.plot.setLabel("bottom", "Samples"); self.plot.addLegend(); self.plot.showGrid(x=True, y=True, alpha=0.2)
        self.curves = {a: self.plot.plot([], [], name=a.upper()) for a in self.history}
        layout.addWidget(self.plot)
    def add_positions(self, positions):
        self.counter += 1
        for axis, value in positions.items():
            if axis in self.history:
                self.history[axis].append(float(value)); self.curves[axis].setData(list(self.history[axis]))
