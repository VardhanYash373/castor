import os
import shutil
import subprocess

import pytest
from PIL import Image

from src.crypto.keygen import generate_key_pair
from src.crypto.verify import VerifyResult
from src.manifest.builder import DigitalSourceType
from src.pipeline import sign_and_embed, verify_signed_image


@pytest.fixture(scope="module")
def key_pair(tmp_path_factory):
    return generate_key_pair(str(tmp_path_factory.mktemp("keys")))


@pytest.fixture(scope="module")
def other_key_pair(tmp_path_factory):
    return generate_key_pair(str(tmp_path_factory.mktemp("other_keys")))


@pytest.fixture
def sample_jpeg(tmp_path):
    img = Image.new("RGB", (100, 100), color=(34, 139, 34))
    path = str(tmp_path / "sample.jpg")
    img.save(path, "JPEG")
    return path


skip_no_exiftool = pytest.mark.skipif(
    shutil.which("exiftool") is None, reason="exiftool not installed"
)


def tamper_copy(signed_path, tmp_path):
    with Image.open(signed_path) as img:
        px = img.convert("RGB")
        px.putpixel((0, 0), (255, 0, 0))
        tampered = str(tmp_path / "tampered.jpg")
        px.save(tampered, "JPEG")
    subprocess.run(
        ["exiftool", "-TagsFromFile", signed_path, "-XMP:All", "-overwrite_original", tampered],
        capture_output=True,
        check=True,
    )
    return tampered


@skip_no_exiftool
def test_sign_and_embed_creates_output(sample_jpeg, key_pair, tmp_path):
    out_path = str(tmp_path / "signed.jpg")
    result = sign_and_embed(sample_jpeg, key_pair[0], output_path=out_path)
    assert os.path.exists(result["output_path"])
    assert result["manifest"]["schema"] == "chain-of-trust/v2"


@skip_no_exiftool
def test_verify_valid_signed_image(sample_jpeg, key_pair, tmp_path):
    out_path = str(tmp_path / "signed.jpg")
    sign_and_embed(sample_jpeg, key_pair[0], output_path=out_path)
    result = verify_signed_image(out_path, key_pair[1])
    assert result["status"] == VerifyResult.VALID


@skip_no_exiftool
def test_verify_detects_pixel_tamper(sample_jpeg, key_pair, tmp_path):
    out_path = str(tmp_path / "signed.jpg")
    sign_and_embed(sample_jpeg, key_pair[0], output_path=out_path)
    tampered = tamper_copy(out_path, tmp_path)
    result = verify_signed_image(tampered, key_pair[1])
    assert result["status"] == VerifyResult.TAMPERED
    assert 0 in result["details"]["changed_tiles"]


@skip_no_exiftool
def test_verify_unsigned_image_reports_no_manifest(sample_jpeg, key_pair):
    result = verify_signed_image(sample_jpeg, key_pair[1])
    assert result["status"] == VerifyResult.NO_MANIFEST


@skip_no_exiftool
def test_verify_with_wrong_key_reports_key_mismatch(sample_jpeg, key_pair, other_key_pair, tmp_path):
    out_path = str(tmp_path / "signed.jpg")
    sign_and_embed(sample_jpeg, key_pair[0], output_path=out_path)
    result = verify_signed_image(out_path, other_key_pair[1])
    assert result["status"] == VerifyResult.KEY_MISMATCH


@skip_no_exiftool
def test_selected_source_type_is_embedded(sample_jpeg, key_pair, tmp_path):
    out_path = str(tmp_path / "signed.jpg")
    sign_and_embed(
        sample_jpeg,
        key_pair[0],
        output_path=out_path,
        source_type=DigitalSourceType.AI_GENERATED,
    )
    result = verify_signed_image(out_path, key_pair[1])
    assert result["status"] == VerifyResult.VALID
    assert result["manifest"]["image"]["digitalSourceType"] == DigitalSourceType.AI_GENERATED


@skip_no_exiftool
def test_manifest_embedded_contains_correct_hash(sample_jpeg, key_pair, tmp_path):
    out_path = str(tmp_path / "signed.jpg")
    sign_result = sign_and_embed(sample_jpeg, key_pair[0], output_path=out_path)
    verify_result = verify_signed_image(out_path, key_pair[1])
    assert (
        verify_result["manifest"]["integrity"]["pixelHash"]
        == sign_result["manifest"]["integrity"]["pixelHash"]
    )
