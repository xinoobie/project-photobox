"""Retake screen: redo any photo you are not happy with."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from app_core.config import Config

from ..widgets import Button, PhotoTile, title_block
from .base_screen import BaseScreen

config = Config.instance()


class RetakeScreen(BaseScreen):
    """Pick which photo to retake (limited by the package's retake count)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._retakes_left = 3

    def setup_ui(self):
        self._lay = self.build_page()
        self._title_holder = QVBoxLayout()
        self._lay.addLayout(self._title_holder)
        self._row = QHBoxLayout()
        self._row.setSpacing(28)
        self._lay.addLayout(self._row, 1)
        self.add_footer(self._lay, self._on_next, "Lanjut", on_back=self.nav("capture"))

    def showEvent(self, event):
        super().showEvent(event)
        for lay in (self._title_holder, self._row):
            while lay.count():
                item = lay.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
        mw = self.main_window()
        pkg = getattr(mw, "package", None) or {}
        self._retakes_left = int(pkg.get("retake_limit", 3))
        imgs = self.photos(int(pkg.get("photo_count", 2)))
        self._title_holder.addWidget(title_block("Ulangi Foto?", f"Sisa retake: {self._retakes_left}x"))
        self._row.addStretch(1)
        for idx, im in enumerate(imgs):
            col = QVBoxLayout()
            col.setSpacing(14)
            tile = PhotoTile(im, radius=24)
            tile.setCursor(Qt.ArrowCursor)
            tile.setMinimumSize(140, 175)
            tile.setMaximumSize(300, 375)
            col.addWidget(tile)
            btn = Button("Ulangi", "ghost", icon="refresh", height=60, font_size=20)
            btn.clicked.connect(self.cb(self._on_retake, idx))
            col.addWidget(btn)
            self._row.addLayout(col)
        self._row.addStretch(1)

    def _on_retake(self, idx: int):
        if self._retakes_left <= 0:
            return
        self._retakes_left -= 1
        self.logger.info("Retake photo %d (%d left)", idx + 1, self._retakes_left)
        self.go("capture")

    def _on_next(self):
        self.go("photo_selection")
