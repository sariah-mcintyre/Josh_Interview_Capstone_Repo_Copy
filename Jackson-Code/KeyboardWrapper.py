import logging

import win32gui
from pynput import keyboard

from globals import Globals


class KeyboardWrapper:
    def __init__(self, stage_control, galvo, confocal):
        self.stage_control = stage_control
        self.galvo = galvo
        self.logger = logging.getLogger(__name__)
        self.logger.info('Keyboard Wrapper initialized')
        self.check_focus = True  # Check if the window is in focus
        self.confocal = confocal

        self.key_status = {
            "+": False,
            "-": False,
            "page_up": False,
            "page_down": False,
            "left": False,
            "right": False,
            "up": False,
            "down": False,
            "i": False,
            "o": False,
            "x": False,
            "y": False,
            "c": False,
            "d": False,
            "*": False,
            "/": False,
            'space': False,
        }
        self.key_list = list(self.key_status.keys())
        self.jog_speed = self.stage_control.GOOD_FOCUS_SPEED
        self.listener = keyboard.Listener(
            on_press=self.on_press, on_release=self.on_release
        )

    def on_press(self, key):
        """
        Callback function for keyboard pressed.
        """
        window_in_focus = win32gui.GetWindowText(
            win32gui.GetForegroundWindow())
        if self.check_focus and window_in_focus != "Nielson Scientific Ablation System":
            return

        try:
            k = key.char  # single-char keys
        except:
            k = key.name  # other keys
        if k in self.key_list:
            if not self.key_status[k]:
                self.key_status[k] = True
                self.logger.debug('Key pressed: %s', k)
                match k:
                    case "+":
                        self.jog_speed = self.stage_control.get_velocity(0)
                        if self.jog_speed == 0:
                            self.jog_speed = 0.03
                        else:
                            self.jog_speed = round(self.jog_speed * 1.5, 4)
                        self.jog_speed = min(self.stage_control.MAX_KEYBOARD_SPEED_XY, self.jog_speed)
                        self.update_PI_jog_speed()
                        self.logger.debug('New speed: %s', self.jog_speed)

                    case "-":
                        self.jog_speed = self.stage_control.get_velocity(1)
                        self.jog_speed = round(self.jog_speed / 1.5, 4)
                        self.jog_speed = max(0, self.jog_speed)
                        self.update_PI_jog_speed()
                        self.logger.debug('New speed: %s', self.jog_speed)
                    case "page_up":
                        axis = 2  # Z axis
                        self.stage_control.jog_action(axis, self.stage_control.get_velocity('X'))
                    case "page_down":
                        axis = 2  # Z axis
                        self.stage_control.jog_action(axis, -self.stage_control.get_velocity('X'))
                    case "left":
                        axis = 0  # X axis
                        self.stage_control.jog_action(axis, self.stage_control.get_velocity('X'))
                    case "right":
                        axis = 0  # X axis
                        self.stage_control.jog_action(axis, -self.stage_control.get_velocity('X'))
                    case "up":
                        axis = 1  # Y axis
                        self.stage_control.jog_action(axis, self.stage_control.get_velocity('X'))
                    case "down":
                        axis = 1  # Y axis
                        self.stage_control.jog_action(axis, -self.stage_control.get_velocity('X'))
                    # No longer needed
                    # case "x":
                    #     self.galvo.scan_horizontal()
                    # case "y":
                    #     self.galvo.scan_vertical()
                    case "d":
                        pass
                        # self.galvo.galvo_control.toggle_shutter()
                    case "*":
                        self.jog_speed = self.stage_control.GOOD_FOCUS_SPEED
                        self.update_PI_jog_speed()
                        self.logger.debug('New speed: %s', self.jog_speed)
                    case "/":
                        self.jog_speed = self.stage_control.GOOD_KEYBOARD_SPEED_XY
                        self.update_PI_jog_speed()
                        self.logger.debug('New speed: %s', self.jog_speed)
                    case 'space':
                        if not self.check_focus:
                            self.confocal.add_point()

    def update_PI_jog_speed(self):
        self.stage_control.set_velocity(0, self.jog_speed)
        self.stage_control.set_velocity(1, self.jog_speed)
        self.stage_control.set_velocity(2, self.jog_speed/self.stage_control.XY_to_Z_FACTOR)  # Z axis is slower

    def on_release(self, key):
        """
        Callback function for keyboard released.
        """
        try:
            k = key.char  # single-char keys
        except:
            k = key.name  # other keys
        if k in self.key_list:
            self.key_status[k] = False
            match k:
                case "page_up":
                    if not self.key_status["page_down"]:
                        self.stage_control.stop_jog_action(2)
                case "page_down":
                    if not self.key_status["page_up"]:
                        self.stage_control.stop_jog_action(2)
                case "left":
                    if not self.key_status["right"]:
                        self.stage_control.stop_jog_action(0)
                case "right":
                    if not self.key_status["left"]:
                        self.stage_control.stop_jog_action(0)
                case "up":
                    if not self.key_status["down"]:
                        self.stage_control.stop_jog_action(1)
                case "down":
                    if not self.key_status["up"]:
                        self.stage_control.stop_jog_action(1)

    def enable(self, check_focus=True):
        """
        Enable the keyboard stage control.
        """
        self.check_focus = check_focus
        try:
            self.listener.start()
        except RuntimeError:
            pass

    def disable(self):
        """
        Disable the keyboard stage control.
        """
        if self.listener.is_alive():
            self.listener.stop()
        self.listener = keyboard.Listener(
            on_press=self.on_press, on_release=self.on_release
        )
