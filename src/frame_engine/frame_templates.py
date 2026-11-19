"""
Frame templates for the photo engine.

A frame template is a decorative overlay composited (later) on top of a
finished photo. Templates live as PNG files on disk; this module turns them
into typed objects the UI can render and price.
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PIL import Image

from app_core.config import Config
from app_core.logging_config import get_logger
from app_core.utils import ensure_dir

config = Config.instance()
logger = get_logger("xinoobie.photo_engine.frame_templates")


@dataclass
class FrameTemplate:
    name: str
    category: str
    path: str
    price: float = 0.0
    is_default: bool = False
    is_enabled: bool = True
    width: int = 1920
    height: int = 1080

    @property
    def display_name(self) -> str:
        return Path(self.path).stem


class FrameTemplateRegistry:
    """Load + index frame templates from disk."""

    def __init__(self, frame_dir: str | None = None):
        self.frame_dir = Path(frame_dir or config.data_dir / "frames")
        ensure_dir(self.frame_dir)
        self._templates: dict[str, FrameTemplate] = {}
        self._default: Optional[str] = None
        self._load()

    # -- internal ---------------------------------------------------------
    def _load(self):
        default_path = self.frame_dir / "default.png"
        if default_path.exists():
            self._add(FrameTemplate(
                name="default", category="Default",
                path=str(default_path), is_default=True, is_enabled=True,
            ))
        for fname in sorted(self.frame_dir.iterdir()):
            if fname.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                continue
            if fname == default_path:
                continue
            try:
                with Image.open(fname) as img:
                    w, h = img.size
            except Exception:
                continue
            self._add(FrameTemplate(
                name=fname.stem, category="Custom",
                path=str(fname), width=w, height=h,
            ))

    def _add(self, tmpl: FrameTemplate):
        self._templates[tmpl.name] = tmpl
        if tmpl.is_default:
            self._default = tmpl.name

    # -- public API -------------------------------------------------------
    def get_all(self):
        return list(self._templates.values())

    def get_enabled(self):
        return [t for t in self._templates.values() if t.is_enabled]

    def get_by_name(self, name: str) -> Optional[FrameTemplate]:
        return self._templates.get(name)

    def get_default(self) -> Optional[FrameTemplate]:
        if self._default is None:
            return None
        return self._templates.get(self._default)

    def set_default(self, name: str) -> bool:
        if name in self._templates:
            self._default = name
            logger.info("Frame template default: %s", name)
            return True
        return False

    def enable(self, name: str, on: bool = True):
        tmpl = self._templates.get(name)
        if tmpl is not None:
            tmpl.is_enabled = on

    def add_from_file(self, file_path: str, name: str = "", category: str = "Custom") -> Optional[FrameTemplate]:
        ensure_dir(self.frame_dir)
        base = Path(file_path).stem
        new_path = self.frame_dir / (Path(name or base).stem + ".png")
        if new_path.exists():
            counter = 1
            while (self.frame_dir / f"{Path(base).stem}_{counter}.png").exists():
                counter += 1
            new_path = self.frame_dir / f"{Path(base).stem}_{counter}.png"
        shutil.copy(file_path, new_path)
        tmpl = FrameTemplate(
            name=name or base, category=category, path=str(new_path),
            width=0, height=0,
        )
        self._add(tmpl)
        logger.info("Frame template added: %s", tmpl.name)
        return tmpl
