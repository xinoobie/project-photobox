"""
Layout composer for the photo engine.

Composes a list of photos into a named layout (strip / grid / single) on a
shared canvas. Kept dependency-light: only PIL.
"""


from __future__ import annotations

import logging
from typing import Optional

from PIL import Image, ImageDraw

from app_core.logging_config import get_logger

from layout_engine import LayoutManager

logger = get_logger("xinoobie.photo_engine.layout_composer")


class LayoutComposer:
    """Compose photos into a named layout on a shared canvas."""

    def __init__(self, manager: LayoutManager | None = None):
        self._manager = manager or LayoutManager()

    def compose(self, images: list[Image.Image], layout_id: str, *, max_w: int = 1920) -> Image.Image:
        """
        Arrange ``images`` into ``layout_id`` and return a single PIL image.

        Layout Manager is shared so the editor, the UI and tests all land on
        the same composition logic.
        """
        layout = self._manager.get_by_id(layout_id)
        if layout is None or not images:
            logger.warning("Layout %r unknown, returning empty canvas", layout_id)
            return Image.new("RGB", (max_w, int(max_w * 0.5625)), (20, 29, 42))

        # Fit each cell to the layout's cell size (or a scaled-down version).
        cell_w = layout.cell_width
        cell_h = layout.cell_height
        scale = min(1.0, max_w / max(cell_w * layout.cols, 1))
        cell_w = int(cell_w * scale)
        cell_h = int(cell_h * scale)

        canvas_w = layout.cols * cell_w
        canvas_h = layout.rows * cell_h
        result = Image.new("RGB", (canvas_w, canvas_h), (20, 29, 42))
        draw = ImageDraw.Draw(result)

        for idx, img in enumerate(images):
            if idx >= layout.cols * layout.rows:
                break
            col = idx % layout.cols
            row = idx // layout.cols
            x = col * cell_w
            y = row * cell_h

            src = img.copy()
            src.thumbnail((cell_w, cell_h), Image.LANCZOS)
            # centre-align within the cell
            left = x + (cell_w - src.width) // 2
            top = y + (cell_h - src.height) // 2
            result.paste(src, (left, top))
            draw = ImageDraw.Draw(result)

        logger.info("Composed %d photos via layout %s (canvas %dx%d)", len(images), layout_id, canvas_w, canvas_h)
        return result
