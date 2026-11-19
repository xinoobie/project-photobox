"""Build script — compile the kiosk app to a standalone Windows executable.

Uses PyInstaller to produce ``dist/XinoobiePhotobooth`` from ``src/main.py``.
Run from the project root:

    python scripts/build_app.py [--clean] [--onefile] [--name NAME]

By default a one-folder build is produced (most reliable for PySide6/Qt, which
needs its plugin tree). Pass ``--onefile`` for a single executable.

Arguments:
    --clean     Remove the PyInstaller build cache before building.
    --onefile   Build a single executable instead of a one-folder bundle.
    --name NAME Output name (default: XinoobiePhotobooth).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
VENV_SCRIPT = PROJECT_ROOT / "venv2" / "Scripts" / "python.exe"
DEFAULT_PYTHON = VENV_SCRIPT

# Modules PyInstaller cannot always discover automatically (dynamic imports).
HIDDEN_IMPORTS = [
    "PIL", "cv2", "numpy", "qrcode",
    "sqlalchemy", "aiosqlite", "pydantic",
    "fastapi", "uvicorn", "log_utils",
    "app_core", "customer_interface", "camera_engine",
    "image_processing_engine", "printing_engine", "payment_engine",
    "qr_engine", "storage_engine", "frame_engine", "layout_engine",
    "photo_session_engine", "hardware_abstraction", "database", "api",
]


def resolve_python() -> Path:
    return DEFAULT_PYTHON if DEFAULT_PYTHON.exists() else Path(sys.executable)


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    print(f"$ {' '.join(cmd)}", flush=True)
    result = subprocess.run(cmd, cwd=PROJECT_ROOT, text=True, capture_output=True)
    if result.stdout:
        print(result.stdout)
    if result.stderr:
        print(result.stderr, file=sys.stderr)
    if result.returncode != 0:
        raise SystemExit(f"Command failed with exit code {result.returncode}")
    return result


def build(*, clean: bool = False, onefile: bool = False,
          name: str = "XinoobiePhotobooth") -> None:
    py = resolve_python()
    entry = SRC_DIR / "main.py"
    if not entry.exists():
        raise SystemExit(f"Entry point not found: {entry}")

    if clean:
        for pattern in ("build", "dist"):
            for p in PROJECT_ROOT.glob(pattern):
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
        print("Cleaned PyInstaller build artifacts.")

    sep = ";" if sys.platform == "win32" else ":"
    cmd = [
        str(py), "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--windowed",                       # kiosk GUI: no console window
        "--name", name,
        "--paths", str(SRC_DIR),
        "--onefile" if onefile else "--onedir",
    ]
    for mod in HIDDEN_IMPORTS:
        cmd += ["--hidden-import", mod]
    # Bundle runtime data (config + assets) next to the executable.
    for data in ("config", "assets"):
        src = PROJECT_ROOT / data
        if src.exists():
            cmd += ["--add-data", f"{src}{sep}{data}"]
    cmd.append(str(entry))

    run(cmd)

    dist = PROJECT_ROOT / "dist"
    if not dist.exists():
        raise SystemExit("PyInstaller finished but 'dist/' was not created.")
    print(f"\nBuilt successfully -> {dist}")
    for item in sorted(dist.iterdir()):
        print("  *", item.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the Xinoobie kiosk app.")
    parser.add_argument("--clean", action="store_true", help="Clear PyInstaller cache first.")
    parser.add_argument("--onefile", action="store_true", default=False,
                        help="Build a single executable (default: one-folder bundle).")
    parser.add_argument("--name", default="XinoobiePhotobooth", help="Output name.")
    args = parser.parse_args()
    build(clean=args.clean, onefile=args.onefile, name=args.name)
