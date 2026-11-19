"""Check which cameras the app can see, and whether they really work.

Run this on the booth PC with the camera plugged in:

    python scripts/camera_probe.py                 # list cameras, test each one
    python scripts/camera_probe.py --capture       # also save a test photo from each
    python scripts/camera_probe.py --mock          # include the mock camera

It prints the resolution each camera really delivers and its measured FPS, so you
can tell a real 1080p feed from a 640x480 fallback before an event.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from camera_engine import CameraManager, MockBackend, OpenCVBackend  # noqa: E402


def measure_fps(cam, seconds: float = 2.0) -> float:
    start_id, t0 = cam.frame_id(), time.monotonic()
    time.sleep(seconds)
    return (cam.frame_id() - start_id) / (time.monotonic() - t0)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--capture", action="store_true", help="save one test photo per camera")
    ap.add_argument("--mock", action="store_true", help="include the mock camera")
    ap.add_argument("--max-width", type=int, default=1920)
    ap.add_argument("--max-height", type=int, default=1080)
    ap.add_argument("--out", default="probe_output", help="folder for test photos")
    args = ap.parse_args()

    backends = [OpenCVBackend(resolution=(args.max_width, args.max_height))]
    if args.mock:
        backends.append(MockBackend())
    mgr = CameraManager(backends)

    print("Scanning cameras...")
    infos = mgr.discover()
    if not infos:
        print("No cameras found. Check the cable/driver, close other apps using the camera,")
        print("and for DSLR/mirrorless: enable its webcam mode or use an HDMI capture card.")
        return 1

    failures = 0
    for info in infos:
        print(f"\n[{info.device_id}] {info.label} (backend: {info.backend})")
        if not mgr.connect(info.device_id):
            print("  FAILED to connect (in use by another app?)")
            failures += 1
            continue
        cam = mgr.get_active()
        cam.start_preview()
        time.sleep(0.3)
        frame = cam.read_frame()
        if frame is not None:
            print(f"  resolution : {frame.shape[1]}x{frame.shape[0]}")
        print(f"  fps        : {measure_fps(cam):.1f}")
        print(f"  features   : {', '.join(cam.capabilities.as_list()) or '-'}")
        if args.capture:
            path = cam.capture(Path(args.out), prefix=info.device_id.replace(":", "_"))
            print(f"  test photo : {path}")
        cam.disconnect()
    mgr.shutdown()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
