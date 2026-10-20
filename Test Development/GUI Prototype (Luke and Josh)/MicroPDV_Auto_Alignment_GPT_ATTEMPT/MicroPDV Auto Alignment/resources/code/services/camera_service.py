"""Camera access wrapper."""
class CameraService:
    def __init__(self, camera_driver, logger): self.driver, self.logger = camera_driver, logger
    def connect(self):
        ok = self.driver.connect()
        self.logger.log("Camera connected" if ok else "No camera found; placeholder shown", "info")
        return ok
    def get_frame(self):
        try: return self.driver.get_frame()
        except Exception as exc:
            self.logger.log(self.driver.handle_errors(exc), "error")
            return None
    def disconnect(self): self.driver.disconnect()
