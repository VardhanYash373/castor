import os
import pytest
from PIL import Image

from src import validation
from src.validation import validate_image, ImageRejected


@pytest.fixture
def jpeg_path(tmp_path):
    path = str(tmp_path / "ok.jpg")
    Image.new("RGB", (64, 64), (100, 149, 237)).save(path, "JPEG")
    return path


def test_valid_jpeg_passes(jpeg_path):
    info = validate_image(jpeg_path)
    assert info["format"] == "JPEG"
    assert info["width"] == 64
    assert info["warnings"] == []


def test_valid_png_passes(tmp_path):
    path = str(tmp_path / "ok.png")
    Image.new("RGB", (32, 32), (10, 20, 30)).save(path, "PNG")
    assert validate_image(path)["format"] == "PNG"


def test_jpeg_with_png_extension_is_detected_by_content(tmp_path):
    path = str(tmp_path / "actually_jpeg.png")
    Image.new("RGB", (32, 32), (10, 20, 30)).save(path, "JPEG")
    assert validate_image(path)["format"] == "JPEG"


def test_empty_file_is_rejected(tmp_path):
    path = str(tmp_path / "empty.jpg")
    open(path, "wb").close()
    with pytest.raises(ImageRejected, match="empty"):
        validate_image(path)


def test_text_file_with_image_extension_is_rejected(tmp_path):
    path = str(tmp_path / "fake.jpg")
    with open(path, "wb") as f:
        f.write(b"this is not an image")
    with pytest.raises(ImageRejected, match="JPEG or PNG"):
        validate_image(path)


def test_gif_disguised_as_jpeg_is_rejected(tmp_path):
    path = str(tmp_path / "animated.jpg")
    Image.new("P", (16, 16)).save(path, "GIF")
    with pytest.raises(ImageRejected, match="JPEG or PNG"):
        validate_image(path)


def test_truncated_jpeg_is_rejected(tmp_path):
    source = str(tmp_path / "noise.jpg")
    Image.frombytes("RGB", (200, 200), os.urandom(200 * 200 * 3)).save(source, "JPEG")
    with open(source, "rb") as f:
        data = f.read()
    broken = str(tmp_path / "broken.jpg")
    with open(broken, "wb") as f:
        f.write(data[: len(data) // 2])
    with pytest.raises(ImageRejected, match="corrupted"):
        validate_image(broken)


def test_oversized_dimensions_are_rejected(jpeg_path, monkeypatch):
    monkeypatch.setattr(validation, "MAX_PIXELS", 100)
    with pytest.raises(ImageRejected, match="too large"):
        validate_image(jpeg_path)


def test_cmyk_jpeg_produces_warning(tmp_path):
    path = str(tmp_path / "cmyk.jpg")
    Image.new("CMYK", (32, 32), (0, 0, 0, 0)).save(path, "JPEG")
    info = validate_image(path)
    assert info["mode"] == "CMYK"
    assert any("CMYK" in w for w in info["warnings"])


def test_rgba_png_produces_transparency_warning(tmp_path):
    path = str(tmp_path / "alpha.png")
    Image.new("RGBA", (32, 32), (10, 20, 30, 128)).save(path, "PNG")
    info = validate_image(path)
    assert any("Transparency" in w for w in info["warnings"])
