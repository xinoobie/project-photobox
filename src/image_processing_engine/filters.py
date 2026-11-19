"""
Image filters for the photo engine.

Every filter is a pure function: ``(PIL Image) -> (PIL Image)``. Names are
human-facing so the customer UI and the engine always agree on what a filter
is called.
"""


from __future__ import annotations

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from .beauty import soft_flash_beauty

__all__ = [
    "FILTER_REGISTRY", "identity", "warm", "black_white", "film", "cool", "soft",
    "soft_flash_beauty",
]


def identity(img: Image.Image) -> Image.Image:
    """No filter - passthrough."""
    return img


def warm(img: Image.Image) -> Image.Image:
    """Warm tone: bump red, drop blue."""
    r, g, b = img.split()
    r = r.point(lambda p: min(255, int(p * 1.10)))
    b = b.point(lambda p: max(0, int(p * 0.90)))
    return Image.merge("RGB", (r, g, b))


def black_white(img: Image.Image) -> Image.Image:
    return img.convert("L").convert("RGB")


def film(img: Image.Image) -> Image.Image:
    """Slight vignette: soft blur + gentle brightening."""
    return ImageEnhance.Brightness(img.filter(ImageFilter.GaussianBlur(2))).enhance(1.05)


def cool(img: Image.Image) -> Image.Image:
    """Cool tone: boost blue, drop red."""
    r, g, b = img.split()
    r = r.point(lambda p: max(0, int(p * 0.90)))
    b = b.point(lambda p: min(255, int(p * 1.12)))
    return Image.merge("RGB", (r, g, b))


def soft(img: Image.Image) -> Image.Image:
    """Soft-focus: 12% blend with a light Gaussian blur."""
    blurred = img.filter(ImageFilter.GaussianBlur(3))
    return Image.blend(img, blurred, 0.12)


# Human-facing filter name -> implementation. The UI (FilterScreen) drives
# directly off this registry so the engine and the view can never drift.
FILTER_REGISTRY = {
    "Normal": identity,
    "Warm": warm,
    "B&W": black_white,
    "Film": film,
    "Cool": cool,
    "Soft": soft,
    "Soft Flash Beauty": soft_flash_beauty,
}
