"""Automatic alignment: a simple coordinate hill-climb that maximises the reflected power.

Runs in its own thread. It only uses the functions it is given (no direct driver access).
"""
import threading
import time

from PySide6.QtCore import QThread, Signal

from drivers.driver_abstract import AXES, LINEAR_AXES


class AlignmentService(QThread):
    status = Signal(str)
    finished_alignment = Signal(bool, str)  # (completed, message)

    def __init__(self, config, limits, get_positions, get_power, request_move, is_busy, log=print):
        super().__init__()
        self.limits = limits
        self.get_positions = get_positions
        self.get_power = get_power
        self.request_move = request_move
        self.is_busy = is_busy
        self.log = log
        self.shrink = config["shrink"]
        self.settle = config["settle_ms"] / 1000
        self.max_evaluations = config["max_evaluations"]
        self.start_step = {a: config["start_step_linear" if a in LINEAR_AXES else "start_step_rotation"] for a in AXES}
        self.min_step = {a: config["min_step_linear" if a in LINEAR_AXES else "min_step_rotation"] for a in AXES}
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def run(self):
        try:
            done, message = self._align()
        except Exception as error:
            done, message = False, f"Alignment failed: {error}"
        self.finished_alignment.emit(done, message)

    def _measure_at(self, target):
        """Move to target, wait until motion stops, let the power reading settle, return power."""
        self.request_move(target)
        deadline = time.monotonic() + 10
        while self.is_busy():
            if self._cancel.is_set() or time.monotonic() > deadline:
                return None
            time.sleep(0.01)
        time.sleep(self.settle)
        return None if self._cancel.is_set() else self.get_power()

    def _inside_limits(self, target):
        return all(self.limits[a][0] <= target[a] <= self.limits[a][1] for a in AXES)

    def _align(self):
        best_pos = self.get_positions()
        best_power = self._measure_at(best_pos)
        if best_power is None:
            return False, "Alignment stopped."

        scale, evaluations = 1.0, 0
        while evaluations < self.max_evaluations:
            active = [a for a in AXES if self.start_step[a] * scale >= self.min_step[a]]
            if not active:
                break
            improved = False
            for axis in active:
                for direction in (1, -1):
                    trial = dict(best_pos)
                    trial[axis] += direction * self.start_step[axis] * scale
                    if not self._inside_limits(trial):
                        continue
                    power = self._measure_at(trial)
                    if power is None:
                        return False, "Alignment stopped."
                    evaluations += 1
                    if power > best_power + 1e-9:
                        best_pos, best_power, improved = trial, power, True
                        self.status.emit(f"Aligning... power {best_power:.3f} mW")
                        break
            if not improved:
                scale *= self.shrink

        if self._measure_at(best_pos) is None:
            return False, "Alignment stopped."
        return True, f"Alignment complete. Power {best_power:.3f} mW."
