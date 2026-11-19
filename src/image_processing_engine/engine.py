"""
Photo Engine - image capture, processing, and rendering.

Phase 3 stack: captures arrive from the camera (Phase 2), then flow through
the dedicated modules below - process, edit, compose layout - into a single
PIL card the UI can paint.

This module is a thin orchestrator kept for backwards compatibility; the
real behaviour lives in processor / editor / filters / layout_composer.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

from PIL import Image

from app_core.config import Config
from app_core.logging_config import get_logger
from app_core.utils import ensure_dir

from .editor import PhotoEditor
from .filters import FILTER_REGISTRY
from .layout_composer import LayoutComposer
from .processor import PhotoProcessor

config = Config.instance()
logger = get_logger("xinoobie.photo_engine")


class PhotoEngine:
    """Orchestrator over the Phase 3 engine modules."""

    def __init__(self):
        self._processor = PhotoProcessor()
        self._editor = PhotoEditor()
        self._composer = LayoutComposer()

    # -- filter / layout -------------------------------------------------
    def apply_filter(self, img: Image.Image, name: str) -> Image.Image:
        return self._editor.apply_filter(img, name)

    def apply_layout(self, images: list[Image.Image], layout: str) -> Image.Image:
        return self._composer.compose(images, layout)

    # -- frame -----------------------------------------------------------
    def render_with_frame(self, img: Image.Image, frame_name: str) -> Image.Image:
        # Frame compositing is a UI-layer responsibility (frame PNG on disk).
        return img

    # -- capture ----------------------------------------------------------
    def capture_from_camera(self, camera) -> Optional[str]:
        try:
            path = camera.capture()
            if path and os.path.exists(path):
                logger.info("Camera capture: %s", path)
                return path
            return None
        except Exception as exc:
            logger.error("Camera capture failed: %s", exc)
            return None

    # -- edits ------------------------------------------------------------
    def process_photo(self, path: str, **edits) -> str:
        return self._processor.process_photo(path, **edits)

    @property
    def editor(self) -> PhotoEditor:
        return self._editor

    @property
    def processor(self) -> PhotoProcessor:
        return self._processor
