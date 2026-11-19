"""Filter Selection screen: live-looking previews of each filter."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout

from app_core.config import Config

from .. import art
from ..theme import INK, heading
from ..widgets import OptionCard, OptionGroup, PhotoTile
from .base_screen import BaseScreen


class FilterScreen(BaseScreen):
    """Pick a colour filter."""

    COLUMNS = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self._selected_filter = None
        self._filters = self._load_filters()

    def setup_ui(self):
        lay = self.build_page("Pilih Filter")
        grid = QGridLayout()
        grid.setHorizontalSpacing(26)
        grid.setVerticalSpacing(20)
        base = art.qimage_to_np(art.sample_portrait(340, 250, 0))
        cards = []
        for i, name in enumerate(self._filters):
            card = OptionCard(radius=24)
            card.setMinimumSize(300, 130)
            card.setMaximumWidth(400)
            v = QVBoxLayout(card)
            v.setContentsMargins(14, 14, 14, 10)
            v.setSpacing(4)
            tile = PhotoTile(art.np_to_qimage(art.apply_filter(base, name)), radius=16)
            tile.setCursor(Qt.ArrowCursor)
            tile.setAttribute(Qt.WA_TransparentForMouseEvents)
            v.addWidget(tile, 1)
            lbl = QLabel(name)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(heading(22, INK, 700))
            v.addWidget(lbl)
            grid.addWidget(card, i // self.COLUMNS, i % self.COLUMNS)
            cards.append(card)
        holder = QHBoxLayout()
        holder.addStretch(1)
        holder.addLayout(grid)
        holder.addStretch(1)
        lay.addLayout(holder, 1)
        self._group = OptionGroup(cards, lambda i: self._on_select(self._filters[i]))
        self._group.select(0)
        self.add_footer(lay, self._on_next, "Next", on_back=self.nav("frame"))

    def _load_filters(self) -> list[str]:
        """Load available filters (from database in future versions)."""
        return list(art.FILTER_NAMES)

    def _on_select(self, filter_name: str):
        self._selected_filter = filter_name
        self.logger.info("Filter selected: %s", filter_name)

    def _on_next(self):
        if not self._selected_filter:
            return
        mw = self.main_window()
        if mw is not None:
            mw.selected_filter = self._selected_filter
        self.go("instructions")
