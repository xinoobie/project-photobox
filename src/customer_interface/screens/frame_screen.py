"""Frame Selection screen."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout

from app_core.config import Config
from app_core.logging_config import get_logger

from frame_engine.frame_templates import FrameTemplateRegistry

from .. import art
from ..theme import INK, heading
from ..widgets import OptionCard, OptionGroup, PixmapView
from .base_screen import BaseScreen

config = Config.instance()


class FrameScreen(BaseScreen):
    """Pick a decorative frame (built-in styles + PNG frames found on disk)."""

    COLUMNS = 4

    def __init__(self, parent=None):
        self._selected_frame = None
        self.logger = get_logger("xinoobie.customer_interface.screens.FrameScreen")
        self._frame_paths = {}
        self._available_frames = []
        for tmpl in FrameTemplateRegistry().get_enabled():
            self._available_frames.append(tmpl.name)
            self._frame_paths[tmpl.name] = tmpl.path
        self._available_frames = sorted(set(self._available_frames))
        super().__init__(parent)

    def setup_ui(self):
        lay = self.build_page("Pilih Frame")
        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(24)
        names = [s["name"] for s in art.FRAME_STYLES]
        names += [n for n in self._available_frames if n not in names and n != "default"]
        self._names = names
        cols = 3 if len(names) <= 6 else self.COLUMNS
        cards = []
        for i, name in enumerate(names):
            card = OptionCard(radius=24)
            card.setMinimumSize(260, 150)
            card.setMaximumWidth(420)
            v = QVBoxLayout(card)
            v.setContentsMargins(16, 18, 16, 14)
            v.setSpacing(6)
            thumb = PixmapView(self._thumbnail(name, i))
            v.addWidget(thumb, 1)
            lbl = QLabel(name)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(heading(22, INK, 700))
            v.addWidget(lbl)
            grid.addWidget(card, i // cols, i % cols)
            cards.append(card)
        holder = QHBoxLayout()
        holder.addStretch(1)
        holder.addLayout(grid)
        holder.addStretch(1)
        lay.addLayout(holder, 1)
        self._group = OptionGroup(cards, lambda i: self._on_select(self._names[i]))
        self._group.select(0)
        self.add_footer(lay, self._on_next, "Next", on_back=self.nav("layout"))

    def _thumbnail(self, name: str, index: int) -> QPixmap:
        path = self._get_frame_path(name)
        if path:
            pm = QPixmap(path)
            if not pm.isNull():
                return pm
        return art.frame_thumb(name, 240, 300)

    def _load_frames(self) -> list[str]:
        """Load available frames (PNG files in data_dir/frames or assets/frames)."""
        frames_dir = Config.instance().data_dir / "frames"
        frame_names = []
        if frames_dir.exists():
            for f in frames_dir.glob("*.png"):
                frame_names.append(f.stem)
            alt_dir = Config.instance().data_dir.parent / "assets" / "frames"
            if alt_dir.exists():
                for f in alt_dir.glob("*.png"):
                    if f.stem not in frame_names:
                        frame_names.append(f.stem)
        return sorted(frame_names)

    def _get_frame_path(self, frame_name: str) -> str:
        """File path for a PNG frame by name ('' for built-in styles)."""
        return self._frame_paths.get(frame_name, "")

    def _on_select(self, frame_name: str):
        self._selected_frame = frame_name
        self.logger.info("Frame selected: %s", frame_name)

    def _on_next(self):
        if not self._selected_frame:
            return
        mw = self.main_window()
        if mw is not None:
            mw.selected_frame = self._selected_frame
        self.go("filter")
