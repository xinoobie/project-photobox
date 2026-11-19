"""Welcome Screen: mascot, script headline and the big Start button."""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QVBoxLayout

from .. import art
from ..theme import INK, MUTED, text_style
from ..widgets import Button, MascotSlot, PixmapView, script_label, script_style
from .base_screen import BaseScreen


def _decor_strips() -> QPixmap:
    """Two small tilted photo strips (decoration, as in the poster)."""
    pm = QPixmap(420, 640)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    for i, (style, x, y, rot) in enumerate((("Pink Bloom", 70, 30, -7), ("Sky Pastel", 210, 90, 6))):
        strip = art.render_strip([art.sample_portrait(240, 300, i * 2 + k) for k in range(3)],
                                 style, 180, 520, caption="", cols=1)
        p.save()
        p.translate(QPointF(x + 90, y + 260))
        p.rotate(rot)
        p.drawPixmap(-90, -260, strip)
        p.restore()
    p.end()
    return pm


class WelcomeScreen(BaseScreen):
    """First screen: Start Photo / Language / Info."""

    def setup_ui(self):
        lay = self.build_page()
        body = QHBoxLayout()
        body.setSpacing(40)
        body.addWidget(MascotSlot("welcome"), 4)

        right = QVBoxLayout()
        right.addStretch(1)
        self._headline = script_label("Capture\nYour Best\nMoments!", 84)
        right.addWidget(self._headline)
        sub = QLabel("More Than Just a Photo")
        sub.setStyleSheet(text_style(26, MUTED))
        right.addWidget(sub)
        right.addSpacing(18)

        start = Button("Start Photo", "primary", icon="plus", icon_right="arrow-right", min_width=520, height=84, font_size=28)
        start.clicked.connect(self._on_start_clicked)
        right.addWidget(start, alignment=Qt.AlignLeft)

        row = QHBoxLayout()
        row.setSpacing(18)
        lang = Button("Language", "ghost", icon="globe", height=64, font_size=22)
        lang.clicked.connect(self._on_lang_clicked)
        info = Button("Info", "ghost", icon="info", height=64, font_size=22)
        info.clicked.connect(self._on_info)
        row.addWidget(lang)
        row.addWidget(info)
        row.addStretch(1)
        right.addLayout(row)
        right.addStretch(1)
        body.addLayout(right, 6)

        decor = PixmapView(_decor_strips())
        decor.setMinimumWidth(300)
        body.addWidget(decor, 3)
        lay.addLayout(body, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        size = max(44, min(84, int(self.height() * 0.078)))     # 84 px at 1080p, ~60 px at 768p
        self._headline.setStyleSheet(script_style(size))

    def _on_lang_clicked(self):
        self.go("language")

    def _on_start_clicked(self):
        # Start by going to language selection (to set language properly)
        self.go("language")

    def _on_info(self):
        from app_core.config import Config

        cfg = Config.instance()
        QMessageBox.information(self, "Info", f"{cfg.app_name}\nVersi {cfg.app_version}\nCapture · Create · Share")
