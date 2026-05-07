"""Tests for PNG support — RGBA transparency, format preservation, hash stability."""

import pytest
from PIL import Image
from src.crypto.sign import hash_pixels, sign_image, normalise_image
from src.crypto.verify import verify_image, VerifyResult
from src.crypto.keygen import generate_key_pair


@pytest.fixture(scope="module")
def key_pair(tmp_path_factory):
    keys_dir = str(tmp_path_factory.mktemp("keys"))
    priv_path, pub_path = generate_key_pair(keys_dir)
    return priv_path, pub_path


@pytest.fixture
def rgb_png(tmp_path):
    img = Image.new("RGB", (64, 64), color=(100, 149, 237))
    path = str(tmp_path / "rgb.png")
    img.save(path, "PNG")
    return path


@pytest.fixture
def rgba_png(tmp_path):
    img = Image.new("RGBA", (64, 64), color=(100, 149, 237, 128))
    path = str(tmp_path / "rgba.png")
    img.save(path, "PNG")
    return path


@pytest.fixture
def rgba_png_fully_transparent(tmp_path):
    img = Image.new("RGBA", (64, 64), color=(0, 0, 0, 0))
    path = str(tmp_path / "transparent.png")
    img.save(path, "PNG")
    return path


# ── Normalisation ──────────────────────────────────────────────────────────────

def test_normalise_rgb_png_returns_rgb(rgb_png):
    img = normalise_image(rgb_png)
    assert img.mode == "RGB"


def test_normalise_rgba_composites_on_white(rgba_png):
    img = normalise_image(rgba_png)
    assert img.mode == "RGB"
    # Result should not be pure black (what convert("RGB") would give)
    pixels = list(img.getdata())
    assert any(p != (0, 0, 0) for p in pixels)


def test_fully_transparent_composites_to_white(rgba_png_fully_transparent):
    img = normalise_image(rgba_png_fully_transparent)
    pixels = list(img.getdata())
    assert all(p == (255, 255, 255) for p in pixels)


# ── Hash stability ─────────────────────────────────────────────────────────────

def test_hash_png_is_deterministic(rgb_png):
    assert hash_pixels(rgb_png) == hash_pixels(rgb_png)


def test_hash_rgba_is_deterministic(rgba_png):
    assert hash_pixels(rgba_png) == hash_pixels(rgba_png)


# ── Sign + verify roundtrip ────────────────────────────────────────────────────

def test_sign_and_verify_rgb_png(rgb_png, key_pair):
    priv_path, pub_path = key_pair
    signed = sign_image(rgb_png, priv_path)
    result = verify_image(rgb_png, signed["pixel_hash"], signed["signature"], pub_path)
    assert result["status"] == VerifyResult.VALID


def test_sign_and_verify_rgba_png(rgba_png, key_pair):
    priv_path, pub_path = key_pair
    signed = sign_image(rgba_png, priv_path)
    result = verify_image(rgba_png, signed["pixel_hash"], signed["signature"], pub_path)
    assert result["status"] == VerifyResult.VALID


def test_unsupported_format_raises(tmp_path):
    # BMP should raise ValueError
    img = Image.new("RGB", (32, 32), color=(255, 0, 0))
    path = str(tmp_path / "test.bmp")
    img.save(path, "BMP")
    with pytest.raises(ValueError, match="Unsupported format"):
        hash_pixels(path)
