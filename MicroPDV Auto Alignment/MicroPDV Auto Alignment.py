"""MicroPDV Auto Alignment - program entry point.

Run with:  python "MicroPDV Auto Alignment.py"
"""
import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent / "Resources" / "Code"
for folder in ("", "Tabs", "Hardware Interface", "Algorithms"):
    sys.path.insert(0, str(CODE_DIR / folder))

# 1) Make sure every required library is installed BEFORE importing anything that needs them.
from dependencies_manager import ensure_dependencies  # noqa: E402

ensure_dependencies()

# 2) Start the program.
import app_controller  # noqa: E402

if __name__ == "__main__":
    sys.exit(app_controller.main())
