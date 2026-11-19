"""Overlay engine: stickers, text and logo overlays (master prompt §7).

Non-destructive: every function returns a new image; the source is never
mutated. Overlays are described as plain dicts so they can be stored in the
session (``final_edits['overlays']``) and re-applied at print time.

Built-in stickers are drawn procedurally (no binary assets required); custom
PNG stickers/logos can be loaded from disk.
"""

from __future__ import annotations

import math
import os
from typing import Optional, Union

from PIL import Image, ImageDraw, ImageFont

from app_core.logging_config import get_logger

logger = get_logger("xinoobie.photo_engine.overlays")

ImageLike = Union[str, Image.Image]

_FONT_CANDIDATES = [
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/calibri.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]


def _load_font(font_size: int, font_path: Optional[str] = None) -> ImageFont.FreeTypeFont:
    candidates = ([font_path] if font_path else []) + _FONT_CANDIDATES
    for path in candidates:
        if path and os.path.exists(path):
            try:
                return ImageFont.truetype(path, font_size)
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=font_size)  # Pillow >= 10.1
    except TypeError:
        return ImageFont.load_default()


def _to_rgba(img: ImageLike) -> Image.Image:
    if isinstance(img, str):
        img = Image.open(img)
    return img.convert("RGBA")


def _apply_opacity(layer: Image.Image, opacity: float) -> Image.Image:
    opacity = max(0.0, min(1.0, opacity))
    if opacity >= 1.0:
        return layer
    alpha = layer.getchannel("A").point(lambda p: int(p * opacity))
    layer.putalpha(alpha)
    return layer


def _paste(base: Image.Image, layer: Image.Image, x: int, y: int) -> Image.Image:
    out = base.convert("RGBA")
    out.alpha_composite(layer, (int(x), int(y)))
    return out


# ── built-in stickers ───────────────────────────────────────────────────────

def _sticker_heart(size=200) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size
    d.ellipse([s*0.10, s*0.18, s*0.55, s*0.62], fill="#FF5C8A")
    d.ellipse([s*0.45, s*0.18, s*0.90, s*0.62], fill="#FF5C8A")
    d.polygon([s*0.13, s*0.45, s*0.87, s*0.45, s*0.50, s*0.90], fill="#FF5C8A")
    d.ellipse([s*0.22, s*0.26, s*0.38, s*0.40], fill="#FFB3C9")
    return img


def _sticker_star(size=200) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy, r = size/2, size/2, size*0.45
    pts = []
    for i in range(10):
        ang = -math.pi/2 + i*math.pi/5
        rad = r if i % 2 == 0 else r*0.45
        pts.append((cx+rad*math.cos(ang), cy+rad*math.sin(ang)))
    d.polygon(pts, fill="#FFC94D", outline="#F59E0B")
    return img


def _sticker_smiley(size=200) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size
    d.ellipse([s*0.08, s*0.08, s*0.92, s*0.92], fill="#FFD93D", outline="#F59E0B", width=3)
    d.ellipse([s*0.30, s*0.34, s*0.42, s*0.50], fill="#3B3B3B")
    d.ellipse([s*0.58, s*0.34, s*0.70, s*0.50], fill="#3B3B3B")
    d.arc([s*0.28, s*0.45, s*0.72, s*0.78], 20, 160, fill="#3B3B3B", width=6)
    return img


def _sticker_crown(size=200) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size
    d.polygon([s*0.15, s*0.72, s*0.15, s*0.35, s*0.33, s*0.55,
               s*0.50, s*0.25, s*0.67, s*0.55, s*0.85, s*0.35,
               s*0.85, s*0.72], fill="#FFC94D", outline="#F59E0B")
    d.rectangle([s*0.15, s*0.72, s*0.85, s*0.82], fill="#F59E0B")
    return img


def _sticker_sparkles(size=200) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def spark(cx, cy, r, color):
        d.polygon([(cx, cy-r), (cx+r*0.25, cy-r*0.25), (cx+r, cy),
                   (cx+r*0.25, cy+r*0.25), (cx, cy+r), (cx-r*0.25, cy+r*0.25),
                   (cx-r, cy), (cx-r*0.25, cy-r*0.25)], fill=color)
    s = size
    spark(s*0.5, s*0.45, s*0.35, "#7C6CF2")
    spark(s*0.22, s*0.75, s*0.14, "#4FD1C5")
    spark(s*0.80, s*0.72, s*0.12, "#FF7AA8")
    return img


def _sticker_flower(size=200) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size
    cx, cy = s/2, s/2
    for i in range(6):
        ang = i*math.pi/3
        px, py = cx+math.cos(ang)*s*0.22, cy+math.sin(ang)*s*0.22
        d.ellipse([px-s*0.16, py-s*0.16, px+s*0.16, py+s*0.16], fill="#FF9BC8")
    d.ellipse([cx-s*0.14, cy-s*0.14, cx+s*0.14, cy+s*0.14], fill="#FFC94D")
    return img


_BUILTIN = {
    "heart": _sticker_heart,
    "star": _sticker_star,
    "smiley": _sticker_smiley,
    "crown": _sticker_crown,
    "sparkles": _sticker_sparkles,
    "flower": _sticker_flower,
}


class StickerLibrary:
    """Built-in procedural stickers + optional PNGs from assets/stickers."""

    def __init__(self, assets_dir: Optional[str] = None):
        self._assets_dir = assets_dir
        self._cache: dict[str, Image.Image] = {}

    def names(self) -> list[str]:
        names = list(_BUILTIN.keys())
        if self._assets_dir and os.path.isdir(self._assets_dir):
            for f in sorted(os.listdir(self._assets_dir)):
                if f.lower().endswith(".png"):
                    names.append(os.path.splitext(f)[0])
        return names

    def get(self, name: str) -> Image.Image:
        if name in self._cache:
            return self._cache[name].copy()
        if name in _BUILTIN:
            img = _BUILTIN[name]()
        elif self._assets_dir:
            path = os.path.join(self._assets_dir, f"{name}.png")
            if not os.path.exists(path):
                raise KeyError(f"Unknown sticker: {name}")
            img = Image.open(path).convert("RGBA")
        else:
            raise KeyError(f"Unknown sticker: {name}")
        self._cache[name] = img
        return img.copy()


# ── overlay primitives ──────────────────────────────────────────────────────

def apply_sticker(img: Image.Image, sticker: Union[str, Image.Image],
                  x: Optional[int] = None, y: Optional[int] = None,
                  scale: float = 1.0, rotation: float = 0.0,
                  opacity: float = 1.0, library: Optional[StickerLibrary] = None
                  ) -> Image.Image:
    """Paste a sticker (built-in name, PNG path, or PIL image) onto img."""
    base = img.convert("RGBA")
    if isinstance(sticker, str) and sticker in _BUILTIN:
        layer = (library or StickerLibrary()).get(sticker)
    else:
        layer = _to_rgba(sticker)
    target_w = max(1, int(base.width * 0.22 * scale))
    ratio = target_w / layer.width
    layer = layer.resize((target_w, max(1, int(layer.height * ratio))), Image.LANCZOS)
    if rotation:
        layer = layer.rotate(rotation, expand=True, resample=Image.BICUBIC)
    layer = _apply_opacity(layer, opacity)
    px = (base.width - layer.width) // 2 if x is None else int(x)
    py = (base.height - layer.height) // 2 if y is None else int(y)
    return _paste(base, layer, px, py)


def apply_text(img: Image.Image, text: str,
               x: Optional[int] = None, y: Optional[int] = None,
               font_size: int = 48, color: str = "#FFFFFF",
               stroke_width: int = 3, stroke_fill: str = "#000000",
               font_path: Optional[str] = None, opacity: float = 1.0
               ) -> Image.Image:
    """Draw an outlined text overlay (readable on any background)."""
    base = img.convert("RGBA")
    if not text:
        return base
    font = _load_font(font_size, font_path)
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    bbox = d.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    px = (base.width - tw) // 2 if x is None else int(x)
    py = base.height - th - int(base.height * 0.06) if y is None else int(y)
    d.text((px - bbox[0], py - bbox[1]), text, font=font, fill=color,
           stroke_width=stroke_width, stroke_fill=stroke_fill)
    layer = _apply_opacity(layer, opacity)
    return _paste(base, layer, 0, 0)


_LOGO_POSITIONS = {
    "top-left", "top-right", "bottom-left", "bottom-right", "center",
}


def apply_logo(img: Image.Image, logo: ImageLike, position: str = "bottom-right",
               scale: float = 0.18, margin: int = 24, opacity: float = 1.0
               ) -> Image.Image:
    """Paste a logo (path or PIL image) at a corner/center, sized relative to img."""
    base = img.convert("RGBA")
    layer = _to_rgba(logo)
    target_w = max(1, int(base.width * scale))
    ratio = target_w / layer.width
    layer = layer.resize((target_w, max(1, int(layer.height * ratio))), Image.LANCZOS)
    layer = _apply_opacity(layer, opacity)
    if position not in _LOGO_POSITIONS:
        position = "bottom-right"
    if position == "center":
        px = (base.width - layer.width) // 2
        py = (base.height - layer.height) // 2
    else:
        px = margin if "left" in position else base.width - layer.width - margin
        py = margin if "top" in position else base.height - layer.height - margin
    return _paste(base, layer, px, py)


def apply_overlays(img: Image.Image, overlays: Optional[list[dict]],
                   library: Optional[StickerLibrary] = None) -> Image.Image:
    """Apply an ordered list of overlay specs ({type: sticker|text|logo, ...})."""
    if not overlays:
        return img
    out = img
    for spec in overlays:
        kind = spec.get("type")
        try:
            if kind == "sticker":
                out = apply_sticker(out, spec.get("sticker", "heart"),
                                    x=spec.get("x"), y=spec.get("y"),
                                    scale=spec.get("scale", 1.0),
                                    rotation=spec.get("rotation", 0.0),
                                    opacity=spec.get("opacity", 1.0),
                                    library=library)
            elif kind == "text":
                out = apply_text(out, spec.get("text", ""),
                                 x=spec.get("x"), y=spec.get("y"),
                                 font_size=spec.get("font_size", 48),
                                 color=spec.get("color", "#FFFFFF"),
                                 stroke_width=spec.get("stroke_width", 3),
                                 stroke_fill=spec.get("stroke_fill", "#000000"),
                                 font_path=spec.get("font_path"),
                                 opacity=spec.get("opacity", 1.0))
            elif kind == "logo":
                out = apply_logo(out, spec.get("logo"),
                                 position=spec.get("position", "bottom-right"),
                                 scale=spec.get("scale", 0.18),
                                 margin=spec.get("margin", 24),
                                 opacity=spec.get("opacity", 1.0))
            else:
                logger.warning("Unknown overlay type: %r", kind)
        except Exception as exc:
            logger.warning("Overlay %r failed: %s", kind, exc)
    return out
