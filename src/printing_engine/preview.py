"""Print preview rendering (master prompt §9).

Composes the photo onto the target paper canvas at the requested print DPI so
the operator/customer can see exactly what will be printed, then saves a
downscaled preview PNG. The full-resolution composition is also returned so a
real backend can spool it.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image

from app_core.config import Config
from app_core.logging_config import get_logger
from app_core.utils import ensure_dir

logger = get_logger("xinoobie.printing_engine.preview")

# Physical paper dimensions in inches (width, height).
PAPER_INCHES: dict[str, Tuple[float, float]] = {
    "4x6": (4.0, 6.0),
    "4x4": (4.0, 4.0),
    "2x6": (2.0, 6.0),
    "A6": (4.13, 5.83),   # 105 x 148 mm
    "A7": (2.91, 4.13),   # 74 x 105 mm
}


def paper_pixels(paper_size: str, resolution: int) -> Tuple[int, int]:
    w_in, h_in = PAPER_INCHES.get(paper_size, PAPER_INCHES["4x6"])
    return max(1, int(w_in * resolution)), max(1, int(h_in * resolution))


def compose_print_image(photo_path: str, paper_size: str = "4x6",
                        resolution: int = 600) -> Image.Image:
    """Fit the photo onto a white paper canvas at print resolution (contain)."""
    pw, ph = paper_pixels(paper_size, resolution)
    canvas = Image.new("RGB", (pw, ph), "white")
    if os.path.exists(photo_path):
        try:
            photo = Image.open(photo_path).convert("RGB")
            photo.thumbnail((pw, ph), Image.LANCZOS)
            x = (pw - photo.width) // 2
            y = (ph - photo.height) // 2
            canvas.paste(photo, (x, y))
        except Exception as exc:
            logger.warning("Could not compose preview for %s: %s", photo_path, exc)
    return canvas


def generate_preview(photo_path: str, paper_size: str = "4x6",
                     resolution: int = 600, max_preview_px: int = 1000,
                     out_dir: Optional[str] = None) -> dict:
    """Render a preview PNG; return {path, name, paper_size, resolution, width, height}.

    The preview is downscaled for display; ``print_width``/``print_height``
    report the full-resolution output dimensions.
    """
    canvas = compose_print_image(photo_path, paper_size, resolution)
    full_w, full_h = canvas.size

    preview = canvas.copy()
    preview.thumbnail((max_preview_px, max_preview_px), Image.LANCZOS)

    directory = Path(out_dir or Path(Config.instance().data_dir) / "print_preview")
    ensure_dir(directory)
    key = hashlib.sha1(
        f"{photo_path}|{paper_size}|{resolution}".encode("utf-8")
    ).hexdigest()[:16]
    name = f"preview_{key}.png"
    path = directory / name
    preview.save(path, "PNG")
    logger.info("Print preview generated: %s (%dx%d print px)", name, full_w, full_h)
    return {
        "path": str(path),
        "name": name,
        "paper_size": paper_size,
        "resolution": resolution,
        "width": preview.width,
        "height": preview.height,
        "print_width": full_w,
        "print_height": full_h,
    }
