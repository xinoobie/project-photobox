"""Start Session screen (shown when a new customer begins)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout

from app_core.config import Config
from app_core.utils import generate_session_id

from ..theme import ACCENT, INK, MUTED, heading, text_style
from ..widgets import Button, MascotSlot
from .base_screen import BaseScreen


class StartSessionScreen(BaseScreen):
    """Greets a new customer and starts a fresh session."""

    def setup_ui(self):
        lay = self.build_page("Mulai Sesi Baru", "Siap untuk berfoto?")
        lay.addWidget(MascotSlot("welcome"), 1)
        self._id_label = QLabel()
        self._id_label.setAlignment(Qt.AlignCenter)
        self._id_label.setStyleSheet(
            f"font-family:'JetBrains Mono','Consolas',monospace;{text_style(22, ACCENT, 700)}"
        )
        lay.addWidget(self._id_label)
        btn = Button("Mulai Sesi", "primary", icon_right="arrow-right", min_width=460, height=84, font_size=28)
        btn.clicked.connect(self._on_start)
        lay.addWidget(btn, alignment=Qt.AlignCenter)
        self._init_session_id()

    def _init_session_id(self):
        self.session_id = generate_session_id("S")
        self._id_label.setText(f"Sesi {self.session_id}")
        self.logger.info("Session ID generated: %s", self.session_id)

    def _on_start(self):
        mw = self.main_window()
        if mw is not None:
            self._init_session_id()
            mw.session_id = self.session_id
        self.go("package")
