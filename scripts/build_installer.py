"""Build script — create a Windows installer (NSIS) for the kiosk app.

Requires NSIS (Nullsoft Scriptable Install System) installed and on ``PATH``,
plus the built executable (``dist/XinoobiePhotobooth.exe``).

Run from the project root:

    python scripts/build_installer.py [--arch x86|amd64] [--prefix "Xinoobie Photobooth"]

Output: ``dist/XinoobiePhotobooth-Setup-<version>.exe`` (or -Portable.exe).
"""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIST = PROJECT_ROOT / "dist"
VERTION_FILE = PROJECT_ROOT / "src" / "app_core" / "config.py"

# NSIS defaults
NSIS_DEFAULT = r"C:\Program Files\NSIS"
CMAKE_DEFAULT = r"C:\Program Files\CMake\bin"


def read_version() -> str:
    """Best-effort project version string."""
    # Full version is loaded lazily from version info in setup.py / git tags.
    try:
        return os.environ.get("XINOBIE_VERSION", "1.0.0")
    except Exception:
        return "1.0.0"


def nsis_path() -> str:
    """Locate the NSIS ``makensis.exe``."""
    candidates = [
        os.environ.get("NSIS"),
        os.environ.get("ProgramFiles(x86)"),
        os.environ.get("ProgramW6432"),
        "C:\\Program Files (x86)\\NSIS",
        "C:\\Program Files\\NSIS",
    ]
    for c in candidates:
        if c and os.path.isdir(c):
            exe = Path(c) / "makensis.exe"
            if exe.exists():
                return str(exe)
    return "makensis"  # fall back to PATH


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    print(f"$ {' '.join(cmd)}")
    result = subprocess.run(cmd, text=True, capture_output=True)
    if result.stdout:
        print(result.stdout)
    if result.stderr:
        print(result.stderr, file=sys.stderr)
    if check and result.returncode != 0:
        raise SystemExit(f"Command failed with exit code {result.returncode}")
    return result


def build_installer(
    arch: str = "amd64",
    name: str = "XinoobiePhotobooth",
    version: str = "1.0.0",
    onefile: bool = True,
) -> None:
    if not DIST.exists():
        raise SystemExit("No built executable found in dist/. Run build_app.py first.")

    # Choose output filename.
    exe = next(DIST.glob("*.exe"), None)
    if exe is None:
        raise SystemExit("No EXE found under dist/.")
    exe_name = exe.name

    # NSIS script lives next to this file.
    installer_script = PROJECT_ROOT / "scripts" / "installer.nsi"

    # Determine target directory hint from arch.
    if arch == "x86":
        sys_prefix = "x86"
    else:
        sys_prefix = "x64"

    cmd = [
        nsis_path(),
        str(installer_script),
        f"INSTDIR={DIST}",
        f"APP_NAME={name}",
        f"APP_VERSION={version}",
        f"EXE={exe_name}",
        f"ARCH={sys_prefix}",
    ]
    run(cmd)
    print("\nInstaller built in dist/ (see makensis output above).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the Windows NSIS installer.")
    parser.add_argument("--arch", choices=["x86", "amd64"], default="amd64")
    parser.add_argument("--name", default="XinoobiePhotobooth")
    parser.add_argument("--version", default="1.0.0")
    args = parser.parse_args()
    build_installer(arch=args.arch, name=args.name, version=args.version)
