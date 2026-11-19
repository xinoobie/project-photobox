"""Instructions screen: pose tips before the camera starts."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from app_core.config import Config

from ..theme import ACCENT, ACCENT_SOFT, INK, MUTED, heading, text_style
from ..widgets import OptionCard, icon_pixmap
from .base_screen import BaseScreen

TIPS = [
    ("hand", "Pose V", "Angkat tanda peace di dekat wajah"),
    ("smile", "Smile", "Tersenyum lebar, rileks saja"),
    ("eye", "Look Here", "Lihat ke arah kamera"),
]


class InstructionsScreen(BaseScreen):
    """Three quick tips, then on to the camera."""

    def setup_ui(self):
        lay = self.build_page("Siap Berfoto?", "Ikuti tips berikut untuk hasil terbaik")
        lay.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(36)
        row.addStretch(1)
        for icon_name, title, desc in TIPS:
            card = OptionCard(badge=False)
            card.setCursor(Qt.ArrowCursor)
            card.flex(220, 280, 360, 360)
            v = QVBoxLayout(card)
            v.setAlignment(Qt.AlignCenter)
            v.setSpacing(14)
            circle = QLabel()
            circle.setFixedSize(110, 110)
            circle.setAlignment(Qt.AlignCenter)
            circle.setStyleSheet(f"background:{ACCENT_SOFT};border-radius:55px;")
            circle.setPixmap(icon_pixmap(icon_name, ACCENT, 56, 1.8))
            v.addWidget(circle, alignment=Qt.AlignCenter)
            for text, style in ((title, heading(34, INK, 800)), (desc, text_style(20, MUTED))):
                lbl = QLabel(text)
                lbl.setAlignment(Qt.AlignCenter)
                lbl.setWordWrap(True)
                lbl.setStyleSheet(style)
                v.addWidget(lbl)
            row.addWidget(card)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        self.add_footer(lay, self._on_next, "Mulai", on_back=self.nav("filter"), next_icon="camera")

    def _on_next(self):
        self.go("live_preview")
