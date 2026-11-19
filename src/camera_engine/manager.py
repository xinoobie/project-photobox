"""Camera manager: discovery, selection, reconnect, fallback.

The UI talks only to this class. Which hardware is behind it (webcam, capture
card, DSLR via a future backend, mock) is decided by the registered backends.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

from app_core.logging_config import get_logger
from .base import Camera, CameraBackend, CameraInfo
from .backends import MockBackend, MockCamera, OpenCVBackend

logger = get_logger("xinoobie.camera_engine")


class CameraManager:
    """Manages camera devices from any number of backends."""

    def __init__(self, backends: Optional[Iterable[CameraBackend]] = None,
                 settings: Optional[dict] = None) -> None:
        self._lock = threading.RLock()
        self._cameras: dict[str, Camera] = {}
        self._discovered_ids: set[str] = set()   # only these may be pruned on rescan
        self._active_camera: Optional[Camera] = None
        self.settings = settings or {}
        self._backends: list[CameraBackend] = list(backends) if backends is not None else []

    # ---- backends --------------------------------------------------------
    def register_backend(self, backend: CameraBackend) -> None:
        if backend.is_available():
            self._backends.append(backend)
            logger.info("Camera backend registered: %s", backend.name)
        else:
            logger.warning("Camera backend not available: %s", backend.name)

    # ---- registry (Phase 1 API, unchanged) --------------------------------
    def register(self, camera: Camera, device_id: Optional[str] = None) -> None:
        with self._lock:
            self._cameras[device_id or camera.device_id] = camera
        logger.info("Camera registered: %s (id=%s)", type(camera).__name__, device_id or camera.device_id)

    def deregister(self, device_id: str) -> None:
        with self._lock:
            cam = self._cameras.pop(device_id, None)
            self._discovered_ids.discard(device_id)
            if cam is not None and cam is self._active_camera:
                self._active_camera = None
        if cam is not None:
            logger.info("Camera deregistered: %s", device_id)

    def set_active(self, device_id: str) -> bool:
        with self._lock:
            if device_id not in self._cameras:
                logger.warning("Camera not found: %s", device_id)
                return False
            self._active_camera = self._cameras[device_id]
        logger.info("Active camera set: %s", device_id)
        return True

    def get_active(self) -> Optional[Camera]:
        return self._active_camera

    # ---- discovery -------------------------------------------------------
    def discover(self) -> list[CameraInfo]:
        """(Re)scan all backends. Cameras already open are left alone."""
        with self._lock:
            busy = {cid for cid, cam in self._cameras.items() if cam.is_connected()}
        found: dict[str, Camera] = {}
        for backend in self._backends:
            try:
                for cam in backend.discover(busy_ids=busy):
                    found[cam.device_id] = cam
            except Exception:
                logger.exception("Discovery failed in backend %s", backend.name)
        with self._lock:
            for cid in list(self._discovered_ids):
                if cid not in found and cid not in busy:
                    self._cameras.pop(cid, None)
                    self._discovered_ids.discard(cid)
            for cid, cam in found.items():
                if cid not in self._cameras:
                    self._cameras[cid] = cam
                    self._discovered_ids.add(cid)
        infos = self.list_cameras()
        logger.info("Discovery found %d camera(s): %s", len(infos), [i.device_id for i in infos])
        return infos

    def list_cameras(self) -> list[CameraInfo]:
        with self._lock:
            cams = list(self._cameras.values())
        return [cam.get_info() for cam in cams]

    # ---- connect ---------------------------------------------------------
    def connect(self, device_id: Optional[str] = None) -> bool:
        """Connect a camera by ID and make it active."""
        if device_id is None or not self.set_active(device_id):
            return False
        cam = self._active_camera
        return bool(cam and cam.connect())

    def connect_best(self, preferred: Optional[str] = None,
                     allow_mock: bool = False) -> Optional[CameraInfo]:
        """Connect the preferred camera, else the first one that works.

        ``allow_mock`` must stay False in production: a kiosk must never hand
        customers fake photos because a cable came loose.
        """
        if not self._cameras:
            self.discover()
        order: list[str] = []
        if preferred and preferred != "default" and preferred in self._cameras:
            order.append(preferred)
        with self._lock:
            order += [cid for cid in self._cameras if cid not in order and not cid.startswith("mock:")]
        for cid in order:
            if self.connect(cid):
                cam = self._cameras[cid]
                cam.start_preview()
                return cam.get_info()
        if allow_mock:
            mock = MockCamera()
            self.register(mock)
            if self.connect(mock.device_id):
                mock.start_preview()
                logger.warning("No real camera available: using MOCK camera")
                return mock.get_info()
        logger.error("No camera could be connected")
        return None

    def disconnect(self, device_id: Optional[str] = None) -> bool:
        cam = self._cameras.get(device_id) if device_id else self._active_camera
        return bool(cam and cam.disconnect())

    def shutdown(self) -> None:
        """Release every device. Call on app exit."""
        with self._lock:
            cams = list(self._cameras.values())
        for cam in cams:
            try:
                cam.disconnect()
            except Exception:
                logger.exception("Error disconnecting %s", cam.device_id)

    def is_camera_connected(self, device_id: Optional[str] = None) -> bool:
        cam = self._cameras.get(device_id) if device_id else self._active_camera
        return bool(cam and cam.is_connected())

    def reconnect_active(self) -> bool:
        """Try once to bring a lost active camera back."""
        cam = self._active_camera
        if cam is None:
            return False
        cam.disconnect()
        ok = cam.connect()
        if ok:
            cam.start_preview()
        logger.info("Reconnect %s: %s", cam.device_id, ok)
        return ok

    # ---- preview / capture -----------------------------------------------
    def start_preview(self, device_id: Optional[str] = None) -> bool:
        if device_id is not None and not self.set_active(device_id):
            return False
        if self._active_camera is None:
            logger.warning("No active camera set")
            return False
        return self._active_camera.start_preview()

    def stop_preview(self, device_id: Optional[str] = None) -> bool:
        cam = self._cameras.get(device_id) if device_id else self._active_camera
        return bool(cam and cam.stop_preview())

    def read_frame(self) -> Optional[np.ndarray]:
        cam = self._active_camera
        return cam.read_frame() if cam else None

    def frame_id(self) -> int:
        cam = self._active_camera
        return cam.frame_id() if cam else 0

    def capture(self, save_dir: Optional[Path] = None, prefix: str = "capture") -> Optional[str]:
        """Capture a photo on the active camera. Retries once after a reconnect."""
        if self._active_camera is None:
            logger.warning("No active camera set")
            return None
        path = self._active_camera.capture(save_dir, prefix)
        if path is None and not self._active_camera.is_connected() and self.reconnect_active():
            path = self._active_camera.capture(save_dir, prefix)
        return path


# ---------------------------------------------------------------------------
_manager: Optional[CameraManager] = None
_manager_lock = threading.Lock()


def get_camera_manager() -> CameraManager:
    """Shared manager, so every screen uses the same open device."""
    global _manager
    with _manager_lock:
        if _manager is None:
            from app_core.config import Config

            settings = Config.instance().camera_settings
            res = settings.get("resolution", {})
            resolution = (int(res.get("width", 1920)), int(res.get("height", 1080)))
            _manager = CameraManager(settings=settings)
            _manager.register_backend(OpenCVBackend(
                max_devices=int(settings.get("max_probe_devices", 6)), resolution=resolution))
        return _manager
