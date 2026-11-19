"""Camera configuration profiles (ISO, shutter, ...). Only applied where supported."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app_core.logging_config import get_logger

logger = get_logger("xinoobie.camera_engine")


@dataclass
class CameraProfile:
    """Camera configuration profile."""
    name: str
    iso: int = 100
    shutter_speed: float = 1 / 125
    aperture: str = "f/5.6"
    white_balance: str = "auto"
    exposure_compensation: int = 0
    auto_focus: bool = True


class CameraProfileManager:
    """Manage camera configuration profiles."""

    def __init__(self) -> None:
        self._profiles: dict[str, CameraProfile] = {}
        self._default_profile = "default"

    def add_profile(self, profile: CameraProfile) -> None:
        self._profiles[profile.name] = profile
        logger.info("Camera profile added: %s", profile.name)

    def remove_profile(self, name: str) -> None:
        if name in self._profiles:
            del self._profiles[name]
            logger.info("Camera profile removed: %s", name)

    def get_profile(self, name: str) -> Optional[CameraProfile]:
        return self._profiles.get(name)

    def set_default(self, name: str) -> None:
        if name in self._profiles:
            self._default_profile = name
            logger.info("Default camera profile set: %s", name)
