"""Photo Review screen: choose the best shots."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app_core.config import Config

from ..theme import INK, MUTED, heading, text_style
from ..widgets import Button, GlassCard, PhotoTile
from .base_screen import BaseScreen

config = Config.instance()


class PhotoSelectionScreen(BaseScreen):
    """Tap photos to pick the ones that go on the print."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._photos = []
        self._selected: list[int] = []
        self._slots = 2

    def setup_ui(self):
        lay = self.build_page()
        body = QHBoxLayout()
        body.setSpacing(40)

        self._grid_card = GlassCard(radius=28, shadow=False)
        self._grid = QGridLayout(self._grid_card)
        self._grid.setContentsMargins(18, 18, 18, 18)
        self._grid.setSpacing(14)
        body.addWidget(self._grid_card, 6)

        right = QVBoxLayout()
        right.setSpacing(18)
        right.addStretch(1)
        t = QLabel("Pilih Foto Terbaik")
        t.setStyleSheet(heading(40, INK, 800))
        right.addWidget(t)
        self._hint = QLabel()
        self._hint.setStyleSheet(text_style(22, MUTED))
        right.addWidget(self._hint)
        self._slots_row = QHBoxLayout()
        self._slots_row.setSpacing(14)
        right.addLayout(self._slots_row)
        right.addSpacing(10)
        retake = Button("Retake", "ghost", icon="refresh", min_width=360)
        retake.clicked.connect(self.nav("retake"))
        right.addWidget(retake)
        self._next = Button("Next", "primary", icon_right="arrow-right", min_width=360)
        self._next.clicked.connect(self._on_next)
        right.addWidget(self._next)
        right.addStretch(1)
        body.addLayout(right, 4)
        lay.addLayout(body, 1)

    def showEvent(self, event):
        super().showEvent(event)
        mw = self.main_window()
        self._slots = int((getattr(mw, "package", None) or {}).get("photo_count", 2))
        self._photos = self.photos(4)
        self._slots = max(1, min(self._slots, len(self._photos)))
        self._selected = []
        self._build_grid()
        self._refresh()

    def _build_grid(self):
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._tiles = []
        cols = 2
        for i, im in enumerate(self._photos):
            tile = PhotoTile(im, radius=22)
            tile.clicked.connect(self.cb(self._toggle, i))
            self._grid.addWidget(tile, i // cols, i % cols)
            self._tiles.append(tile)

    def _toggle(self, i: int):
        if i in self._selected:
            self._selected.remove(i)
        else:
            if len(self._selected) >= self._slots:
                self._selected.pop(0)
            self._selected.append(i)
        self._refresh()

    def _refresh(self):
        for n, tile in enumerate(self._tiles):
            tile.set_order(self._selected.index(n) + 1 if n in self._selected else 0)
        self._hint.setText(f"Pilih {self._slots} foto  ({len(self._selected)}/{self._slots})")
        while self._slots_row.count():
            item = self._slots_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for k in range(self._slots):
            slot = QWidget()
            slot.setFixedSize(110, 140)
            if k < len(self._selected):
                lay = QVBoxLayout(slot)
                lay.setContentsMargins(0, 0, 0, 0)
                t = PhotoTile(self._photos[self._selected[k]], radius=14)
                t.setCursor(Qt.ArrowCursor)
                lay.addWidget(t)
            else:
                slot.setStyleSheet("background:rgba(124,108,242,0.10);border:2px dashed rgba(124,108,242,0.45);border-radius:14px;")
            self._slots_row.addWidget(slot)
        self._slots_row.addStretch(1)

    def _on_next(self):
        if not self._selected:   # nothing picked: take the first photos
            self._selected = list(range(self._slots))
        mw = self.main_window()
        if mw is not None:
            mw.selected_photos = [self._photos[i] for i in self._selected]
        self.go("photo_editor")
