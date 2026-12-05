import os

import pytest
from PIL import Image

from src.crypto.keygen import (
    generate_key_pair,
    load_private_key,
    load_public_key,
    fingerprint_from_public_path,
    fingerprint_from_private_path,
)
from src.crypto.sign import hash_pixels, sign_image
from src.crypto.verify import verify_image, VerifyResult
from src.manifest.builder import build_manifest


@pytest.fixture(scope="module")
def key_pair(tmp_path_factory):
    return generate_key_pair(str(tmp_path_factory.mktemp("keys")))


@pytest.fixture(scope="module")
def other_key_pair(tmp_path_factory):
    return generate_key_pair(str(tmp_path_factory.mktemp("other_keys")))


@pytest.fixture
def sample_jpeg(tmp_path):
    img = Image.new("RGB", (64, 64), color=(100, 149, 237))
    path = str(tmp_path / "sample.jpg")
    img.save(path, "JPEG")
    return path


@pytest.fixture
def tampered_jpeg(tmp_path):
    img = Image.new("RGB", (64, 64), color=(100, 149, 237))
    img.putpixel((0, 0), (255, 0, 0))
    path = str(tmp_path / "tampered.jpg")
    img.save(path, "JPEG")
    return path


def make_manifest(image_path, private_path):
    signed = sign_image(image_path, private_path)
    return build_manifest(
        pixel_hash=signed["pixel_hash"],
        signature=signed["signature"],
        image_path="sample.jpg",
        source_type=signed["source_type"],
        tiles=signed["tiles"],
        key_fingerprint=signed["key_fingerprint"],
        exif={"score": signed["exif_score"], "grade": None, "flags": []},
    )


def test_generate_key_pair_creates_files(key_pair):
    priv_path, pub_path = key_pair
    assert os.path.exists(priv_path)
    assert os.path.exists(pub_path)


def test_load_private_key(key_pair):
    assert load_private_key(key_pair[0]) is not None


def test_load_public_key(key_pair):
    assert load_public_key(key_pair[1]) is not None


def test_fingerprints_match(key_pair):
    priv_path, pub_path = key_pair
    assert fingerprint_from_private_path(priv_path) == fingerprint_from_public_path(pub_path)
    assert len(fingerprint_from_public_path(pub_path)) == 64


def test_hash_pixels_returns_hex_string(sample_jpeg):
    h = hash_pixels(sample_jpeg)
    assert isinstance(h, str)
    assert len(h) == 64


def test_hash_pixels_is_deterministic(sample_jpeg):
    assert hash_pixels(sample_jpeg) == hash_pixels(sample_jpeg)


def test_sign_image_returns_expected_fields(sample_jpeg, key_pair):
    result = sign_image(sample_jpeg, key_pair[0])
    assert len(result["pixel_hash"]) == 64
    assert len(result["tiles"]) == 9
    assert len(result["signature"]) > 0
    assert len(result["key_fingerprint"]) == 64


def test_verify_valid_image(sample_jpeg, key_pair):
    priv_path, pub_path = key_pair
    manifest = make_manifest(sample_jpeg, priv_path)
    result = verify_image(sample_jpeg, manifest, pub_path)
    assert result["status"] == VerifyResult.VALID


def test_verify_detects_tampered_pixels(sample_jpeg, tampered_jpeg, key_pair):
    priv_path, pub_path = key_pair
    manifest = make_manifest(sample_jpeg, priv_path)
    result = verify_image(tampered_jpeg, manifest, pub_path)
    assert result["status"] == VerifyResult.TAMPERED
    assert 0 in result["details"]["changed_tiles"]
    assert len(result["details"]["changed_tiles"]) < 9


def test_verify_detects_forged_signature(sample_jpeg, key_pair):
    priv_path, pub_path = key_pair
    manifest = make_manifest(sample_jpeg, priv_path)
    manifest["signature"]["value"] = "aW52YWxpZHNpZ25hdHVyZQ=="
    result = verify_image(sample_jpeg, manifest, pub_path)
    assert result["status"] == VerifyResult.INVALID_SIGNATURE


def test_verify_detects_edited_source_type(sample_jpeg, key_pair):
    priv_path, pub_path = key_pair
    manifest = make_manifest(sample_jpeg, priv_path)
    manifest["image"]["digitalSourceType"] = "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"
    result = verify_image(sample_jpeg, manifest, pub_path)
    assert result["status"] == VerifyResult.INVALID_SIGNATURE


def test_verify_detects_key_mismatch(sample_jpeg, key_pair, other_key_pair):
    manifest = make_manifest(sample_jpeg, key_pair[0])
    result = verify_image(sample_jpeg, manifest, other_key_pair[1])
    assert result["status"] == VerifyResult.KEY_MISMATCH


def test_verify_rejects_old_schema(sample_jpeg, key_pair):
    manifest = make_manifest(sample_jpeg, key_pair[0])
    manifest["schema"] = "chain-of-trust/v1"
    result = verify_image(sample_jpeg, manifest, key_pair[1])
    assert result["status"] == VerifyResult.MANIFEST_CORRUPT
