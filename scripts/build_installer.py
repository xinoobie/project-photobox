"""Build script — create a Windows installer (NSIS) for the kiosk app.

Requires NSIS (``makensis.exe``) and a prior PyInstaller build
(``scripts/build_app.py``). Packages the one-folder bundle
``dist/XinoobiePhotobooth/`` into ``dist/XinoobiePhotobooth-Setup-<version>.exe``.

Run from the project root:

    python scripts/build_installer.py [--version 1.0.0] [--name XinoobiePhotobooth]

If NSIS is not installed the script still validates the bundle and reports how
to install NSIS (``winget install NSIS.NSIS``), leaving ``scripts/installer.nsi``
ready to compile.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIST = PROJECT_ROOT / "dist"
NSI_SCRIPT = PROJECT_ROOT / "scripts" / "installer.nsi"


def nsis_path() -> str | None:
    """Locate ``makensis.exe``; return None if NSIS is not installed."""
    candidates = [
        os.environ.get("NSIS"),
        r"C:\Program Files (x86)\NSIS",
        r"C:\Program Files\NSIS",
    ]
    for c in candidates:
        if c and Path(c).is_dir():
            exe = Path(c) / "makensis.exe"
            if exe.exists():
                return str(exe)
    # Fall back to PATH.
    from shutil import which
    return which("makensis")


def find_bundle(name: str) -> Path:
    """Return the one-folder bundle directory produced by build_app.py."""
    bundle = DIST / name
    if bundle.is_dir() and (bundle / f"{name}.exe").exists():
        return bundle
    raise SystemExit(
        f"No built bundle found at {bundle}. Run scripts/build_app.py first."
    )


def build_installer(*, name: str = "XinoobiePhotobooth", version: str = "1.0.0") -> None:
    bundle = find_bundle(name)
    print(f"Bundle: {bundle}")
    if not NSI_SCRIPT.exists():
        raise SystemExit(f"NSIS script missing: {NSI_SCRIPT}")

    makensis = nsis_path()
    if makensis is None:
        print("\nNSIS (makensis.exe) is not installed.")
        print("Install it with:  winget install NSIS.NSIS")
        print(f"The installer script is ready: {NSI_SCRIPT}")
        print(f"After installing NSIS, re-run this script to produce "
              f"{DIST / (name + '-Setup-' + version + '.exe')}")
        raise SystemExit(2)

    cmd = [
        makensis,
        f"/DAPP_NAME={name}",
        f"/DAPP_VERSION={version}",
        f"/DBUNDLE_DIR={DIST}",
        str(NSI_SCRIPT),
    ]
    print(f"$ {' '.join(cmd)}", flush=True)
    result = subprocess.run(cmd, cwd=PROJECT_ROOT, text=True, capture_output=True)
    if result.stdout:
        print(result.stdout)
    if result.stderr:
        print(result.stderr, file=sys.stderr)
    if result.returncode != 0:
        raise SystemExit(f"makensis failed with exit code {result.returncode}")

    setup = DIST / f"{name}-Setup-{version}.exe"
    if setup.exists():
        print(f"\nInstaller built: {setup} ({setup.stat().st_size / 1e6:.1f} MB)")
    else:
        print("\nmakensis finished; check output above for the installer path.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the Windows NSIS installer.")
    parser.add_argument("--name", default="XinoobiePhotobooth")
    parser.add_argument("--version", default="1.0.0")
    args = parser.parse_args()
    build_installer(name=args.name, version=args.version)
