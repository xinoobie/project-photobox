"""Printing screen: progress while the photo prints."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QVBoxLayout

from app_core.config import Config

from ..theme import ACCENT, INK, MUTED, heading, text_style
from ..widgets import PrinterArt, icon_pixmap
from .base_screen import BaseScreen

config = Config.instance()


class PrintingScreen(BaseScreen):
    """Shows print progress, then moves on to the QR gallery.

    Progress is simulated until the printing engine reports real job status.
    """

    TICK_MS = 100
    STEP = 1.6   # percent per tick -> ~6 s

    def __init__(self, parent=None):
        super().__init__(parent)
        self._print_queue = []
        self._printing = False
        self._progress_value = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def setup_ui(self):
        lay = self.build_page()
        lay.addStretch(1)
        self._icon = QLabel()
        self._icon.setAlignment(Qt.AlignCenter)
        self._icon.setPixmap(icon_pixmap("check-circle", INK, 64, 1.6))
        lay.addWidget(self._icon)
        self._title = QLabel("Mencetak Foto...")
        self._title.setAlignment(Qt.AlignCenter)
        self._title.setStyleSheet(heading(48, INK, 800))
        lay.addWidget(self._title)
        self._sub = QLabel("Mohon tunggu sebentar")
        self._sub.setAlignment(Qt.AlignCenter)
        self._sub.setStyleSheet(text_style(24, MUTED))
        lay.addWidget(self._sub)
        lay.addWidget(PrinterArt(), 3)
        self._bar = QProgressBar()
        self._bar.setRange(0, 100)
        self._bar.setMinimumWidth(720)
        self._bar.setMaximumWidth(900)
        lay.addWidget(self._bar, alignment=Qt.AlignCenter)
        self._pct = QLabel("0%")
        self._pct.setAlignment(Qt.AlignCenter)
        self._pct.setStyleSheet(heading(28, INK, 700))
        lay.addWidget(self._pct)
        lay.addStretch(1)

    def showEvent(self, event):
        super().showEvent(event)
        self._progress_value = 0.0
        self._printing = True
        self._title.setText("Mencetak Foto...")
        self._sub.setText("Mohon tunggu sebentar")
        self._set_progress(0)
        self._timer.start(self.TICK_MS)

    def hideEvent(self, event):
        self._timer.stop()
        self._printing = False
        super().hideEvent(event)

    def _set_progress(self, value: int):
        self._bar.setValue(value)
        self._pct.setText(f"{value}%")

    def _tick(self):
        self._progress_value = min(100.0, self._progress_value + self.STEP)
        self._set_progress(int(self._progress_value))
        if self._progress_value >= 100:
            self._timer.stop()
            self._title.setText("Selesai!")
            self._sub.setText("Foto kamu sudah tercetak")
            QTimer.singleShot(1400, self._on_print)

    def _on_print(self):
        """Printing finished (or skipped): go to the QR gallery."""
        if self._printing:
            self._printing = False
            self.logger.info("Print finished")
            self.go("qr_download")
