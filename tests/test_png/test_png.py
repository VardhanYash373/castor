import pytest
from PIL import Image

from src.crypto.keygen import generate_key_pair
from src.crypto.formats import ImageError, inspect_image, normalise_image
from src.crypto.sign import sign_image, GRID
from src.crypto.verify import verify_image, VerifyResult, SCHEMA


@pytest.fixture(scope="module")
def key_pair(tmp_path_factory):
    return generate_key_pair(str(tmp_path_factory.mktemp("keys")))


@pytest.fixture
def rgb_png(tmp_path):
    path = str(tmp_path / "rgb.png")
    Image.new("RGB", (64, 64), (10, 120, 200)).save(path, "PNG")
    return path


@pytest.fixture
def rgba_png(tmp_path):
    path = str(tmp_path / "rgba.png")
    Image.new("RGBA", (64, 64), (200, 50, 50, 128)).save(path, "PNG")
    return path


def manifest_for(signed):
    return {
        "schema": SCHEMA,
        "image": {"digitalSourceType": signed["source_type"]},
        "integrity": {"pixelHash": signed["pixel_hash"], "tiles": signed["tiles"]},
        "signature": {"value": signed["signature"], "keyFingerprint": signed["key_fingerprint"]},
        "exif": {"score": signed["exif_score"]},
    }


def test_normalise_rgb_png_unchanged(rgb_png):
    img = normalise_image(rgb_png)
    assert img.mode == "RGB"
    assert img.getpixel((0, 0)) == (10, 120, 200)


def test_normalise_rgba_composites_on_white(rgba_png):
    img = normalise_image(rgba_png)
    assert img.mode == "RGB"
    r, g, b = img.getpixel((0, 0))
    assert r > 200 and g > 50 and b > 50


def test_fully_transparent_composites_to_white(tmp_path):
    path = str(tmp_path / "clear.png")
    Image.new("RGBA", (16, 16), (0, 0, 0, 0)).save(path, "PNG")
    img = normalise_image(path)
    assert img.getpixel((8, 8)) == (255, 255, 255)


def test_sign_and_verify_rgb_png(rgb_png, key_pair):
    priv_path, pub_path = key_pair
    signed = sign_image(rgb_png, priv_path)
    result = verify_image(rgb_png, manifest_for(signed), pub_path)
    assert result["status"] == VerifyResult.VALID


def test_sign_and_verify_rgba_png(rgba_png, key_pair):
    priv_path, pub_path = key_pair
    signed = sign_image(rgba_png, priv_path)
    result = verify_image(rgba_png, manifest_for(signed), pub_path)
    assert result["status"] == VerifyResult.VALID


def test_png_tamper_detected_in_first_tile(rgb_png, key_pair, tmp_path):
    priv_path, pub_path = key_pair
    signed = sign_image(rgb_png, priv_path)
    tampered = str(tmp_path / "tampered.png")
    with Image.open(rgb_png) as img:
        img = img.convert("RGB")
        img.putpixel((0, 0), (255, 0, 0))
        img.save(tampered, "PNG")
    result = verify_image(tampered, manifest_for(signed), pub_path)
    assert result["status"] == VerifyResult.TAMPERED
    assert result["details"]["changed_tiles"] == [0]
    assert result["details"]["grid"] == GRID


def test_bmp_is_accepted(tmp_path, key_pair):
    priv_path, pub_path = key_pair
    path = str(tmp_path / "test.bmp")
    Image.new("RGB", (32, 32), (255, 0, 0)).save(path, "BMP")
    info = inspect_image(path)
    assert info["format"] == "BMP"
    assert info["native"] is False
    signed = sign_image(path, priv_path)
    assert verify_image(path, manifest_for(signed), pub_path)["status"] == VerifyResult.VALID


def test_non_image_rejected(tmp_path):
    path = str(tmp_path / "fake.png")
    with open(path, "wb") as f:
        f.write(b"not an image at all, just text")
    with pytest.raises(ImageError, match="not a recognised image"):
        inspect_image(path)
