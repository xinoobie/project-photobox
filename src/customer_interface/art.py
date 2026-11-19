"""Procedural art: sample portraits, photo filters, frames, strips, layout thumbnails.

Used so every screen looks finished before real photos exist. Once real captures
are available (main window ``captured_photos``) the screens use those instead.
"""

from __future__ import annotations

import math
import random
from typing import Optional

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
    QRadialGradient,
)

from .theme import ACCENT, INK, SCRIPT

# ---- numpy <-> QImage -----------------------------------------------------------
def qimage_to_np(img: QImage) -> np.ndarray:
    img = img.convertToFormat(QImage.Format_RGB888)
    w, h = img.width(), img.height()
    buf = np.frombuffer(img.constBits(), np.uint8).reshape(h, img.bytesPerLine())
    return buf[:, : w * 3].reshape(h, w, 3).copy()


def np_to_qimage(arr: np.ndarray) -> QImage:
    arr = np.ascontiguousarray(arr)
    h, w, _ = arr.shape
    return QImage(arr.data, w, h, 3 * w, QImage.Format_RGB888).copy()


# ---- sample portraits ---------------------------------------------------------
_SKIN = ["#F4C9A8", "#EFC0A0", "#F8D3B5", "#E8B896"]
_HAIR = ["#2B2233", "#4A3326", "#1E1A2B", "#6B4A3A"]
_TOPS = ["#F8F4FF", "#FFD6E8", "#CDE7FF", "#2D2A4A"]
_BGS = [("#FFE3EC", "#E8D9FF"), ("#DDEBFF", "#F6E1FF"), ("#FFF1D9", "#FFD9E6"), ("#E0F7F1", "#DDE4FF")]


def sample_portrait(w: int = 400, h: int = 500, seed: int = 0) -> QImage:
    img = QImage(w, h, QImage.Format_RGB888)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    c1, c2 = _BGS[seed % len(_BGS)]
    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0, QColor(c1))
    g.setColorAt(1, QColor(c2))
    p.fillRect(0, 0, w, h, g)
    base = min(w, h * 0.8)          # keep the face inside wide crops too
    cx, head_r, head_cy = w * 0.5, base * 0.2, h * 0.42
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(_TOPS[(seed + 1) % len(_TOPS)]))
    p.drawEllipse(QRectF(cx - base * 0.42, h * 0.68, base * 0.84, h * 0.6))
    p.setBrush(QColor(_SKIN[seed % len(_SKIN)]))
    p.drawRect(QRectF(cx - head_r * 0.3, head_cy + head_r * 0.7, head_r * 0.6, head_r * 0.8))
    hair = QColor(_HAIR[seed % len(_HAIR)])
    p.setBrush(hair)
    p.drawEllipse(QRectF(cx - head_r * 1.15, head_cy - head_r * 1.35, head_r * 2.3, head_r * 2.5))
    p.setBrush(QColor(_SKIN[seed % len(_SKIN)]))
    p.drawEllipse(QRectF(cx - head_r, head_cy - head_r * 1.1, head_r * 2, head_r * 2.3))
    p.setBrush(hair)
    p.drawChord(QRectF(cx - head_r * 1.05, head_cy - head_r * 1.25, head_r * 2.1, head_r * 1.5), 0, 180 * 16)
    p.setBrush(QColor("#2A2230"))
    for dx in (-0.38, 0.38):
        p.drawEllipse(QRectF(cx + dx * head_r - head_r * 0.06, head_cy - head_r * 0.02, head_r * 0.12, head_r * 0.17))
    p.setBrush(QColor(255, 140, 160, 90))
    for dx in (-0.62, 0.62):
        p.drawEllipse(QRectF(cx + dx * head_r - head_r * 0.16, head_cy + head_r * 0.28, head_r * 0.32, head_r * 0.2))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#C2566B"), max(2, w * 0.008), Qt.SolidLine, Qt.RoundCap))
    p.drawArc(QRectF(cx - head_r * 0.28, head_cy + head_r * 0.3, head_r * 0.56, head_r * 0.38), 200 * 16, 140 * 16)
    p.end()
    return img


# ---- filters / adjustments ------------------------------------------------------
FILTER_NAMES = ["Normal", "Warm", "B&W", "Film", "Soft", "Cool", "Soft Flash Beauty"]


def apply_filter(arr: np.ndarray, name: str, intensity: float = 1.0) -> np.ndarray:
    # The beauty preset uses the canonical engine implementation so the live
    # preview, thumbnails and final saved photo all match exactly.
    if name == "Soft Flash Beauty":
        from image_processing_engine.beauty import soft_flash_beauty_np
        return soft_flash_beauty_np(arr, intensity)
    x = arr.astype(np.float32)
    if name == "Warm":
        x[..., 0] = x[..., 0] * 1.08 + 8
        x[..., 2] = x[..., 2] * 0.90
    elif name == "B&W":
        g = x @ np.array([0.299, 0.587, 0.114], np.float32)
        x = np.repeat(g[..., None], 3, axis=2)
    elif name == "Film":
        x = (x - 128) * 0.88 + 128 + 10
        x[..., 1] *= 1.03
        x[..., 2] *= 1.05
        rng = np.random.default_rng(3)
        x += rng.normal(0, 5, x.shape[:2])[..., None]
    elif name == "Soft":
        blur = cv2.GaussianBlur(arr, (0, 0), max(2, arr.shape[1] / 90)).astype(np.float32)
        x = x * 0.45 + blur * 0.55
        x = x * 1.04 + 6
    elif name == "Cool":
        x[..., 2] = x[..., 2] * 1.10 + 4
        x[..., 0] *= 0.92
    return np.clip(x, 0, 255).astype(np.uint8)


def adjust(arr: np.ndarray, brightness: float = 1.0, contrast: float = 1.0, saturation: float = 1.0) -> np.ndarray:
    """brightness/contrast/saturation are multipliers (1.0 = unchanged)."""
    if brightness == 1.0 and contrast == 1.0 and saturation == 1.0:
        return arr
    x = arr.astype(np.float32) * brightness
    x = (x - 128) * contrast + 128
    gray = (x @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
    x = gray + (x - gray) * saturation
    return np.clip(x, 0, 255).astype(np.uint8)


# ---- helpers --------------------------------------------------------------------
def cover_scaled(img: QImage, w: int, h: int) -> QImage:
    """Scale to fill w x h, centre-cropping (CSS object-fit: cover)."""
    if img.width() == w and img.height() == h:
        return img
    scaled = img.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x, y = (scaled.width() - w) // 2, (scaled.height() - h) // 2
    return scaled.copy(x, y, w, h)


def rounded_pixmap(img, w: int, h: int, radius: int) -> QPixmap:
    src = img if isinstance(img, QImage) else img.toImage()
    cov = cover_scaled(src, w, h)
    out = QPixmap(w, h)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, w, h), radius, radius)
    p.setClipPath(path)
    p.drawImage(0, 0, cov)
    p.end()
    return out


# ---- frames ---------------------------------------------------------------------
FRAME_STYLES = [
    dict(name="Rainbow Doodle", bg="#FFF6FB", band="#FF9BC8", dots=["#7C6CF2", "#FFC94D", "#4FD1C5", "#FF7AA8"], ink="#C2417A"),
    dict(name="Pink Bloom", bg="#FFE6F0", band="#FF8DB6", dots=["#FFFFFF", "#FFB5D0"], ink="#C2417A"),
    dict(name="Sky Pastel", bg="#E6F3FF", band="#7DB8F5", dots=["#FFFFFF", "#B9DBFF"], ink="#2F6DB5"),
    dict(name="Peach Pop", bg="#FFE9D6", band="#FF9B6B", dots=["#FFFFFF", "#FFC7A3"], ink="#C2552B"),
    dict(name="Blue Cloud", bg="#EAF0FF", band="#8FA5FF", dots=["#FFFFFF", "#C9D4FF"], ink="#4A5FD0"),
    dict(name="Sunny", bg="#FFF6D6", band="#FFC94D", dots=["#FFFFFF", "#FFE49A"], ink="#B7860B"),
]


def frame_style(name_or_index) -> dict:
    if isinstance(name_or_index, int):
        return FRAME_STYLES[name_or_index % len(FRAME_STYLES)]
    for s in FRAME_STYLES:
        if s["name"] == name_or_index:
            return s
    return FRAME_STYLES[abs(hash(name_or_index)) % len(FRAME_STYLES)]


def _draw_frame(p: QPainter, rect: QRectF, style: dict) -> float:
    """Draw the decorative frame; return the border thickness."""
    band = rect.width() * 0.055
    path = QPainterPath()
    path.addRoundedRect(rect, rect.width() * 0.06, rect.width() * 0.06)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(style["bg"]))
    p.drawPath(path)
    p.setPen(QPen(QColor(style["band"]), band))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(rect.adjusted(band / 2, band / 2, -band / 2, -band / 2), rect.width() * 0.05, rect.width() * 0.05)
    rng = random.Random(abs(hash(style["name"])) % 1000)
    p.setPen(Qt.NoPen)
    for i in range(30):
        side = rng.randint(0, 3)
        t = rng.random()
        off = rng.uniform(0.15, 0.85) * band
        if side == 0:
            x, y = rect.left() + t * rect.width(), rect.top() + off
        elif side == 1:
            x, y = rect.left() + t * rect.width(), rect.bottom() - off
        elif side == 2:
            x, y = rect.left() + off, rect.top() + t * rect.height()
        else:
            x, y = rect.right() - off, rect.top() + t * rect.height()
        r = rng.uniform(0.14, 0.28) * band
        p.setBrush(QColor(rng.choice(style["dots"])))
        p.drawEllipse(QPointF(x, y), r, r)
    return band


def frame_thumb(name_or_index, w: int, h: int) -> QPixmap:
    style = frame_style(name_or_index)
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    rect = QRectF(1, 1, w - 2, h - 2)
    band = _draw_frame(p, rect, style)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 235))
    inner = rect.adjusted(band * 1.8, band * 1.8, -band * 1.8, -band * 1.8)
    p.drawRoundedRect(inner, w * 0.04, w * 0.04)
    p.end()
    return pm


def render_strip(images: list[QImage], style_name, w: int, h: int, caption: str = "Good Vibes", cols: int = 2) -> QPixmap:
    """A finished photo card: frame + photo grid + script caption."""
    style = frame_style(style_name)
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    rect = QRectF(0, 0, w, h)
    band = _draw_frame(p, rect, style)
    m = band * 1.7
    foot = h * 0.13 if caption else 0
    area = QRectF(m, m, w - 2 * m, h - 2 * m - foot)
    n = max(1, len(images))
    cols = min(cols, n)
    rows = math.ceil(n / cols)
    gap = w * 0.02
    cw = (area.width() - gap * (cols - 1)) / cols
    ch = (area.height() - gap * (rows - 1)) / rows
    for i, im in enumerate(images):
        r, c = divmod(i, cols)
        x, y = area.left() + c * (cw + gap), area.top() + r * (ch + gap)
        p.drawPixmap(int(x), int(y), rounded_pixmap(im, int(cw), int(ch), int(w * 0.025)))
    if caption:
        f = QFont()
        f.setFamilies(["Segoe Script", "Lucida Handwriting", "Brush Script MT", "Snell Roundhand"])
        f.setItalic(True)
        f.setBold(True)
        f.setPixelSize(int(foot * 0.55))
        p.setFont(f)
        p.setPen(QColor(style["ink"]))
        p.drawText(QRectF(0, h - foot - m * 0.4, w, foot), Qt.AlignCenter, caption)
    p.end()
    return pm


# ---- layout thumbnails -------------------------------------------------------------
def layout_thumb(layout: dict, w: int, h: int) -> QPixmap:
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    name = layout.get("name", "")
    n = int(layout.get("photo_count", 1))
    slot, paper = QColor("#D9D2FF"), QColor("#FFFFFF")
    if "Custom" in name:
        p.setPen(QPen(QColor(ACCENT), 3, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(w * 0.2, h * 0.12, w * 0.6, h * 0.76), 14, 14)
        p.setPen(QPen(QColor(ACCENT), 5, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(w * 0.5, h * 0.4), QPointF(w * 0.5, h * 0.6))
        p.drawLine(QPointF(w * 0.4, h * 0.5), QPointF(w * 0.6, h * 0.5))
        p.end()
        return pm
    if "Strip" in name:
        pw, ph = w * 0.36, h * 0.9
    elif "Square" in name:
        pw = ph = min(w, h) * 0.72
    else:
        pw, ph = w * 0.78, w * 0.78 * 2 / 3
    paper_rect = QRectF((w - pw) / 2, (h - ph) / 2, pw, ph)
    p.setPen(QPen(QColor("#CFC8F5"), 2))
    p.setBrush(paper)
    p.drawRoundedRect(paper_rect, 10, 10)
    pad = pw * 0.1
    inner = paper_rect.adjusted(pad, pad, -pad, -pad)
    cols = 1
    rows = n
    gap = pad * 0.8
    sh = (inner.height() - gap * (rows - 1)) / rows
    p.setPen(Qt.NoPen)
    p.setBrush(slot)
    for r in range(rows):
        p.drawRoundedRect(QRectF(inner.left(), inner.top() + r * (sh + gap), inner.width(), sh), 6, 6)
    p.end()
    return pm


# ---- finished result ------------------------------------------------------------
DEFAULT_EDITS = {"brightness": 1.0, "contrast": 1.0, "saturation": 1.0}


def process_images(images: list[QImage], filter_name: str = "Normal", edits: Optional[dict] = None,
                   max_w: int = 420, intensity: float = 1.0) -> list[QImage]:
    """Apply filter + brightness/contrast/saturation to (downscaled) copies of the photos."""
    edits = {**DEFAULT_EDITS, **(edits or {})}
    out = []
    for im in images:
        if im.width() > max_w:
            im = im.scaledToWidth(max_w, Qt.SmoothTransformation)
        arr = apply_filter(qimage_to_np(im), filter_name or "Normal", intensity)
        arr = adjust(arr, edits["brightness"], edits["contrast"], edits["saturation"])
        out.append(np_to_qimage(arr))
    return out


def render_result(images: list[QImage], frame_name: str, filter_name: str = "Normal",
                  edits: Optional[dict] = None, w: int = 560, caption: str = "Good Vibes",
                  overlays: Optional[list] = None, intensity: float = 1.0) -> QPixmap:
    """The finished card as the customer will get it."""
    cols = 2 if len(images) >= 4 else 1          # 4+ photos: 2x2 grid, fewer: a single strip
    rows = max(1, math.ceil(len(images) / cols))
    h = int(w * (0.34 + 0.66 * rows)) if rows > 1 else int(w * 1.05)
    pm = render_strip(process_images(images, filter_name, edits, intensity=intensity),
                      frame_name, w, h, caption, cols)
    if overlays:
        pm = apply_overlays_pixmap(pm, overlays)
    return pm


def apply_overlays_pixmap(pm: QPixmap, overlays: list) -> QPixmap:
    """Apply sticker/text/logo overlays to a rendered card pixmap."""
    from PIL import Image
    from image_processing_engine import apply_overlays
    arr = qimage_to_np(pm.toImage())
    pil = apply_overlays(Image.fromarray(arr), overlays).convert("RGB")
    return QPixmap.fromImage(np_to_qimage(np.asarray(pil)))
