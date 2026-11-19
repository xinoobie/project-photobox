"""SOFT FLASH BEAUTY — permanent built-in beauty editorial filter.

Visual target (master brief):
    "Smooth flawless skin + dramatic flash lighting + soft shadow effect +
     wide-angle lens + high contrast + soft make up."

A real, working image-processing pipeline (OpenCV + numpy), not a UI mock.
The same canonical numpy implementation is used by the camera live preview,
the filter thumbnails and the final rendered/saved photo, so preview and
output always match.

Design guarantees
-----------------
* Non-destructive: returns a new array/image; the source is never mutated.
* Identity / face shape preserved: smoothing is edge-preserving, colour edits
  are confined to a skin mask, and the wide-angle character is a *subtle*
  radius-weighted barrel distortion that leaves the image centre (where the
  face sits) essentially untouched.
* Natural skin tone kept: chroma is blended back toward the original so the
  filter changes luminance/contrast/flash, not the person's skin colour.
* Intensity: the full-strength effect is computed once, then blended with the
  original by ``intensity`` (0 = untouched, 1 = full effect).
"""

from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

__all__ = ["soft_flash_beauty_np", "soft_flash_beauty", "FILTER_NAME"]

FILTER_NAME = "Soft Flash Beauty"


# ── helpers ─────────────────────────────────────────────────────────────────

def _skin_mask(rgb: np.ndarray) -> np.ndarray:
    """Soft skin-probability mask in [0,1] from YCrCb chroma thresholds."""
    ycrcb = cv2.cvtColor(rgb, cv2.COLOR_RGB2YCrCb)
    cr = ycrcb[..., 1].astype(np.float32)
    cb = ycrcb[..., 2].astype(np.float32)
    # Classic skin chroma window, feathered for a soft transition.
    cr_m = np.clip((cr - 133) / 12, 0, 1) * np.clip((178 - cr) / 12, 0, 1)
    cb_m = np.clip((cb - 77) / 12, 0, 1) * np.clip((127 - cb) / 12, 0, 1)
    mask = cr_m * cb_m
    mask = cv2.GaussianBlur(mask, (0, 0), 3)
    return np.clip(mask, 0, 1)[..., None]


def _radial_mask(h: int, w: int, cx: float = 0.5, cy: float = 0.42,
                 radius: float = 0.75) -> np.ndarray:
    """1 at the centre, falling to 0 toward the edges (flash falloff)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx / w - cx) / radius
    ny = (yy / h - cy) / radius
    r = np.sqrt(nx * nx + ny * ny)
    return np.clip(1.0 - r, 0, 1)[..., None]


def _barrel_remap(rgb: np.ndarray, strength: float) -> np.ndarray:
    """Subtle wide-angle barrel distortion, weighted by r^2 so the centre
    (the face) is preserved while edges gain a wide-angle perspective."""
    h, w = rgb.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w / 2.0, h / 2.0
    nx = (xx - cx) / cx
    ny = (yy - cy) / cy
    r2 = nx * nx + ny * ny
    k = strength * r2          # displacement grows toward the edges only
    map_x = (cx + nx * (1.0 + k) * cx).astype(np.float32)
    map_y = (cy + ny * (1.0 + k) * cy).astype(np.float32)
    return cv2.remap(rgb, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def _clahe_contrast(rgb: np.ndarray, clip: float) -> np.ndarray:
    """Detail-preserving local contrast via CLAHE on the L channel."""
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=clip, tileGridSize=(8, 8))
    l = clahe.apply(l)
    return cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2RGB)


def _s_curve(x: np.ndarray, amount: float) -> np.ndarray:
    """Gentle filmic S-curve around mid-grey (firm but detail-safe)."""
    n = x / 255.0
    curved = n + amount * np.sin((n - 0.5) * np.pi) * 0.5
    return np.clip(curved * 255.0, 0, 255)


# ── full-strength pipeline ──────────────────────────────────────────────────

def _beauty_full(rgb: np.ndarray) -> np.ndarray:
    src = rgb.astype(np.float32)
    h, w = src.shape[:2]
    skin = _skin_mask(rgb)

    # 1) Edge-preserving skin smoothing that keeps pore texture.
    u8 = np.clip(src, 0, 255).astype(np.uint8)
    low = cv2.bilateralFilter(u8, d=9, sigmaColor=60, sigmaSpace=60).astype(np.float32)
    texture = src - cv2.GaussianBlur(src, (0, 0), 1.2)
    smoothed = low + texture * 0.55                 # retain fine detail
    out = src * (1 - 0.7 * skin) + smoothed * (0.7 * skin)

    # 2) Blemish retouching: light median only on skin.
    med = cv2.medianBlur(np.clip(out, 0, 255).astype(np.uint8), 5).astype(np.float32)
    out = out * (1 - 0.35 * skin) + med * (0.35 * skin)

    # 3) Soft makeup: even skin tone + a faint peach warmth on skin only.
    peach = np.array([1.04, 1.005, 0.98], np.float32)
    out = out * (1 - skin) + (out * peach + np.array([4, 1, 0], np.float32)) * skin

    # 4) Dramatic direct flash: centre exposure lift + highlight bloom.
    centre = _radial_mask(h, w, cy=0.42, radius=0.8)
    out = out * (1.0 + 0.22 * centre)
    hi = np.clip((out - 200) / 55, 0, 1)
    bloom = cv2.GaussianBlur(out * hi, (0, 0), max(3, w / 60))
    out = 255 - (255 - out) * (255 - bloom * 0.25) / 255   # screen blend glow

    # 5) Soft dimensional shadow + flash falloff vignette.
    edge = 1.0 - centre
    out = out * (1.0 - 0.20 * edge)
    yy = np.mgrid[0:h, 0:w][0].astype(np.float32) / h
    soft_shadow = (0.06 * yy)[..., None]            # gentle bottom shading
    out = out * (1.0 - soft_shadow)

    # 6) High contrast: detail-preserving CLAHE + mild S-curve.
    out = _clahe_contrast(np.clip(out, 0, 255).astype(np.uint8), clip=2.0).astype(np.float32)
    out = _s_curve(out, amount=0.12)

    # 7) Wide-angle character (subtle, centre-preserving).
    out = _barrel_remap(np.clip(out, 0, 255).astype(np.uint8), strength=-0.10).astype(np.float32)

    # 8) Preserve natural skin tone: pull chroma back toward the original.
    lab_o = cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
    lab_s = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    keep = 0.65
    lab_o[..., 1] = lab_o[..., 1] * (1 - keep) + lab_s[..., 1] * keep
    lab_o[..., 2] = lab_o[..., 2] * (1 - keep) + lab_s[..., 2] * keep
    out = cv2.cvtColor(np.clip(lab_o, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB).astype(np.float32)

    return np.clip(out, 0, 255)


# ── public API ──────────────────────────────────────────────────────────────

def soft_flash_beauty_np(arr: np.ndarray, intensity: float = 1.0) -> np.ndarray:
    """Apply SOFT FLASH BEAUTY to an RGB uint8 array (non-destructive).

    ``intensity`` in [0,1]: 0 returns the original, 1 the full effect.
    """
    if arr is None or arr.size == 0:
        return arr
    t = float(np.clip(intensity, 0.0, 1.0))
    rgb = arr[..., :3] if arr.ndim == 3 else cv2.cvtColor(arr, cv2.COLOR_GRAY2RGB)
    if t <= 0.0:
        return rgb.astype(np.uint8).copy()
    processed = _beauty_full(rgb)
    blended = rgb.astype(np.float32) * (1 - t) + processed * t
    return np.clip(blended, 0, 255).astype(np.uint8)


def soft_flash_beauty(img: Image.Image, intensity: float = 1.0) -> Image.Image:
    """PIL wrapper used by the engine FILTER_REGISTRY."""
    rgb = img.convert("RGB")
    arr = np.asarray(rgb)
    out = soft_flash_beauty_np(arr, intensity)
    return Image.fromarray(out)
