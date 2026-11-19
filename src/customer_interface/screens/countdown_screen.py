"""Countdown screen: big glowing ring, then the camera fires."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel

from ..theme import heading
from ..widgets import CountdownRing
from .base_screen import BaseScreen


class CountdownScreen(BaseScreen):
    """3 - 2 - 1, then the capture screen."""

    START_VALUE = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self._countdown_timer = QTimer(self)
        self._countdown_timer.timeout.connect(self._countdown_tick)
        self._countdown_value = self.START_VALUE

    def setup_ui(self):
        lay = self.build_page(dark=True, shadow=False)
        lay.addStretch(1)
        self.ring = CountdownRing(self.START_VALUE)
        lay.addWidget(self.ring, 3, alignment=Qt.AlignCenter)
        self.ready_label = QLabel("Get Ready!")
        self.ready_label.setAlignment(Qt.AlignCenter)
        self.ready_label.setStyleSheet(heading(56, "#FFFFFF", 800))
        lay.addWidget(self.ready_label)
        lay.addStretch(1)

    def showEvent(self, event):
        """Every visit starts a fresh 3-2-1."""
        super().showEvent(event)
        self._countdown_value = self.START_VALUE
        self.ring.set_value(self._countdown_value)
        self._countdown_timer.start(1000)

    def hideEvent(self, event):
        self._countdown_timer.stop()
        super().hideEvent(event)

    def _countdown_tick(self):
        """Decrement countdown every second."""
        self._countdown_value -= 1
        if self._countdown_value <= 0:
            self._countdown_value = 0
            self._on_countdown_complete()
            return
        self.ring.set_value(self._countdown_value)
        self.logger.info("Countdown: %d", self._countdown_value)

    def _on_countdown_complete(self):
        self._countdown_timer.stop()
        self.ring.set_value(0)
        self.logger.info("Countdown complete - trigger capture")
        self._transition_to_capture()

    def _transition_to_capture(self):
        self.go("capture")


class CountDownStageScreen(CountdownScreen):
    """Kept for backwards compatibility with the screens registry."""
