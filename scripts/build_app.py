"""Build script — compile the kiosk app to a standalone Windows executable.

Uses PyInstaller (one-file) to produce ``dist/XinoobiePhotobooth.exe`` from
``src/main.py``. Run from the project root:

    python scripts/build_app.py [--clean] [--onefile] [--name NAME]

Arguments:
    --clean     Remove the PyInstaller build cache before building.
    --onefile   Build as a single executable (default when a bundled folder is
                not required; the booth typically uses one-file).
    --name NAME Use a custom output executable name (default: XinoobiePhotobooth).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
VENV_SCRIPT = PROJECT_ROOT / "venv2" / "Scripts" / "python.exe"

# Default target: the project's own venv (so PyInstaller shares its libs).
DEFAULT_PYTHON = VENV_SCRIPT


def resolve_python() -> Path:
    """Use the project venv python when present, otherwise the current interpreter."""
    return DEFAULT_PYTHON if DEFAULT_PYTHON.exists() else Path(sys.executable)


def run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    """Run a command and stream its output."""
    print(f"$ {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=PROJECT_ROOT, text=True, capture_output=True)
    if result.stdout:
        print(result.stdout)
    if result.stderr:
        print(result.stderr, file=sys.stderr)
    if check and result.returncode != 0:
        raise SystemExit(f"Command failed with exit code {result.returncode}")
    return result


def build(*, clean: bool = False, onefile: bool = True, name: str = "XinoobiePhotobooth") -> None:
    py = resolve_python()
    spec = PROJECT_ROOT / "src" / "main.py"
    if not spec.exists():
        raise SystemExit(f"Entry point not found: {spec}")

    # Clean PyInstaller cache when requested.
    if clean:
        for pattern in ("build", "dist", "__pycache__"):
            for p in PROJECT_ROOT.glob(pattern):
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
        for p in PROJECT_ROOT.glob("**/__pycache__"):
            shutil.rmtree(p, ignore_errors=True)
        print("Cleaned PyInstaller build artifacts.")

    cmd = [
        str(py),
        "-m",
        "PyInstaller",
        "--clean" if clean else "--noconfirm",
        "--hidden-import",
        "PIL",
        "--hidden-import",
        "cv2",
        "--hidden-import",
        "qrcode",
        "--hidden-import",
        "openai",  # placeholder for any future AI module
        "--name",
        name,
        "--onefile" if onefile else "--windowed",
        str(SRC_DIR / "main.py"),
    ]

    run(cmd)

    dist = PROJECT_ROOT / "dist"
    if dist.exists():
        print(f"\nBuilt successfully → {dist}")
        for exe in sorted(dist.iterdir()):
            print("  •", exe.name)
    else:
        raise SystemExit("PyInstaller finished but 'dist/' was not created.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the Xinoobie kiosk app.")
    parser.add_argument("--clean", action="store_true", help="Clear PyInstaller cache first.")
    parser.add_argument(
        "--onefile", action="store_true", default=True,
        help="Build one-file executable (default).",
    )
    parser.add_argument("--name", default="XinoobiePhotobooth", help="Output executable name.")
    args = parser.parse_args()
    build(clean=args.clean, onefile=args.onefile, name=args.name)
