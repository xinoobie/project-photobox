"""Tests for the permanent SOFT FLASH BEAUTY filter (real image processing)."""

from __future__ import annotations

import cv2
import numpy as np
import pytest
from PIL import Image

from image_processing_engine import (
    FILTER_REGISTRY, PhotoEditor, soft_flash_beauty, soft_flash_beauty_np,
)
from image_processing_engine.beauty import _barrel_remap, _skin_mask
from customer_interface import art


@pytest.fixture()
def portrait():
    """Synthetic portrait: skin-tone face oval on a dark background."""
    rng = np.random.default_rng(1)
    h, w = 400, 300
    img = np.full((h, w, 3), 35, np.uint8)
    yy, xx = np.mgrid[0:h, 0:w]
    face = ((xx - w / 2) ** 2 / (w * 0.27) ** 2
            + (yy - h * 0.42) ** 2 / (h * 0.30) ** 2) < 1
    img[face] = np.array([222, 174, 138], np.uint8)
    img = (img.astype(np.int16) + rng.normal(0, 5, img.shape)).clip(0, 255).astype(np.uint8)
    return img


class TestRegistration:
    def test_in_engine_registry(self):
        assert "Soft Flash Beauty" in FILTER_REGISTRY

    def test_in_ui_filter_list(self):
        assert "Soft Flash Beauty" in art.FILTER_NAMES

    def test_permanent_default_intensity(self):
        # Registry callable works with a single arg (default intensity).
        img = Image.new("RGB", (60, 80), (200, 150, 120))
        out = FILTER_REGISTRY["Soft Flash Beauty"](img)
        assert out.size == img.size


class TestRealEffect:
    def test_changes_pixels(self, portrait):
        out = soft_flash_beauty_np(portrait, 1.0)
        assert not np.array_equal(out, portrait)

    def test_flash_brightens(self, portrait):
        out = soft_flash_beauty_np(portrait, 1.0)
        assert out.mean() > portrait.mean()

    def test_non_destructive(self, portrait):
        before = portrait.copy()
        soft_flash_beauty_np(portrait, 1.0)
        assert np.array_equal(portrait, before)

    def test_shape_and_dtype(self, portrait):
        out = soft_flash_beauty_np(portrait, 1.0)
        assert out.shape == portrait.shape
        assert out.dtype == np.uint8


class TestIntensity:
    def test_zero_is_original(self, portrait):
        assert np.array_equal(soft_flash_beauty_np(portrait, 0.0), portrait)

    def test_full_differs(self, portrait):
        assert not np.array_equal(soft_flash_beauty_np(portrait, 1.0), portrait)

    def test_monotonic(self, portrait):
        low = soft_flash_beauty_np(portrait, 0.25).astype(np.float32)
        high = soft_flash_beauty_np(portrait, 1.0).astype(np.float32)
        base = portrait.astype(np.float32)
        # Higher intensity moves further from the original.
        assert np.abs(high - base).mean() > np.abs(low - base).mean()

    def test_clamped(self, portrait):
        assert np.array_equal(soft_flash_beauty_np(portrait, -1.0), portrait)
        assert np.array_equal(soft_flash_beauty_np(portrait, 2.0),
                              soft_flash_beauty_np(portrait, 1.0))


class TestSkinToneAndIdentity:
    def test_skin_mask_detects_face(self, portrait):
        mask = _skin_mask(portrait)
        h, w = portrait.shape[:2]
        centre = mask[h // 2, w // 2, 0]
        corner = mask[5, 5, 0]
        assert centre > corner  # face centre is skin, corner is background

    def test_skin_tone_preserved(self, portrait):
        out = soft_flash_beauty_np(portrait, 1.0)
        lab_o = cv2.cvtColor(portrait, cv2.COLOR_RGB2LAB).astype(np.float32)
        lab_p = cv2.cvtColor(out, cv2.COLOR_RGB2LAB).astype(np.float32)
        mask = _skin_mask(portrait)[..., 0] > 0.5
        # Chroma (a/b) on skin stays close to the original (natural skin tone).
        da = np.abs(lab_o[..., 1][mask] - lab_p[..., 1][mask]).mean()
        db = np.abs(lab_o[..., 2][mask] - lab_p[..., 2][mask]).mean()
        assert da < 12 and db < 12

    def test_barrel_preserves_centre(self, portrait):
        # Wide-angle distortion must leave the image centre (the face) in place.
        out = _barrel_remap(portrait, strength=-0.10)
        h, w = portrait.shape[:2]
        cy, cx = h // 2, w // 2
        # Centre pixel maps to itself (identity at r=0).
        assert np.array_equal(out[cy, cx], portrait[cy, cx])


class TestConsistencyAcrossPaths:
    def test_art_matches_engine(self, portrait):
        a = art.apply_filter(portrait, "Soft Flash Beauty", 1.0)
        b = soft_flash_beauty_np(portrait, 1.0)
        assert np.array_equal(a, b)

    def test_editor_matches_engine(self, portrait):
        pil = Image.fromarray(portrait)
        ed = PhotoEditor().apply_filter(pil, "Soft Flash Beauty", intensity=1.0)
        assert np.array_equal(np.asarray(ed), soft_flash_beauty_np(portrait, 1.0))

    def test_pil_wrapper_matches_numpy(self, portrait):
        pil_out = soft_flash_beauty(Image.fromarray(portrait), 0.7)
        np_out = soft_flash_beauty_np(portrait, 0.7)
        assert np.array_equal(np.asarray(pil_out), np_out)

    def test_thumbnail_renders(self, portrait):
        # Thumbnails feed art.apply_filter a plain RGB array (no Qt needed).
        thumb = art.apply_filter(portrait, "Soft Flash Beauty", 1.0)
        assert thumb.shape == portrait.shape
        assert not np.array_equal(thumb, portrait)
