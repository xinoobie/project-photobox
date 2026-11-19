"""Language Selection screen."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from app_core.config import Config
from app_core.utils import generate_session_id

from ..theme import INK, MUTED, heading, text_style
from ..widgets import FlagBadge, OptionCard, OptionGroup
from .base_screen import BaseScreen

config = Config.instance()

LANGS = [("id", "Bahasa Indonesia", "Indonesia"), ("en", "English", "English"), ("ja", "日本語", "Japanese")]


class LanguageScreen(BaseScreen):
    """Choose the language (id / en / ja)."""

    def setup_ui(self):
        lay = self.build_page("Pilih Bahasa / Language")
        lay.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(36)
        row.addStretch(1)
        cards = []
        for code, name, sub in LANGS:
            card = OptionCard()
            card.flex(220, 260, 360, 380)
            v = QVBoxLayout(card)
            v.setAlignment(Qt.AlignCenter)
            v.setSpacing(18)
            v.addStretch(1)
            v.addWidget(FlagBadge(code, 110), alignment=Qt.AlignCenter)
            n = QLabel(name)
            n.setAlignment(Qt.AlignCenter)
            n.setWordWrap(True)
            n.setStyleSheet(heading(32, INK, 700))
            v.addWidget(n)
            v.addStretch(1)
            row.addWidget(card)
            cards.append(card)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)

        self._codes = [c for c, _, _ in LANGS]
        self._group = OptionGroup(cards)
        current = str(config.language or "id")[:2]
        self._group.select(self._codes.index(current) if current in self._codes else 0)
        self.add_footer(lay, self._on_proceed, "Continue", on_back=self.nav("welcome"))

    def _on_proceed(self):
        mw = self.main_window()
        selected_lang = self._codes[max(self._group.index, 0)]
        Config.instance()._data["language"] = selected_lang
        try:
            import json

            config_path = Config.instance().data_dir / "config.json"
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(json.dumps({"language": selected_lang}, indent=2), encoding="utf-8")
            self.logger.info("Language set to: %s", selected_lang)
        except Exception as exc:
            self.logger.warning("Could not save language config: %s", exc)
        if mw is not None and not getattr(mw, "session_id", None):
            mw.session_id = generate_session_id("S")
        self.go("package")
