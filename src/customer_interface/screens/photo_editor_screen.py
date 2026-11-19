"""Photo Editor screen: frame / filter / brightness-contrast-saturation with a live preview."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSlider, QStackedWidget,
    QVBoxLayout, QWidget,
)

from app_core.config import Config

import numpy as np
from PIL import Image

from image_processing_engine import PhotoEditor, StickerLibrary

from .. import art
from ..icons import icon
from ..theme import INK, MUTED, heading, text_style
from ..widgets import Button, GlassCard, OptionCard, OptionGroup, PhotoTile, PixmapView
from .base_screen import BaseScreen

config = Config.instance()


class PhotoEditorScreen(BaseScreen):
    """Pick frame + filter and fine-tune the look; the card on the left updates live."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._base_images = []
        self._frame = art.FRAME_STYLES[0]["name"]
        self._filter = "Normal"
        self._edits = dict(art.DEFAULT_EDITS)
        self._overlays = []
        self._editor = PhotoEditor()

    # ---- UI ----------------------------------------------------------------
    def setup_ui(self):
        lay = self.build_page()
        body = QHBoxLayout()
        body.setSpacing(36)
        self._preview = PixmapView()
        self._preview.setMinimumWidth(420)
        body.addWidget(self._preview, 4)

        panel = GlassCard(radius=28, shadow=False)
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(28, 20, 28, 24)
        pv.setSpacing(14)

        tabs = QHBoxLayout()
        tabs.setSpacing(8)
        self._tab_group = QButtonGroup(self)
        self._stack = QStackedWidget()
        for i, (name, ic) in enumerate((("Frame", "image"), ("Filter", "sparkles"), ("Edit", "sliders"), ("Sticker", "smile"))):
            b = QPushButton(f" {name}")
            b.setProperty("variant", "tab")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setIcon(icon(ic, MUTED, 26, 2))
            b.setStyleSheet("font-size:24px;font-weight:700;padding:10px 22px;")
            self._tab_group.addButton(b, i)
            tabs.addWidget(b)
        tabs.addStretch(1)
        pv.addLayout(tabs)
        self._tab_group.idClicked.connect(self._stack.setCurrentIndex)
        self._tab_group.button(0).setChecked(True)

        self._stack.addWidget(self._build_frame_tab())
        self._stack.addWidget(self._build_filter_tab())
        self._stack.addWidget(self._build_edit_tab())
        self._stack.addWidget(self._build_sticker_tab())
        pv.addWidget(self._stack, 1)

        done = Button("Done", "primary", icon_right="arrow-right", min_width=300)
        done.clicked.connect(self._on_done)
        pv.addWidget(done, alignment=Qt.AlignRight)
        body.addWidget(panel, 5)
        lay.addLayout(body, 1)

    def _thumb_grid(self, cards: list[OptionCard], cols: int) -> QWidget:
        w = QWidget()
        g = QGridLayout(w)
        g.setSpacing(16)
        g.setContentsMargins(0, 8, 0, 0)
        for i, c in enumerate(cards):
            g.addWidget(c, i // cols, i % cols)
        g.setRowStretch(len(cards) // cols + 1, 1)
        return w

    def _build_frame_tab(self) -> QWidget:
        cards = []
        for i, st in enumerate(art.FRAME_STYLES):
            c = OptionCard(radius=18, badge=False)
            c.setMinimumSize(120, 100)
            v = QVBoxLayout(c)
            v.setContentsMargins(10, 10, 10, 8)
            v.addWidget(PixmapView(art.frame_thumb(i, 150, 190)))
            cards.append(c)
        self._frame_group = OptionGroup(cards, lambda i: self._set_frame(art.FRAME_STYLES[i]["name"]))
        return self._thumb_grid(cards, 3)

    def _build_filter_tab(self) -> QWidget:
        base = art.qimage_to_np(art.sample_portrait(240, 260, 0))
        cards = []
        for name in art.FILTER_NAMES:
            c = OptionCard(radius=18, badge=False)
            c.setMinimumSize(120, 100)
            v = QVBoxLayout(c)
            v.setContentsMargins(10, 10, 10, 8)
            t = PhotoTile(art.np_to_qimage(art.apply_filter(base, name)), radius=12)
            t.setCursor(Qt.ArrowCursor)
            t.setAttribute(Qt.WA_TransparentForMouseEvents)
            v.addWidget(t, 1)
            lbl = QLabel(name)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(heading(18, INK, 700))
            v.addWidget(lbl)
            cards.append(c)
        self._filter_group = OptionGroup(cards, lambda i: self._set_filter(art.FILTER_NAMES[i]))
        return self._thumb_grid(cards, 3)

    def _build_edit_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setSpacing(18)
        v.setContentsMargins(0, 10, 0, 0)
        self._sliders: dict[str, tuple[QSlider, QLabel]] = {}
        for key, label, lo, hi, default, handler in (
            ("brightness", "Brightness", -50, 50, 0, self._on_brightness),
            ("contrast", "Contrast", 50, 150, 100, self._on_contrast),
            ("saturation", "Saturation", 0, 200, 100, self._on_saturation),
        ):
            row = QHBoxLayout()
            name = QLabel(label)
            name.setStyleSheet(text_style(22, INK, 700))
            val = QLabel()
            val.setStyleSheet(text_style(20, MUTED, 600))
            val.setAlignment(Qt.AlignRight)
            row.addWidget(name)
            row.addStretch(1)
            row.addWidget(val)
            v.addLayout(row)
            s = QSlider(Qt.Horizontal)
            s.setRange(lo, hi)
            s.setValue(default)
            s.setMinimumHeight(34)
            s.valueChanged.connect(handler)
            v.addWidget(s)
            self._sliders[key] = (s, val)
            self._defaults = getattr(self, "_defaults", {})
            self._defaults[key] = default
        v.addStretch(1)
        btns = QHBoxLayout()
        btns.setSpacing(16)
        reset = Button("Reset", "ghost", icon="refresh", height=60, font_size=20, min_width=200)
        reset.clicked.connect(self._on_revert)
        apply_ = Button("Apply", "primary", icon="check", height=60, font_size=20, min_width=200)
        apply_.clicked.connect(self._on_apply)
        btns.addWidget(reset)
        btns.addWidget(apply_)
        btns.addStretch(1)
        v.addLayout(btns)
        self._sync_value_labels()
        return w

    def _build_sticker_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setSpacing(14)
        v.setContentsMargins(0, 10, 0, 0)

        lbl = QLabel("Stiker")
        lbl.setStyleSheet(text_style(22, INK, 700))
        v.addWidget(lbl)

        self._sticker_lib = StickerLibrary()
        cards = []
        for name in self._sticker_lib.names():
            c = OptionCard(radius=18, badge=False)
            c.setMinimumSize(96, 96)
            cv = QVBoxLayout(c)
            cv.setContentsMargins(8, 8, 8, 8)
            cv.addWidget(PixmapView(self._sticker_pixmap(name, 80)))
            cards.append(c)
        self._sticker_group = OptionGroup(cards, lambda i: self._add_sticker(self._sticker_lib.names()[i]))
        v.addWidget(self._thumb_grid(cards, 4))

        txt = QLabel("Teks")
        txt.setStyleSheet(text_style(22, INK, 700))
        v.addWidget(txt)
        row = QHBoxLayout()
        self._text_input = QLineEdit()
        self._text_input.setPlaceholderText("Tulis teks...")
        self._text_input.setStyleSheet("font-size:20px;padding:10px;")
        self._text_input.returnPressed.connect(self._add_text)
        row.addWidget(self._text_input, 1)
        add_text = Button("Tambah", "ghost", icon="plus", height=52, font_size=18, min_width=150)
        add_text.clicked.connect(self._add_text)
        row.addWidget(add_text)
        v.addLayout(row)

        btns = QHBoxLayout()
        logo_btn = Button("Logo", "ghost", icon="image", height=56, font_size=18, min_width=160)
        logo_btn.clicked.connect(self._add_logo)
        clear_btn = Button("Hapus Overlay", "ghost", icon="refresh", height=56, font_size=18, min_width=200)
        clear_btn.clicked.connect(self._clear_overlays)
        btns.addWidget(logo_btn)
        btns.addWidget(clear_btn)
        btns.addStretch(1)
        v.addLayout(btns)
        v.addStretch(1)
        return w

    def _sticker_pixmap(self, name: str, size: int):
        from PySide6.QtGui import QImage, QPixmap
        pil = self._sticker_lib.get(name).resize((size, size), Image.LANCZOS)
        arr = np.asarray(pil)
        h, wd, _ = arr.shape
        qimg = QImage(arr.data, wd, h, 4 * wd, QImage.Format_RGBA8888).copy()
        return QPixmap.fromImage(qimg)

    def _sample_logo(self) -> Image.Image:
        from PIL import ImageDraw
        logo = Image.new("RGBA", (240, 80), (0, 0, 0, 0))
        d = ImageDraw.Draw(logo)
        d.rounded_rectangle([0, 0, 239, 79], radius=18, fill=(255, 255, 255, 230))
        d.text((20, 22), "Xinoobie", fill="#C2417A")
        return logo

    def _add_sticker(self, name: str):
        self._overlays.append({"type": "sticker", "sticker": name, "scale": 1.0})
        self._update_display()

    def _add_text(self):
        text = self._text_input.text().strip()
        if not text:
            return
        self._overlays.append({"type": "text", "text": text, "font_size": 44})
        self._text_input.clear()
        self._update_display()

    def _add_logo(self):
        self._overlays.append({"type": "logo", "logo": self._sample_logo(),
                               "position": "bottom-right", "scale": 0.2})
        self._update_display()

    def _clear_overlays(self):
        self._overlays = []
        self._update_display()

    # ---- state -----------------------------------------------------------------
    def showEvent(self, event):
        super().showEvent(event)
        mw = self.main_window()
        self._base_images = list(getattr(mw, "selected_photos", None) or self.photos(2)[:2])
        self._frame = getattr(mw, "selected_frame", None) or self._frame
        self._filter = getattr(mw, "selected_filter", None) or self._filter
        self._overlays = list((getattr(mw, "final_edits", None) or {}).get("overlays") or [])
        names = [s["name"] for s in art.FRAME_STYLES]
        if self._frame in names:
            self._frame_group.select(names.index(self._frame), notify=False)
        if self._filter in art.FILTER_NAMES:
            self._filter_group.select(art.FILTER_NAMES.index(self._filter), notify=False)
        self._update_display()

    def _set_frame(self, name: str):
        self._frame = name
        self._update_display()

    def _set_filter(self, name: str):
        self._filter = name
        self._update_display()

    def _on_brightness(self, value):
        self._edits["brightness"] = (value + 100) / 100.0
        self._update_display()

    def _on_contrast(self, value):
        self._edits["contrast"] = value / 100.0
        self._update_display()

    def _on_saturation(self, value):
        self._edits["saturation"] = value / 100.0
        self._update_display()

    def _sync_value_labels(self):
        for key, (slider, lbl) in self._sliders.items():
            lbl.setText(f"{slider.value():+d}" if key == "brightness" else f"{slider.value()}%")

    def _update_display(self):
        """Re-render the finished card with the current frame/filter/edits.

        The pixels come from the Phase 3 photo engine (filter + edits), while
        the frame border / photo grid / script caption come from the UI layer.
        """
        if not self._base_images:
            return
        self._sync_value_labels()

        imgs = self._base_images
        intensity = getattr(self.main_window(), "filter_intensity", 1.0)
        if self._filter != "Normal" or self._edits != art.DEFAULT_EDITS:
            imgs = []
            for im in self._base_images:
                arr = art.qimage_to_np(im)
                pil = Image.fromarray(arr)
                pil = self._editor.apply_filter(pil, self._filter, intensity=intensity)
                pil = self._editor.apply_edits(pil, **self._edits)
                imgs.append(art.np_to_qimage(np.asarray(pil)))

        self._preview.set_pixmap(
            art.render_result(imgs, self._frame, self._filter, self._edits, 560,
                              overlays=self._overlays, intensity=intensity)
        )

    def _on_revert(self):
        """Reset all sliders to neutral."""
        for key, (slider, _) in self._sliders.items():
            slider.blockSignals(True)
            slider.setValue(self._defaults[key])
            slider.blockSignals(False)
        self._edits = dict(art.DEFAULT_EDITS)
        self._update_display()
        self.logger.info("Edits reverted")

    def _on_apply(self):
        """Bake the current filter/edits into the photos via the photo engine,
        then reset the sliders so the live preview reflects reality."""
        imgs = []
        for im in self._base_images:
            arr = art.qimage_to_np(im)
            pil = Image.fromarray(arr)
            pil = self._editor.apply_filter(pil, self._filter)
            pil = self._editor.apply_edits(pil, **self._edits)
            imgs.append(art.np_to_qimage(np.asarray(pil)))
        self._base_images = imgs
        self._on_revert()
        self.logger.info("Edits applied via photo engine")

    def _on_done(self):
        mw = self.main_window()
        if mw is not None:
            mw.selected_photos = self._base_images
            mw.selected_frame, mw.selected_filter = self._frame, self._filter
            mw.final_edits = {"frame": self._frame, "filter": self._filter,
                              "edits": dict(self._edits), "overlays": list(self._overlays)}
        self.go("final_preview")
