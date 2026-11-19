"""Core types for the universal camera layer.

Every camera source (USB webcam, HDMI capture card, a DSLR/mirrorless in
"webcam mode", a vendor SDK, a mock) implements :class:`Camera`. The rest of
the app only talks to :class:`camera_engine.manager.CameraManager`, so adding a
new brand later means adding a backend, never touching the UI.
"""

from __future__ import annotations

import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional

import cv2
import numpy as np

from app_core.logging_config import get_logger

logger = get_logger("xinoobie.camera_engine")


class CameraError(RuntimeError):
    """Raised for unrecoverable camera problems."""


@dataclass
class CameraCapabilities:
    """What a camera can really do. The UI should check this, not assume."""

    live_preview: bool = True
    still_capture: bool = True
    # True only when a still is better than a preview frame (DSLR/SDK backends).
    full_resolution_still: bool = False
    autofocus_control: bool = False
    exposure_control: bool = False
    iso_control: bool = False
    shutter_control: bool = False
    exposure_compensation: bool = False

    def as_list(self) -> list[str]:
        return [name for name, value in self.__dict__.items() if value]


@dataclass
class CameraInfo:
    """Description of a camera. Field order kept compatible with Phase 1."""

    device_id: str
    manufacturer: str = "Unknown"
    model: str = "Unknown"
    resolution_width: int = 0
    resolution_height: int = 0
    supported_features: list[str] = field(default_factory=list)
    connected: bool = False
    backend: str = "unknown"
    display_name: str = ""

    @property
    def label(self) -> str:
        return self.display_name or self.model or self.device_id


class Camera(ABC):
    """Base class for all camera devices."""

    backend_name = "base"

    def __init__(self, device_id: str, display_name: str = "") -> None:
        self.device_id = device_id
        self.display_name = display_name or device_id
        self.capabilities = CameraCapabilities()
        self._preview_running = False

    # ---- lifecycle -------------------------------------------------------
    @abstractmethod
    def connect(self) -> bool:
        """Open the device. Return True on success."""

    @abstractmethod
    def disconnect(self) -> bool:
        """Release the device."""

    @abstractmethod
    def is_connected(self) -> bool:
        """True while the device is open and delivering frames."""

    # ---- frames ----------------------------------------------------------
    @abstractmethod
    def read_frame(self) -> Optional[np.ndarray]:
        """Return the most recent preview frame (BGR ndarray) or None."""

    def frame_id(self) -> int:
        """Monotonic counter that changes whenever a new frame arrives."""
        return 0

    def start_preview(self) -> bool:
        if not self.is_connected():
            return False
        self._preview_running = True
        return True

    def stop_preview(self) -> bool:
        self._preview_running = False
        return True

    # ---- still capture ---------------------------------------------------
    def grab_still_frame(self) -> Optional[np.ndarray]:
        """Frame used for a still. Backends override to get a fresher/better one."""
        return self.read_frame()

    def capture(self, save_dir: Optional[Path] = None, prefix: str = "capture") -> Optional[str]:
        """Take a photo, save it as JPEG, return the file path (or None)."""
        frame = self.grab_still_frame()
        if frame is None:
            logger.warning("Capture failed on %s: no frame", self.device_id)
            return None
        directory = Path(save_dir) if save_dir else _default_capture_dir()
        return save_frame_jpeg(frame, directory, prefix)

    # ---- controls (best effort; default = unsupported) -------------------
    def set_auto_focus(self, enabled: bool) -> bool:
        return False

    def set_iso(self, iso: int) -> bool:
        return False

    def set_shutter_speed(self, speed: float) -> bool:
        return False

    def set_exposure_compensation(self, ev: int) -> bool:
        return False

    # ---- info ------------------------------------------------------------
    def get_info(self) -> CameraInfo:
        frame = self.read_frame() if self.is_connected() else None
        h, w = (frame.shape[:2] if frame is not None else (0, 0))
        return CameraInfo(
            device_id=self.device_id,
            model=self.display_name,
            display_name=self.display_name,
            resolution_width=w,
            resolution_height=h,
            supported_features=self.capabilities.as_list(),
            connected=self.is_connected(),
            backend=self.backend_name,
        )

    def get_status(self) -> dict:
        return {
            "device_id": self.device_id,
            "connected": self.is_connected(),
            "preview": self._preview_running,
            "capabilities": self.capabilities.as_list(),
        }


class CameraBackend(ABC):
    """A source of cameras (OpenCV/UVC, gphoto2, a vendor SDK, ...)."""

    name = "backend"

    def is_available(self) -> bool:
        return True

    @abstractmethod
    def discover(self, busy_ids: Iterable[str] = ()) -> list[Camera]:
        """Find cameras. Skip ids in ``busy_ids`` (already open by us)."""


# ---------------------------------------------------------------------------
def _default_capture_dir() -> Path:
    from app_core.config import Config

    return Path(Config.instance().data_dir) / "capture"


def save_frame_jpeg(frame: np.ndarray, directory: Path, prefix: str = "capture",
                    quality: int = 95) -> Optional[str]:
    """Encode + write atomically. Uses imencode so non-ASCII Windows paths work."""
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    if not ok:
        logger.error("JPEG encode failed")
        return None
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    final = directory / f"{prefix}_{stamp}.jpg"
    tmp = final.with_suffix(".jpg.tmp")
    tmp.write_bytes(buf.tobytes())
    os.replace(tmp, final)
    logger.info("Photo saved: %s (%dx%d)", final, frame.shape[1], frame.shape[0])
    return str(final)


def wait_for_fresh_frame(camera: Camera, min_new_frames: int = 2,
                         timeout: float = 2.0) -> Optional[np.ndarray]:
    """Wait until ``min_new_frames`` newer frames arrived, so a still is not a stale buffer."""
    start = camera.frame_id()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if camera.frame_id() >= start + min_new_frames:
            break
        time.sleep(0.01)
    return camera.read_frame()
