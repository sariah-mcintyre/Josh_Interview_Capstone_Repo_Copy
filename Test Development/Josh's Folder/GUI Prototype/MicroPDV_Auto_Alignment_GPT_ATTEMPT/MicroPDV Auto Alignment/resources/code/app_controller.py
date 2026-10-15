"""Top-level application composition and lifecycle."""
from pathlib import Path
from settings_manager import SettingsManager
from logger_manager import LoggerManager
from drivers.driver_implementations import SimulatedMotorController, SimulatedCamera, SimulatedPowerMeter
from services.camera_service import CameraService
from services.alignment_service import AlignmentService
from workers.motor_polling_worker import MotorPollingWorker
from main_window import MainWindow

class AppController:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.settings = SettingsManager(self.root / "resources" / "settings" / "app_settings.json")
        s = self.settings.settings
        self.logger = LoggerManager(self.root / "resources" / "saved_data" / "logs", s.get("project_name", "default"), s.get("verbose_terminal", True))
        # Safe simulation drivers are the only drivers enabled by default.
        self.motor_driver = SimulatedMotorController(s.get("limits")); self.power_driver = SimulatedPowerMeter()
        self.camera_driver = SimulatedCamera(s.get("drivers", {}).get("camera_index", 0))
        self.motor_driver.connect(); self.power_driver.connect()
        self.camera_service = CameraService(self.camera_driver, self.logger)
        if s.get("camera_enabled", True): self.camera_service.connect()
        self.alignment_service = AlignmentService(self.power_driver, self.logger)
        self.window = MainWindow(self)
        self.poller = MotorPollingWorker(self.motor_driver, self.power_driver, s.get("poll_interval_ms", 250))
        self.poller.positions_updated.connect(self.window.update_positions)
        self.poller.power_updated.connect(self.window.update_power)
        self.poller.worker_error.connect(lambda message: self.logger.log(message, "error"))
        self.poller.start(); self.logger.log("Application started in simulation mode")
        self.alignment_worker = None

    def show(self): self.window.show()

    def shutdown(self):
        if self.poller.isRunning():
            self.poller.stop(); self.poller.wait(1500)
        if self.alignment_worker is not None and self.alignment_worker.isRunning():
            self.alignment_worker.cancel(); self.alignment_worker.wait(1000)
        self.camera_service.disconnect(); self.motor_driver.disconnect(); self.power_driver.disconnect()
        self.settings.update("step_size", self.window.step.value())
        self.settings.update("step_unit", self.window.unit.currentText())
        self.logger.log("Application stopped")
