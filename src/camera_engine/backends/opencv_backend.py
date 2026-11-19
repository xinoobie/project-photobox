"""OpenCV/UVC backend.

Covers, with one code path:
  * any USB webcam (built-in or external)
  * HDMI/SDI capture cards (so ANY camera with clean HDMI out works:
    Sony, Canon, Nikon, Fujifilm, Panasonic, camcorders, ...)
  * cameras exposing a "webcam mode" (Sony Imaging Edge Webcam, Canon EOS
    Webcam Utility, Nikon Webcam Utility, Fujifilm X Webcam, ...)

Stills are taken from the video stream, so their quality is limited to the
resolution the device delivers. Full-resolution stills from a DSLR/mirrorless
need a dedicated backend (gphoto2, digiCamControl, vendor SDK).
"""

from __future__ import annotations

import platform
import threading
import time
from typing import Iterable, Optional

import cv2
import numpy as np

from app_core.logging_config import get_logger
from ..base import Camera, CameraBackend, CameraCapabilities, wait_for_fresh_frame

logger = get_logger("xinoobie.camera_engine.opencv")

# Highest first. Negotiation walks down from the requested size.
RESOLUTION_LADDER = [(3840, 2160), (2560, 1440), (1920, 1080), (1280, 720), (800, 600), (640, 480)]

_BRANDS = ("Sony", "Canon", "Nikon", "Fujifilm", "Fuji", "Panasonic", "Logitech", "Elgato",
           "Razer", "Microsoft", "Insta360", "OBSBOT", "GoPro", "Blackmagic", "AVerMedia")


def _api_candidates() -> list[int]:
    system = platform.system()
    if system == "Windows":
        return [cv2.CAP_DSHOW, cv2.CAP_MSMF]
    if system == "Darwin":
        return [cv2.CAP_AVFOUNDATION]
    return [cv2.CAP_V4L2, cv2.CAP_ANY]


def _windows_device_names() -> list[str]:
    """Friendly DirectShow names via the optional `pygrabber` package (best effort)."""
    if platform.system() != "Windows":
        return []
    try:
        from pygrabber.dshow_graph import FilterGraph  # type: ignore
        return list(FilterGraph().get_input_devices())
    except Exception:
        return []


def _open_capture(index: int):
    """Try each OS API until one opens AND returns a frame. -> (cap, api) or None."""
    for api in _api_candidates():
        cap = cv2.VideoCapture(index, api)
        if cap.isOpened():
            ok, frame = cap.read()
            if ok and frame is not None:
                return cap, api
        cap.release()
    return None


class _FrameGrabber(threading.Thread):
    """Keeps the newest frame in memory so the UI never blocks on the driver."""

    LOST_AFTER_FAILURES = 30

    def __init__(self, cap: "cv2.VideoCapture") -> None:
        super().__init__(daemon=True, name="camera-grabber")
        self._cap = cap
        self._lock = threading.Lock()
        self._frame: Optional[np.ndarray] = None
        self._frame_id = 0
        self._stop_event = threading.Event()
        self.lost = False

    def run(self) -> None:
        failures = 0
        while not self._stop_event.is_set():
            ok, frame = self._cap.read()
            if ok and frame is not None:
                failures = 0
                with self._lock:
                    self._frame = frame
                    self._frame_id += 1
            else:
                failures += 1
                if failures >= self.LOST_AFTER_FAILURES:
                    self.lost = True  # device unplugged / driver died
                    return
                time.sleep(0.03)

    def latest(self) -> tuple[Optional[np.ndarray], int]:
        with self._lock:
            return self._frame, self._frame_id

    def stop(self) -> None:
        self._stop_event.set()
        self.join(timeout=2.0)


class OpenCVCamera(Camera):
    backend_name = "opencv"

    def __init__(self, index: int, display_name: str = "",
                 resolution: tuple[int, int] = (1920, 1080)) -> None:
        super().__init__(f"opencv:{index}", display_name or f"Kamera {index}")
        self.index = index
        self.requested_resolution = resolution
        self.actual_resolution: tuple[int, int] = (0, 0)
        self.capabilities = CameraCapabilities(autofocus_control=True)  # best effort
        self._cap: Optional["cv2.VideoCapture"] = None
        self._grabber: Optional[_FrameGrabber] = None

    # ---- lifecycle -------------------------------------------------------
    def connect(self) -> bool:
        if self.is_connected():
            return True
        if self._cap is not None or self._grabber is not None:
            self.disconnect()  # stale handle from a lost device: release before reopening
        opened = _open_capture(self.index)
        if opened is None:
            logger.warning("Cannot open %s", self.device_id)
            return False
        cap, api = opened
        self._cap = cap
        self.actual_resolution = self._negotiate_resolution(cap)
        self._grabber = _FrameGrabber(cap)
        self._grabber.start()
        # wait for first frame from the thread
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and self._grabber.latest()[0] is None:
            time.sleep(0.01)
        ok = self._grabber.latest()[0] is not None
        logger.info("Connected %s (api=%s) at %dx%d", self.device_id, api, *self.actual_resolution)
        if not ok:
            self.disconnect()
        return ok

    def _negotiate_resolution(self, cap: "cv2.VideoCapture") -> tuple[int, int]:
        """Pick the largest resolution <= requested that the device really delivers."""
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))  # needed for HD on many USB cams
        want_w, want_h = self.requested_resolution
        for w, h in RESOLUTION_LADDER:
            if w > want_w or h > want_h:
                continue
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
            frame = None
            for _ in range(3):  # some drivers apply the new size only after a frame
                ok, f = cap.read()
                if ok and f is not None:
                    frame = f
            if frame is not None and frame.shape[1] == w and frame.shape[0] == h:
                return w, h
        ok, f = cap.read()
        return (f.shape[1], f.shape[0]) if ok and f is not None else (0, 0)

    def disconnect(self) -> bool:
        self._preview_running = False
        if self._grabber is not None:
            self._grabber.stop()
            self._grabber = None
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        return True

    def is_connected(self) -> bool:
        g = self._grabber
        return bool(g is not None and g.is_alive() and not g.lost)

    # ---- frames ----------------------------------------------------------
    def read_frame(self) -> Optional[np.ndarray]:
        return self._grabber.latest()[0] if self._grabber else None

    def frame_id(self) -> int:
        return self._grabber.latest()[1] if self._grabber else 0

    def grab_still_frame(self) -> Optional[np.ndarray]:
        return wait_for_fresh_frame(self)

    # ---- controls (driver dependent, so best effort) ---------------------
    def set_auto_focus(self, enabled: bool) -> bool:
        if self._cap is None:
            return False
        return bool(self._cap.set(cv2.CAP_PROP_AUTOFOCUS, 1.0 if enabled else 0.0))


class OpenCVBackend(CameraBackend):
    name = "opencv"

    def __init__(self, max_devices: int = 6, resolution: tuple[int, int] = (1920, 1080)) -> None:
        self.max_devices = max_devices
        self.resolution = resolution

    def discover(self, busy_ids: Iterable[str] = ()) -> list[Camera]:
        busy = set(busy_ids)
        names = _windows_device_names()
        found: list[Camera] = []
        misses = 0
        for index in range(self.max_devices):
            device_id = f"opencv:{index}"
            if device_id in busy:
                misses = 0
                continue
            opened = _open_capture(index)
            if opened is None:
                misses += 1
                if misses >= 3:
                    break
                continue
            opened[0].release()
            misses = 0
            name = names[index] if index < len(names) else f"Kamera {index}"
            found.append(OpenCVCamera(index, name, self.resolution))
        return found
