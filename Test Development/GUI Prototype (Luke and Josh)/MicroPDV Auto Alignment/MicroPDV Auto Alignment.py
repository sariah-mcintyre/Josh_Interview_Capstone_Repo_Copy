"""MicroPDV Auto Alignment - main executable script. Run with: python "MicroPDV Auto Alignment.py"."""
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT_DIR / "resources" / "code"))

from dependency_manager import ensure_dependencies


def main():
    if not ensure_dependencies(ROOT_DIR / "dependencies.txt"):
        sys.exit(1)

    # Make pyqtgraph use the same Qt binding as the rest of the app.
    os.environ.setdefault("PYQTGRAPH_QT_LIB", "PySide6")

    from PySide6.QtWidgets import QApplication
    from app_controller import AppController
    from main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("MicroPDV Auto Alignment")

    controller = AppController()
    window = MainWindow(controller)
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
