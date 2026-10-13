import os
from pylablib.devices import Thorlabs
import logging
import threading
from time import sleep

try:
    os.add_dll_directory(r"C:\Program Files\Thorlabs\Kinesis")
except Exception as e:
    logger = logging.getLogger(__name__)
    logger.warning("Failed to import Thorlabs drivers: %s", e)

MM_PER_STEP = 0.0000289393947 # mm

class LinearKinesis():
    connected : bool            # Whether or not we are currently connected.
    polling : bool              # Whether or not the _update function is running
    homed : bool                # Has the controller been homed
    homing : bool               # Is the controller being homed
    position : int | None       # Number of steps
    position_mm : float | None  # Position in mm

    _logger : logging.Logger
    _stage : Thorlabs.KinesisMotor
    _serial_number : str | None
    _stage_lock : threading.Lock

    def __init__(self, sn: str | None):
        self._logger = logging.getLogger(__name__) # get active logger
        self._serial_number = sn
        self._stage_lock = threading.Lock()

        self.connected = False
        self.homed = False
        self.polling = False
        self.position = None
        self.position_mm = None

        self.connect_to_stage()
        if not self.connected:
            return

    def __del__(self):
        if self.connected:
            self._logger.info("Disconnecting from Kinesis stage '%s'", self._serial_number)
            self._stage.close()
    
    def connect_to_stage(self) -> bool:
        """
        Attempts to connect to the Kinesis stage. Starts the update function in a separate thread.

        Returns: 
            bool: True if successful, False otherwise.
        """
        if self._serial_number is None:
            self._logger.info("No serial number was provided. Foregoing conenction to Kinesis Stage")
            self.connected = False
            self.homed = False
            self.homing = False
            return False
        try:
            if self.connected: # If we are already connected, make sure we disconnect before attempting to connect
                self._logger.info("Disconnecting from stage '%s'", self._serial_number)
                self.connected = False
                self._stage.close()
            self._logger.info("Connecting to stage with serial number '%s'", self._serial_number)
            self._stage = Thorlabs.KinesisMotor(self._serial_number)
            self.connected = True

            self.home() # Home the stage after new connection
            threading.Thread(target=self._update, daemon=True).start() # Start polling the controller.

        except Exception as e:
            self._logger.error("""Unable to connect to Kinesis stage with SN '%s'.
                               \nMake sure all other kinesis software is closed and physically reconnect devices.
                               \nError: %s""", self._serial_number, e)
            self.connected = False
            self.homed = False
            self.homing = False
            return False
        
        self.connected = True
        return True
    
    def _update(self, poll_per_sec: float=5.0) -> None:
        """
        Continuously updates any relevant data about the controller.

        Args:
            poll_per_sec: The number of times to poll the controller a second 
        """
        if not self.connected:
            self._logger.error("Can't update information about Kinesis stage %s because it has not been connected.", self._serial_number)
            return
        
        while True:
            self.polling = True
            if not self.connected:
                self.polling = False
                break
            sleep(1/poll_per_sec)
            try:
                self.position = self._get_position()
                if self.position is not None:
                    self.position_mm = self.position * MM_PER_STEP
            except Exception as e:
                self.polling = False
                self._handle_disconnect(e)
                break # Exit the update function

    def _handle_disconnect(self, e: Exception):
        if self.connected:
            self._logger.error("Stage %s disconnected unexpectedly.\nError: %s", self._serial_number, e)
            self.connected = False
            self.homed = False
            self._stage.close()

    def _get_position(self) -> int | None:
        """
        Gets the position of the stage in steps

        Returns:
            int: Position of stage in number of steps. Returns None if unable to retrieve position or error
        """
        if not self.connected:
            self._logger.error("Cannot get position. Kinesis stage %s is not connected.", self._serial_number)
            return None
        
        with self._stage_lock:
            return self._stage.get_position()

    def move_to(self, pos: int):
        """
        Moves the stage to the specified position in steps

        Args:
            pos: number of steps to move the stage to.
        """
        if not self.connected:
            self._logger.error("Cannot move stage. Kinesis stage %s is not connected.", self._serial_number)
            return
        
        try:
            self._logger.debug("Moving stage %s to %s steps.", self._serial_number, pos)
            if self.is_moving():
                self._logger.debug("Kinesis stage %s is moving. Stopping motion...", self._serial_number)
                self.stop()
            with self._stage_lock:
                self._stage.move_to(pos)
        except Exception as e:
            self._handle_disconnect(e)

    def wait_move(self):
        """Blocks execution until motor is finished moving."""
        if not self.connected:
            self._logger.error("Cannot verify movement of stage. Kinesis stage %s is not connected.", self._serial_number)
            return
        
        self._logger.debug("Waiting for stage '%s' to finish moving.", self._serial_number)
        while True:
            if not self.is_moving():
                break
            sleep(0.05)

    def stop(self):
        """Stops motion of stage"""
        if not self.connected:
            self._logger.error("Cannot stop stage. Kinesis stage %s is not connected.", self._serial_number)
            return
        
        with self._stage_lock:
            self._stage.stop()

    def is_moving(self) -> bool:
        """Returns moving status of stage"""
        if not self.connected:
            self._logger.error("Can't verify movement. Not connected to stage with S/N '%s'", self._serial_number)
            return False
        
        with self._stage_lock:
            return self._stage.is_moving()
        return False

    def home(self):
        if not self.connected:
            self._logger.error("Unable to home stage. Stage %s is not connected.", self._serial_number)
            return
        
        if self.is_moving(): # Stop controller if it is currently moving
            self._logger.debug("Stage %s is moving. Stopping movement...", self._serial_number)
            self.stop()

        self._logger.info("Homing stage '%s'...", self._serial_number)
        try:
            with self._stage_lock:
                self._stage.home()

            self.homing = True
            self._wait_for_home()
            self.homed = True
            self.homing = False
            self._logger.info("Stage '%s' homed successfully", self._serial_number)
        
        except Exception as e:
            self._logger.error("Failed to home stage '%s'.\nError: %s", self._serial_number, e)
            self.homing = False
            self.homed = False

    def _wait_for_home(self):
        """Blocks execution until stage is homed"""
        while True:
            if not self.is_moving():
                break
            sleep(0.05)