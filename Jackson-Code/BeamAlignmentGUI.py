import logging
import threading
import tkinter as tk
from tkinter.ttk import Button, LabelFrame, Frame, Label, Entry
from time import sleep
from typing import Literal

from Controllers.ControllersSingleton import Controllers
from globals import Globals

class BeamAlignmentGUI:
    def __init__(self, frame: LabelFrame):
        self.frame = frame
        self.frame.grid_columnconfigure(0, weight=1)
        self._logger: logging.Logger = logging.getLogger(__name__)

        # Laser Control
        self.laser_control = Controllers.laser_control

        # Beam Path Control
        self.beam_path_control = Controllers.beam_path_control

        # Temporary message wipe flags
        self._timers = {}

        # Show the UI
        self.show_UI()

        threading.Thread(target=self._update, daemon=True).start()

    def _update(self):
        """Updates the UI at a set rate of 2 times a second"""
        while True:
            if self.beam_path_control:
                if self.beam_path_control.connected:
                    beam_path = self.beam_path_control.get_beam_path()
                    match beam_path:
                        case self.beam_path_control.BeamPath.HIGH_POWER:
                            foreground = "green"
                        case self.beam_path_control.BeamPath.LOW_POWER:
                            foreground = "green"
                        case self.beam_path_control.BeamPath.UNKNOWN:
                            foreground = "red"
                        case _:
                            foreground = "red"
                    self.beam_path_text.config(text=beam_path.value, foreground=foreground)

                    # Position mm
                    self.position_mm.config(text=f"{self.beam_path_control.position_mm:.4f} mm")
                    
                    # Connection
                    self.controller_status.config(text="Connected", foreground="green")
                    self.connect_button.config(text="Reconnect")
                else:
                    self.beam_path_text.config(text="Unknown", foreground="red")
                    self.position_mm.config(text="")
                    self.controller_status.config(text="Disconnected", foreground="red")
                    self.connect_button.config(text="Connect")

            sleep(0.5) # Poll twice a second

    def show_UI(self):
        """Displays the main UI"""
        ########## Beam Path GUI ##########
        ##### Top Frame #####
        top_frame = Frame(self.frame)
        top_frame.grid(row=0, column=0, columnspan=3, sticky="ew")
        top_frame.grid_columnconfigure(0, weight=1)
        top_frame.grid_columnconfigure(1, weight=1)
        top_frame.grid_columnconfigure(2, weight=1)
        
        ### Row 0 ###
        row = 0
        top_text_frame = Frame(top_frame)
        top_text_frame.grid(row=row, column=0, columnspan=2, sticky="w")

        Label(top_text_frame, text="Beam Path Controller:").grid(row=row, column=0, sticky="w")

        self.controller_status = Label(top_text_frame, text="Disconnected", foreground="red")
        self.controller_status.grid(row=row, column=1, sticky="w")
        
        self.connect_button = Button(top_frame, text="Connect")
        self.connect_button.grid(row=row, column=2, sticky="e")
        self.connect_button.config(command=lambda: threading.Thread(target=self._connect_beam_path_controller, daemon=True).start())

        ### Row 1 ###
        row = 1
        self.connection_message = Label(top_frame, text="")
        self.connection_message.grid(row=row, column=0, columnspan=3, sticky="w")

        ##### Mid Frame #####
        mid_frame = Frame(self.frame)
        mid_frame.grid(row=1, column=0, columnspan=3, sticky="ew")
        mid_frame.grid_columnconfigure(0, weight=1)
        mid_frame.grid_columnconfigure(1, weight=1)

        ## Row 0 ##
        row = 0
        # Text frame
        text_frame = Frame(mid_frame)
        text_frame.grid(row=row, column=0, sticky="w")
        # Beam Path Label
        Label(text_frame, text="Current beam path:").grid(row=row, column=0, sticky="w")

        self.beam_path_text = Label(text_frame, text="Unknown", foreground="red")
        self.beam_path_text.grid(row=row, column=1, sticky="w")

        self.position_mm = Label(text_frame, text="")
        self.position_mm.grid(row=0, column=2, sticky="w")

        ## Row 1 ##
        row = 1
        button_frame = Frame(mid_frame)
        button_frame.grid(row=row, column=0, columnspan=2, sticky="ew")
        button_frame.grid_columnconfigure(0, weight=1)
        button_frame.grid_columnconfigure(1, weight=1)

        # Low Power Button
        low_power_button = Button(button_frame, text="Move to Low Power")
        low_power_button.grid(row=0, column=0, sticky="e")

        # High Power Button
        high_power_button = Button(button_frame, text="Move to High Power")
        high_power_button.grid(row=0, column=1, sticky="w")

        if self.beam_path_control: # If we have hardware connected
            high_power_button.config(command=lambda: threading.Thread(target=self._switch_beam_path, args=[self.beam_path_control.BeamPath.HIGH_POWER], daemon=True).start()) # type: ignore
            low_power_button.config(command=lambda: threading.Thread(target=self._switch_beam_path, args=[self.beam_path_control.BeamPath.LOW_POWER], daemon=True).start()) # type: ignore
        else:
            high_power_button.config(command=lambda: self._update_status_text(self.path_status_text, "Unable to switch paths; No hardware configured", "red"))
            low_power_button.config(command=lambda: self._update_status_text(self.path_status_text, "Unable to switch paths; No hardware configured", "red"))

        ## Row 2 ##
        row = 2
        # Message
        self.path_status_text = Label(mid_frame, text="")
        self.path_status_text.grid(row=row, column=0, columnspan=2, sticky="w")

        ########## Beam Alignment GUI ##########
        small_entry_width = 13
        ##### Bottom Frame #####
        bottom_frame = Frame(self.frame)
        bottom_frame.grid(row=2, column=0, columnspan=3, sticky="ew")
        bottom_frame.grid_columnconfigure(0, weight=1)
        bottom_frame.grid_columnconfigure(1, weight=1)
        bottom_frame.grid_columnconfigure(2, weight=1)
        ### Row 0 ###
        row = 0
        # Title
        Label(bottom_frame, text="Low Power Alignment").grid(row=row, columnspan=3, sticky="w")

        ### Row 1 ###
        row = 1
        # Align Beam button
        self.align_beam_button = Button(bottom_frame, text="Align Beam", width=small_entry_width)
        self.align_beam_button.grid(row=row, column=1)
        self.align_beam_button.config(command=self._align_beam)

        # Calibrate Alignment Button
        self.calibrate_button = Button(bottom_frame, text="Calibrate", width=small_entry_width)
        self.calibrate_button.grid(row=row, column=2)
        self.calibrate_button.config(command=self._show_calibrate_alignment_GUI)

        # Align Top and Align Bottom buttons
        if (Globals.VIEW_MODE == 'Basic View') or (Globals.VIEW_MODE == 'Technician View'):
            return
        else:
            # Align Bottom
            self.align_bottom_button = Button(bottom_frame, text='Align Bottom')
            self.align_bottom_button.grid(row=row, column=0, sticky="w")
            self.align_bottom_button.config(command=lambda: self._align_beam("b"))

            # Align Top
            self.align_top_button = Button(bottom_frame, text='Align Top')
            self.align_top_button.grid(row=row, column=3, sticky="e")
            self.align_top_button.config(command=lambda: self._align_beam("t"))

        ### Row 2 ###
        row = 2
        # Message text
        self.align_message = Label(bottom_frame, text="")
        self.align_message.grid(row=row, column=0, columnspan=4, sticky="w")

    def _connect_beam_path_controller(self):
        """Connects to the beam path controller if hardware is enabled"""
        if self.beam_path_control:
            self._static_status_text(self.connection_message, "Connecting...", "orange")

            self._logger.info("Attempting to connect to beam path controller...")
            if self.beam_path_control.connect_to_stage():
                self._update_status_text(self.connection_message, "Connection successful.", "green")
        else:
            self._update_status_text(self.connection_message, "Hardware not detected. Unable to connect.", "red")

    def _switch_beam_path(self, beam_path):
        """
        Moves the beam path controller to the desired beam path

        Args:
            beam_path: A BeamPath enum from the BeamPathControl class
        """
        if self.beam_path_control:
            if self.beam_path_control.is_moving():
                self._update_status_text(self.path_status_text, "Beam path is currently moving. Please wait.", "orange")
                self._logger.info("Unable to switch beam paths; Beam path is currently moving.")
                return
        self._logger.info("Switching to %s beam path...", beam_path.value)
        self._static_status_text(self.path_status_text, "Switching beam paths...", "orange")
        if self.beam_path_control:
            if self.beam_path_control.switch_to_path(beam_path):
                self._update_status_text(self.path_status_text, "Complete", "green")
            else:
                self._update_status_text(self.path_status_text, "Error. Failed to switch beam paths.", "red")

    def _update_status_text(self, message_obj: Label, text: str, color: str, wait_time: int = 5):
        """
        Updates the text of a label and creates a timer. When the timer expires, it will wipe the message.

        Args:
            message_obj: The tkinter Label object
            text: The temporary message
            color: Color of the temporary text
            wait_time: How long to wait before wiping the message in seconds
        """
        message_obj.config(text=text, foreground=color)

        # 1. If this specific label already has a timer running, cancel it
        if message_obj in self._timers:
            message_obj.after_cancel(self._timers[message_obj])

        # 2. Create the new timer and save its ID in the dictionary
        self._timers[message_obj] = message_obj.after(
            wait_time * 1000, 
            lambda: self._wipe_status_text(message_obj)
        )

    def _static_status_text(self, message_obj: Label, text: str, color: str="black"):
        """
        Changes the text of a label object without a wipe timer.

        Args:
            message_obj: The tkinter Label to update
            text: The message to be written to the Label
            color: Color of the Label
        """
        message_obj.config(text=text, foreground=color)
        if message_obj in self._timers:
            message_obj.after_cancel(self._timers[message_obj])
            self._timers.pop(message_obj)
        
    def _wipe_status_text(self, message_obj: Label):
        """
        Sets the tkinter Label text to "" and removes its timer.

        Args:
            message_obj: The tkinter Label to be wiped
        """
        message_obj.config(text="")
        
        if message_obj in self._timers:
            self._timers.pop(message_obj)

    def _run_alignment(self, beam: Literal["bt", "b", "t"] = "bt"):
        """
        Runs the alignment function for the given camera(s)
        
        Args:
            beam: A string indicating which camera(s) to align
        """
        match beam:
            case "b":
                self.alignment_status = self.laser_control.align_bottom()
            case "t":
                self.alignment_status = self.laser_control.align_top()
            case "bt":
                self.alignment_status = self.laser_control.align_beam()
            case _:
                self.alignment_status = self.laser_control.align_beam()

        # Update status text
        if self.alignment_status:
            self._update_status_text(self.align_message, "Alignment Completed!", "green")
        else:
            self._update_status_text(self.align_message, "Alignment failed. See logs for more details.", "red")
        
    def _align_beam(self, beam: Literal["bt", "b", "t"] = "bt"):
        """
        Starts a thread for aligning the given camera(s) and updates the UI messages.

        Args:
            beam: A string indicating which camera(s) to align
        """
        if not Globals.HARDWARE:
            self._update_status_text(self.align_message, "Hardware not connected. Unable to align beam.", "red")
            return
        
        if not self.beam_path_control or self.beam_path_control.get_beam_path() is self.beam_path_control.BeamPath.LOW_POWER:
            self._static_status_text(self.align_message, "Aligning beam...", "orange")
            threading.Thread(target=self._run_alignment, args=[beam], daemon=True).start() # begin alignment
        elif self.beam_path_control.get_beam_path() is self.beam_path_control.BeamPath.HIGH_POWER:
            self._logger.error("Unable to align beam. Beam is on High Power path.")
            self._update_status_text(self.align_message, "Unable to align beam while on high power path.", "red")
            return
        else:
            self._logger.error("Unable to align beam. Beam is on unknown path or stage is still moving.")
            self._update_status_text(self.align_message, "Unable to align beam. Beam is on unknown path or beam is still moving.", "red")
            return

    def _show_calibrate_alignment_GUI(self):
        """Creates a popup UI for calibrating the alignment cameras."""
        if not Globals.HARDWARE:
            self._update_status_text(self.align_message, "Hardware not connected. Unable to calibrate alignment.", "red")
            return

        # If the beam path controller isn't connected, or we are connected and on low power, show the UI.
        if not self.beam_path_control or self.beam_path_control.get_beam_path() is self.beam_path_control.BeamPath.LOW_POWER:
            popup = tk.Toplevel(padx=10, pady=10)
            popup.title("Calibrate Alignment")
            popup.geometry("800x250")
            popup.grab_set()
            popup.grid_columnconfigure(0, weight=1)
            popup.grid_columnconfigure(1, weight=1)

            title_font = ('Arial', 15)
            POSITION_ENTRY_SIZE = 9
            STEPS_ENTRY_SIZE = 5
            ##### Top Camera Alignment #####
            top_frame = Frame(popup)
            top_frame.grid(row=0, column=0, sticky="nsew")
            Label(top_frame, text="Top Alignment", font=title_font).grid(row=0, column=0, columnspan=2)

            top_pos_button = Button(top_frame, text="Get Current Position", command=lambda: threading.Thread(target=self._get_alignment, args=('t',), daemon=True).start())
            top_pos_button.grid(row=1, column=0, sticky="e")
            top_set_center_button = Button(top_frame, text="Set as Center", command=lambda: self._set_alignment('t'))
            top_set_center_button.grid(row=1, column=1, sticky="w")

            Label(top_frame, text="X Position:").grid(row=2, column=0, sticky="e")
            self.tx_position = Entry(top_frame, width=POSITION_ENTRY_SIZE)
            self.tx_position.insert(0, "Unknown")
            self.tx_position.grid(row=2, column=1, sticky="w")

            Label(top_frame, text="Saved X:").grid(row=2, column=2, sticky="e")
            self.tx_saved_position = tk.StringVar(value=str(Globals.hardware_config['alignment_position']['top_x']))
            Entry(top_frame, textvariable=self.tx_saved_position, state="readonly", width=POSITION_ENTRY_SIZE).grid(row=2, column=3, sticky="w")

            Label(top_frame, text="Y Position:").grid(row=3, column=0, sticky="e")
            self.ty_position = Entry(top_frame, width=POSITION_ENTRY_SIZE)
            self.ty_position.insert(0, "Unknown")
            self.ty_position.grid(row=3, column=1, sticky="w")

            Label(top_frame, text="Saved Y:").grid(row=3, column=2, sticky="e")
            self.ty_saved_position = tk.StringVar(value=str(Globals.hardware_config['alignment_position']['top_y']))
            Entry(top_frame, textvariable=self.ty_saved_position, state="readonly", width=POSITION_ENTRY_SIZE).grid(row=3, column=3, sticky="w")

            # Status Text
            self.top_status_text = Label(top_frame, text="")
            self.top_status_text.grid(row=4, column=0, columnspan=4)

            ### Alignment Calibration ###
            Label(top_frame, text="").grid(row=5, column=0) # Spacer
            Label(top_frame, text="Alignment Calibration").grid(row=6, column=0, columnspan=2)

            top_run_calibration_button = Button(top_frame, text="Run Calibration", command=lambda:threading.Thread(target=self._calibrate_alignment, args=('t',), daemon=True).start())
            top_run_calibration_button.grid(row=7, column=0, sticky="e")
            top_save_values_button = Button(top_frame, text="Save Values", command=lambda:self._set_calibration('t'))
            top_save_values_button.grid(row=7, column=1, sticky="w")

            Label(top_frame, text="X steps per pixel:").grid(row=8, column=0, sticky="e")
            self.tx_steps_per_pixel = Entry(top_frame, width=STEPS_ENTRY_SIZE)
            self.tx_steps_per_pixel.grid(row=8, column=1, sticky="w")

            Label(top_frame, text="Saved X:").grid(row=8, column=2, sticky="e")
            self.tx_saved_steps = tk.StringVar(value=str(Globals.hardware_config['alignment_steps_per_pixel']['top_x']))
            Entry(top_frame, textvariable=self.tx_saved_steps, state="readonly", width=STEPS_ENTRY_SIZE).grid(row=8, column=3, sticky="w")

            Label(top_frame, text="Y steps per pixel:").grid(row=9, column=0, sticky="e")
            self.ty_steps_per_pixel = Entry(top_frame, width=STEPS_ENTRY_SIZE)
            self.ty_steps_per_pixel.grid(row=9, column=1, sticky="w")

            Label(top_frame, text="Saved Y:").grid(row=9, column=2, sticky="e")
            self.ty_saved_steps = tk.StringVar(value=str(Globals.hardware_config['alignment_steps_per_pixel']['top_y']))
            Entry(top_frame, textvariable=self.ty_saved_steps, state="readonly", width=STEPS_ENTRY_SIZE).grid(row=9, column=3, sticky="w")

            self.top_calibration_status = Label(top_frame, text="")
            self.top_calibration_status.grid(row=10, column=0, columnspan=4)

            ##### Bottom Camera Alignment #####
            bottom_frame = Frame(popup)
            bottom_frame.grid(row=0, column=1, sticky="nsew")
            Label(bottom_frame, text="Bottom Alignment", font=title_font).grid(row=0, column=0, columnspan=2)

            bottom_pos_button = Button(bottom_frame, text="Get Current Position", command=lambda:threading.Thread(target=self._get_alignment, args=('b',), daemon=True).start())
            bottom_pos_button.grid(row=1, column=0, sticky="e")
            bottom_set_center_button = Button(bottom_frame, text="Set as Center", command=lambda: self._set_alignment('b'))
            bottom_set_center_button.grid(row=1, column=1, sticky="w")

            Label(bottom_frame, text="X Position:").grid(row=2, column=0, sticky="e")
            self.bx_position = Entry(bottom_frame, width=POSITION_ENTRY_SIZE)
            self.bx_position.insert(0, "Unknown")
            self.bx_position.grid(row=2, column=1, sticky="w")

            Label(bottom_frame, text="Saved X:").grid(row=2, column=2, sticky="e")
            self.bx_saved_position = tk.StringVar(value=str(Globals.hardware_config['alignment_position']['bottom_x']))
            Entry(bottom_frame, textvariable=self.bx_saved_position, state="readonly", width=POSITION_ENTRY_SIZE).grid(row=2, column=3, sticky="w")

            Label(bottom_frame, text="Y Position:").grid(row=3, column=0, sticky="e")
            self.by_position = Entry(bottom_frame, width=POSITION_ENTRY_SIZE)
            self.by_position.insert(0, "Unknown")
            self.by_position.grid(row=3, column=1, sticky="w")

            Label(bottom_frame, text="Saved Y:").grid(row=3, column=2, sticky="e")
            self.by_saved_position = tk.StringVar(value=str(Globals.hardware_config['alignment_position']['bottom_y']))
            Entry(bottom_frame, textvariable=self.by_saved_position, state="readonly", width=POSITION_ENTRY_SIZE).grid(row=3, column=3, sticky="w")

            # Status Text
            self.bottom_status_text = Label(bottom_frame, text="")
            self.bottom_status_text.grid(row=4, column=0, columnspan=4)

            ### Alignment Calibration ###
            Label(bottom_frame, text="").grid(row=5, column=0) # Spacer
            Label(bottom_frame, text="Alignment Calibration").grid(row=6, column=0, columnspan=2)

            bottom_run_calibration_button = Button(bottom_frame, text="Run Calibration", command=lambda:threading.Thread(target=self._calibrate_alignment, args=('b',), daemon=True).start())
            bottom_run_calibration_button.grid(row=7, column=0, sticky="e")
            bottom_save_values_button = Button(bottom_frame, text="Save Values", command=lambda:self._set_calibration('b'))
            bottom_save_values_button.grid(row=7, column=1, sticky="w")

            Label(bottom_frame, text="X steps per pixel:").grid(row=8, column=0, sticky="e")
            self.bx_steps_per_pixel = Entry(bottom_frame, width=STEPS_ENTRY_SIZE)
            self.bx_steps_per_pixel.grid(row=8, column=1, sticky="w")

            Label(bottom_frame, text="Saved X:").grid(row=8, column=2, sticky="e")
            self.bx_saved_steps = tk.StringVar(value=str(Globals.hardware_config['alignment_steps_per_pixel']['bottom_x']))
            Entry(bottom_frame, textvariable=self.bx_saved_steps, state="readonly", width=STEPS_ENTRY_SIZE).grid(row=8, column=3, sticky="w")

            Label(bottom_frame, text="Y steps per pixel:").grid(row=9, column=0, sticky="e")
            self.by_steps_per_pixel = Entry(bottom_frame, width=STEPS_ENTRY_SIZE)
            self.by_steps_per_pixel.grid(row=9, column=1, sticky="w")

            Label(bottom_frame, text="Saved Y:").grid(row=9, column=2, sticky="e")
            self.by_saved_steps = tk.StringVar(value=str(Globals.hardware_config['alignment_steps_per_pixel']['bottom_y']))
            Entry(bottom_frame, textvariable=self.by_saved_steps, state="readonly", width=STEPS_ENTRY_SIZE).grid(row=9, column=3, sticky="w")

            self.bottom_calibration_status = Label(bottom_frame, text="")
            self.bottom_calibration_status.grid(row=10, column=0, columnspan=4)

        # Beam path control is connected and showing we are on high power. Don't show UI.
        elif self.beam_path_control.get_beam_path() is self.beam_path_control.BeamPath.HIGH_POWER:
            self._logger.error("Unable to calibrate alignment. Beam is on High Power path.")
            self._update_status_text(self.align_message, "Unable to calibrate alignment while on high power path.", "red")
            return

        # Unknown state, don't show UI.
        else:
            self._logger.error("Unable to calibrate alignment. Beam is on unknown path or stage is still moving.")
            self._update_status_text(self.align_message, "Unable to calibrate alignment. Beam is on unknown path or beam is still moving.", "red")
            return

    def _get_alignment(self, cam: Literal['t', 'b']):
        """
        Finds the center of the beam on the given camera

        Args:
            cam: A string indicating which camera to find the alignment for
        """
        match cam:
            case 't':
                camera = "top"
                status_text = self.top_status_text
                x_position = self.tx_position
                y_position = self.ty_position
            case 'b':
                camera = "bottom"
                status_text = self.bottom_status_text
                x_position = self.bx_position
                y_position = self.by_position
            case _:
                self._logger.error("Cannot get position for unknown camera")
                return

        self._static_status_text(status_text, "Finding center...", "orange")
        self._logger.info("Finding center of beam for %s camera.", camera)
        center = self.laser_control.beam_alignment.get_alignment(cam) #type: ignore
        if not center:
            self._logger.error("Unable to get center for %s camera, or alignment not enabled.", camera)
            self._update_status_text(status_text, "Unable to find center, or alignment is not enabled.", "red")
            return

        x_position.delete(0, 'end')
        x_position.insert(0, str(center[0]))

        y_position.delete(0, 'end')
        y_position.insert(0, str(center[1]))

        self._update_status_text(status_text, f"Center found at {center}", "green")
        self._logger.info("Center found at %s for %s camera.", center, camera)

    def _set_alignment(self, cam: Literal['t', 'b']):
        """
        Saves the alignment to hardware.json and updates Globals
        
        Args:
            cam: A string indicating which camera to find the alignment for
        """
        match cam:
            case 't':
                camera = "top"
                status_text = self.top_status_text
                x_position = self.tx_position
                y_position = self.ty_position
                saved_x = self.tx_saved_position
                saved_y = self.ty_saved_position
            case 'b':
                camera = "bottom"
                status_text = self.bottom_status_text
                x_position = self.bx_position
                y_position = self.by_position
                saved_x = self.bx_saved_position
                saved_y = self.by_saved_position
            case _:
                self._logger.error("Cannot save position for unknown camera")
                return    
            
        try: # Convert the positions to integers.
            x_pos = int(x_position.get())
            y_pos = int(y_position.get())
        except ValueError:
            self._logger.info("Cannot set the center of alignment to an unknown position.")
            self._update_status_text(status_text, "Cannot set the center of alignment to an unknown position.", "red")
            return

        if x_pos < 0 or y_pos < 0:
            self._logger.info("Center cannot be negative.")
            self._update_status_text(status_text, "Center cannot be negative", "red")
            return

        # Set the positions in hardware_config
        self._static_status_text(status_text, "Saving to file...", "orange")
        Globals.hardware_config['alignment_position'][f"{camera}_x"] = x_pos
        Globals.hardware_config['alignment_position'][f"{camera}_y"] = y_pos
        Globals.write_hardware_config_to_file()
        saved_x.set(str(x_pos))
        saved_y.set(str(y_pos))
        self._update_status_text(status_text, "Settings saved to file.", "green", 3)

    def _calibrate_alignment(self, cam: Literal['t', 'b']):
        """
        Calibrates the alignment sequence and inserts the values into the Entry boxes.

        Args:
            cam: A string indicating which camera to find the alignment for
        """
        match cam:
            case 't':
                camera = "top"
                status_text = self.top_calibration_status
                x_steps_per_pixel = self.tx_steps_per_pixel
                y_steps_per_pixel = self.ty_steps_per_pixel
            case 'b':
                camera = "bottom"
                status_text = self.bottom_calibration_status
                x_steps_per_pixel = self.bx_steps_per_pixel
                y_steps_per_pixel = self.by_steps_per_pixel
            case _:
                self._logger.error("Cannot calibrate alignment for unknown camera")
                return   

        center_x = Globals.hardware_config['alignment_position'][f'{camera}_x']
        center_y = Globals.hardware_config['alignment_position'][f'{camera}_y']
        if center_x is None or center_y is None:
            self._logger.info("Cannot calibrate alignment for %s camera. Center is not set.", camera)
            self._update_status_text(status_text, "Cannot calibrate alignment. Center is not set.", "red")
            return

        self._static_status_text(status_text, "Running calibration...", "orange")
        try:
            x, y = self.laser_control.beam_alignment.calibrate_alignment(cam) #type: ignore

        except RuntimeError as e:
            self._logger.error("Failed to calibrate beam alignment.\n%s", e)
            self._update_status_text(status_text, "Calibration failed. See logs for details.", "red")
            return

        x_steps_per_pixel.delete(0, 'end')
        x_steps_per_pixel.insert(0, str(x))

        y_steps_per_pixel.delete(0, 'end')
        y_steps_per_pixel.insert(0, str(y))

        self._update_status_text(status_text, "Calibration finished.", "green")

    def _set_calibration(self, cam: Literal['t', 'b']):
        """
        Saves the calibration set in the Entry boxes to hardware.json and updates Globals.

        Args:
            cam: A string indicating which camera to find the alignment for
        """
        match cam:
            case 't':
                camera = "top"
                status_text = self.top_calibration_status
                x_steps = self.tx_steps_per_pixel
                y_steps = self.ty_steps_per_pixel
                x_saved_steps = self.tx_saved_steps
                y_saved_steps = self.ty_saved_steps
            case 'b':
                camera = "bottom"
                status_text = self.bottom_calibration_status
                x_steps = self.bx_steps_per_pixel
                y_steps = self.by_steps_per_pixel
                x_saved_steps = self.bx_saved_steps
                y_saved_steps = self.by_saved_steps
            case _:
                self._logger.error("Cannot save calibration for unknown camera")
                return    

        try:
            x = int(x_steps.get())
            y = int(y_steps.get())
        except ValueError:
            self._logger.info("Cannot set calibration to an unknown value")
            self._update_status_text(status_text, "Cannot set calibration to an unknown value", "red")
            return

        if x == 0 or y == 0:
            self._logger.info("Cannot set calibration to 0")
            self._update_status_text(status_text, "Cannot set calibration to 0", "red")
            return

        self._static_status_text(status_text, "Saving values...", "orange")
        Globals.hardware_config['alignment_steps_per_pixel'][f'{camera}_x'] = x
        Globals.hardware_config['alignment_steps_per_pixel'][f'{camera}_y'] = y
        Globals.write_hardware_config_to_file()
        x_saved_steps.set(str(x))
        y_saved_steps.set(str(y))
        self._update_status_text(status_text, "Settings saved to file.", "green", 3)
