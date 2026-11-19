"""Tests for the overlay engine: stickers, text, logo (master prompt §7)."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from image_processing_engine import (
    PhotoEditor, StickerLibrary, apply_sticker, apply_text, apply_logo, apply_overlays,
)


@pytest.fixture()
def base():
    return Image.new("RGB", (400, 600), (30, 60, 120))


def _changed(a: Image.Image, b: Image.Image) -> bool:
    return not np.array_equal(np.asarray(a.convert("RGB")), np.asarray(b.convert("RGB")))


class TestStickerLibrary:
    def test_builtin_names(self):
        lib = StickerLibrary()
        names = lib.names()
        for expected in ("heart", "star", "smiley", "crown", "sparkles", "flower"):
            assert expected in names

    def test_get_returns_rgba(self):
        lib = StickerLibrary()
        img = lib.get("heart")
        assert img.mode == "RGBA"
        assert img.size[0] > 0

    def test_unknown_raises(self):
        with pytest.raises(KeyError):
            StickerLibrary().get("does-not-exist")

    def test_custom_png(self, tmp_path):
        p = tmp_path / "custom.png"
        Image.new("RGBA", (50, 50), (255, 0, 0, 255)).save(p)
        lib = StickerLibrary(assets_dir=str(tmp_path))
        assert "custom" in lib.names()
        assert lib.get("custom").size == (50, 50)


class TestSticker:
    def test_changes_pixels(self, base):
        out = apply_sticker(base, "heart")
        assert _changed(base, out)

    def test_non_destructive(self, base):
        before = np.asarray(base).copy()
        apply_sticker(base, "star", scale=1.5, rotation=20)
        assert np.array_equal(np.asarray(base), before)

    def test_scale_affects_size(self, base):
        small = apply_sticker(base, "star", scale=0.5).convert("RGB")
        large = apply_sticker(base, "star", scale=2.0).convert("RGB")
        base_rgb = np.asarray(base)
        # Larger sticker changes more pixels than a smaller one.
        diff_small = np.sum(np.asarray(small) != base_rgb)
        diff_large = np.sum(np.asarray(large) != base_rgb)
        assert diff_large > diff_small

    def test_position(self, base):
        out = apply_sticker(base, "smiley", x=10, y=10, scale=0.5)
        arr = np.asarray(out.convert("RGB"))
        # Top-left region should differ from the plain background.
        assert not np.array_equal(arr[10:60, 10:60], np.asarray(base)[10:60, 10:60])

    def test_opacity_zero_is_noop(self, base):
        out = apply_sticker(base, "heart", opacity=0.0)
        assert not _changed(base, out)


class TestText:
    def test_draws_text(self, base):
        out = apply_text(base, "XINOOBIE", font_size=40)
        assert _changed(base, out)

    def test_empty_text_noop(self, base):
        out = apply_text(base, "")
        assert not _changed(base, out)

    def test_color(self, base):
        out = apply_text(base, "HI", font_size=60, color="#FF0000", stroke_width=0)
        arr = np.asarray(out.convert("RGB"))
        # Some pure-red-ish pixels should exist now.
        assert np.any(arr[:, :, 0] > 200)

    def test_non_destructive(self, base):
        before = np.asarray(base).copy()
        apply_text(base, "hello", font_size=30)
        assert np.array_equal(np.asarray(base), before)


class TestLogo:
    @pytest.fixture()
    def logo(self, tmp_path):
        p = tmp_path / "logo.png"
        Image.new("RGBA", (100, 60), (255, 255, 255, 255)).save(p)
        return str(p)

    def test_bottom_right(self, base, logo):
        out = apply_logo(base, logo, position="bottom-right", scale=0.2, margin=10)
        arr = np.asarray(out.convert("RGB"))
        h, w = arr.shape[:2]
        # Bottom-right corner should now contain white logo pixels.
        assert np.any(arr[h-40:h-10, w-60:w-10] > 200)

    def test_top_left(self, base, logo):
        out = apply_logo(base, logo, position="top-left", scale=0.2, margin=10)
        arr = np.asarray(out.convert("RGB"))
        assert np.any(arr[10:40, 10:60] > 200)

    def test_center(self, base, logo):
        out = apply_logo(base, logo, position="center", scale=0.2)
        assert _changed(base, out)

    def test_non_destructive(self, base, logo):
        before = np.asarray(base).copy()
        apply_logo(base, logo)
        assert np.array_equal(np.asarray(base), before)


class TestOverlayStack:
    def test_ordered_stack(self, base, tmp_path):
        logo = tmp_path / "logo.png"
        Image.new("RGBA", (80, 40), (255, 255, 0, 255)).save(logo)
        overlays = [
            {"type": "sticker", "sticker": "heart", "x": 20, "y": 20, "scale": 0.6},
            {"type": "text", "text": "Good Vibes", "font_size": 36},
            {"type": "logo", "logo": str(logo), "position": "bottom-right"},
        ]
        out = apply_overlays(base, overlays)
        assert _changed(base, out)

    def test_none_and_empty(self, base):
        assert apply_overlays(base, None) is base
        assert not _changed(base, apply_overlays(base, []))

    def test_unknown_type_ignored(self, base):
        out = apply_overlays(base, [{"type": "bogus"}])
        assert not _changed(base, out)

    def test_bad_spec_does_not_crash(self, base):
        out = apply_overlays(base, [{"type": "sticker", "sticker": "nope"},
                                    {"type": "logo", "logo": "/missing.png"}])
        assert out.size == base.size

    def test_editor_render_card_with_overlays(self, base):
        editor = PhotoEditor()
        overlays = [{"type": "text", "text": "X", "font_size": 40},
                    {"type": "sticker", "sticker": "star"}]
        card = editor.render_card([base, base], layout="2x6", overlays=overlays)
        plain = editor.render_card([base, base], layout="2x6")
        assert _changed(plain, card)
