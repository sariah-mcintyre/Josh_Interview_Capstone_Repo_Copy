"""Dependency manager - runs FIRST (before any third-party import) from MicroPDV Auto Alignment.py.

Checks that every third-party library the program needs can be imported and pip-installs
any that are missing. Only the Python standard library may be imported in this file.
"""
import importlib
import importlib.util
import logging
import subprocess
import sys

log = logging.getLogger("microPDV.dependencies")

# import name -> pip package name
REQUIRED_PACKAGES = {
    "PyQt6": "PyQt6",
    "pyqtgraph": "pyqtgraph",
    "numpy": "numpy",
}


def missing_packages():
    """Return the pip names of every required package that cannot be imported."""
    return [pip for module, pip in REQUIRED_PACKAGES.items() if importlib.util.find_spec(module) is None]


def install_packages(packages):
    """pip-install the given packages into the running interpreter. Returns True on success."""
    if not packages:
        return True
    print(f"[dependencies] Installing missing packages: {', '.join(packages)}")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", *packages])
        return True
    except (subprocess.CalledProcessError, OSError) as exc:
        log.error("pip install failed: %s", exc)
        print(f"[dependencies] Could not install {packages}: {exc}")
        return False


def ensure_dependencies():
    """Make sure every required library is available; exit with a clear message if not."""
    missing = missing_packages()
    if missing and not install_packages(missing):
        sys.exit("MicroPDV Auto Alignment could not install: " + ", ".join(missing)
                 + "\nInstall them manually with: pip install " + " ".join(missing))
    importlib.invalidate_caches()
    still_missing = missing_packages()
    if still_missing:
        sys.exit("Required libraries are still missing: " + ", ".join(still_missing))
