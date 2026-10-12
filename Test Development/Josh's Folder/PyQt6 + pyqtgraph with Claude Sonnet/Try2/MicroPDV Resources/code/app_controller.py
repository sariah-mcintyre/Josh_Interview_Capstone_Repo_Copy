"""Coordinates GUI requests, drivers, vision, power optimization and the worker threads.

Thread layout (none of it touches the GUI directly - everything reaches the GUI through Qt signals):
    GUI thread        widgets only; calls the request methods below and listens to the signals
    command-worker    runs moves, centering, alignment, connection tests one at a time, in order
    position-poller   polls every motion driver                         -> position_changed
    camera-poller     polls the camera through the vision module        -> frame_ready
    power-poller      polls the PDV / power feed                        -> power_updated
"""
from __future__ import annotations

import threading
from typing import Any

from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot

import computer_vision_centering as cvc
import driver_class as dc
import drivers as d
import experiment as e
import logging_utils as lu
import power_optimization as po
import settings_utils as su
import thread_utils as tu

TASKS = ("connect", "center", "align", "test_connections")
MOTION_LOCKING_TASKS = ("center", "align")


class AppController(QObject):
    position_changed = pyqtSignal(str, float, str)   # axis id, position, source (slider/jog/center/align/init/poll/revert)
    frame_ready = pyqtSignal(object)                 # numpy image from the camera
    power_updated = pyqtSignal(float)
    status_changed = pyqtSignal(str, str)            # message, level (info/success/warning/error)
    busy_changed = pyqtSignal(bool, str)             # busy?, task name
    verbose_changed = pyqtSignal(bool)

    def __init__(
        self,
        settings: su.Settings,
        drivers: dict[str, dc.Driver],
        vision: cvc.CenteringVision,
        optimizer: po.PowerOptimizer,
        experiment: e.Experiment | None = None,
        logger: lu.VerboseLogger | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.settings = settings
        self.drivers = drivers
        self.vision = vision
        self.optimizer = optimizer
        self.experiment = experiment
        self.log = logger or lu.get_logger()

        self.axis_specs: tuple[su.AxisSpec, ...] = tuple(settings.axis_specs())
        self._specs = {spec.id: spec for spec in self.axis_specs}
        self._targets = {spec.id: spec.home for spec in self.axis_specs}
        self._last_polled: dict[str, float] = {}
        self._state_lock = threading.Lock()
        self._busy_task: str | None = None
        self._started = False
        self._cancel = tu.CancelToken()

        self._commands = tu.CommandWorker(self)
        self._commands.command_finished.connect(self._on_command_finished)
        self._commands.command_failed.connect(self._on_command_failed)
        self._pollers = self._build_pollers()

    # ---- state -----------------------------------------------------------------------------

    @property
    def verbose(self) -> bool:
        return self.log.verbose

    @property
    def is_started(self) -> bool:
        return self._started

    @property
    def busy_task(self) -> str | None:
        return self._busy_task

    def target(self, axis_id: str) -> float:
        with self._state_lock:
            return self._targets[axis_id]

    def wait_idle(self, timeout_s: float = 5.0) -> bool:
        return self._commands.wait_idle(timeout_s)

    # ---- lifecycle -------------------------------------------------------------------------

    def start(self) -> None:
        """Start the worker threads and connect the hardware."""
        if self._started:
            return
        self._started = True
        self._cancel.reset()
        self.log.thread("Starting command-worker thread")
        self._commands.start()
        self._begin_task("connect", self._connect_all)
        for poller in self._pollers:
            self.log.thread(f"Starting {poller.name} thread (every {poller.interval_ms} ms)")
            poller.start()

    def shutdown(self, power_off: bool = False) -> None:
        """Stop every thread, then disconnect (or power off) the hardware. Safe to call repeatedly."""
        if not self._started:
            return
        self._started = False
        self.log.thread("Stopping worker threads")
        self._cancel.cancel()
        timeout_ms = int(self.settings.get("threads.shutdown_timeout_ms"))
        for poller in self._pollers:
            if not poller.stop(timeout_ms):
                self.log.warning(f"{poller.name} did not stop within {timeout_ms} ms")
        if not self._commands.stop(timeout_ms):
            self.log.warning(f"command-worker did not stop within {timeout_ms} ms")
        for name, driver in self.drivers.items():
            try:
                driver.power_off() if power_off else driver.disconnect()
            except Exception as exc:
                self.log.error(f"{name}: shutdown failed ({type(exc).__name__}: {exc})")
        self._busy_task = None

    def power_off(self) -> None:
        self.log.info("Powering down all hardware")
        self.shutdown(power_off=True)

    # ---- requests from the GUI ---------------------------------------------------------------

    def set_verbose(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self.log.verbose:
            return
        if enabled:
            self.log.set_verbose(True)
            self.log.notice("Verbose terminal ON")
        else:
            self.log.notice("Verbose terminal OFF (warnings and errors are still shown)")
            self.log.set_verbose(False)
        self.verbose_changed.emit(enabled)

    def request_move(self, axis_id: str, target: float, source: str = "slider") -> None:
        """Move one axis to an absolute position."""
        spec = self._accepting_axis(axis_id, f"{source} move")
        if spec is None:
            return
        target = spec.clamp(float(target))
        self.log.input(f"{source.capitalize()} {spec.label} -> {spec.format(target, long_units=True)}")
        with self._state_lock:
            self._targets[axis_id] = target
        self._commands.submit(f"move:{axis_id}", self._execute_move, axis_id, target, source, key=f"move:{axis_id}")

    def request_jog(self, axis_id: str, delta: float) -> None:
        """Nudge one axis by ``delta`` (axis units) from its last commanded position."""
        spec = self._accepting_axis(axis_id, "jog")
        if spec is None:
            return
        with self._state_lock:
            current = self._targets[axis_id]
            target = spec.clamp(current + delta)
            if target != current:
                self._targets[axis_id] = target
        if target == current:
            self.log.input(f"Jog {spec.label} {delta:+g} {spec.units_long}: already at the travel limit")
            return
        self.log.input(f"Jog {spec.label} by {delta:+g} {spec.units_long}")
        self._commands.submit(f"move:{axis_id}", self._execute_move, axis_id, target, "jog", key=f"move:{axis_id}")

    def center(self) -> None:
        self.log.input("CENTER button pressed")
        self._begin_task("center", self._run_center)

    def align(self) -> None:
        self.log.input("ALIGN button pressed")
        self._begin_task("align", self._run_align)

    def test_connections(self) -> None:
        self.log.input("Test Connections button pressed")
        self._begin_task("test_connections", self._run_test_connections)

    def run_experiment(self) -> None:
        """Not wired to the GUI yet (experiments are out of scope for now)."""
        if self.experiment is not None:
            self._commands.submit("experiment", self.experiment.run)

    # ---- work executed on the command-worker thread -------------------------------------------

    def _execute_move(self, axis_id: str, target: float, source: str) -> None:
        driver = self._motion_driver(axis_id)
        try:
            driver.move(target)
            self.position_changed.emit(axis_id, driver.poll_position(), source)
        except Exception:
            self._resync_target(axis_id)
            raise

    def _connect_all(self) -> None:
        failed = []
        for name, driver in self.drivers.items():
            try:
                if not driver.connect():
                    failed.append(name)
            except Exception as exc:
                self.log.error(f"{name}: connect failed ({type(exc).__name__}: {exc})")
                failed.append(name)
        self._sync_positions("init")
        self._report_devices("Hardware connected", failed)

    def _run_center(self) -> None:
        corrections = self.vision.center_fiber(self._cancel)
        self._apply_corrections(corrections, "center")
        self.status_changed.emit("Centering complete", "success")

    def _run_align(self) -> None:
        corrections = self.optimizer.optimize_power(self._cancel)
        self._apply_corrections(corrections, "align")
        self.status_changed.emit("Power optimization complete", "success")

    def _run_test_connections(self) -> None:
        failed = [name for name, driver in self.drivers.items() if not driver.test_connection()]
        self._report_devices("Connection test passed", failed)

    def _report_devices(self, success_text: str, failed: list[str]) -> None:
        total = len(self.drivers)
        if failed:
            self.status_changed.emit(f"{len(failed)} of {total} devices failed: {', '.join(failed)}", "error")
        else:
            self.status_changed.emit(f"{success_text} ({total} devices)", "success")

    def _apply_corrections(self, corrections: dict[str, float], source: str) -> None:
        for spec in self.axis_specs:
            delta = corrections.get(spec.driver)
            if delta:
                driver = self._motion_driver(spec.id)
                driver.move(spec.clamp(driver.poll_position() + delta))
        self._sync_positions(source)

    def _sync_positions(self, source: str) -> None:
        """Read every axis back from the hardware and tell the GUI (the sliders follow for non-slider sources)."""
        for spec in self.axis_specs:
            driver = self._motion_driver(spec.id)
            if not driver.is_connected:
                continue
            position = driver.poll_position()
            with self._state_lock:
                self._targets[spec.id] = position
            self.position_changed.emit(spec.id, position, source)

    def _resync_target(self, axis_id: str) -> None:
        try:
            position = self._motion_driver(axis_id).poll_position()
        except Exception:
            return
        with self._state_lock:
            self._targets[axis_id] = position
        self.position_changed.emit(axis_id, position, "revert")

    # ---- polling (each runs on its own PollWorker thread) -------------------------------------------

    def _build_pollers(self) -> list[tu.PollWorker]:
        threads = self.settings.get("threads")
        pollers = []

        position_poller = tu.PollWorker("position-poller", self._poll_positions, threads["position_poll_ms"], self)
        position_poller.reading.connect(self._on_positions_polled)
        pollers.append(position_poller)

        if self.vision.camera is not None and self.settings.feature_enabled("camera_feed"):
            camera_poller = tu.PollWorker("camera-poller", self.vision.get_frame, threads["camera_poll_ms"], self)
            camera_poller.reading.connect(self.frame_ready)
            pollers.append(camera_poller)

        if self.optimizer.sensor is not None:
            power_poller = tu.PollWorker("power-poller", self.optimizer.read_power, threads["power_poll_ms"], self)
            power_poller.reading.connect(self._on_power_polled)
            pollers.append(power_poller)

        for poller in pollers:
            poller.poll_failed.connect(self.log.error)
        return pollers

    def _poll_positions(self) -> dict[str, float] | None:
        positions = {}
        for spec in self.axis_specs:
            driver = self._motion_driver(spec.id)
            if driver.is_connected:
                positions[spec.id] = driver.poll_position()
        return positions or None

    @pyqtSlot(object)
    def _on_positions_polled(self, positions: dict[str, float]) -> None:
        for axis_id, position in positions.items():
            if self._last_polled.get(axis_id) != position:
                self._last_polled[axis_id] = position
                self.position_changed.emit(axis_id, position, "poll")

    @pyqtSlot(object)
    def _on_power_polled(self, power: float) -> None:
        self.power_updated.emit(float(power))

    # ---- task bookkeeping (runs on the GUI thread) ----------------------------------------------------

    def _begin_task(self, name: str, func) -> bool:
        if self._busy_task is not None:
            self.log.warning(f"Ignored {name}: '{self._busy_task}' is still running")
            return False
        self._busy_task = name
        self.busy_changed.emit(True, name)
        self._commands.submit(name, func)
        return True

    def _end_task(self, name: str) -> None:
        if name == self._busy_task:
            self._busy_task = None
            self.busy_changed.emit(False, name)

    @pyqtSlot(str, object)
    def _on_command_finished(self, name: str, _result: Any) -> None:
        self._end_task(name)

    @pyqtSlot(str, str)
    def _on_command_failed(self, name: str, message: str) -> None:
        self.log.error(f"{name} failed: {message}")
        self.status_changed.emit(f"{name} failed: {message}", "error")
        self._end_task(name)

    def _accepting_axis(self, axis_id: str, what: str) -> su.AxisSpec | None:
        """The axis spec if a motion request can be accepted right now; otherwise warn and return None."""
        spec = self._specs.get(axis_id)
        if spec is None:
            self.log.warning(f"Ignored {what}: unknown axis '{axis_id}'")
        elif not self._started:
            self.log.warning(f"Ignored {what} of {spec.label}: controller is not running")
        elif self._busy_task in MOTION_LOCKING_TASKS:
            self.log.warning(f"Ignored {what} of {spec.label}: '{self._busy_task}' is moving the stages")
        else:
            return spec
        return None

    def _motion_driver(self, axis_id: str) -> dc.MotionDriver:
        return d.get_driver(self.drivers, self._specs[axis_id].driver, dc.MotionDriver, required=True)
