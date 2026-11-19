"""Base Screen class for all customer screens (Xinoobie Photobooth look)."""

from __future__ import annotations

import logging
import weakref
from typing import Callable, Optional

from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from .. import art
from ..theme import THEME_QSS
from ..widgets import AppHeader, Button, GlassCard, RoundButton, app_background, title_block

__all__ = ["BaseScreen", "ScreenId"]


class ScreenId(str):
    """Identifier for a customer screen."""

    WELCOME = "welcome"
    LANGUAGE = "language"
    START = "start"
    PACKAGE = "package"
    LAYOUT = "layout"
    FRAME = "frame"
    FILTER = "filter"
    INSTRUCTIONS = "instructions"
    LIVE_PREVIEW = "live_preview"
    COUNTDOWN = "countdown"
    CAPTURE = "capture"
    PHOTO_SELECTION = "photo_selection"
    RETAKE = "retake"
    PHOTO_EDITOR = "photo_editor"
    FINAL_PREVIEW = "final_preview"
    PAYMENT = "payment"
    PRINTING = "printing"
    QR_DOWNLOAD = "qr_download"
    THANK_YOU = "thank_you"


class BaseScreen(QWidget):
    """Paints the purple studio background and offers page/footer/navigation helpers."""

    dark = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self.logger = logging.getLogger(
            f"xinoobie.customer_interface.screens.{self.__class__.__name__}"
        )
        self.setStyleSheet(THEME_QSS)
        self.setMinimumSize(1280, 720)

    def setup_ui(self):
        """Subclasses should build their UI here."""
        raise NotImplementedError

    def paintEvent(self, _event):
        QPainter(self).drawPixmap(0, 0, app_background(self.width(), self.height(), self.dark))

    # ---- navigation ------------------------------------------------------
    def main_window(self):
        from ..main_window import MainApplicationWindow

        w = self.parent()
        while w:
            if isinstance(w, MainApplicationWindow):
                return w
            w = w.parent()
        return None

    def nav(self, name: str) -> Callable:
        """Slot that navigates to ``name``. Holds the screen only weakly.

        A plain ``lambda: self.go(...)`` connected to a child's signal keeps the screen alive
        through a C++ connection Python's GC cannot see; PySide then tears objects down in the
        wrong order at exit. Always connect navigation with ``self.nav(...)`` / ``self.cb(...)``.
        """
        ref = weakref.ref(self)

        def _go(*_args):
            screen = ref()
            if screen is not None:
                screen.go(name)
        return _go

    def cb(self, method: Callable, *args) -> Callable:
        """Weak slot calling ``method(*args)`` (``method`` must be a bound method)."""
        ref = weakref.WeakMethod(method)

        def _call(*_args):
            fn = ref()
            if fn is not None:
                fn(*args)
        return _call

    def go(self, name: str) -> None:
        mw = self.main_window()
        if mw is not None:
            mw.show_screen(name)
        else:
            self.logger.warning("No main window: cannot navigate to %s", name)

    def photos(self, n: int = 4, w: int = 600, h: int = 750) -> list[QImage]:
        """Real captured photos (main window ``captured_photos``) or sample portraits as placeholders."""
        mw = self.main_window()
        imgs: list[QImage] = []
        for path in (getattr(mw, "captured_photos", None) or []):
            im = QImage(str(path))
            if not im.isNull():
                imgs.append(im)
        if imgs:
            return imgs
        return [art.sample_portrait(w, h, i) for i in range(n)]

    def result_pixmap(self, w: int = 560):
        """Finished card from the current session choices (frame, filter, edits, photos)."""
        mw = self.main_window()
        imgs = list(getattr(mw, "selected_photos", None) or self.photos(2)[:2])
        fx = getattr(mw, "final_edits", None) or {}
        frame = fx.get("frame") or getattr(mw, "selected_frame", None) or art.FRAME_STYLES[0]["name"]
        flt = fx.get("filter") or getattr(mw, "selected_filter", None) or "Normal"
        return art.render_result(imgs, frame, flt, fx.get("edits"), w,
                                 overlays=fx.get("overlays"),
                                 intensity=getattr(mw, "filter_intensity", 1.0))

    def show_error(self, title: str, message: str):
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.critical(self, title, message)

    # ---- layout helpers --------------------------------------------------
    def build_page(self, title: str = "", subtitle: str = "", dark: bool = False,
                   header_right: Optional[QWidget] = None, shadow: bool = True,
                   margins: tuple = (64, 40, 64, 40), center_title: bool = True) -> QVBoxLayout:
        """Create the full-screen glass card with header (+ title). Returns the body layout."""
        self.dark = dark
        outer = QVBoxLayout(self)
        outer.setContentsMargins(40, 32, 40, 32)
        self.page = GlassCard(dark=dark, shadow=shadow)
        outer.addWidget(self.page)
        lay = QVBoxLayout(self.page)
        lay.setContentsMargins(*margins)
        lay.setSpacing(22)
        lay.addWidget(AppHeader(dark=dark, right=header_right))
        if title:
            lay.addWidget(title_block(title, subtitle, dark))
        return lay

    def add_footer(self, lay: QVBoxLayout, on_next: Optional[Callable] = None, next_text: str = "Next",
                   on_back: Optional[Callable] = None, next_icon: str = "arrow-right",
                   dark: bool = False, next_variant: str = "primary", min_width: int = 360) -> Button:
        """Back (round) on the left, primary button centred. Returns the primary button."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 8, 0, 0)
        if on_back:
            back = RoundButton("arrow-left", "glass" if dark else "ghost", 72)
            back.clicked.connect(on_back)
            row.addWidget(back)
        else:
            row.addSpacing(72)
        row.addStretch(1)
        nxt = Button(next_text, next_variant, icon_right=next_icon, min_width=min_width)
        if on_next:
            nxt.clicked.connect(on_next)
        row.addWidget(nxt)
        row.addStretch(1)
        row.addSpacing(72)
        lay.addLayout(row)
        return nxt
