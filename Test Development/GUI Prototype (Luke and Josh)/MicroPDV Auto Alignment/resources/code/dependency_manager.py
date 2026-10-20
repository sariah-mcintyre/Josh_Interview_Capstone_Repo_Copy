"""Checks that the third-party libraries in dependencies.txt are installed.

Uses only the standard library so it can run before anything else is imported.
Reminder: every library listed in dependencies.txt must be cleared with LANL software security.
"""
import importlib.util
import re
import subprocess
import sys

# pip package name -> import name (only needed when they differ)
IMPORT_NAMES = {"opencv-python": "cv2"}


def read_requirements(path):
    names = []
    for line in open(path, encoding="utf-8"):
        line = line.split("#")[0].strip()
        if line:
            names.append(re.split(r"[<>=!~\[ ]", line)[0])
    return names


def find_missing(path):
    missing = []
    for pip_name in read_requirements(path):
        module = IMPORT_NAMES.get(pip_name, pip_name)
        if importlib.util.find_spec(module) is None:
            missing.append(pip_name)
    return missing


def ensure_dependencies(path):
    """Return True when everything is installed (offering to pip install what is missing)."""
    missing = find_missing(path)
    if not missing:
        print("[deps] all dependencies found")
        return True

    print(f"[deps] missing packages: {', '.join(missing)}")
    if not sys.stdin or not sys.stdin.isatty():
        print(f"[deps] install them with: pip install -r \"{path}\"")
        return False

    if input("[deps] install now with pip? [y/N] ").strip().lower() != "y":
        return False

    result = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(path)])
    return result.returncode == 0 and not find_missing(path)
