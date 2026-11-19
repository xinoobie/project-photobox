"""Package Selection screen."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from app_core.config import Config
from app_core.logging_config import get_logger
from database.models import Package, Base, User, Role  # noqa: F401
from database.database import Database

from ..theme import ACCENT, INK, MUTED, heading, text_style
from ..widgets import OptionCard, OptionGroup, pill_label, icon_pixmap
from .base_screen import BaseScreen

config = Config.instance()
db = Database(config.db_path)
logger = get_logger("xinoobie.customer_interface.packages")


def _load_packages():
    """Placeholder packages (Phase 1). Replace with a database query later."""
    return {
        "Basic": {"id": 1, "name": "Basic", "label": "1 Strip", "photo_count": 1,
                  "price": 20000, "retake_limit": 2, "icon": "image"},
        "Standard": {"id": 2, "name": "Standard", "label": "2 Strip", "photo_count": 2,
                     "price": 35000, "retake_limit": 3, "icon": "image", "recommended": True},
        "Premium": {"id": 3, "name": "Premium", "label": "4 Strip", "photo_count": 4,
                    "price": 50000, "retake_limit": 5, "icon": "sparkles"},
    }


def rupiah(value: float) -> str:
    return "Rp " + f"{value:,.0f}".replace(",", ".")


class PackageScreen(BaseScreen):
    """Pick a photo package."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._selected_package = None
        self._packages = _load_packages()

    def setup_ui(self):
        lay = self.build_page("Pilih Paket Foto")
        lay.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(36)
        row.addStretch(1)
        cards = []
        for name, data in self._packages.items():
            cards.append(self._create_package_widget(name, data))
            row.addWidget(cards[-1])
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        self._names = list(self._packages)
        self._group = OptionGroup(cards, self._on_index)
        rec = next((i for i, d in enumerate(self._packages.values()) if d.get("recommended")), 0)
        self._group.select(rec)
        self.add_footer(lay, self._on_next, "Next", on_back=self.nav("language"))

    def _create_package_widget(self, pkg_name: str, pkg_data: dict) -> OptionCard:
        card = OptionCard()
        card.flex(240, 300, 380, 470)
        v = QVBoxLayout(card)
        v.setContentsMargins(24, 22, 24, 26)
        v.setSpacing(6)
        v.setAlignment(Qt.AlignHCenter)
        if pkg_data.get("recommended"):
            v.addWidget(pill_label("Recommended", ACCENT), alignment=Qt.AlignHCenter)
        else:
            v.addSpacing(34)
        ic = QLabel()
        ic.setAlignment(Qt.AlignCenter)
        ic.setPixmap(icon_pixmap(pkg_data.get("icon", "image"), ACCENT, 64, 1.8))
        v.addWidget(ic)
        for text, style in (
            (pkg_name, heading(36, INK, 800)),
            (pkg_data["label"], text_style(22, MUTED, 600)),
            (rupiah(pkg_data["price"]), heading(40, ACCENT, 800)),
            (f"Retake: {pkg_data['retake_limit']}x", text_style(20, MUTED, 500)),
        ):
            lbl = QLabel(text)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(style)
            v.addWidget(lbl)
        v.addStretch(1)
        return card

    def _on_index(self, i: int):
        name = self._names[i]
        self._selected_package = self._packages[name]
        self.logger.info("Package selected: %s (%s)", name, self._selected_package["price"])

    def _on_select(self, pkg_name: str, pkg_data: dict):
        self._group.select(self._names.index(pkg_name))

    def _on_next(self):
        if not self._selected_package:
            return
        mw = self.main_window()
        if mw is not None:
            mw.package = self._selected_package
        self.go("layout")
