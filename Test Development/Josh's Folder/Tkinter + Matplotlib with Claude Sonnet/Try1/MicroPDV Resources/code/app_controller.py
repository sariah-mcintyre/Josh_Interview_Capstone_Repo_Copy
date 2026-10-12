"""Coordinates GUI requests, drivers, optimization and vision without putting that logic in GUI.py.

The GUI only calls the public methods below and reads the latest data; it never touches
a driver. Hardware work (moves, connecting, centering, aligning) runs on the single
"hardware-commands" thread, and each driver is polled on its own thread (see thread_utils.py).
"""
from __future__ import annotations

import queue
import threading
from collections import namedtuple

import driver_class as dc
import thread_utils as tu

ControllerEvent = namedtuple("ControllerEvent", ["name", "payload"])


class AppController:
    """Single entry point the GUI uses to command and observe the system."""

    def __init__(self, settings, drivers: dict[str, dc.Driver], centering, optimizer, experiment, reporter):
        self.settings = settings
        self.drivers = drivers
        self.centering = centering
        self.optimizer = optimizer
        self.experiment = experiment
        self.reporter = reporter

        self.axes = dc.load_axes(settings)
        self._axes_by_id = {axis.id: axis for axis in self.axes}
        camera_name = settings.get("gui.camera.driver", None)
        self._camera_name = camera_name if camera_name in drivers else None

        self.events: queue.Queue = queue.Queue()
        self._latest = {name: tu.LatestValue() for name in drivers}
        self._pollers: list[tu.PollingWorker] = []
        self._commands = tu.CommandWorker("hardware-commands", reporter)
        self._task_lock = threading.Lock()
        self._active_task: tuple[str, str] | None = None
        self._started = False
        self._closed = False

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> bool:
        """Connect all hardware and start the polling threads (pressed Start on the logo screen)."""
        if self._started or self._closed:
            return False
        self._started = True
        self._commands.start()
        return self._start_task("connect", "Connecting hardware", self._connect_all)

    def shutdown(self) -> None:
        """Stop every thread and disconnect all hardware. Safe to call more than once."""
        if self._closed:
            return
        self._closed = True
        self.reporter.report("Shutting down: stopping threads and disconnecting hardware", "CONTROL")
        self._commands.stop()
        for poller in self._pollers:
            poller.stop()
        self._pollers.clear()
        for driver in reversed(list(self.drivers.values())):
            if driver.connected:
                try:
                    driver.disconnect()
                except Exception as exc:
                    self.reporter.error(f"Disconnecting '{driver.name}' failed: {exc}", "CONTROL")

    def set_verbose(self, enabled: bool) -> None:
        """Turn the verbose terminal on or off (the confirmation line is always printed)."""
        if enabled:
            self.reporter.enabled = True
            self.reporter.always("Verbose terminal ON", "CONTROL")
        else:
            self.reporter.always("Verbose terminal OFF (tick the checkbox to turn it back on)", "CONTROL")
            self.reporter.enabled = False

    # ------------------------------------------------------------------ state for the GUI
    @property
    def busy(self) -> bool:
        return self._active_task is not None

    @property
    def active_task(self) -> str | None:
        """Kind of the running task ('connect', 'center', 'align', 'test_connections', ...) or None."""
        task = self._active_task
        return task[0] if task else None

    def drain_events(self) -> list[ControllerEvent]:
        """Return and clear the events posted by background threads (call from the GUI thread)."""
        events = []
        while True:
            try:
                events.append(self.events.get_nowait())
            except queue.Empty:
                return events

    def latest_positions(self) -> dict[str, float]:
        """Newest known position of every axis, merged across all motion drivers."""
        merged: dict[str, float] = {}
        for name, driver in self.drivers.items():
            if driver.family == "motion":
                merged.update(self._latest[name].get() or {})
        return merged

    def latest_frame(self):
        """Return (frame, version) for the GUI camera feed; frame is None until a camera delivers one."""
        if self._camera_name is None:
            return None, 0
        return self._latest[self._camera_name].snapshot()

    def latest_power(self):
        """Newest reading from the PDV power feed (None until a real feed exists)."""
        return self._latest[self.optimizer.power_feed.name].get()

    # ------------------------------------------------------------------ commands from the GUI
    def move_axis_to(self, axis_id: str, target: float) -> bool:
        """Move one axis to an absolute position (slider)."""
        return self._submit_motion(axis_id, target, relative=False)

    def jog_axis(self, axis_id: str, delta: float) -> bool:
        """Move one axis by a relative amount (jog buttons)."""
        return self._submit_motion(axis_id, delta, relative=True)

    def center(self) -> bool:
        return self._start_task("center", "Centering", self.centering.run)

    def align(self) -> bool:
        return self._start_task("align", "Power optimization", self.optimizer.run)

    def test_connections(self) -> bool:
        return self._start_task("test_connections", "Testing connections", self._test_connections)

    def run_experiment(self) -> bool:
        return self._start_task("experiment", "Experiment", self.experiment.run)

    # ------------------------------------------------------------------ internals
    def _submit_motion(self, axis_id: str, amount: float, relative: bool) -> bool:
        axis = self._axes_by_id.get(axis_id)
        if axis is None:
            raise ValueError(f"Unknown axis '{axis_id}'")
        if self.busy:
            self.reporter.report(f"Motion ignored: '{self._active_task[1]}' is running", "CONTROL")
            return False
        driver = self.drivers[axis.driver]
        return self._commands.submit(self._execute_motion, driver, axis_id, amount, relative, label=f"move {axis_id}")

    def _execute_motion(self, driver: dc.MotionDriver, axis_id: str, amount: float, relative: bool) -> None:
        driver.move(axis_id, amount, relative)
        self._latest[driver.name].set(driver.poll())  # fresh readback so the GUI updates right away

    def _start_task(self, kind: str, title: str, fn) -> bool:
        with self._task_lock:
            if self._active_task is not None:
                self.reporter.report(f"'{self._active_task[1]}' is still running; '{title}' ignored", "CONTROL")
                return False
            self._active_task = (kind, title)
        if not self._commands.submit(self._run_task, kind, title, fn, label=title):
            with self._task_lock:
                self._active_task = None
            return False
        self.reporter.report(f"Task started: {title}", "CONTROL")
        return True

    def _run_task(self, kind: str, title: str, fn) -> None:
        ok, result = True, None
        try:
            result = fn(self._commands.cancel)
        except Exception as exc:
            ok = False
            self.reporter.error(f"{title} failed: {exc}", "CONTROL")
        finally:
            with self._task_lock:
                self._active_task = None
        self.reporter.report(f"Task finished: {title}", "CONTROL")
        self.events.put(ControllerEvent("task_finished", {"task": kind, "title": title, "ok": ok, "result": result}))

    def _connect_all(self, cancel_event: threading.Event) -> dict[str, bool]:
        results = {}
        for name, driver in self.drivers.items():
            if cancel_event.is_set():
                break
            results[name] = self._connect_driver(driver)
        if not cancel_event.is_set():
            self._start_pollers()
        return results

    def _connect_driver(self, driver: dc.Driver) -> bool:
        try:
            return bool(driver.connect())
        except Exception as exc:
            self.reporter.error(f"Connecting '{driver.name}' failed: {exc}", "CONTROL")
            return False

    def _start_pollers(self) -> None:
        for name, driver in self.drivers.items():
            poller = tu.PollingWorker(f"{name}-poll", driver.poll, driver.poll_hz, self._latest[name], self.reporter)
            self._pollers.append(poller)
            poller.start()

    def _test_connections(self, cancel_event: threading.Event) -> dict[str, bool]:
        results = {}
        for name, driver in self.drivers.items():
            if cancel_event.is_set():
                break
            try:
                if not driver.connected:
                    driver.connect()
                results[name] = bool(driver.test_connection())
            except Exception as exc:
                self.reporter.error(f"Testing '{name}' failed: {exc}", "CONTROL")
                results[name] = False
            self.reporter.report(f"Connection test '{name}': {'OK' if results[name] else 'FAILED'}", "CONTROL")
        failed = [name for name, ok in results.items() if not ok]
        self.reporter.report("All connections OK" if not failed else f"Connection problems: {', '.join(failed)}", "CONTROL")
        return results
