"""Thank You screen."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from app_core.config import Config
from app_core.utils import generate_session_id
import logging

from ..theme import ACCENT, INK, MUTED, text_style
from ..widgets import Button, MascotSlot, script_label, script_style
from .base_screen import BaseScreen

config = Config.instance()
logger = logging.getLogger("xinoobie.customer_interface.thank_you")


class ThankYouScreen(BaseScreen):
    """Say goodbye and go back to the menu."""

    def setup_ui(self):
        lay = self.build_page()
        body = QHBoxLayout()
        body.setSpacing(40)
        left = QVBoxLayout()
        left.addStretch(1)
        self._big = script_label("Terima Kasih!", 96, INK)
        self._small = script_label("Sampai jumpa lagi!", 46, "#4B3FC4")
        left.addWidget(self._big)
        left.addWidget(self._small)
        left.addSpacing(20)
        btn = Button("Kembali ke Menu", "primary", icon="home", min_width=440, height=84, font_size=28)
        btn.clicked.connect(self._on_new_session)
        left.addWidget(btn, alignment=Qt.AlignLeft)
        self._sid = QLabel()
        self._sid.setStyleSheet(text_style(18, MUTED))
        left.addWidget(self._sid)
        left.addStretch(1)
        body.addLayout(left, 6)
        body.addWidget(MascotSlot("thanks"), 5)
        lay.addLayout(body, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        h = self.height()
        self._big.setStyleSheet(script_style(max(52, min(96, int(h * 0.089))), INK))
        self._small.setStyleSheet(script_style(max(28, min(46, int(h * 0.043))), "#4B3FC4"))

    def showEvent(self, event):
        super().showEvent(event)
        self._sid.setText(f"Sesi {self._session_id}")

    @property
    def _session_id(self):
        """Get the session ID from main window."""
        return getattr(self.main_window(), "session_id", "S-UNKNOWN")

    def _on_new_session(self):
        """Start a new session."""
        mw = self.main_window()
        if mw is not None:
            mw.session_id = generate_session_id("S")
            for attr in ("selected_photos", "captured_photos", "final_edits"):
                setattr(mw, attr, None)   # nothing from the last customer carries over
            logger.info("New session started: %s", mw.session_id)
        self.go("start")

    def _on_exit(self):
        """Exit the application."""
        from PySide6.QtWidgets import QApplication

        QApplication.quit()
