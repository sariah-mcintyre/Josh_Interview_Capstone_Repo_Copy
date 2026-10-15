"""Entry point for MicroPDV Auto Alignment."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CODE = ROOT / "resources" / "code"
sys.path.insert(0, str(CODE))

from app_controller import AppController


def main():
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:
        raise SystemExit("PySide6 is missing. Run: pip install -r dependencies.txt") from exc
    app = QApplication(sys.argv)
    app.setApplicationName("MicroPDV Auto Alignment")
    controller = AppController(ROOT)
    controller.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
