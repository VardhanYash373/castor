import io
import shutil
import uuid
import base64

import pytest
from PIL import Image
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from src import config, db, service
from src.crypto.keygen import generate_key_pair, load_private_key, public_key_fingerprint
from src.crypto.sign import analyse_pixels, build_payload_v1, sign_image
from src.crypto.verify import verify_image, VerifyResult
from src.ledger import client as ledger_client
from src.ledger.client import LedgerError
from src.manifest.builder import DigitalSourceType, build_manifest, manifest_from_signed
from src.pipeline import sign_and_embed, verify_signed_image
from src.web.app import app, resolve_secret

skip_no_exiftool = pytest.mark.skipif(
    shutil.which("exiftool") is None, reason="exiftool not installed"
)

MULTIPART = "multipart/form-data"
DETAILS = {"payload_version": 2, "payload_digest": "d" * 64}
ANCHORED = {"ledger": {"anchored": True, "provider": "mock"}}


@pytest.fixture(scope="module")
def key_pair(tmp_path_factory):
    return generate_key_pair(str(tmp_path_factory.mktemp("keys")))


def make_png(tmp_path, name="a.png", color=(30, 90, 150), size=(320, 320)):
    path = str(tmp_path / name)
    Image.new("RGB", size, color).save(path, "PNG")
    return path


def png_buffer(color=(30, 90, 150), size=(320, 320)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    buf.seek(0)
    return buf


def signed_manifest(path, private_path):
    signed = sign_image(path, private_path)
    return signed, manifest_from_signed(signed, "a.png")


def legacy_manifest(path, private_path):
    pixel_hash, tiles = analyse_pixels(path)
    private_key = load_private_key(private_path)
    fingerprint = public_key_fingerprint(private_key.public_key())
    payload = build_payload_v1(
        pixel_hash, tiles, DigitalSourceType.CAMERA_CAPTURE, fingerprint, None
    )
    signature = base64.b64encode(
        private_key.sign(payload, ec.ECDSA(hashes.SHA256()))
    ).decode()
    return build_manifest(
        pixel_hash=pixel_hash,
        signature=signature,
        image_path="a.png",
        tiles=tiles,
        key_fingerprint=fingerprint,
    )


def good_anchor(digest, timeout=None):
    return {
        "status": "anchored",
        "record": {
            "hash": digest,
            "timestamp": "2026-12-13T10:00:00+00:00",
            "provider": "mock",
        },
    }


def failing_anchor(digest, timeout=None):
    raise LedgerError("down")


def unsupported_anchor(digest, timeout=None):
    raise NotImplementedError("stub")


def test_v2_manifest_verifies(tmp_path, key_pair):
    path = make_png(tmp_path)
    signed, manifest = signed_manifest(path, key_pair[0])
    assert manifest["signature"]["payloadVersion"] == 2
    result = verify_image(path, manifest, key_pair[1])
    assert result["status"] == VerifyResult.VALID
    assert result["details"]["payload_version"] == 2
    assert result["details"]["payload_digest"] == signed["payload_digest"]


@pytest.mark.parametrize("field,value", [
    ("id", "00000000-0000-0000-0000-000000000000"),
    ("timestamp", "2020-01-01T00:00:00+00:00"),
    ("author", "someone else"),
])
def test_editing_protected_fields_breaks_signature(tmp_path, key_pair, field, value):
    path = make_png(tmp_path)
    _, manifest = signed_manifest(path, key_pair[0])
    manifest[field] = value
    result = verify_image(path, manifest, key_pair[1])
    assert result["status"] == VerifyResult.INVALID_SIGNATURE


def test_removing_payload_version_does_not_downgrade(tmp_path, key_pair):
    path = make_png(tmp_path)
    _, manifest = signed_manifest(path, key_pair[0])
    manifest["signature"]["payloadVersion"] = None
    result = verify_image(path, manifest, key_pair[1])
    assert result["status"] == VerifyResult.INVALID_SIGNATURE


def test_unknown_payload_version_is_corrupt(tmp_path, key_pair):
    path = make_png(tmp_path)
    _, manifest = signed_manifest(path, key_pair[0])
    manifest["signature"]["payloadVersion"] = 3
    result = verify_image(path, manifest, key_pair[1])
    assert result["status"] == VerifyResult.MANIFEST_CORRUPT


def test_legacy_manifest_still_verifies(tmp_path, key_pair):
    path = make_png(tmp_path)
    manifest = legacy_manifest(path, key_pair[0])
    result = verify_image(path, manifest, key_pair[1])
    assert result["status"] == VerifyResult.VALID
    assert result["details"]["payload_version"] == 1


def test_legacy_manifest_rejected_when_disabled(tmp_path, key_pair):
    path = make_png(tmp_path)
    manifest = legacy_manifest(path, key_pair[0])
    result = verify_image(path, manifest, key_pair[1], allow_legacy=False)
    assert result["status"] == VerifyResult.MANIFEST_CORRUPT
    assert "older signature format" in result["message"]


@skip_no_exiftool
def test_legacy_warning_is_reported_by_pipeline(tmp_path, key_pair):
    from src.manifest.embed import embed_manifest

    path = make_png(tmp_path)
    manifest = legacy_manifest(path, key_pair[0])
    out = str(tmp_path / "legacy.png")
    embed_manifest(path, manifest, output_path=out)
    result = verify_signed_image(out, key_pair[1])
    assert result["status"] == VerifyResult.VALID
    assert any("older signature format" in w for w in result["warnings"])


def test_resolve_secret_accepts_strong(monkeypatch):
    monkeypatch.setattr(config, "SECRET_KEY", "x" * 32)
    assert resolve_secret(False) == "x" * 32


@pytest.mark.parametrize("weak", ["", "dev-secret", "change-me-in-production", "short"])
def test_resolve_secret_rejects_weak_in_production(monkeypatch, weak):
    monkeypatch.setattr(config, "SECRET_KEY", weak)
    monkeypatch.setattr(config, "ALLOW_INSECURE_SECRET", False)
    with pytest.raises(RuntimeError, match="FLASK_SECRET_KEY"):
        resolve_secret(False)


def test_resolve_secret_dev_server_gets_random_secret(monkeypatch):
    monkeypatch.setattr(config, "SECRET_KEY", "")
    monkeypatch.setattr(config, "ALLOW_INSECURE_SECRET", False)
    first = resolve_secret(True)
    second = resolve_secret(True)
    assert first != second
    assert len(first) == 64


def test_resolve_secret_explicit_override(monkeypatch):
    monkeypatch.setattr(config, "SECRET_KEY", "")
    monkeypatch.setattr(config, "ALLOW_INSECURE_SECRET", True)
    assert resolve_secret(False) == "dev-secret"


def test_ledger_check_not_anchored():
    result = service.ledger_check({"ledger": {"anchored": False}}, DETAILS)
    assert result["label"] == "Not anchored"
    assert result["anchored"] is False


def test_ledger_check_handles_garbage_ledger_field():
    result = service.ledger_check({"ledger": "nonsense"}, DETAILS)
    assert result["anchored"] is False


def test_ledger_check_confirmed(monkeypatch):
    monkeypatch.setattr(
        ledger_client,
        "lookup",
        lambda digest, timeout=None: {"status": "found", "record": {"timestamp": "T1"}},
    )
    result = service.ledger_check(ANCHORED, DETAILS)
    assert result["confirmed"] is True
    assert "T1" in result["label"]


def test_ledger_check_not_found(monkeypatch):
    monkeypatch.setattr(
        ledger_client, "lookup", lambda digest, timeout=None: {"status": "not_found"}
    )
    assert service.ledger_check(ANCHORED, DETAILS)["confirmed"] is False


def test_ledger_check_unreachable(monkeypatch):
    def down(digest, timeout=None):
        raise LedgerError("down")

    monkeypatch.setattr(ledger_client, "lookup", down)
    result = service.ledger_check(ANCHORED, DETAILS)
    assert result["confirmed"] is None
    assert "unreachable" in result["label"]


def test_ledger_check_skips_lookup_for_legacy(monkeypatch):
    def forbidden(digest, timeout=None):
        raise AssertionError("lookup must not run")

    monkeypatch.setattr(ledger_client, "lookup", forbidden)
    result = service.ledger_check(ANCHORED, {"payload_version": 1})
    assert result["confirmed"] is None


@skip_no_exiftool
def test_anchoring_stores_ledger_info(tmp_path, key_pair, monkeypatch):
    monkeypatch.setattr(ledger_client, "anchor", good_anchor)
    path = make_png(tmp_path)
    result = sign_and_embed(path, key_pair[0], original_name="a.png", anchor=True)
    ledger = result["manifest"]["ledger"]
    assert ledger["anchored"] is True
    assert ledger["provider"] == "mock"
    assert ledger["anchoredAt"] == "2026-12-13T10:00:00+00:00"
    assert result["anchored"] is True

    verified = verify_signed_image(result["output_path"], key_pair[1])
    assert verified["status"] == VerifyResult.VALID
    assert verified["manifest"]["ledger"]["txHash"] == verified["details"]["payload_digest"]


@skip_no_exiftool
def test_unreachable_ledger_does_not_block_signing(tmp_path, key_pair, monkeypatch):
    monkeypatch.setattr(ledger_client, "anchor", failing_anchor)
    path = make_png(tmp_path)
    result = sign_and_embed(path, key_pair[0], original_name="a.png", anchor=True)
    assert result["anchored"] is False
    assert result["manifest"]["ledger"]["anchored"] is False
    assert any("not anchored" in w for w in result["warnings"])
    assert verify_signed_image(result["output_path"], key_pair[1])["status"] == VerifyResult.VALID


@skip_no_exiftool
def test_unsupported_ledger_mode_does_not_block_signing(tmp_path, key_pair, monkeypatch):
    monkeypatch.setattr(ledger_client, "anchor", unsupported_anchor)
    path = make_png(tmp_path)
    result = sign_and_embed(path, key_pair[0], original_name="a.png", anchor=True)
    assert result["anchored"] is False
    assert any("not available" in w for w in result["warnings"])


@skip_no_exiftool
def test_anchoring_is_off_by_default_in_pipeline(tmp_path, key_pair, monkeypatch):
    def forbidden(digest, timeout=None):
        raise AssertionError("anchor must not run")

    monkeypatch.setattr(ledger_client, "anchor", forbidden)
    path = make_png(tmp_path)
    result = sign_and_embed(path, key_pair[0], original_name="a.png")
    assert result["anchored"] is False
    assert not any("ledger" in w.lower() for w in result["warnings"])


@skip_no_exiftool
def test_resigning_warns(tmp_path, key_pair):
    path = make_png(tmp_path)
    first = sign_and_embed(path, key_pair[0], original_name="a.png")
    assert not any("already carried" in w for w in first["warnings"])

    again_input = str(tmp_path / "again.png")
    shutil.copy2(first["output_path"], again_input)
    second = sign_and_embed(again_input, key_pair[0], original_name="again.png")
    assert any("already carried" in w for w in second["warnings"])
    assert second["manifest"]["id"] != first["manifest"]["id"]


@skip_no_exiftool
def test_api_sign_anchors_and_verify_confirms(monkeypatch):
    monkeypatch.setattr(config, "LEDGER_ANCHOR", True)
    store = {}

    def anchor(digest, timeout=None):
        store[digest] = "2026-12-13T10:00:00+00:00"
        return {
            "status": "anchored",
            "record": {"hash": digest, "timestamp": store[digest], "provider": "mock"},
        }

    def lookup(digest, timeout=None):
        if digest in store:
            return {"status": "found", "record": {"hash": digest, "timestamp": store[digest]}}
        return {"status": "not_found", "hash": digest}

    monkeypatch.setattr(ledger_client, "anchor", anchor)
    monkeypatch.setattr(ledger_client, "lookup", lookup)

    client = app.test_client()
    _, token = db.create_api_key("anc-" + uuid.uuid4().hex[:6], 100)
    headers = {"X-API-Key": token}

    signed = client.post(
        "/api/v1/sign",
        headers=headers,
        data={"image": (png_buffer(), "p.png")},
        content_type=MULTIPART,
    ).get_json()
    assert signed["anchored"] is True
    assert "anchored" in signed["ledger"]

    download = client.get(signed["download_url"], headers=headers)
    verified = client.post(
        "/api/v1/verify",
        headers=headers,
        data={"image": (io.BytesIO(download.data), "signed.png")},
        content_type=MULTIPART,
    ).get_json()
    assert verified["status"] == "VALID"
    assert verified["ledger"]["confirmed"] is True

    store.clear()
    again = client.post(
        "/api/v1/verify",
        headers=headers,
        data={"image": (io.BytesIO(download.data), "signed.png")},
        content_type=MULTIPART,
    ).get_json()
    assert again["status"] == "VALID"
    assert again["ledger"]["confirmed"] is False
