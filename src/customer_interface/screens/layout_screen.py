"""Layout Selection screen."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from app_core.config import Config

from .. import art
from ..theme import INK, MUTED, heading, text_style
from ..widgets import OptionCard, OptionGroup, PixmapView
from .base_screen import BaseScreen


class LayoutScreen(BaseScreen):
    """Pick how the photos are arranged on the print."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._selected_layout = None
        self._layouts = self._load_layouts()

    def setup_ui(self):
        self._layouts = self._load_layouts()
        lay = self.build_page("Pilih Layout")
        lay.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(28)
        row.addStretch(1)
        cards = []
        for name, data in self._layouts.items():
            card = OptionCard()
            card.flex(200, 270, 330, 450)
            v = QVBoxLayout(card)
            v.setContentsMargins(20, 24, 20, 24)
            v.setSpacing(8)
            thumb = PixmapView(art.layout_thumb(data, 260, 260))
            thumb.setMinimumHeight(120)
            v.addWidget(thumb, 1)
            for text, style in ((name, heading(30, INK, 800)), (data["description"], text_style(20, MUTED))):
                lbl = QLabel(text)
                lbl.setAlignment(Qt.AlignCenter)
                lbl.setWordWrap(True)
                lbl.setStyleSheet(style)
                v.addWidget(lbl)
            cards.append(card)
            row.addWidget(card)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        self._names = list(self._layouts)
        self._group = OptionGroup(cards, lambda i: self._on_select(self._names[i]))
        self._group.select(0)
        self.add_footer(lay, self._on_next, "Next", on_back=self.nav("package"))

    def _load_layouts(self) -> dict:
        """Load available layouts (from database in future versions)."""
        return {
            "Strip 2x6": {"name": "Strip 2x6", "description": "2 foto dalam strip",
                          "photo_count": 2, "width": 320, "height": 100},
            "Single 4x6": {"name": "Single 4x6", "description": "1 foto ukuran 4x6 inch",
                           "photo_count": 1, "width": 600, "height": 400},
            "Square 1:1": {"name": "Square 1:1", "description": "1 foto format persegi",
                           "photo_count": 1, "width": 500, "height": 500},
            "Custom": {"name": "Custom", "description": "Ukuran khusus",
                       "photo_count": 1, "width": 1920, "height": 1080},
        }

    def _on_select(self, layout_name: str):
        self._selected_layout = self._layouts[layout_name]
        self.logger.info("Layout selected: %s", layout_name)

    def _on_next(self):
        if not self._selected_layout:
            return
        mw = self.main_window()
        if mw is not None:
            mw.selected_layout = self._selected_layout
        self.go("frame")
