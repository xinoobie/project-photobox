"""Reusable widgets for the Xinoobie Photobooth look (see theme.py)."""

from __future__ import annotations

import math
import random
import weakref
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QCoreApplication, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import (
    QBrush, QColor, QConicalGradient, QFont, QImage, QLinearGradient, QPainter, QPainterPath,
    QPen, QPixmap, QRadialGradient,
)
from PySide6.QtWidgets import (
    QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from . import art
from .icons import icon_pixmap
from .theme import (
    ACCENT, ACCENT_HI, ACCENT_LO, INK, LINE, MUTED, SCRIPT, VARIANT_FG, heading, text_style,
)

# ---------------------------------------------------------------------------
# Background
# ---------------------------------------------------------------------------
_bg_cache: dict[tuple, QPixmap] = {}
_bg_hooked = False


def clear_caches() -> None:
    """Drop cached pixmaps. They must not outlive the QGuiApplication (crash at exit)."""
    _bg_cache.clear()


def app_background(w: int, h: int, dark: bool = False) -> QPixmap:
    """Blurred purple 'photo studio' backdrop, drawn procedurally."""
    global _bg_hooked
    if not _bg_hooked and QCoreApplication.instance() is not None:
        QCoreApplication.instance().aboutToQuit.connect(clear_caches)
        _bg_hooked = True
    key = (w, h, dark)
    if key in _bg_cache:
        return _bg_cache[key]
    if len(_bg_cache) > 6:
        _bg_cache.clear()
    pm = QPixmap(max(w, 1), max(h, 1))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, w, h)
    if dark:
        g.setColorAt(0, QColor("#150C33"))
        g.setColorAt(0.5, QColor("#2E1A63"))
        g.setColorAt(1, QColor("#5A3A99"))
    else:
        g.setColorAt(0, QColor("#2A1A55"))
        g.setColorAt(0.45, QColor("#5A3C9C"))
        g.setColorAt(1, QColor("#B58BE0"))
    p.fillRect(0, 0, w, h, g)
    rng = random.Random(11)
    p.setPen(Qt.NoPen)
    palette = [(255, 170, 230), (190, 160, 255), (255, 255, 255), (255, 200, 150), (150, 200, 255)]
    for _ in range(30):
        x, y = rng.random() * w, rng.random() * h
        r = rng.uniform(0.04, 0.17) * min(w, h)
        col = rng.choice(palette)
        a = rng.randint(24, 62)
        rg = QRadialGradient(x, y, r)
        rg.setColorAt(0, QColor(*col, a))
        rg.setColorAt(0.7, QColor(*col, a // 2))
        rg.setColorAt(1, QColor(*col, 0))
        p.setBrush(rg)
        p.drawEllipse(QPointF(x, y), r, r)
    vg = QRadialGradient(w / 2, h / 2, max(w, h) * 0.75)
    vg.setColorAt(0.55, QColor(10, 4, 30, 0))
    vg.setColorAt(1, QColor(10, 4, 30, 150))
    p.fillRect(0, 0, w, h, vg)
    p.end()
    _bg_cache[key] = pm
    return pm


# ---------------------------------------------------------------------------
# Cards
# ---------------------------------------------------------------------------
class GlassCard(QFrame):
    """Rounded translucent card. ``dark`` is for the camera/countdown screens."""

    def __init__(self, dark: bool = False, radius: int = 32, shadow: bool = True, parent=None):
        super().__init__(parent)
        self.dark, self.radius = dark, radius
        if shadow:
            eff = QGraphicsDropShadowEffect(self)
            eff.setBlurRadius(70)
            eff.setOffset(0, 24)
            eff.setColor(QColor(20, 8, 50, 140))
            self.setGraphicsEffect(eff)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        g = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if self.dark:
            g.setColorAt(0, QColor(40, 28, 80, 228))
            g.setColorAt(1, QColor(20, 12, 46, 232))
            border = QColor(255, 255, 255, 55)
        else:
            g.setColorAt(0, QColor(255, 255, 255, 240))
            g.setColorAt(1, QColor(244, 240, 255, 236))
            border = QColor(255, 255, 255, 210)
        p.setBrush(g)
        p.setPen(QPen(border, 2))
        p.drawRoundedRect(rect, self.radius, self.radius)


class _BadgeOverlay(QWidget):
    """Check badge drawn above the card's children (so photos never hide it)."""

    def __init__(self, card: "OptionCard"):
        super().__init__(card)
        self._card = card
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, _e):
        if not self._card.selected:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(5, 5, -5, -5)
        c = QPointF(rect.right() - 18, rect.top() + 18)
        p.setPen(QPen(QColor("white"), 3))
        p.setBrush(QColor(ACCENT))
        p.drawEllipse(c, 17, 17)
        p.drawPixmap(int(c.x() - 11), int(c.y() - 11), icon_pixmap("check", "#FFFFFF", 22, 3))


class OptionCard(QFrame):
    """Selectable card (language, package, layout, frame, payment method...)."""

    clicked = Signal()

    def __init__(self, parent=None, radius: int = 26, badge: bool = True):
        super().__init__(parent)
        self.radius, self._badge = radius, badge
        self._selected = False
        self._hover = False
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self._overlay = _BadgeOverlay(self) if badge else None

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._overlay is not None:
            self._overlay.setGeometry(self.rect())

    def showEvent(self, e):
        super().showEvent(e)
        if self._overlay is not None:
            self._overlay.raise_()

    def flex(self, min_w: int, min_h: int, max_w: int, max_h: int) -> "OptionCard":
        """Shrink on small displays, never grow past the designed size."""
        self.setMinimumSize(min_w, min_h)
        self.setMaximumSize(max_w, max_h)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        return self

    @property
    def selected(self) -> bool:
        return self._selected

    def set_selected(self, value: bool) -> None:
        self._selected = value
        if self._overlay is not None:
            self._overlay.raise_()
            self._overlay.update()
        self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(5, 5, -5, -5)
        if self._selected:
            for i, a in enumerate((26, 18, 10)):
                p.setPen(QPen(QColor(124, 108, 242, a), 4))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(rect.adjusted(-2 - i * 2, -2 - i * 2, 2 + i * 2, 2 + i * 2), self.radius + i, self.radius + i)
            fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
            fill.setColorAt(0, QColor("#F6F3FF"))
            fill.setColorAt(1, QColor("#E9E4FF"))
            p.setBrush(fill)
            p.setPen(QPen(QColor(ACCENT), 4))
        else:
            p.setBrush(QColor(255, 255, 255, 250))
            p.setPen(QPen(QColor(124, 108, 242, 120) if self._hover else QColor(LINE), 2.5))
        p.drawRoundedRect(rect, self.radius, self.radius)


class OptionGroup:
    """Exclusive selection over a list of OptionCards."""

    def __init__(self, cards: list[OptionCard], on_change: Optional[Callable[[int], None]] = None):
        self.cards, self.on_change, self.index = cards, on_change, -1
        ref = weakref.ref(self)

        def make(i):
            def _clicked():
                grp = ref()
                if grp is not None:
                    grp.select(i)
            return _clicked

        for i, c in enumerate(cards):
            c.clicked.connect(make(i))

    def select(self, i: int, notify: bool = True) -> None:
        self.index = i
        for j, c in enumerate(self.cards):
            c.set_selected(j == i)
        if notify and self.on_change:
            self.on_change(i)


class PhotoTile(QWidget):
    """A photo with rounded corners and an optional selection ring + order badge."""

    clicked = Signal()

    def __init__(self, image: QImage, radius: int = 22, parent=None):
        super().__init__(parent)
        self._img, self.radius = image, radius
        self._order = 0
        self._cache: Optional[QPixmap] = None
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_order(self, n: int) -> None:   # 0 = not selected
        self._order = n
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.cursor().shape() == Qt.PointingHandCursor:
            self.clicked.emit()
        else:
            e.ignore()   # decorative tile inside a card: let the card handle the click

    def paintEvent(self, _event):
        w, h = self.width(), self.height()
        if self._cache is None or self._cache.size() != QSize(w, h):
            self._cache = art.rounded_pixmap(self._img, w, h, self.radius)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.drawPixmap(0, 0, self._cache)
        if self._order:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(ACCENT), 6))
            p.drawRoundedRect(QRectF(3, 3, w - 6, h - 6), self.radius, self.radius)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(ACCENT))
            p.drawEllipse(QPointF(w - 30, 30), 20, 20)
            p.setPen(QColor("white"))
            f = QFont()
            f.setPixelSize(22)
            f.setBold(True)
            p.setFont(f)
            p.drawText(QRectF(w - 50, 10, 40, 40), Qt.AlignCenter, str(self._order))


class PixmapView(QWidget):
    """Draws a pixmap scaled to fit (keeps aspect ratio), centred."""

    def __init__(self, pixmap: Optional[QPixmap] = None, parent=None):
        super().__init__(parent)
        self._pm = pixmap
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_pixmap(self, pm: Optional[QPixmap]) -> None:
        self._pm = pm
        self.update()

    def paintEvent(self, _e):
        if self._pm is None or self._pm.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        sc = self._pm.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawPixmap((self.width() - sc.width()) // 2, (self.height() - sc.height()) // 2, sc)


def pill_label(text: str, bg: str = ACCENT, fg: str = "#FFFFFF", size: int = 16) -> QLabel:
    lbl = QLabel(text)
    lbl.setAlignment(Qt.AlignCenter)
    lbl.setStyleSheet(
        f"background:{bg};color:{fg};font-size:{size}px;font-weight:700;border-radius:{size}px;padding:4px 18px;"
    )
    return lbl


# ---------------------------------------------------------------------------
# Buttons
# ---------------------------------------------------------------------------
class Button(QPushButton):
    """Pill button with optional leading/trailing line icon (variant: see theme.QSS)."""

    def __init__(self, text: str = "", variant: str = "primary", icon: Optional[str] = None,
                 icon_right: Optional[str] = None, height: int = 72, min_width: int = 0,
                 font_size: int = 24, parent=None):
        super().__init__(parent)
        self.setProperty("variant", variant)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(height)
        if min_width:
            self.setMinimumWidth(min_width)
        fg = VARIANT_FG.get(variant, "#FFFFFF")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(28, 0, 28, 0)
        lay.setSpacing(12)
        lay.setAlignment(Qt.AlignCenter)
        isz = int(font_size * 1.1)
        self._left, self._right = QLabel(), QLabel()
        self._text = QLabel(text)
        self._text.setStyleSheet(f"font-size:{font_size}px;font-weight:700;color:{fg};background:transparent;")
        for lbl, name in ((self._left, icon), (self._right, icon_right)):
            lbl.setStyleSheet("background:transparent;")
            if name:
                lbl.setPixmap(icon_pixmap(name, fg, isz, 2.4))
            else:
                lbl.hide()
        for w in (self._left, self._text, self._right):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            lay.addWidget(w)

    def set_label(self, text: str) -> None:
        self._text.setText(text)
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        """A QPushButton ignores its inner layout, so size to the label + icons ourselves."""
        hint = self.layout().sizeHint()
        return QSize(max(hint.width(), self.minimumWidth()), max(hint.height(), self.minimumHeight()))

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()


class RoundButton(QPushButton):
    """Circular icon button (back arrow, camera shutter...). Custom-painted: no per-widget stylesheet."""

    def __init__(self, icon: str, variant: str = "ghost", size: int = 72, icon_size: int = 0, parent=None):
        super().__init__(parent)
        self._variant = variant
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WA_Hover, True)
        self._icon_pm = icon_pixmap(icon, VARIANT_FG.get(variant, "#FFFFFF"), icon_size or int(size * 0.42), 2.4)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        boost = 28 if self.isDown() else (14 if self.underMouse() else 0)
        if self._variant == "primary":
            g = QLinearGradient(rect.topLeft(), rect.bottomRight())
            g.setColorAt(0, QColor(ACCENT_HI).lighter(100 + boost // 2))
            g.setColorAt(1, QColor(ACCENT_LO))
            p.setBrush(g)
            p.setPen(Qt.NoPen)
        elif self._variant == "glass":
            p.setBrush(QColor(255, 255, 255, 36 + boost))
            p.setPen(QPen(QColor(255, 255, 255, 97), 2))
        else:  # ghost
            p.setBrush(QColor(124, 108, 242, 26 + boost))
            p.setPen(QPen(QColor(124, 108, 242, 102), 2))
        p.drawEllipse(rect)
        p.drawPixmap((self.width() - self._icon_pm.width()) // 2,
                     (self.height() - self._icon_pm.height()) // 2, self._icon_pm)


# ---------------------------------------------------------------------------
# Header / titles
# ---------------------------------------------------------------------------
class LogoMark(QWidget):
    def __init__(self, dark: bool = False, size: int = 60, parent=None):
        super().__init__(parent)
        self.dark = dark
        self.setFixedSize(size, size)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.width()
        col = QColor("#FFD9A0") if self.dark else QColor(ACCENT)
        p.setPen(QPen(col, 3.4))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(3, 3, s - 6, s - 6), s * 0.28, s * 0.28)
        cam = icon_pixmap("camera", col.name(), int(s * 0.56), 2.2)
        p.drawPixmap(int((s - cam.width()) / 2), int((s - cam.height()) / 2) + 1, cam)
        star = icon_pixmap("star", col.name(), int(s * 0.22), 2.6)
        p.drawPixmap(int(s / 2 - star.width() / 2), int(s * 0.46), star)


class AppHeader(QWidget):
    """Logo + brand name on the left, optional widget on the right."""

    def __init__(self, dark: bool = False, right: Optional[QWidget] = None, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        lay.addWidget(LogoMark(dark))
        col = QVBoxLayout()
        col.setSpacing(0)
        fg = "#FFFFFF" if dark else INK
        a = QLabel("Xinoobie")
        a.setStyleSheet(heading(30, fg, 800))
        b = QLabel("Photobooth")
        b.setStyleSheet(text_style(22, "#CFC8F5" if dark else MUTED, 500))
        col.addWidget(a)
        col.addWidget(b)
        lay.addLayout(col)
        lay.addStretch(1)
        if right is not None:
            lay.addWidget(right)


def title_block(title: str, subtitle: str = "", dark: bool = False) -> QWidget:
    w = QWidget()
    w.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    t = QLabel(title)
    t.setAlignment(Qt.AlignCenter)
    t.setStyleSheet(heading(46, "#FFFFFF" if dark else INK))
    lay.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setAlignment(Qt.AlignCenter)
        s.setStyleSheet(text_style(22, "#CFC8F5" if dark else MUTED))
        lay.addWidget(s)
    return w


def script_style(size: int, color: str = INK) -> str:
    return f"font-family:{SCRIPT};font-style:italic;font-weight:700;font-size:{size}px;color:{color};background:transparent;"


def script_label(text: str, size: int = 72, color: str = INK) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(script_style(size, color))
    lbl.setWordWrap(True)
    return lbl


# ---------------------------------------------------------------------------
# Flags, mascot, QR, printer, countdown ring
# ---------------------------------------------------------------------------
class FlagBadge(QWidget):
    def __init__(self, code: str, size: int = 84, parent=None):
        super().__init__(parent)
        self.code = code
        self.setFixedSize(size, size)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.width()
        path = QPainterPath()
        path.addEllipse(QRectF(3, 3, s - 6, s - 6))
        p.setClipPath(path)
        full = QRectF(0, 0, s, s)
        if self.code == "id":
            p.fillRect(full, QColor("#E70011"))
            p.fillRect(QRectF(0, s / 2, s, s / 2), QColor("#FFFFFF"))
        elif self.code == "ja":
            p.fillRect(full, QColor("#FFFFFF"))
            p.setBrush(QColor("#BC002D"))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(s / 2, s / 2), s * 0.22, s * 0.22)
        else:  # en: simplified Union Jack
            p.fillRect(full, QColor("#012169"))
            p.setPen(QPen(QColor("#FFFFFF"), s * 0.2))
            p.drawLine(0, 0, s, s)
            p.drawLine(0, s, s, 0)
            p.setPen(QPen(QColor("#C8102E"), s * 0.08))
            p.drawLine(0, 0, s, s)
            p.drawLine(0, s, s, 0)
            p.setPen(QPen(QColor("#FFFFFF"), s * 0.3))
            p.drawLine(s / 2, 0, s / 2, s)
            p.drawLine(0, s / 2, s, s / 2)
            p.setPen(QPen(QColor("#C8102E"), s * 0.18))
            p.drawLine(s / 2, 0, s / 2, s)
            p.drawLine(0, s / 2, s, s / 2)
        p.setClipping(False)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 40), 2))
        p.drawEllipse(QRectF(3, 3, s - 6, s - 6))


def _sparkle(p: QPainter, c: QPointF, r: float, color: QColor) -> None:
    path = QPainterPath()
    for i in range(8):
        ang = math.pi / 4 * i
        rad = r if i % 2 == 0 else r * 0.25
        pt = QPointF(c.x() + rad * math.sin(ang), c.y() - rad * math.cos(ang))
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawPath(path)


class MascotSlot(QWidget):
    """Shows ``assets/mascot/<kind>.png`` if present, else a friendly placeholder badge."""

    def __init__(self, kind: str = "welcome", parent=None):
        super().__init__(parent)
        from app_core.config import BASE_DIR

        self.kind = kind
        self._img: Optional[QPixmap] = None
        for ext in (".png", ".webp"):
            f = Path(BASE_DIR) / "assets" / "mascot" / f"{kind}{ext}"
            if f.exists():
                pm = QPixmap(str(f))
                if not pm.isNull():
                    self._img = pm
                    break
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(200, 200)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        if self._img is not None:
            sc = self._img.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            p.drawPixmap((w - sc.width()) // 2, (h - sc.height()) // 2, sc)
            return
        r = min(w, h) * 0.38
        c = QPointF(w / 2, h / 2)
        g = QRadialGradient(c, r * 1.3)
        g.setColorAt(0, QColor(154, 139, 250, 90))
        g.setColorAt(1, QColor(154, 139, 250, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(c, r * 1.3, r * 1.3)
        lg = QLinearGradient(c.x() - r, c.y() - r, c.x() + r, c.y() + r)
        lg.setColorAt(0, QColor(ACCENT_HI))
        lg.setColorAt(1, QColor(ACCENT_LO))
        p.setBrush(lg)
        p.drawEllipse(c, r, r)
        cam = icon_pixmap("camera", "#FFFFFF", int(r * 1.0), 2.0)
        p.drawPixmap(int(c.x() - cam.width() / 2), int(c.y() - cam.height() / 2), cam)
        _sparkle(p, QPointF(c.x() + r * 0.95, c.y() - r * 0.8), r * 0.22, QColor("#FFD9A0"))
        _sparkle(p, QPointF(c.x() - r * 1.05, c.y() + r * 0.55), r * 0.15, QColor("#FFFFFF"))


class QRWidget(QWidget):
    """Crisp QR code painted from the module matrix."""

    def __init__(self, data: str, size: int = 320, parent=None):
        super().__init__(parent)
        self._pref = size
        self.setMinimumSize(170, 170)
        self.setMaximumSize(size, size)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._matrix: list[list[bool]] = []
        self.set_data(data)

    def sizeHint(self) -> QSize:
        return QSize(self._pref, self._pref)

    def set_data(self, data: str) -> None:
        try:
            import qrcode

            qr = qrcode.QRCode(version=None, box_size=1, border=0, error_correction=qrcode.constants.ERROR_CORRECT_M)
            qr.add_data(data)
            qr.make(fit=True)
            self._matrix = qr.get_matrix()
        except Exception:
            self._matrix = []
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        side = min(self.width(), self.height())          # always a centred square
        x0, y0 = (self.width() - side) / 2, (self.height() - side) / 2
        p.fillRect(QRectF(x0, y0, side, side), QColor("white"))
        n = len(self._matrix)
        if not n:
            return
        pad = side * 0.045
        cell = (side - 2 * pad) / n
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#141230"))
        for y, row in enumerate(self._matrix):
            for x, on in enumerate(row):
                if on:
                    p.drawRect(QRectF(x0 + pad + x * cell, y0 + pad + y * cell, cell + 0.6, cell + 0.6))


class PrinterArt(QWidget):
    """Stylised printer with a photo coming out."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(300, 150)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        cx = w / 2
        bw, bh = min(w * 0.8, 440), min(h * 0.46, 150)
        top = h * 0.36
        # paper coming out (behind body)
        card = QRectF(cx - bw * 0.26, h * 0.04, bw * 0.52, h * 0.5)
        p.setPen(QPen(QColor("#E3DFF7"), 2))
        p.setBrush(QColor("white"))
        p.drawRoundedRect(card, 8, 8)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#D9D2FF"))
        p.drawRoundedRect(card.adjusted(10, 10, -10, -34), 6, 6)
        # body
        body = QRectF(cx - bw / 2, top, bw, bh)
        g = QLinearGradient(body.topLeft(), body.bottomLeft())
        g.setColorAt(0, QColor("#6B6890"))
        g.setColorAt(1, QColor("#3D3A63"))
        p.setBrush(g)
        p.drawRoundedRect(body, 22, 22)
        p.setBrush(QColor("#2A2750"))
        p.drawRoundedRect(QRectF(body.left() + 22, body.top() + bh * 0.52, bw - 44, bh * 0.12), 6, 6)
        p.setBrush(QColor("#8EE6B0"))
        p.drawEllipse(QPointF(body.right() - 34, body.top() + 26), 7, 7)
        # tray
        tray = QRectF(cx - bw * 0.36, body.bottom() - 6, bw * 0.72, h * 0.12)
        p.setBrush(QColor("#F1EEFF"))
        p.setPen(QPen(QColor("#CFC8F5"), 2))
        p.drawRoundedRect(tray, 10, 10)


class CountdownRing(QWidget):
    """Glowing gradient ring with the big number (countdown screen)."""

    def __init__(self, value: int = 3, parent=None):
        super().__init__(parent)
        self._value = value
        self._scale = 1.0
        self.setMinimumSize(760, 480)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(420)
        self._anim.setStartValue(1.10)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._on_anim)

    def _on_anim(self, v):
        self._scale = float(v)
        self.update()

    def set_value(self, v: int) -> None:
        self._value = v
        self._anim.stop()
        self._anim.start()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        c = QPointF(w / 2, h / 2)
        r = min(w, h) * 0.34 * self._scale
        for i in range(10, 0, -1):          # soft glow
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(177, 140, 255, 9), 18 + i * 7))
            p.drawEllipse(c, r, r)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 12, 45, 175))
        p.drawEllipse(c, r, r)
        cg = QConicalGradient(c, 90)
        for pos, col in ((0.0, "#FFB86B"), (0.25, "#FF6FB5"), (0.5, "#8B7CF6"), (0.75, "#5ED3F3"), (1.0, "#FFB86B")):
            cg.setColorAt(pos, QColor(col))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QBrush(cg), 18, Qt.SolidLine, Qt.RoundCap))
        p.drawEllipse(c, r, r)
        f = QFont()
        f.setPixelSize(int(r * 1.15))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), Qt.AlignCenter, str(self._value))
        _sparkle(p, QPointF(c.x() - r * 1.55, c.y() + r * 0.1), r * 0.2, QColor("#FFC94D"))
        _sparkle(p, QPointF(c.x() + r * 1.55, c.y() + r * 0.1), r * 0.2, QColor("#B9A4FF"))
        _sparkle(p, QPointF(c.x() + r * 1.25, c.y() - r * 0.9), r * 0.1, QColor("#FFFFFF"))
