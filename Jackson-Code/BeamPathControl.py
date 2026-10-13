from Controllers.ThorLabsStageControl.LinearKinesis import LinearKinesis
from enum import Enum

# Known positions and tolerance
HIGH_POWER_POS  = 0         # steps
LOW_POWER_POS   = 1278534   # steps
TOLERANCE       = 10        # steps

class BeamPathControl(LinearKinesis):
    class BeamPath(Enum):
        HIGH_POWER  = "High Power" # Indicates that the laser is on the high power path
        LOW_POWER   = "Low Power" # Indicates that the laser is on the low power path
        UNKNOWN     = "Unknown Path" # Indicates that the laser is in an unknown position

    def get_beam_path(self) -> BeamPath:
        """Gets the current beam path"""
        if not self.connected:
            self._logger.error("Cannot get beam path. Beam Path controller is disconnected.")
            return self.BeamPath.UNKNOWN
        
        if self.polling: # If the update funciton is running, use the last polled position.
            pos = self.position
        else:
            pos = self._get_position()

        if pos is None:
            self._logger.error("Failed to get position of stage.")
            return self.BeamPath.UNKNOWN
        
        if pos < HIGH_POWER_POS + TOLERANCE and pos > HIGH_POWER_POS - TOLERANCE:
            return self.BeamPath.HIGH_POWER
        elif pos < LOW_POWER_POS + TOLERANCE and pos > LOW_POWER_POS - TOLERANCE:
            return self.BeamPath.LOW_POWER
        else:
            return self.BeamPath.UNKNOWN
        
    def switch_to_path(self, path: BeamPath) -> bool:
        """Switches the beam path to specified beam path."""
        if not self.connected:
            self._logger.error("Cannot switch beam paths. Kinesis stage '%s' is not connected.", self._serial_number)
            return False
        
        if not self._is_valid_path(path):
            self._logger.error("Can't switch beam paths to unknown path '%s'", path)
            return False
        
        if self.get_beam_path() == path: # We are already in the right beam path
            return True
        else:
            steps = self._get_steps_for_path(path)
            if steps is None:
                self._logger.error("Failed to switch beam paths to path %s. Steps for location is unknown.", path)
                return False
            
            self.move_to(steps)
            self.wait_move()

            if self.get_beam_path() == path: # Verify that we are in the right position
                return True
        return False # Shouldn't ever reach here. Indicates error
    
    def _is_valid_path(self, path: BeamPath) -> bool:
        if path == self.BeamPath.HIGH_POWER or path == self.BeamPath.LOW_POWER:
            return True
        return False
    
    def _get_steps_for_path(self, path: BeamPath) -> int | None:
        """
        Returns the number of steps corresponding to a beam path.
        
        Returns:
            int: Number of steps to corresponding path. Returns -1 if invalid path or error
        """
        if not self._is_valid_path(path):
            self._logger.debug("Can't get steps for unknown path '%s'", path)
            return None
        
        match path:
            case self.BeamPath.HIGH_POWER:
                return HIGH_POWER_POS
            case self.BeamPath.LOW_POWER:
                return LOW_POWER_POS
            case _:
                return None