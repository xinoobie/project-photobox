"""Final Preview screen: the finished card, then edit or pay."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from app_core.config import Config

from ..theme import ACCENT, INK, MUTED, heading, text_style
from ..widgets import Button, PixmapView
from .base_screen import BaseScreen
from .package_screen import rupiah

config = Config.instance()


class FinalPreviewScreen(BaseScreen):
    """Shows exactly what will be printed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap = None

    def setup_ui(self):
        lay = self.build_page()
        body = QHBoxLayout()
        body.setSpacing(60)
        self._view = PixmapView()
        self._view.setMinimumWidth(420)
        body.addWidget(self._view, 4)

        right = QVBoxLayout()
        right.setSpacing(16)
        right.addStretch(1)
        t = QLabel("Hasil Akhir")
        t.setStyleSheet(heading(48, INK, 800))
        right.addWidget(t)
        self._summary = QLabel()
        self._summary.setStyleSheet(text_style(24, MUTED, 500))
        right.addWidget(self._summary)
        self._price = QLabel()
        self._price.setStyleSheet(heading(54, ACCENT, 800))
        right.addWidget(self._price)
        right.addSpacing(14)
        edit = Button("Edit", "ghost", icon="sliders", min_width=380)
        edit.clicked.connect(self._on_edit)
        pay = Button("Bayar", "primary", icon_right="arrow-right", min_width=380, height=84, font_size=28)
        pay.clicked.connect(self._on_payment)
        right.addWidget(edit, alignment=Qt.AlignLeft)
        right.addWidget(pay, alignment=Qt.AlignLeft)
        right.addStretch(1)
        body.addLayout(right, 4)
        lay.addLayout(body, 1)

    def showEvent(self, event):
        super().showEvent(event)
        mw = self.main_window()
        pkg = getattr(mw, "package", None) or {}
        self._pixmap = self.result_pixmap(560)
        self._view.set_pixmap(self._pixmap)
        self._summary.setText(f"Paket {pkg.get('name', '-')}  ·  {pkg.get('label', '')}")
        self._price.setText(rupiah(pkg.get("price", 0)))

    def _on_edit(self):
        self.go("photo_editor")

    def _on_payment(self):
        self.go("payment")
