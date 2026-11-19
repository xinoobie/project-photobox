"""QR Gallery screen: scan to download the photos."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout

from app_core.config import Config

from ..theme import ACCENT, INK, MUTED, heading, text_style
from ..widgets import Button, GlassCard, PixmapView, QRWidget
from .base_screen import BaseScreen

config = Config.instance()


class QRCodeDownloadScreen(BaseScreen):
    """QR code + download / share, next to the finished card."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._gallery_url = None

    def setup_ui(self):
        lay = self.build_page()
        body = QHBoxLayout()
        body.setSpacing(48)

        qr_card = GlassCard(radius=28, shadow=False)
        qv = QVBoxLayout(qr_card)
        qv.setContentsMargins(24, 24, 24, 24)
        self._qr = QRWidget("https://xinoobie.example/gallery", 380)
        qv.addWidget(self._qr)
        body.addWidget(qr_card, 0, Qt.AlignVCenter)

        mid = QVBoxLayout()
        mid.setSpacing(14)
        mid.addStretch(1)
        t = QLabel("Scan QR Code")
        t.setStyleSheet(heading(46, INK, 800))
        mid.addWidget(t)
        for text in ("untuk mengunduh foto", "atau klik tombol di bawah"):
            lbl = QLabel(text)
            lbl.setStyleSheet(text_style(24, MUTED))
            mid.addWidget(lbl)
        mid.addSpacing(10)
        dl = Button("Download Gallery", "primary", icon="download", min_width=420)
        dl.clicked.connect(self._on_download)
        sh = Button("Share Link", "ghost", icon="share", min_width=420)
        sh.clicked.connect(self._on_share)
        mid.addWidget(dl, alignment=Qt.AlignLeft)
        mid.addWidget(sh, alignment=Qt.AlignLeft)
        self._note = QLabel("Link berlaku selama 7 hari")
        self._note.setStyleSheet(text_style(20, MUTED))
        mid.addWidget(self._note)
        mid.addStretch(1)
        body.addLayout(mid, 1)

        self._strip = PixmapView()
        self._strip.setMinimumWidth(240)
        body.addWidget(self._strip, 1)
        lay.addLayout(body, 1)
        self.add_footer(lay, self.nav("thank_you"), "Selesai", on_back=self._on_back, next_icon="check")

    def showEvent(self, event):
        super().showEvent(event)
        sid = getattr(self.main_window(), "session_id", None) or "S-UNKNOWN"
        self._gallery_url = f"https://xinoobie.example/gallery/{sid}"
        self._qr.set_data(self._gallery_url)
        self._strip.set_pixmap(self.result_pixmap(420))
        self._note.setText("Link berlaku selama 7 hari")

    def _on_back(self):
        """Go back to the printing screen."""
        self.go("printing")

    def _on_share(self):
        QApplication.clipboard().setText(self._gallery_url or "")
        self._note.setText("Link disalin ke clipboard")

    def _on_download(self):
        """Save the gallery QR code as a PNG file."""
        from PySide6.QtWidgets import QFileDialog

        save_path, _ = QFileDialog.getSaveFileName(
            self, "Simpan QR Code", str(config.data_dir / "qrcode"), "PNG Files (*.png)"
        )
        if not save_path:
            return
        try:
            self._qr.grab().save(save_path, "PNG")
            self.logger.info("QR code saved to %s", save_path)
            QMessageBox.information(self, "Selesai", "QR code berhasil disimpan!")
        except Exception as exc:
            self.logger.error("Failed to save QR code: %s", exc)
            QMessageBox.critical(self, "Error", f"Gagal menyimpan QR code: {exc}")
