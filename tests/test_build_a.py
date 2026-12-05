import os
import shutil

import pytest
from PIL import Image

from src.crypto.formats import ImageError, inspect_image, output_extension, sniff
from src.crypto.keygen import generate_key_pair
from src.crypto.sign import analyse_pixels, hash_pixels
from src.crypto.verify import VerifyResult
from src.manifest import exif_score
from src.pipeline import sign_and_embed, verify_signed_image


skip_no_exiftool = pytest.mark.skipif(
    shutil.which("exiftool") is None, reason="exiftool not installed"
)


@pytest.fixture(scope="module")
def key_pair(tmp_path_factory):
    return generate_key_pair(str(tmp_path_factory.mktemp("keys")))


def test_sniff_known_signatures():
    assert sniff(b"\xff\xd8\xff\xe0" + b"\x00" * 20) == "JPEG"
    assert sniff(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20) == "PNG"
    assert sniff(b"GIF89a" + b"\x00" * 20) == "GIF"
    assert sniff(b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 20) == "WEBP"
    assert sniff(b"%PDF-1.4" + b"\x00" * 20) is None


def test_empty_file_is_rejected(tmp_path):
    path = tmp_path / "empty.jpg"
    path.write_bytes(b"")
    with pytest.raises(ImageError, match="empty"):
        inspect_image(str(path))


def test_non_image_is_rejected(tmp_path):
    path = tmp_path / "doc.jpg"
    path.write_bytes(b"%PDF-1.4 this is not an image at all")
    with pytest.raises(ImageError, match="not a recognised image"):
        inspect_image(str(path))


def test_truncated_jpeg_is_rejected(tmp_path):
    noise = Image.frombytes("RGB", (200, 200), os.urandom(200 * 200 * 3))
    full = tmp_path / "full.jpg"
    noise.save(str(full), "JPEG", quality=90)
    data = full.read_bytes()
    broken = tmp_path / "broken.jpg"
    broken.write_bytes(data[: int(len(data) * 0.5)])
    with pytest.raises(ImageError, match="corrupted"):
        inspect_image(str(broken))


def test_extension_mismatch_warns(tmp_path):
    path = tmp_path / "actually_jpeg.png"
    Image.new("RGB", (32, 32), (10, 20, 30)).save(str(path), "JPEG")
    info = inspect_image(str(path), "actually_jpeg.png")
    assert info["format"] == "JPEG"
    assert any("does not match" in w for w in info["warnings"])


def test_cmyk_jpeg_warns_and_hashes(tmp_path):
    path = tmp_path / "cmyk.jpg"
    Image.new("CMYK", (32, 32), (0, 0, 0, 0)).save(str(path), "JPEG")
    info = inspect_image(str(path), "cmyk.jpg")
    assert any("CMYK" in w for w in info["warnings"])
    assert len(hash_pixels(str(path))) == 64


@pytest.mark.parametrize("fmt,ext", [
    ("PNG", ".png"),
    ("JPEG", ".jpg"),
    ("BMP", ".bmp"),
    ("GIF", ".gif"),
    ("WEBP", ".webp"),
    ("TIFF", ".tif"),
])
def test_every_format_is_accepted_and_hashable(tmp_path, fmt, ext):
    path = str(tmp_path / f"img{ext}")
    Image.new("RGB", (40, 40), (200, 100, 50)).save(path, fmt)
    info = inspect_image(path, f"img{ext}")
    assert info["format"] == fmt
    assert hash_pixels(path) == hash_pixels(path)


def test_non_native_formats_output_png(tmp_path):
    path = str(tmp_path / "img.bmp")
    Image.new("RGB", (40, 40), (200, 100, 50)).save(path, "BMP")
    info = inspect_image(path, "img.bmp")
    assert info["native"] is False
    assert output_extension(info, "img.bmp") == ".png"


def test_native_format_keeps_extension(tmp_path):
    path = str(tmp_path / "img.jpeg")
    Image.new("RGB", (40, 40), (200, 100, 50)).save(path, "JPEG")
    info = inspect_image(path, "img.jpeg")
    assert info["native"] is True
    assert output_extension(info, "img.jpeg") == ".jpeg"


def test_tile_hashes_localise_a_change(tmp_path):
    base = Image.new("RGB", (90, 90), (34, 139, 34))
    a = str(tmp_path / "a.png")
    b = str(tmp_path / "b.png")
    base.save(a, "PNG")
    changed = base.copy()
    changed.putpixel((85, 85), (255, 0, 0))
    changed.save(b, "PNG")
    _, tiles_a = analyse_pixels(a)
    _, tiles_b = analyse_pixels(b)
    diff = [i for i, (x, y) in enumerate(zip(tiles_a, tiles_b)) if x != y]
    assert diff == [8]


def full_camera_tags():
    return {
        "Make": "Canon",
        "Model": "EOS R5",
        "DateTimeOriginal": "2026:01:01 10:00:00",
        "GPSLatitude": 26.9,
        "GPSLongitude": 75.8,
        "ExposureTime": 0.004,
        "FNumber": 2.8,
        "ISO": 200,
        "ThumbnailImage": "(Binary data 5000 bytes)",
        "Software": "Firmware 1.0",
    }


def test_exif_score_full_camera(monkeypatch):
    monkeypatch.setattr(exif_score, "_read_tags", lambda path: full_camera_tags())
    result = exif_score.score_exif("x.jpg")
    assert result["score"] == 100
    assert result["grade"] == "High"
    assert result["flags"] == []


def test_exif_score_missing_metadata(monkeypatch):
    monkeypatch.setattr(exif_score, "_read_tags", lambda path: {})
    result = exif_score.score_exif("x.png")
    assert result["score"] == 0
    assert any("No camera metadata" in f for f in result["flags"])


def test_exif_score_implausible_exposure(monkeypatch):
    tags = full_camera_tags()
    tags["ExposureTime"] = 100000
    monkeypatch.setattr(exif_score, "_read_tags", lambda path: tags)
    result = exif_score.score_exif("x.jpg")
    assert result["score"] == 85
    assert any("implausible" in f for f in result["flags"])


def test_exif_score_suspect_software(monkeypatch):
    tags = full_camera_tags()
    tags["Software"] = "Adobe Photoshop 25"
    monkeypatch.setattr(exif_score, "_read_tags", lambda path: tags)
    result = exif_score.score_exif("x.jpg")
    assert result["score"] == 90
    assert any("software" in f.lower() for f in result["flags"])


def test_exif_score_unreadable(monkeypatch):
    def boom(path):
        raise FileNotFoundError

    monkeypatch.setattr(exif_score, "_read_tags", boom)
    result = exif_score.score_exif("x.jpg")
    assert result["score"] is None
    assert result["grade"] == "Unavailable"


@skip_no_exiftool
@pytest.mark.parametrize("fmt,ext", [
    ("BMP", ".bmp"),
    ("GIF", ".gif"),
    ("WEBP", ".webp"),
    ("TIFF", ".tif"),
    ("PNG", ".png"),
    ("JPEG", ".jpg"),
])
def test_round_trip_for_every_format(tmp_path, key_pair, fmt, ext):
    src = str(tmp_path / f"src{ext}")
    Image.new("RGB", (60, 60), (12, 90, 200)).save(src, fmt)
    result = sign_and_embed(src, key_pair[0], original_name=f"src{ext}")
    verified = verify_signed_image(result["output_path"], key_pair[1])
    assert verified["status"] == VerifyResult.VALID


@skip_no_exiftool
def test_animated_gif_signs_first_frame_as_png(tmp_path, key_pair):
    src = str(tmp_path / "anim.gif")
    frames = [Image.new("RGB", (40, 40), c) for c in ((255, 0, 0), (0, 255, 0))]
    frames[0].save(src, "GIF", save_all=True, append_images=frames[1:])
    result = sign_and_embed(src, key_pair[0], original_name="anim.gif")
    assert result["output_path"].endswith(".png")
    assert any("first frame" in w for w in result["warnings"])
    verified = verify_signed_image(result["output_path"], key_pair[1])
    assert verified["status"] == VerifyResult.VALID
