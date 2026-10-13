import contextlib
import logging
import time
from typing import Callable, Optional
from Wrappers.CameraControl import CameraControl
from dataclasses import dataclass

import cv2

from Cancellation import Cancelled, RunContext, NEVER_CANCELLED
from globals import Globals

ERROR_TOLERANCE = 5
MAX_ERROR_COUNT = 5
MAX_CORRECTION_COUNT = 20
MAX_ALIGNMENT_ATTEMPTS = 2

LASER_SETTLE_DELAY = 0.1

# Ceilings on the waits that previously had none at all. Each of these loops
# could hang the application forever if the camera stopped delivering frames or
# a picomotor never reported that it had stopped -- independently of whether
# anyone had pressed Stop.
CAMERA_FRAME_TIMEOUT_S = 10.0
MOTOR_MOVE_TIMEOUT_S = 30.0


@dataclass  # Acts like a struct
class Point:
    """
    Simple Point dataclass to represent x and y coordinates as integers.

    :param x: x-value
    :param y: y-value
    """
    x: int
    y: int


class BeamAlignmentWrapper:
    def __init__(
            self,
            stage_control,
            power_meter,
            set_voltage: Callable[[float], None],
            get_current_voltage: Callable[[], float],
            open_gate: Callable[[], None],
            close_gate: Callable[[], None],
            get_gate_status: Callable[[], bool],
            get_alignment_position: Callable[[], list],
            logger: Optional[logging.Logger] = None,
            get_cancel_token: Optional[Callable[[], object]] = None,
    ):
        # Camera controls for top and bottom cameras

        self.stage_control = stage_control
        self.power_meter = power_meter

        self._set_voltage = set_voltage
        self._get_current_voltage = get_current_voltage
        self._open_gate = open_gate
        self._close_gate = close_gate
        self._get_gate_status = get_gate_status
        self._get_alignment_position = get_alignment_position

        # Injected the same way as the eight callables above, so this class stays
        # ignorant of how runs are managed. Defaults to the active run's token,
        # which means alignment driven from the GUI (calibration, manual align)
        # is uncancellable while alignment inside an experiment is cancellable --
        # exactly the desired behaviour.
        self._get_token = get_cancel_token or RunContext.current

        self.logger = logger or logging.getLogger(__name__)

        self.enabled = bool(Globals.hardware_config.get('alignment_enabled', False))
        self.controller1 = None

        if not self.enabled:
            return

        self._load_alignment_config()
        self._init_controller()

        self._top_camera_control = CameraControl(self.top_camera_id, Globals.hardware_config['alignment_camera_exposures']['top'], self.logger)
        self._bottom_camera_control = CameraControl(self.bottom_camera_id, Globals.hardware_config['alignment_camera_exposures']['bottom'], self.logger)

    # ------------------------------------------------------------------
    # Cancellation helpers
    # ------------------------------------------------------------------

    @property
    def _token(self):
        return self._get_token()

    def _wait_for_motors(self, timeout: float = MOTOR_MOVE_TIMEOUT_S):
        """
        Wait for the picomotors to stop, with a cancel check and a hard timeout.

        Replaces two copies of

            while any(self.controller1.is_moving()):
                time.sleep(0.1)

        which had neither. With MAX_CORRECTION_COUNT=20 corrections per camera,
        two cameras and MAX_ALIGNMENT_ATTEMPTS=2, that was the single biggest
        contributor to a multi-minute Stop -- and it hung forever if a motor
        never cleared its moving flag.
        """
        if self.controller1 is None:
            raise RuntimeError("Picomotor controller not initialized")
        self._token.wait_until(
            lambda: not any(self.controller1.is_moving()),  # type: ignore
            timeout=timeout, poll=0.05, what="picomotor move")

    def _wait_for_frame(self, camera_control: CameraControl,
                        timeout: float = CAMERA_FRAME_TIMEOUT_S):
        """Wait for a fresh camera frame, with a cancel check and a timeout."""
        self._token.wait_until(
            lambda: camera_control.new_frame,
            timeout=timeout, poll=0.01, what=f"frame from camera {camera_control.camera_id}")

    @contextlib.contextmanager
    def _prep_beam(self):
        """
        Bring the laser to prep voltage with the gate open, and put it back
        afterwards -- whatever happens in between.

        Five methods used to repeat this save/prep/restore block by hand and
        three of them (align_beam, align_top, align_bottom) had no try/finally,
        so any exception -- including a stop -- left the laser sitting at
        prep_voltage with the gate OPEN.

        The gate is closed first and unconditionally on the way out, before the
        voltage is restored, so there is never a window where the previous
        voltage is applied to an open gate.
        """
        prev_v = self._get_current_voltage()
        prev_gate = self._get_gate_status()
        self._set_voltage(Globals.hardware_config['prep_voltage'])
        self._open_gate()
        try:
            yield
        finally:
            try:
                self._close_gate()
                self._set_voltage(prev_v)
                if prev_gate:
                    self._open_gate()
                time.sleep(LASER_SETTLE_DELAY)
            except BaseException:
                self.logger.exception("Failed to restore laser state after alignment")

    def _load_alignment_config(self):
        cfg = Globals.hardware_config
        self.ip = cfg['alignment_ip']

        # Top Camera
        self.top_camera_id = cfg['alignment_camera_ids']['top']
        self.top_aligned_value = Point(cfg['alignment_position']['top_x'], cfg['alignment_position']['top_y'])
        self.top_motors = Point(cfg['alignment_motors']['top_x'], cfg['alignment_motors']['top_y'])
        self._top_camera_steps = Point(cfg['alignment_steps_per_pixel']['top_x'], cfg['alignment_steps_per_pixel']['top_y'])

        # Bottom Camera
        self.bottom_camera_id = cfg['alignment_camera_ids']['bottom']
        self.bottom_aligned_value = Point(cfg['alignment_position']['bottom_x'], cfg['alignment_position']['bottom_y'])
        self.bottom_motors = Point(cfg['alignment_motors']['bottom_x'], cfg['alignment_motors']['bottom_y'])
        self._bottom_camera_steps = Point(cfg['alignment_steps_per_pixel']['bottom_x'], cfg['alignment_steps_per_pixel']['bottom_y'])

    def _init_controller(self):
        if not Globals.HARDWARE:
            return

        try:
            from pylablib.devices import Newport  # type: ignore
        except Exception as e:
            self.logger.error("Failed to import Newport Picomotor library: %s", e)
            return

        self.controller1 = Newport.Picomotor8742(self.ip)

    def stop_motors(self):
        """
        Command the picomotors to stop.

        _move_motor() is fire-and-forget (controller1.move_by returns
        immediately), so simply ceasing to issue new moves does not stop a move
        already in flight. Used on the abort path.
        """
        if self.controller1 is None:
            return
        try:
            self.controller1.stop()
        except Exception:
            self.logger.exception("Failed to stop picomotors")

    def get_alignment(self, cam):
        if not self.enabled:
            self.logger.error("Alignment not enabled. Cannot get alignment position.")
            return

        match cam:
            case 't':
                camera_control = self._top_camera_control
            case 'b':
                camera_control = self._bottom_camera_control
            case _:
                return

        with self._prep_beam():
            try:
                camera_control.start()
                self._wait_for_frame(camera_control)
                center = self.read_current_center(camera_control)
            finally:
                camera_control.stop()

        return center

    def calibrate_alignment(self, cam):
        if not self.enabled:
            return

        match cam:
            case 't':
                camera = 'top'
                motors = self.top_motors
                camera_control = self._top_camera_control
            case 'b':
                camera = 'bottom'
                motors = self.bottom_motors
                camera_control = self._bottom_camera_control
            case _:
                self.logger.error("Cannot calibrate alignment for unknown camera")
                return

        def wait_move():
            camera_control.new_frame = False
            self._wait_for_motors()

        tok = self._token

        with self._prep_beam():
            try:
                camera_control.start()
            except Exception as e:
                self.logger.error("Failed to start camera.\n%s", e)
                return

            try:
                X_VAL = 0
                Y_VAL = 1
                x_direction = 0
                y_direction = 0

                ### X-Axis Calibration ###
                NUM_ITERATIONS = 10
                NUM_STEPS = 100
                i = 0
                pixels_moved = 0
                while i < NUM_ITERATIONS:
                    tok.check()
                    i += 1
                    center_0 = self.read_current_center(camera_control) # read initial center
                    self._move_motor(motors.x, NUM_STEPS) # Move 100 steps
                    wait_move()
                    center_1 = self.read_current_center(camera_control) # read new center

                    pixels_moved += center_1[X_VAL]-center_0[X_VAL]

                if pixels_moved == 0:
                    raise RuntimeError(f"pixels_moved = 0 after {NUM_ITERATIONS*NUM_STEPS} steps moved.")

                small_x_steps_per_pixel = (NUM_STEPS*NUM_ITERATIONS)/pixels_moved

                if small_x_steps_per_pixel < 0:
                    x_direction = -1
                else:
                    x_direction = 1

                center_0 = self.read_current_center(camera_control)
                steps_moved = -NUM_STEPS*NUM_ITERATIONS
                self._move_motor(motors.x, steps_moved) # move back to initial position
                wait_move()
                center_1 = self.read_current_center(camera_control)
                pixels_moved = center_1[X_VAL]-center_0[X_VAL]

                if pixels_moved == 0:
                    raise RuntimeError(f"pixels_moved = 0 after {NUM_ITERATIONS*NUM_STEPS} steps moved.")

                avg_x_small = (abs(small_x_steps_per_pixel) + abs(steps_moved/pixels_moved))/2

                NUM_ITERATIONS = 5
                NUM_STEPS = -500 # Move in the opposite direction to test other side of center
                i = 0
                pixels_moved = 0
                while i < NUM_ITERATIONS:
                    tok.check()
                    i += 1
                    center_0 = self.read_current_center(camera_control) # read initial center
                    self._move_motor(motors.x, NUM_STEPS) # Move
                    wait_move()
                    center_1 = self.read_current_center(camera_control) # read new center

                    pixels_moved += center_1[X_VAL]-center_0[X_VAL]

                if pixels_moved == 0:
                    raise RuntimeError(f"pixels_moved = 0 after {NUM_ITERATIONS*NUM_STEPS} steps moved.")

                big_x_steps_per_pixel = abs((NUM_STEPS*NUM_ITERATIONS)/pixels_moved)

                center_0 = self.read_current_center(camera_control)
                steps_moved = -NUM_STEPS*NUM_ITERATIONS
                self._move_motor(motors.x, steps_moved)
                wait_move()
                center_1 = self.read_current_center(camera_control)
                pixels_moved = center_1[X_VAL]-center_0[X_VAL]

                if pixels_moved == 0:
                    raise RuntimeError(f"pixels_moved = 0 after {NUM_ITERATIONS*NUM_STEPS} steps moved.")

                avg_x_big = (big_x_steps_per_pixel + abs(steps_moved/pixels_moved))/2

                x_steps_per_pixel = int(x_direction*min(avg_x_small, avg_x_big)*0.9) # Take 90% of the smallest average to undercut movement

                ### Y-Axis Calibration ###
                NUM_ITERATIONS = 10
                NUM_STEPS = 100
                i = 0
                pixels_moved = 0
                while i < NUM_ITERATIONS:
                    tok.check()
                    i += 1
                    center_0 = self.read_current_center(camera_control) # read initial center
                    self._move_motor(motors.y, NUM_STEPS) # Move 100 steps
                    wait_move()
                    center_1 = self.read_current_center(camera_control) # read new center

                    pixels_moved += center_1[Y_VAL]-center_0[Y_VAL]

                if pixels_moved == 0:
                    raise RuntimeError(f"pixels_moved = 0 after {NUM_ITERATIONS*NUM_STEPS} steps moved.")

                small_y_steps_per_pixel = (NUM_STEPS*NUM_ITERATIONS)/pixels_moved

                if small_y_steps_per_pixel < 0:
                    y_direction = -1
                else:
                    y_direction = 1

                center_0 = self.read_current_center(camera_control)
                steps_moved = -NUM_STEPS*NUM_ITERATIONS
                self._move_motor(motors.y, steps_moved) # move back to initial position
                wait_move()
                center_1 = self.read_current_center(camera_control)
                pixels_moved = center_1[Y_VAL]-center_0[Y_VAL]

                if pixels_moved == 0:
                    raise RuntimeError(f"pixels_moved = 0 after {NUM_ITERATIONS*NUM_STEPS} steps moved.")

                avg_y_small = (abs(small_y_steps_per_pixel) + abs(steps_moved/pixels_moved))/2

                NUM_ITERATIONS = 5
                NUM_STEPS = -500 # Move in the opposite direction to test other side of center
                i = 0
                pixels_moved = 0
                while i < NUM_ITERATIONS:
                    tok.check()
                    i += 1
                    center_0 = self.read_current_center(camera_control) # read initial center
                    self._move_motor(motors.y, NUM_STEPS) # Move
                    wait_move()
                    center_1 = self.read_current_center(camera_control) # read new center

                    pixels_moved += center_1[Y_VAL]-center_0[Y_VAL]

                if pixels_moved == 0:
                    raise RuntimeError(f"pixels_moved = 0 after {NUM_ITERATIONS*NUM_STEPS} steps moved.")

                big_y_steps_per_pixel = abs((NUM_STEPS*NUM_ITERATIONS)/pixels_moved)

                center_0 = self.read_current_center(camera_control)
                steps_moved = -NUM_STEPS*NUM_ITERATIONS
                self._move_motor(motors.y, steps_moved)
                wait_move()
                center_1 = self.read_current_center(camera_control)
                pixels_moved = center_1[Y_VAL]-center_0[Y_VAL]

                if pixels_moved == 0:
                    raise RuntimeError(f"pixels_moved = 0 after {NUM_ITERATIONS*NUM_STEPS} steps moved.")

                avg_y_big = (big_y_steps_per_pixel + abs(steps_moved/pixels_moved))/2

                y_steps_per_pixel = int(y_direction*min(avg_y_small, avg_y_big)*0.9) # Take 90% of the smallest average to undercut movement

            finally:
                camera_control.stop()
                # Motors are fire-and-forget; make sure nothing is still
                # travelling if we left early.
                self.stop_motors()

        return (x_steps_per_pixel, y_steps_per_pixel)

    def align_beam(self):
        """
        Aligns the laser beam by adjusting the picomotors based on feedback from the cameras until the beam is centered within the error tolerance on both cameras.
        """
        if not self.enabled:
            return

        tok = self._token
        attempt_count = 0
        aligned = False

        with self._prep_beam():
            while not aligned:
                # Without this, a Stop pressed during alignment was invisible
                # until the whole thing finished -- minutes, in the worst case.
                tok.check()
                try:
                    top_aligned = self.align_top()
                    bottom_aligned = self.align_bottom()
                except Cancelled:
                    # Cancelled derives from BaseException precisely so that it
                    # is NOT caught by the `except Exception` below, which would
                    # log "Could not align beam" and carry on as if a stop were
                    # an alignment failure.
                    raise
                except Exception as e:
                    self.logger.error('Could not align beam')
                    self.logger.error(e)
                    break
                if top_aligned and bottom_aligned:
                    aligned = True
                else:
                    attempt_count += 1
                    if attempt_count >= MAX_ALIGNMENT_ATTEMPTS:
                        self.logger.error("Failed to align beam after %s attempts", MAX_ALIGNMENT_ATTEMPTS)
                        break

            if self.power_meter is not None and self.power_meter.isConnected():
                try:
                    self._set_voltage(Globals.hardware_config['prep_voltage'])
                    self._open_gate()
                    tok.sleep(LASER_SETTLE_DELAY)
                    self.logger.info("Voltage is %s", self._get_current_voltage())
                    self.power_meter.recordPower()
                except Cancelled:
                    raise
                except Exception as e:
                    self.logger.error(e)

        if aligned:
            self.logger.info("Beam Alignment Complete")
        else:
            self.logger.error("Beam Alignment Failed. See logs for details.")

        return aligned

    def align_camera(
        self,
        camera_control: CameraControl,
        camera_name: str,
        aligned_value: Point,
        motors: Point,
        steps_per_pixel: Point
    ) -> bool:
        """
        Aligns the specified camera by moving the motors until the center of the beam is within the error tolerance of the aligned value.

:param aligned_value: A Point representing the desired center position for the camera.
:param motors: A Point where the x and y values are the motor id numbers for the corresponding axes.
:param steps_per_pixel: A Point where the x and y values are the number of motor steps to move for each pixel of error in the corresponding axis.
        :returns: True if the camera is aligned successfully, False otherwise.
        """
        self.logger.info("Aligning %s...", camera_name)
        if not self.enabled:
            return True
        aligned = False
        error_count = 0
        correction_count = 0
        tok = self._token

        try:
            camera_control.start() # start the camera feed

            while not aligned:
                tok.check()
                if correction_count >= MAX_CORRECTION_COUNT:
                    self.logger.error("Failed to align %s after %s correction attempts", camera_name, MAX_CORRECTION_COUNT)
                    break
                if not camera_control.new_frame:  # Wait unitl the handler receives a new frame
                    # tok.sleep() returns instantly on Stop, where time.sleep()
                    # had to run its course first.
                    tok.sleep(0.005)
                    continue

                if self.controller1 is None: # Check to make sure the controller is initialized before trying to use it.
                    raise RuntimeError("Picomotor controller not initialized")
                if any(self.controller1.is_moving()): # If the controller is still moving from the last correction, wait until it stops before reading a new frame # type: ignore
                    camera_control.new_frame = False
                    self._wait_for_motors()
                    continue

                center = self.read_current_center(camera_control)
                self.logger.info("%s center read as: %s. Expected: (%s, %s). Tolerance: %s.", camera_name, center, aligned_value.x, aligned_value.y, ERROR_TOLERANCE)
                if center == (0, 0):
                    error_count += 1
                    if error_count >= MAX_ERROR_COUNT:  # If we fail to read the center after several attempts, stop the camera and raise an exception
                        raise Exception("Center cannot be zero")

                    # Retry reading the center.
                    self.logger.warning('Could not read center, trying again')
                    continue

                correction_count += 1
                if (center[0] + ERROR_TOLERANCE) < aligned_value.x:
                    error = aligned_value.x - center[0]
                    self.logger.info("Moving %s X motor by %s steps", camera_name, steps_per_pixel.x*error)
                    self._move_motor(motors.x, steps_per_pixel.x * error)
                elif (center[0] - ERROR_TOLERANCE) > aligned_value.x:
                    error = center[0] - aligned_value.x
                    self.logger.info("Moving %s X motor by %s steps", camera_name, -1*steps_per_pixel.x*error)
                    self._move_motor(motors.x, -1 * steps_per_pixel.x * error)

                self._wait_for_motors()

                if (center[1] + ERROR_TOLERANCE) < aligned_value.y:
                    error = aligned_value.y - center[1]
                    self.logger.info("Moving %s Y motor by %s steps", camera_name, steps_per_pixel.y*error)
                    self._move_motor(motors.y, steps_per_pixel.y * error)
                elif (center[1] - ERROR_TOLERANCE) > aligned_value.y:
                    error = center[1] - aligned_value.y
                    self.logger.info("Moving %s Y motor by %s steps", camera_name, -1*steps_per_pixel.y*error)
                    self._move_motor(motors.y, -1 * steps_per_pixel.y * error)

                aligned = all(
                    abs(center[i] - [aligned_value.x, aligned_value.y][i]) < ERROR_TOLERANCE
                    for i in range(2)
                )
                if aligned:
                    self.logger.info("%s Aligned", camera_name)
        finally: # Stop the camera
            camera_control.stop()
            if not aligned:
                # We may be leaving early because of a Stop; do not leave a
                # fire-and-forget move travelling behind us.
                self.stop_motors()

        return aligned

    def align_top(self, turn_on_laser = False) -> bool:
        if not self.enabled:
            return False

        with contextlib.ExitStack() as stack:
            if turn_on_laser:
                stack.enter_context(self._prep_beam())
            self._load_alignment_config()
            aligned = self.align_camera(self._top_camera_control, "top camera", self.top_aligned_value, self.top_motors, self._top_camera_steps)

        return aligned

    def align_bottom(self, turn_on_laser = False) -> bool:
        if not self.enabled:
            return False

        with contextlib.ExitStack() as stack:
            if turn_on_laser:
                stack.enter_context(self._prep_beam())
            self._load_alignment_config()
            aligned = self.align_camera(self._bottom_camera_control, "bottom camera", self.bottom_aligned_value, self.bottom_motors, self._bottom_camera_steps)

        return aligned

    def _move_motor(self, motor: int, steps: int) -> None:
        """
        Moves the specified motor by the given number of steps. Does not wait for motor to stop moving.

        :param motor: The motor id number to move.
        :param steps: The number of steps to move the motor. Can be positive or negative.
        """
        if self.controller1 is None:
            raise RuntimeError("Picomotor controller not initialized")
        # Two independent guards, because they fail differently:
        #   - check() unwinds a run that has been asked to stop.
        #   - assert_current() refuses to drive the motors on behalf of a run
        #     that has been SUPERSEDED, which is the backstop for a zombie that
        #     somehow survived its cancellation.
        self._token.check()
        RunContext.assert_current()
        self.controller1.move_by(motor, steps)

    def read_current_center(self, camera_control: CameraControl):
        """
        Read the beam centroid from the most recent frame.

        The frame wait used to be an unbounded `while not new_frame: sleep(0.01)`
        with no timeout and no cancel check, so a camera that stopped delivering
        frames hung the whole application permanently.
        """
        if not camera_control.is_running:
            self.logger.error("Cannot get center for camera. Camera is not running.")
            return (0, 0)
        self._wait_for_frame(camera_control)
        frame = camera_control.get_latest_frame()
        if frame is None:  # If the camera fails to read a frame, return (0, 0) which will be treated as an error
            self.logger.debug("camera_control.get_latest_frame() returned None")
            return (0, 0)
        return self.get_image_center(frame.image_gray, 204)  # TODO: Get rid of magic number

    # TODO: We should change this so that it doesn't return (0, 0) on failure. Raise an exception or something else instead so we are properly handling errors.
    # TODO: Add docstring here
    def get_image_center(self, gray, min: int, OTSU: bool = False):
        ret, thresh = cv2.threshold(gray, min, 255, cv2.THRESH_OTSU if OTSU else cv2.THRESH_TOZERO)

        if ret:
            try:
                M = cv2.moments(thresh)
                return_val = (int(M["m10"] / M["m00"]), int(M["m01"] / M["m00"]))
            except ZeroDivisionError:
                return_val = (0, 0)
            return return_val
        return (0, 0)  # return (0, 0) if this code fails
