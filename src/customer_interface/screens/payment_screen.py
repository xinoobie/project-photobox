"""Payment screen: choose a method, scan / pay."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout

from app_core.config import Config

from ..theme import ACCENT, INK, MUTED, heading, text_style
from ..widgets import GlassCard, OptionCard, OptionGroup, QRWidget, icon_pixmap
from .base_screen import BaseScreen
from .package_screen import rupiah

from payment_engine import PaymentManager

config = Config.instance()

METHODS = [("cash", "Cash (Tunai)"), ("qr", "QRIS"), ("wallet", "E-Wallet"), ("card", "Payment Gateway")]


class PaymentScreen(BaseScreen):
    """Payment method list on the left, QR / instructions on the right."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._selected_method = None
        self._package = None
        self._amount = 0.0

    def setup_ui(self):
        lay = self.build_page("Pilih Metode Pembayaran")
        body = QHBoxLayout()
        body.setSpacing(40)

        left = QVBoxLayout()
        left.setSpacing(16)
        left.addStretch(1)
        cards = []
        for icon_name, label in METHODS:
            c = OptionCard(radius=22)
            c.setMinimumHeight(96)
            r = QHBoxLayout(c)
            r.setContentsMargins(28, 0, 28, 0)
            r.setSpacing(20)
            ic = QLabel()
            ic.setPixmap(icon_pixmap(icon_name, ACCENT, 38, 2))
            t = QLabel(label)
            t.setStyleSheet(heading(28, INK, 700))
            r.addWidget(ic)
            r.addWidget(t, 1)
            left.addWidget(c)
            cards.append(c)
        left.addStretch(1)
        body.addLayout(left, 5)

        self._panel = GlassCard(radius=28, shadow=False)
        pv = QVBoxLayout(self._panel)
        pv.setContentsMargins(32, 28, 32, 28)
        pv.setSpacing(12)
        self._qr = QRWidget("xinoobie://pay", 300)
        pv.addWidget(self._qr, 1, Qt.AlignHCenter)
        self._panel_title = QLabel()
        self._panel_title.setAlignment(Qt.AlignCenter)
        self._panel_title.setWordWrap(True)
        self._panel_title.setStyleSheet(text_style(22, MUTED, 600))
        pv.addWidget(self._panel_title)
        self._total = QLabel()
        self._total.setAlignment(Qt.AlignCenter)
        self._total.setStyleSheet(heading(44, ACCENT, 800))
        pv.addWidget(self._total)
        self._amount_input = QLineEdit()
        self._amount_input.setAlignment(Qt.AlignCenter)
        self._amount_input.setPlaceholderText("Jumlah tunai")
        self._amount_input.setMaximumWidth(360)
        pv.addWidget(self._amount_input, alignment=Qt.AlignCenter)
        body.addWidget(self._panel, 4)
        lay.addLayout(body, 1)

        self._group = OptionGroup(cards, self._on_method_changed)
        self.add_footer(lay, self._on_pay, "Continue", on_back=self.nav("final_preview"))
        self._group.select(1)

    def showEvent(self, event):
        super().showEvent(event)
        self._package = self._get_selected_package()
        self._on_method_changed(max(self._group.index, 0))

    def _get_selected_package(self):
        """Get the currently selected package from main window."""
        return getattr(self.main_window(), "package", None)

    def _on_method_changed(self, index: int = -1):
        """Update the right panel for the chosen method."""
        index = self._group.index if index < 0 else index
        key, label = METHODS[index]
        self._selected_method = label
        price = float((self._package or {}).get("price", 0))
        self._total.setText(rupiah(price))
        is_cash, is_qris = key == "cash", key == "qr"
        self._qr.setVisible(is_qris)
        self._amount_input.setVisible(is_cash)
        if is_cash:
            self._amount_input.setText(str(int(price)) if price else "")
            self._panel_title.setText("Serahkan uang tunai kepada operator,\nlalu tekan Continue")
        elif is_qris:
            sid = getattr(self.main_window(), "session_id", "S-UNKNOWN")
            self._qr.set_data(f"xinoobie://pay/{sid}/{int(price)}")
            self._panel_title.setText("Scan untuk melakukan pembayaran")
        else:
            self._panel_title.setText(f"Pembayaran via {label}\nakan diproses setelah Continue")
        self.logger.info("Payment method selected: %s", label)

    def _on_pay(self):
        """Handle payment confirmation."""
        price = float((self._package or {}).get("price", 0))
        text = self._amount_input.text().replace(",", "").replace(".", "").strip()
        self._amount = float(text) if (self._amount_input.isVisible() and text.isdigit()) else price
        self.logger.info("Payment confirmed: %s %s", self._selected_method, self._amount)

        # Record the transaction on the payment engine, then move to printing.
        pm = PaymentManager()
        session_id = getattr(self.main_window(), "session_id", "S-UNKNOWN")
        method_id = self._selected_method.lower().replace(" ", "_")
        txn = pm.create_transaction(
            session_id=session_id,
            package_name=(self._package or {}).get("name", "Default"),
            amount=self._amount,
            payment_method=method_id,
        )
        pm.verify_payment(txn.id, self._amount)
        self.logger.info("Payment recorded: %s (status=%s)", txn.id, txn.status)

        self.go("printing")
