"""app_controller.py (ac) - coordinates GUI requests, drivers, optimization and vision.

GUI.py only calls the public methods below and listens to the signals; it never touches
a driver. The controller owns every worker thread (see thread_utils.py) and is the only
place that knows which driver owns which axis.

Public requests (GUI thread):  start, shutdown, set_verbose, move_axis_to, jog_axis,
                               center, align, test_connections, power_off
Signals (delivered on the GUI thread): position_changed, frame_ready, power_changed,
                               connections_checked, status_changed, busy_changed
"""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal, Slot

import driver_class as dc
import thread_utils as tu


class AppController(QObject):
    position_changed = Signal(str, float)  # axis id, position
    frame_ready = Signal(object)  # numpy camera frame
    power_changed = Signal(float)  # PDV power
    connections_checked = Signal(object)  # {driver name: bool}
    status_changed = Signal(str)  # status key (see gui.status in settings.json)
    busy_changed = Signal(bool)  # True while a long task (connect/center/align/test) runs
    _task_position = Signal(str, float)  # internal: long task thread -> GUI thread

    def __init__(self, settings, logger, drivers: dict[str, dc.Driver], optimizer, vision,
                 experiment=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.log = logger
        self.drivers = drivers
        self.optimizer = optimizer
        self.vision = vision
        self.experiment = experiment

        self.axes = settings.axes()
        self._axes_by_id = {axis["id"]: axis for axis in self.axes}
        self.cur_pos = {axis_id: float(axis.get("start", 0.0)) for axis_id, axis in self._axes_by_id.items()}
        self._pending_moves = dict.fromkeys(self._axes_by_id, 0)
        self._tolerance = settings.get("process.position_tolerance")

        self._motion_drivers = [d for d in drivers.values() if isinstance(d, dc.MotionDriver)]
        self._axis_driver = {
            axis_id: driver for driver in self._motion_drivers for axis_id in driver.axis_ids
            if axis_id in self._axes_by_id
        }
        for axis_id in self._axes_by_id:
            if axis_id not in self._axis_driver:
                self.log.warning(f"Axis '{axis_id}' has no motion driver; its controls will do nothing")
        self.camera = next((d for d in drivers.values() if isinstance(d, dc.CameraDriver)), None)
        self.power_meter = next((d for d in drivers.values() if isinstance(d, dc.PowerMeterDriver)), None)
        self.power = 0.0
        self.status = "idle"

        self._busy = False
        self._started = False
        self._shut_down = False

        self._motion_worker = tu.JobWorker("MotionCommands", self)
        self._motion_worker.job_finished.connect(self._on_move_done)
        self._motion_worker.job_failed.connect(self._on_move_done)
        self._task_worker = tu.JobWorker("LongTasks", self)
        self._task_worker.job_finished.connect(self._on_task_done)
        self._task_worker.job_failed.connect(self._on_task_done)
        self._task_position.connect(self._on_task_position)
        self._pollers = self._build_pollers()

    # ------------------------------------------------------------------ properties
    @property
    def verbose(self) -> bool:
        return self.log.enabled

    @property
    def is_busy(self) -> bool:
        return self._busy

    @property
    def power_units(self) -> str:
        return self.power_meter.units if self.power_meter else ""

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        """Launch the worker and polling threads and connect every driver."""
        if self._started or self._shut_down:
            return
        self._started = True
        self.log.info("CONTROLLER", "Starting: launching worker/polling threads and connecting drivers")
        self._motion_worker.start()
        self._task_worker.start()
        self._run_task("connecting", "connect drivers", lambda: self._each_driver("connect"), tag="connections")
        for poller in self._pollers.values():
            poller.start()

    def shutdown(self) -> None:
        """Stop every thread and disconnect every driver (safe to call more than once)."""
        if self._shut_down:
            return
        self._shut_down = True
        self.log.info("CONTROLLER", "Shutting down: stopping threads and disconnecting drivers")
        timeout = self.settings.get("process.shutdown_timeout_ms")
        for thread in [*self._pollers.values(), self._motion_worker, self._task_worker]:
            if not thread.stop(timeout):
                self.log.warning(f"Thread '{thread.objectName()}' did not stop within {timeout} ms")
        for name, driver in self.drivers.items() if self._started else ():
            try:
                with driver.lock:
                    driver.disconnect()
            except Exception as exc:
                self.log.error(f"Disconnecting driver '{name}' failed: {exc}")

    def power_off(self) -> None:
        self.log.info("CONTROLLER", "Power off requested")
        self.shutdown()

    def set_verbose(self, enabled: bool) -> None:
        if enabled:
            self.log.enabled = True
            self.log.info("CONTROLLER", "Verbose terminal ON")
        else:
            self.log.info("CONTROLLER", "Verbose terminal OFF (warnings and errors still print)")
            self.log.enabled = False

    # ------------------------------------------------------------------ motion requests
    def move_axis_to(self, axis_id: str, value: float) -> None:
        """Absolute move (slider)."""
        driver = self._ready_driver_for(axis_id)
        if driver is None:
            return
        target = self._clamp(axis_id, value)
        self.log.info("CONTROLLER", f"{axis_id}: move_to({target:+g}) -> driver '{driver.name}'")
        self._queue_move(axis_id, driver, "move_to", target, target)

    def jog_axis(self, axis_id: str, delta: float) -> None:
        """Relative move (jog buttons), limited by the axis travel range."""
        driver = self._ready_driver_for(axis_id)
        if driver is None:
            return
        target = self._clamp(axis_id, self.cur_pos[axis_id] + delta)
        effective = target - self.cur_pos[axis_id]
        if abs(effective) < self._tolerance:
            self.log.info("CONTROLLER", f"{axis_id}: jog of {delta:+g} ignored, already at the travel limit")
            return
        self.log.info("CONTROLLER", f"{axis_id}: move_by({effective:+g}) -> driver '{driver.name}'")
        self._queue_move(axis_id, driver, "move_by", effective, target)

    def move_axis_by_blocking(self, axis_id: str, delta: float) -> None:
        """Relative move for algorithm code running on the LongTasks thread (waits for the move)."""
        driver = self._axis_driver[axis_id]
        with driver.lock:
            driver.move_by(axis_id, delta)
            position = driver.poll_position(axis_id)[axis_id]
        self._task_position.emit(axis_id, position)

    # ------------------------------------------------------------------ long task requests
    def center(self) -> None:
        self.log.info("CONTROLLER", "Center requested -> computer vision centering")
        self._run_task("centering", "center", self._center_task)

    def align(self) -> None:
        self.log.info("CONTROLLER", "Align requested -> fiber power optimization")
        self._run_task("aligning", "align", self._align_task)

    def test_connections(self) -> None:
        self.log.info("CONTROLLER", "Test connections requested -> pinging every driver")
        self._run_task("testing_connections", "test connections",
                       lambda: self._each_driver("test_connection"), tag="connections")

    # ------------------------------------------------------------------ long task bodies (LongTasks thread)
    def _center_task(self) -> bool:
        if self.camera is None:
            raise RuntimeError("no camera driver is configured")
        return self.vision.center(self._grab_frame, self.move_axis_by_blocking)

    def _align_task(self) -> float:
        if self.power_meter is None:
            raise RuntimeError("no PDV power driver is configured")
        return self.optimizer.optimize(self._read_power, self.move_axis_by_blocking)

    def _each_driver(self, method_name: str) -> dict[str, bool]:
        results = {}
        for name, driver in self.drivers.items():
            try:
                with driver.lock:
                    results[name] = bool(getattr(driver, method_name)())
            except Exception as exc:
                self.log.error(f"{method_name} failed for driver '{name}': {exc}")
                results[name] = False
        return results

    # ------------------------------------------------------------------ polling (poll threads)
    def _build_pollers(self) -> dict[str, tu.PollingThread]:
        polling = self.settings.get("process.polling")
        candidates = {
            "camera": (self.camera is not None, self._poll_camera, self._on_frame),
            "motion": (bool(self._axis_driver), self._poll_motion, self._on_positions),
            "pdv": (self.power_meter is not None, self._poll_power, self._on_power),
        }
        pollers = {}
        for key, (available, poll_fn, slot) in candidates.items():
            if not available or not polling[key]["enabled"]:
                continue
            thread = tu.PollingThread(f"{key.capitalize()}Poll", poll_fn, polling[key]["interval_ms"], self)
            thread.data_ready.connect(slot)
            thread.failed.connect(self._on_poll_failed)
            pollers[key] = thread
        return pollers

    def _grab_frame(self):
        with self.camera.lock:
            return self.camera.grab_frame()

    def _read_power(self) -> float:
        with self.power_meter.lock:
            return self.power_meter.read_power()

    def _poll_camera(self):
        return self._grab_frame() if self.camera.is_connected else None

    def _poll_power(self):
        return self._read_power() if self.power_meter.is_connected else None

    def _poll_motion(self):
        positions: dict[str, float] = {}
        for driver in self._motion_drivers:
            if driver.is_connected:
                with driver.lock:
                    positions.update(driver.poll_position())
        return positions or None

    # ------------------------------------------------------------------ internals (GUI thread)
    def _clamp(self, axis_id: str, value: float) -> float:
        axis = self._axes_by_id[axis_id]
        return min(max(float(value), axis["min"]), axis["max"])

    def _ready_driver_for(self, axis_id: str):
        driver = self._axis_driver.get(axis_id)
        if driver is None:
            self.log.warning(f"Axis '{axis_id}' has no motion driver; request ignored")
            return None
        if not self._started or self._shut_down:
            self.log.warning("Controller is not running; motion request ignored")
            return None
        return driver

    def _queue_move(self, axis_id: str, driver: dc.MotionDriver, method: str, argument: float,
                    new_position: float) -> None:
        self.cur_pos[axis_id] = new_position
        self.position_changed.emit(axis_id, new_position)
        self._pending_moves[axis_id] += 1
        self._motion_worker.submit(f"{method} {axis_id}", self._call_driver, driver, method, axis_id, argument,
                                   tag=axis_id)

    @staticmethod
    def _call_driver(driver: dc.Driver, method: str, *args) -> None:
        with driver.lock:
            getattr(driver, method)(*args)

    def _run_task(self, status: str, label: str, fn, tag=None) -> bool:
        if self._shut_down or not self._started:
            self.log.warning(f"Controller is not running; '{label}' request ignored")
            return False
        if self._busy:
            self.log.warning(f"Busy ({self.status}); '{label}' request ignored")
            return False
        self._busy = True
        self._set_status(status)
        self.busy_changed.emit(True)
        self._task_worker.submit(label, fn, tag=tag)
        return True

    def _set_status(self, key: str) -> None:
        self.status = key
        self.status_changed.emit(key)

    @Slot(object)
    def _on_move_done(self, job) -> None:
        self._pending_moves[job.tag] -= 1
        if job.error:
            self.log.error(f"{job.label} failed: {job.error}")
            self._set_status("error")
        elif self.status == "error" and not self._busy:
            self._set_status("idle")

    @Slot(object)
    def _on_task_done(self, job) -> None:
        self._busy = False
        if job.error:
            self.log.error(f"{job.label} failed: {job.error}")
        elif job.tag == "connections":
            self.connections_checked.emit(job.result)
        self._set_status("error" if job.error else "idle")
        self.busy_changed.emit(False)

    @Slot(object)
    def _on_positions(self, positions: dict) -> None:
        for axis_id, value in positions.items():
            if axis_id not in self.cur_pos or self._pending_moves[axis_id]:
                continue
            if abs(value - self.cur_pos[axis_id]) > self._tolerance:
                self.cur_pos[axis_id] = value
                self.position_changed.emit(axis_id, value)

    @Slot(str, float)
    def _on_task_position(self, axis_id: str, value: float) -> None:
        self.cur_pos[axis_id] = value
        self.position_changed.emit(axis_id, value)

    @Slot(object)
    def _on_frame(self, frame) -> None:
        self.frame_ready.emit(frame)

    @Slot(object)
    def _on_power(self, value) -> None:
        self.power = float(value)
        self.power_changed.emit(self.power)

    @Slot(str)
    def _on_poll_failed(self, message: str) -> None:
        self.log.error(f"Polling error - {message}")
