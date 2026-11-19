"""Mock camera: synthetic frames, for development and tests without hardware."""

from __future__ import annotations

import time
from typing import Iterable, Optional

import cv2
import numpy as np

from app_core.logging_config import get_logger
from ..base import Camera, CameraBackend, CameraCapabilities

logger = get_logger("xinoobie.camera_engine.mock")


class MockCamera(Camera):
    backend_name = "mock"

    def __init__(self, device_id: str = "mock:0", width: int = 1280, height: int = 720) -> None:
        super().__init__(device_id, "Mock Camera")
        self.width, self.height = width, height
        self.capabilities = CameraCapabilities(
            full_resolution_still=True, autofocus_control=True, exposure_control=True,
            iso_control=True, shutter_control=True, exposure_compensation=True,
        )
        self._connected = False
        self._counter = 0
        self._t0 = 0.0
        self.settings: dict = {}

    def connect(self) -> bool:
        self._connected = True
        self._t0 = time.monotonic()
        logger.info("Mock camera connected")
        return True

    def disconnect(self) -> bool:
        self._connected = False
        self._preview_running = False
        return True

    def is_connected(self) -> bool:
        return self._connected

    def read_frame(self) -> Optional[np.ndarray]:
        if not self._connected:
            return None
        t = time.monotonic() - self._t0
        h, w = self.height, self.width
        x = np.linspace(0, 1, w, dtype=np.float32)[None, :]
        y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
        frame = np.empty((h, w, 3), dtype=np.uint8)
        frame[..., 0] = (60 + 90 * x) .astype(np.uint8)          # B
        frame[..., 1] = (40 + 60 * y).astype(np.uint8)           # G
        frame[..., 2] = (70 + 40 * (1 - x)).astype(np.uint8)     # R
        cx = int(w * (0.5 + 0.35 * np.sin(t * 1.5)))
        cv2.circle(frame, (cx, h // 2), h // 6, (255, 255, 255), -1)
        cv2.putText(frame, "MOCK CAMERA", (40, 80), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (255, 255, 255), 3)
        cv2.putText(frame, f"frame {self.frame_id()}", (40, 140), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (230, 230, 230), 2)
        return frame

    def frame_id(self) -> int:
        """Simulates a 30 fps stream so FPS probes and freshness checks behave like real hardware."""
        return int((time.monotonic() - self._t0) * 30) if self._connected else 0

    def capture(self, save_dir=None, prefix: str = "capture") -> Optional[str]:
        self._counter += 1
        return super().capture(save_dir, prefix)

    def set_auto_focus(self, enabled: bool) -> bool:
        self.settings["auto_focus"] = enabled
        return True

    def set_iso(self, iso: int) -> bool:
        self.settings["iso"] = iso
        return True

    def set_shutter_speed(self, speed: float) -> bool:
        self.settings["shutter_speed"] = speed
        return True

    def set_exposure_compensation(self, ev: int) -> bool:
        self.settings["exposure_compensation"] = ev
        return True

    def get_status(self) -> dict:
        status = super().get_status()
        status.update(capture_count=self._counter, settings=dict(self.settings))
        return status


class MockBackend(CameraBackend):
    name = "mock"

    def discover(self, busy_ids: Iterable[str] = ()) -> list[Camera]:
        return [] if "mock:0" in set(busy_ids) else [MockCamera()]
