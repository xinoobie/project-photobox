"""
Photo processor: load, resize, normalise and finalise a single photo.

Responsible for the mechanical part of the chain:
``disk -> RGB -> optionally-resize -> edits -> disk``. Everything here is a
pure transform of the pixel data, so the editor and the UI can rely on it.
"""


from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from PIL import Image, ImageEnhance

from app_core.config import Config
from app_core.logging_config import get_logger
from app_core.utils import ensure_dir

config = Config.instance()
logger = get_logger("xinoobie.photo_engine.processor")


class PhotoProcessor:
    """Load + normalise + apply non-destructive edits to a single photo."""

    MAX_WIDTH = 1920  # cap on still dimensions

    def load(self, path: str | Path) -> Image.Image:
        return Image.open(Path(path)).convert("RGB")

    def resize(self, img: Image.Image, max_w: int = MAX_WIDTH) -> Image.Image:
        if img.width <= max_w:
            return img
        new_h = int(img.height * max_w / img.width)
        return img.resize((max_w, new_h), Image.LANCZOS)

    def apply_edits(self, img: Image.Image, *, brightness=1.0, contrast=1.0, saturation=1.0, color_temp=0) -> Image.Image:
        img = ImageEnhance.Brightness(img).enhance(brightness)
        img = ImageEnhance.Contrast(img).enhance(contrast)
        img = ImageEnhance.Color(img).enhance(saturation)
        if color_temp != 0:
            img = self._apply_color_temp(img, color_temp)
        return img

    @staticmethod
    def _apply_color_temp(img: Image.Image, temp: int) -> Image.Image:
        factor = 1.0 + (temp / 100.0) * 0.1
        r, g, b = img.split()
        r = r.point(lambda p: min(255, int(p * factor)))
        b = b.point(lambda p: max(0, int(p * (2 - factor))))
        return Image.merge("RGB", (r, g, b))

    def process_photo(self, path: str | Path, *, brightness=1.0, contrast=1.0, saturation=1.0, color_temp=0) -> str:
        img = self.load(path)
        img = self.resize(img)
        img = self.apply_edits(img, brightness=brightness, contrast=contrast, saturation=saturation, color_temp=color_temp)
        out = Path(path).with_name(Path(path).stem + "_processed" + Path(path).suffix)
        ensure_dir(out.parent)
        img.save(out, "PNG", quality=95)
        logger.info("Processed photo saved: %s", out)
        return str(out)
