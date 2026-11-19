"""
Photo Engine - image processing, editing and layout composition.

Phase 3 stack: captures arrive from the camera (Phase 2), then flow through
the dedicated modules below - process, edit, compose layout - into a single
PIL card the UI can paint.
"""

from .editor import PhotoEditor
from .engine import PhotoEngine  # thin orchestrator, kept for backwards compat
from .filters import (
    FILTER_REGISTRY,
    black_white,
    cool,
    film,
    identity,
    soft,
    warm,
)
from .layout_composer import LayoutComposer
from .processor import PhotoProcessor
from .beauty import soft_flash_beauty, soft_flash_beauty_np
from .overlays import (
    StickerLibrary,
    apply_sticker,
    apply_text,
    apply_logo,
    apply_overlays,
)

__all__ = [
    "identity", "warm", "black_white", "film", "cool", "soft",
    "FILTER_REGISTRY",
    "PhotoProcessor",
    "PhotoEditor",
    "LayoutComposer",
    "soft_flash_beauty",
    "soft_flash_beauty_np",
    "StickerLibrary",
    "apply_sticker",
    "apply_text",
    "apply_logo",
    "apply_overlays",
]
