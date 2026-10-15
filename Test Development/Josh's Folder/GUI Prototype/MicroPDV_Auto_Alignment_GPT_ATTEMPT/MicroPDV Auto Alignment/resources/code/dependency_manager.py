"""Small dependency diagnostics; installation is handled by pip/dependencies.txt."""
import importlib.util

class DependencyManager:
    REQUIRED = {"PySide6": "PySide6", "pyqtgraph": "pyqtgraph", "OpenCV": "cv2"}

    @classmethod
    def check(cls):
        return {name: importlib.util.find_spec(module) is not None for name, module in cls.REQUIRED.items()}
