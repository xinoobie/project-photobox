"""Printing screen: drives a real print job from the printing engine.

Flow: payment -> printing -> qr_download -> thank_you

The progress bar is fed by the printing engine (a backend updating the job's
``progress``), not by a fake timer.  When the job reaches a terminal state the
screen hands off to the QR gallery.
"""

from __future__ import annotations

import tempfile

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QVBoxLayout

from app_core.config import Config
from app_core.logging_config import get_logger

from printing_engine import get_print_manager, PrintStatus
from ..theme import ACCENT, INK, MUTED, heading, text_style
from ..widgets import PrinterArt, icon_pixmap
from .base_screen import BaseScreen

config = Config.instance()
logger = get_logger("xinoobie.customer_interface.screens.PrintingScreen")


class PrintingScreen(BaseScreen):
    """Shows print progress, then moves on to the QR gallery."""

    TICK_MS = 100          # used by the legacy simulated path
    POLL_MS = 250          # UI polls the engine's job status
    DONE_DELAY_MS = 1400   # pause after completion before leaving

    def __init__(self, parent=None):
        super().__init__(parent)
        self._job = None
        self._printing = False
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
        lay.addWidget(self._pct, alignment=Qt.AlignCenter)
        lay.addStretch(1)

    def showEvent(self, event):
        super().showEvent(event)
        self._printing = True
        self._title.setText("Mencetak Foto...")
        self._sub.setText("Menyiapkan printer...")
        self._set_progress(0)
        self._start_print()

    def hideEvent(self, event):
        self._timer.stop()
        self._printing = False
        super().hideEvent(event)

    def _start_print(self):
        mw = self.main_window()
        session_id = getattr(mw, "session_id", None) or "unknown"
        photos = getattr(mw, "selected_photos", None) or []
        manager = get_print_manager()

        photo_path = self._first_photo_to_path(photos)
        try:
            self._job = manager.add_job(
                session_id=session_id,
                photo_path=photo_path,
                quantity=1,
                paper_size="A6",
                resolution=config.printing_settings.get("default_resolution", 600),
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.error("Failed to enqueue print job: %s", exc)
            self._sub.setText("Gagal memulai cetak.")
            QTimer.singleShot(self.DONE_DELAY_MS, self._on_done)
            return

        self._sub.setText("Sedang mencetak...")
        self._timer.start(self.POLL_MS)

    def _tick(self):
        if self._job is None or self._job.status in (PrintStatus.CANCELLED,):
            self._timer.stop()
            self._on_error("Cetak dibatalkan.")
            QTimer.singleShot(self.DONE_DELAY_MS, self._on_done)
            return

        job = self._job
        self._set_progress(int(round(job.progress)))
        state = {"pending": "Menunggu printer...", "printing": "Mencetak...", "completed": "Selesai!", "failed": "Cetak gagal", "cancelled": "Dibatalkan"}
        self._sub.setText(state.get(job.status, "Mencetak..."))

        if job.status == PrintStatus.COMPLETED:
            self._timer.stop()
            self._title.setText("Selesai!")
            self._sub.setText("Foto kamu sudah tercetak")
            QTimer.singleShot(self.DONE_DELAY_MS, self._on_done)
        elif job.status == PrintStatus.FAILED:
            self._timer.stop()
            self._title.setText("Cetak gagal")
            self._sub.setText(
                f"{job.error or 'Coba lagi.'} · {job.attempts}/{job.max_attempts} percobaan"
            )
            QTimer.singleShot(self.DONE_DELAY_MS, self._on_done)

    def _on_error(self, message: str):
        self._title.setText("Cetak gagal")
        self._sub.setText(message)

    def _on_done(self):
        """Leave to the QR gallery (printing finished, or skipped)."""
        if self._printing:
            self._printing = False
            self.logger.info("Print finished")
            self.go("qr_download")

    def _first_photo_to_path(self, photos):
        """Turn the first selected photo into a PNG path the backend can dump."""
        from PySide6.QtGui import QPixmap

        if photos:
            photo = photos[0]
            if isinstance(photo, QPixmap):
                photo = photo.toImage()
            if isinstance(photo, QImage):
                tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
                tmp.close()
                if photo.save(tmp.name, "PNG"):
                    return tmp.name
        # Fallback: a quiet placeholder frame so the flow never dead-ends.
        img = QImage(420, 300, QImage.Format_RGB32)
        img.fill(QColor(30, 41, 59).toArgb32())
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp.close()
        img.save(tmp.name, "PNG")
        return tmp.name

    def _set_progress(self, value: int):
        self._bar.setValue(value)
        self._pct.setText(f"{value}%")


# Keep the legacy attribute name in case something outside this file reads it.
PrintingScreen.STEP = 1.6
