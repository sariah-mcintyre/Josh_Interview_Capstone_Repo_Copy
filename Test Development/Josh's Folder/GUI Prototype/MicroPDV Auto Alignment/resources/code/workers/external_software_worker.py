"""Background thread for third-party software / instruments (here: the power meter)."""
import threading

from PySide6.QtCore import QThread, Signal


class ExternalSoftwareWorker(QThread):
    power_updated = Signal(float)
    error = Signal(str)

    def __init__(self, power_meter, interval_ms=40, software_path="", auto_launch=False, log=print):
        super().__init__()
        self.power_meter = power_meter
        self.interval = interval_ms / 1000
        self.software_path = software_path
        self.auto_launch = auto_launch
        self.log = log
        self._quit = threading.Event()
        self.launch_flag = threading.Event()

    def request_launch(self):
        self.launch_flag.set()

    def shutdown(self):
        self._quit.set()
        self.wait(2000)

    def _launch_software(self):
        # PLACEHOLDER: start the vendor software (e.g. subprocess.Popen(self.software_path)).
        self.log(f"[external] placeholder: launch third-party software '{self.software_path}'")

    def run(self):
        if self.auto_launch:
            self._launch_software()
        failing = False
        while not self._quit.is_set():
            if self.launch_flag.is_set():
                self.launch_flag.clear()
                self._launch_software()

            power = self.power_meter.safe_call(self.power_meter.get_power)
            if power is None:
                if not failing:
                    self.error.emit("Lost communication with the power meter.")
                failing = True
            else:
                failing = False
                self.power_updated.emit(float(power))
            self._quit.wait(self.interval)
