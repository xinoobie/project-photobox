"""
Non-destructive editing stack for the photo engine.

The editor sits between raw captures and the materialised print: it applies
a colour filter, then brightness / contrast / saturation / colour-temp
sliders, returning pixel-perfect PIL images the UI can paint straight away.
"""


from __future__ import annotations

import logging
from typing import Iterable

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from app_core.logging_config import get_logger

logger = get_logger("xinoobie.photo_engine.editor")


class PhotoEditor:
    """Apply filter + brightness/contrast/saturation/colour-temp to photos."""

    def __init__(self, ui_stage=None):
        self._ui_stage = ui_stage
        self._defaults = {
            "brightness": 1.0,
            "contrast": 1.0,
            "saturation": 1.0,
            "color_temp": 0,
        }

    # -- helpers -----------------------------------------------------------
    def apply_filter(self, img: Image.Image, name: str, intensity=None) -> Image.Image:
        import inspect
        from .filters import FILTER_REGISTRY

        fn = FILTER_REGISTRY.get(name)
        if fn is None:
            logger.warning("Filter %r unknown", name)
            return img
        if intensity is not None:
            try:
                if "intensity" in inspect.signature(fn).parameters:
                    return fn(img, intensity=float(intensity))
            except (ValueError, TypeError):
                pass
        return fn(img)

    @staticmethod
    def apply_edits(img: Image.Image, *, brightness=1.0, contrast=1.0, saturation=1.0, color_temp=0) -> Image.Image:
        img = ImageEnhance.Brightness(img).enhance(brightness)
        img = ImageEnhance.Contrast(img).enhance(contrast)
        img = ImageEnhance.Color(img).enhance(saturation)
        if color_temp != 0:
            img = _apply_color_temp(img, color_temp)
        return img

    @staticmethod
    def _apply_color_temp(img: Image.Image, temp: int) -> Image.Image:
        factor = 1.0 + (temp / 100.0) * 0.1
        r, g, b = img.split()
        r = r.point(lambda p: min(255, int(p * factor)))
        b = b.point(lambda p: max(0, int(p * (2 - factor))))
        return Image.merge("RGB", (r, g, b))

    # -- main entry points -------------------------------------------------
    def process(self, path: str, *, brightness=1.0, contrast=1.0, saturation=1.0, color_temp=0) -> str:
        """Run the non-destructive stack on a file, return the new path."""
        from .processor import PhotoProcessor

        proc = PhotoProcessor()
        return proc.process_photo(
            path,
            brightness=brightness,
            contrast=contrast,
            saturation=saturation,
            color_temp=color_temp,
        )

    def render_card(self, images: Iterable[Image.Image], *, layout="2x6", filter_name="Normal", edits=None, max_w=1920, overlays=None, filter_intensity=None) -> Image.Image:
        """
        Turn a list of photos into one composited card.

        1. normalise each photo,
        2. apply the selected filter,
        3. compose the chosen layout,
        4. apply sticker/text/logo overlays (non-destructive),
        5. drop a soft frame border (UI-layer responsibility).
        """
        from .layout_composer import LayoutComposer
        from .processor import PhotoProcessor

        edits = {**self._defaults, **(edits or {})}
        out = []
        for img in images:
            pil = img.convert("RGB")
            pil = self.apply_filter(pil, filter_name, intensity=filter_intensity)
            pil = self.apply_edits(pil, **edits)
            out.append(pil)
        composer = LayoutComposer()
        card = composer.compose(out, layout, max_w=max_w)
        if overlays:
            card = self.apply_overlays(card, overlays)
        return card

    def apply_overlays(self, img: Image.Image, overlays) -> Image.Image:
        """Apply sticker/text/logo overlays (see overlays.apply_overlays)."""
        from .overlays import apply_overlays
        return apply_overlays(img, overlays)
