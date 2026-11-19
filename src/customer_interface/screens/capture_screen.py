"""Capture screen: shows the photos just taken, with retake / continue."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from app_core.config import Config

from ..theme import INK, MUTED
from ..widgets import Button, PhotoTile, title_block
from .base_screen import BaseScreen

config = Config.instance()


class CaptureScreen(BaseScreen):
    """Review the shots right after the countdown."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._captured_photos = []
        self._retake_limit = 3

    def setup_ui(self):
        self._lay = self.build_page()
        self._title_holder = QVBoxLayout()
        self._lay.addLayout(self._title_holder)
        self._row = QHBoxLayout()
        self._row.setSpacing(28)
        self._lay.addLayout(self._row, 1)

        btns = QHBoxLayout()
        btns.setSpacing(20)
        btns.addStretch(1)
        retake = Button("Retake", "ghost", icon="refresh", min_width=240)
        retake.clicked.connect(self._on_retake)
        gallery = Button("Lihat Galeri", "ghost", icon="image", min_width=280)
        gallery.clicked.connect(self._on_gallery)
        cont = Button("Lanjut", "primary", icon_right="arrow-right", min_width=300)
        cont.clicked.connect(self._on_continue)
        for b in (retake, gallery, cont):
            btns.addWidget(b)
        btns.addStretch(1)
        self._lay.addLayout(btns)

    def showEvent(self, event):
        super().showEvent(event)
        self._populate()

    def _populate(self):
        for lay in (self._title_holder, self._row):
            while lay.count():
                item = lay.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
        mw = self.main_window()
        count = int((getattr(mw, "package", None) or {}).get("photo_count", 2))
        imgs = self.photos(count)
        self._captured_photos = imgs
        self._title_holder.addWidget(title_block("Foto Berhasil!", f"{len(imgs)} foto sudah diambil"))
        self._row.addStretch(1)
        for im in imgs:
            tile = PhotoTile(im, radius=26)
            tile.setCursor(Qt.ArrowCursor)
            tile.setMinimumSize(150, 190)
            tile.setMaximumSize(340, 425)
            self._row.addWidget(tile)
        self._row.addStretch(1)

    def _on_retake(self):
        self.go("retake")

    def _on_gallery(self):
        self.go("photo_selection")

    def _on_continue(self):
        self.go("photo_selection")


class CaptureStageScreen(CaptureScreen):
    """Kept for backwards compatibility with the screens registry."""
