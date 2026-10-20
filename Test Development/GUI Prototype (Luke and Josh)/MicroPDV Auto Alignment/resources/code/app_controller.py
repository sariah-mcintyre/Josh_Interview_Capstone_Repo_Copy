"""Top-level app controller: owns settings, logger, drivers, worker threads and services.

Screens only talk to this class. It validates requests, sets flags for the worker threads
and re-emits their results as Qt signals so the GUI never blocks.
"""
import math

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from drivers.driver_abstract import AXES, AXIS_NAMES, AXIS_UNITS, LINEAR_AXES
from drivers.driver_implementations import SimulatedCameraDriver, create_driver
from logger_manager import LoggerManager
from services.alignment_service import AlignmentService
from services.camera_service import CameraService
from settings_manager import RESOURCES_DIR, SettingsManager
from workers.external_software_worker import ExternalSoftwareWorker
from workers.motor_polling_worker import MotorPollingWorker


class AppController(QObject):
    positions_changed = Signal(dict)
    moving_changed = Signal(bool)
    power_changed = Signal(float)
    frame_ready = Signal(QImage)
    offset_text_changed = Signal(str)
    alignment_changed = Signal(bool)
    status_message = Signal(str)
    limit_violation = Signal(str)     # GUI shows a pop-up with an OK button
    hardware_error = Signal(str)
    settings_changed = Signal()

    def __init__(self):
        super().__init__()
        self.settings = SettingsManager()
        self.logger = LoggerManager(
            RESOURCES_DIR / self.settings.get("paths.logs_dir"),
            verbose=self.settings.get("logging.verbose_terminal"),
        )
        self.log = self.logger.system  # drivers/workers use this for their short messages

        self.session_active = False
        self.positions = {a: 0.0 for a in AXES}
        self.commanded = dict(self.positions)   # last target we asked the motors for
        self.power = 0.0
        self.moving = False
        self.aligning = False
        self.last_offset = None
        self.step_linear = self.settings.get("steps.fine.linear")
        self.step_rotation = self.settings.get("steps.fine.rotation")

        self.motors = self.camera = self.power_meter = None
        self.motor_worker = self.external_worker = self.camera_service = self.alignment = None
        self._have_positions = False
        self._resync_after_stop = False

    # ------------------------------------------------------------ session
    def start_session(self, project):
        """Create drivers + threads. Returns (ok, message)."""
        if self.session_active:
            return True, ""
        project = project.strip() or "Untitled"
        self.settings.set("project_name", project)
        self.logger.start_session(project)
        self.logger.input(f"start session, project '{project}'")

        drivers = self.settings.get("drivers")
        retries = drivers["max_retries"]
        try:
            self.motors = create_driver("motors", drivers["motors"], self.log, retries)
            self.power_meter = create_driver("power_meter", drivers["power_meter"], self.log, retries)
            self.camera = create_driver("camera", drivers["camera"], self.log, retries,
                                        drivers["camera_index"])
        except ValueError as error:
            return False, str(error)

        if not self.motors.connect():
            return False, "Could not connect to the motors."
        if not self.power_meter.connect():
            self.logger.error("power meter not found")
            self.hardware_error.emit("Could not connect to the power meter.")
        if not self.camera.connect():
            self.logger.system("camera not found, using simulated view")
            self.camera = SimulatedCameraDriver(self.log, retries)
            self.camera.connect()

        # Simulated devices need to know where the (simulated) motors are.
        for device in (self.camera, self.power_meter):
            if hasattr(device, "position_source"):
                device.position_source = self.motors.get_pos

        process = self.settings.get("process")
        self.motor_worker = MotorPollingWorker(self.motors, process["motor_poll_ms"])
        self.external_worker = ExternalSoftwareWorker(
            self.power_meter, process["power_poll_ms"], drivers["external_software_path"],
            process["launch_external_software"], self.log)
        self.camera_service = CameraService(self.camera, process["camera_fps"])

        self.motor_worker.positions_updated.connect(self._on_positions)
        self.motor_worker.moving_changed.connect(self._on_moving)
        self.motor_worker.error.connect(self._on_hardware_error)
        self.external_worker.power_updated.connect(self._on_power)
        self.external_worker.error.connect(self._on_hardware_error)
        self.camera_service.frame_ready.connect(self.frame_ready)
        self.camera_service.offset_changed.connect(self._on_offset)
        self.camera_service.error.connect(self._on_hardware_error)

        self._have_positions = False
        for thread in (self.motor_worker, self.external_worker, self.camera_service):
            thread.start()
        self.session_active = True
        self.status_message.emit("Ready.")
        return True, ""

    def end_session(self):
        if not self.session_active and not self.motors:
            return
        self.logger.input("end session")
        if self.alignment:
            self.alignment.cancel()
            self.alignment.wait(3000)
        for thread in (self.motor_worker, self.external_worker, self.camera_service):
            if thread:
                thread.shutdown()
        for device in (self.motors, self.camera, self.power_meter):
            if device:
                device.disconnect()
        self.motors = self.camera = self.power_meter = None
        self.motor_worker = self.external_worker = self.camera_service = self.alignment = None
        self.session_active = False
        self.aligning = False
        self.moving = False
        self.logger.close()

    def shutdown(self):
        self.end_session()
        self.settings.save()

    # ------------------------------------------------------------ worker results
    def _on_positions(self, pos):
        self.positions = pos
        if not self._have_positions:
            self._have_positions = True
            self.commanded = dict(pos)
        self.positions_changed.emit(pos)

    def _on_moving(self, moving):
        self.moving = moving
        if not moving:
            if not self.aligning:
                self.logger.output("motion finished: " + self._format_positions(self.positions))
            if self._resync_after_stop:
                self._resync_after_stop = False
                self.commanded = dict(self.positions)
        self.moving_changed.emit(moving)

    def _on_power(self, power):
        self.power = power
        self.power_changed.emit(power)

    def _on_offset(self, offset):
        self.last_offset = offset
        if offset is None:
            self.offset_text_changed.emit("")
        else:
            self.offset_text_changed.emit(f"target offset: dx={offset[0]:.1f}px dy={offset[1]:.1f}px")

    def _on_hardware_error(self, message):
        self.logger.error(message)
        self.hardware_error.emit(message)

    # ------------------------------------------------------------ user commands
    def set_step(self, linear, rotation):
        self.step_linear, self.step_rotation = linear, rotation
        self.logger.input(f"step set: {linear:g} um / {rotation:g} udeg")

    def jog(self, axis, direction):
        step = self.step_linear if axis in LINEAR_AXES else self.step_rotation
        target = dict(self.commanded)
        target[axis] += direction * step
        self.logger.input(f"jog {AXIS_NAMES[axis]} {'+' if direction > 0 else '-'}{step:g}")
        return self._send_move(target)

    def move_axis_to(self, axis, value):
        target = dict(self.commanded)
        target[axis] = value
        self.logger.input(f"enter {AXIS_NAMES[axis]} = {value:g} {AXIS_UNITS[axis]}")
        return self._send_move(target)

    def go_home(self):
        self.logger.input("HOME")
        return self._send_move(dict(self.settings.get("home")))

    def set_home(self):
        if not self.session_active:
            return
        home = {a: round(self.positions[a], 3) for a in AXES}
        self.settings.set("home", home)
        self.logger.input("SET AS HOME: " + self._format_positions(home))
        self.status_message.emit("Home position saved.")

    def stop(self):
        self.logger.input("STOP")
        if self.alignment:
            self.alignment.cancel()
        if self.motor_worker:
            self.motor_worker.request_stop()
            self._resync_after_stop = True
        self.commanded = dict(self.positions)
        self.status_message.emit("Stopped.")

    def align(self):
        if not self.session_active or self.aligning:
            return
        self.logger.input("ALIGN")
        self.aligning = True
        self.alignment = AlignmentService(
            self.settings.get("alignment"), self.settings.get("limits"),
            get_positions=lambda: dict(self.positions),
            get_power=lambda: self.power,
            request_move=self._align_move,
            is_busy=self.motor_worker.is_busy,
            log=self.log,
        )
        self.alignment.status.connect(self.status_message)
        self.alignment.finished_alignment.connect(self._on_alignment_finished)
        self.alignment_changed.emit(True)
        self.status_message.emit("Aligning...")
        self.alignment.start()

    def _align_move(self, target):  # called from the alignment thread
        self.commanded = dict(target)
        self.motor_worker.request_move(target)

    def _on_alignment_finished(self, completed, message):
        self.aligning = False
        self.commanded = dict(self.positions)
        if completed and self.last_offset is not None:
            offset = math.hypot(*self.last_offset)
            message += f" Laser-to-target offset: {offset:.1f} px"
        self.logger.output(message)
        self.alignment_changed.emit(False)
        self.status_message.emit(message)

    # ------------------------------------------------------------ settings
    def set_setting(self, key_path, value):
        self.settings.set(key_path, value)
        self.logger.input(f"setting {key_path} = {value}")
        if key_path == "logging.verbose_terminal":
            self.logger.set_verbose(value)
        self.settings_changed.emit()

    # ------------------------------------------------------------ helpers
    def _send_move(self, target):
        """Validate against the axis limits, then raise the move flag for the motor thread."""
        if not self.session_active:
            return False
        if self.aligning:
            self.status_message.emit("Alignment running. Press STOP to cancel it.")
            return False
        problem = self.check_limits(target)
        if problem:
            self.logger.error("move refused: " + problem)
            self.limit_violation.emit(problem)
            return False
        self.commanded = dict(target)
        self.logger.output("move to " + self._format_positions(target))
        self.motor_worker.request_move(target)
        return True

    def check_limits(self, target):
        limits = self.settings.get("limits")
        for axis in AXES:
            low, high = limits[axis]
            if not low <= target[axis] <= high:
                return (f"{AXIS_NAMES[axis]} = {target[axis]:g} {AXIS_UNITS[axis]} is out of range "
                        f"({low:g} to {high:g}). The move was not made.")
        return None

    @staticmethod
    def _format_positions(pos):
        return " ".join(f"{a}={pos[a]:.1f}" for a in AXES)
