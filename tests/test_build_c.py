import io
import os
import time
import uuid
import shutil

import pytest
from PIL import Image

from src import config, db, registry, cleanup
from src.crypto.keygen import (
    generate_key_pair,
    generate_private_key_file,
    load_public_key,
)
from src.crypto.sign import sign_image
from src.crypto.verify import verify_image, VerifyResult
from src.manifest.builder import build_manifest
from src.manifest.qr import stamp_qr
from src.pipeline import sign_and_embed, verify_signed_image
from src.web.app import app

skip_no_exiftool = pytest.mark.skipif(
    shutil.which("exiftool") is None, reason="exiftool not installed"
)

MULTIPART = "multipart/form-data"
URL = "http://localhost:5000/r/" + str(uuid.uuid4())


@pytest.fixture(scope="module")
def key_pair(tmp_path_factory):
    return generate_key_pair(str(tmp_path_factory.mktemp("keys")))


@pytest.fixture(scope="module")
def other_pair(tmp_path_factory):
    return generate_key_pair(str(tmp_path_factory.mktemp("other_keys")))


@pytest.fixture
def client():
    return app.test_client()


@pytest.fixture
def api_key():
    return db.create_api_key("c-" + uuid.uuid4().hex[:6], 1000)


def png_bytes(color=(34, 139, 34), size=(320, 320)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    buf.seek(0)
    return buf


def test_stamp_qr_marks_only_the_corner():
    canvas = Image.new("RGB", (400, 400), (120, 160, 200))
    out, ok = stamp_qr(canvas, URL)
    assert ok is True
    assert out.getpixel((5, 5)) == (120, 160, 200)
    corner = out.crop((250, 250, 400, 400))
    assert corner.tobytes() != canvas.crop((250, 250, 400, 400)).tobytes()
    assert any(px == (0, 0, 0) for px in corner.getdata())


def test_stamp_qr_skips_small_images():
    canvas = Image.new("RGB", (100, 100), (1, 2, 3))
    out, ok = stamp_qr(canvas, URL)
    assert ok is False
    assert out.tobytes() == canvas.tobytes()


def test_stamp_qr_keeps_alpha_canvas_mode():
    canvas = Image.new("RGBA", (400, 400), (10, 20, 30, 0))
    out, ok = stamp_qr(canvas, URL)
    assert ok is True
    assert out.mode == "RGBA"


def test_private_key_file_is_created_and_not_overwritten(tmp_path):
    path = str(tmp_path / "s" / "one.pem")
    fingerprint, public_pem = generate_private_key_file(path)
    assert os.path.exists(path)
    assert len(fingerprint) == 64
    assert "BEGIN PUBLIC KEY" in public_pem
    with pytest.raises(FileExistsError):
        generate_private_key_file(path)


def test_resolver_accepts_registered_key(tmp_path, key_pair, other_pair):
    src = tmp_path / "a.png"
    Image.new("RGB", (64, 64), (1, 2, 3)).save(str(src), "PNG")
    signed = sign_image(str(src), other_pair[0])
    manifest = build_manifest(
        pixel_hash=signed["pixel_hash"],
        signature=signed["signature"],
        image_path="a.png",
        source_type=signed["source_type"],
        tiles=signed["tiles"],
        key_fingerprint=signed["key_fingerprint"],
        exif={"score": signed["exif_score"], "grade": None, "flags": []},
    )
    assert verify_image(str(src), manifest, key_pair[1])["status"] == VerifyResult.KEY_MISMATCH

    def resolver(fingerprint):
        if fingerprint == signed["key_fingerprint"]:
            return load_public_key(other_pair[1])
        return None

    result = verify_image(str(src), manifest, key_pair[1], key_resolver=resolver)
    assert result["status"] == VerifyResult.VALID


def test_registry_create_clean_and_limit(monkeypatch):
    key_id, _ = db.create_api_key("reg", 100)
    row = registry.create_signer(key_id, "  Ana\x00 Rao ", "The Daily", "Editor")
    assert row["name"] == "Ana Rao"
    assert os.path.exists(row["key_path"])
    assert registry.resolve_key(row["fingerprint"]) is not None
    assert registry.identity_for(row["fingerprint"])["name"] == "Ana Rao"

    with pytest.raises(registry.RegistryError):
        registry.create_signer(key_id, "", "", "")
    with pytest.raises(registry.RegistryError):
        registry.create_signer(key_id, "x" * 101, "", "")

    monkeypatch.setattr(config, "MAX_SIGNERS_PER_KEY", 1)
    with pytest.raises(registry.RegistryError):
        registry.create_signer(key_id, "Second", "", "")


def test_registry_revoke_is_owner_only():
    owner_id, _ = db.create_api_key("owner", 100)
    other_id, _ = db.create_api_key("other", 100)
    row = registry.create_signer(owner_id, "Rev", "", "")
    assert registry.revoke_signer(other_id, row["id"]) is False
    assert registry.revoke_signer(owner_id, row["id"]) is True
    assert not os.path.exists(row["key_path"])
    assert registry.revoke_signer(owner_id, row["id"]) is False
    with pytest.raises(registry.SignerNotFound):
        registry.signer_for_signing(owner_id, row["id"])
    assert registry.resolve_key(row["fingerprint"]) is not None


def test_identity_for_unknown_fingerprint_is_none():
    assert registry.identity_for("0" * 64) is None


def test_old_records_are_purged(monkeypatch):
    manifest_id = str(uuid.uuid4())
    db.add_record({
        "manifest_id": manifest_id,
        "signer_id": None,
        "signer_name": None,
        "organisation": "",
        "role": "",
        "fingerprint": "f" * 64,
        "signed_at": "2026-01-01T00:00:00+00:00",
        "source_type": "Composite",
        "pixel_hash": "h" * 64,
        "exif_score": None,
        "ledger": "Not anchored",
        "qr_stamped": 0,
        "original_name": "a.png",
    })
    with db.connection() as conn:
        conn.execute(
            "UPDATE records SET created_at = ? WHERE manifest_id = ?",
            (time.time() - 3 * 86400, manifest_id),
        )
    monkeypatch.setattr(config, "RECORD_DAYS", 1)
    stats = cleanup.purge()
    assert db.get_record(manifest_id) is None
    assert stats["records"] >= 1


def test_record_page_unknown_and_malformed_ids(client):
    assert client.get("/r/not-a-real-id").status_code == 404
    assert client.get("/r/" + str(uuid.uuid4())).status_code == 404
    assert client.get("/api/v1/records/" + str(uuid.uuid4())).status_code == 404


def test_signer_endpoints_require_key(client):
    assert client.post("/api/v1/signers", json={"name": "x"}).status_code == 401
    assert client.get("/api/v1/signers").status_code == 401


def test_public_registry_hides_private_material(client, api_key):
    _, token = api_key
    client.post("/api/v1/signers", headers={"X-API-Key": token}, json={"name": "Visible"})
    body = client.get("/api/v1/registry").get_json()
    assert any(s["name"] == "Visible" for s in body["signers"])
    text = str(body)
    assert "key_path" not in text
    assert "PRIVATE" not in text


def test_signer_creation_validation(client, api_key):
    _, token = api_key
    r = client.post("/api/v1/signers", headers={"X-API-Key": token}, json={"name": ""})
    assert r.status_code == 400


@skip_no_exiftool
@pytest.mark.parametrize("fmt,ext", [
    ("PNG", ".png"),
    ("JPEG", ".jpg"),
    ("BMP", ".bmp"),
    ("WEBP", ".webp"),
    ("TIFF", ".tif"),
])
def test_stamped_round_trip(tmp_path, key_pair, fmt, ext):
    src = str(tmp_path / f"src{ext}")
    Image.new("RGB", (320, 320), (12, 90, 200)).save(src, fmt)
    result = sign_and_embed(
        src, key_pair[0], original_name=f"src{ext}", qr_base_url="http://localhost:5000"
    )
    assert result["qr_stamped"] is True
    assert result["manifest"]["qr"]["stamped"] is True
    assert result["manifest"]["qr"]["url"] == "http://localhost:5000/r/" + result["manifest"]["id"]
    verified = verify_signed_image(result["output_path"], key_pair[1])
    assert verified["status"] == VerifyResult.VALID
    before = Image.open(src).convert("RGB")
    after = Image.open(result["output_path"]).convert("RGB")
    assert before.tobytes() != after.tobytes()


@skip_no_exiftool
def test_small_image_skips_qr_with_warning(tmp_path, key_pair):
    src = str(tmp_path / "tiny.png")
    Image.new("RGB", (64, 64), (5, 5, 5)).save(src, "PNG")
    result = sign_and_embed(
        src, key_pair[0], original_name="tiny.png", qr_base_url="http://localhost:5000"
    )
    assert result["qr_stamped"] is False
    assert any("too small" in w for w in result["warnings"])
    assert verify_signed_image(result["output_path"], key_pair[1])["status"] == VerifyResult.VALID


@skip_no_exiftool
def test_unstamped_signing_leaves_pixels_unchanged(tmp_path, key_pair):
    src = str(tmp_path / "plain.png")
    Image.new("RGB", (320, 320), (77, 88, 99)).save(src, "PNG")
    result = sign_and_embed(src, key_pair[0], original_name="plain.png")
    assert result["qr_stamped"] is False
    assert result["manifest"]["qr"] == {"stamped": False, "url": None}
    before = Image.open(src).convert("RGB")
    after = Image.open(result["output_path"]).convert("RGB")
    assert before.tobytes() == after.tobytes()


@skip_no_exiftool
def test_named_signer_end_to_end(client, api_key):
    _, token = api_key
    headers = {"X-API-Key": token}

    created = client.post(
        "/api/v1/signers",
        headers=headers,
        json={"name": "Ana Rao", "organisation": "The Daily", "role": "Photographer"},
    )
    assert created.status_code == 201
    signer = created.get_json()
    assert "BEGIN PUBLIC KEY" in signer["public_key"]
    assert "key_path" not in signer

    signed = client.post(
        "/api/v1/sign",
        headers=headers,
        data={
            "image": (png_bytes((9, 9, 9)), "p.png"),
            "signer_id": signer["id"],
            "stamp_qr": "1",
        },
        content_type=MULTIPART,
    )
    assert signed.status_code == 201
    body = signed.get_json()
    assert body["signer"]["name"] == "Ana Rao"
    assert body["qr_stamped"] is True
    assert body["record_url"].endswith("/r/" + body["manifest_id"])

    download = client.get(body["download_url"], headers=headers)
    verified = client.post(
        "/api/v1/verify",
        headers=headers,
        data={"image": (io.BytesIO(download.data), "signed.png")},
        content_type=MULTIPART,
    ).get_json()
    assert verified["status"] == "VALID"
    assert verified["signer"]["name"] == "Ana Rao"
    assert verified["signer"]["organisation"] == "The Daily"
    assert verified["record_url"].endswith(body["manifest_id"])

    record = client.get("/api/v1/records/" + body["manifest_id"]).get_json()
    assert record["signer_name"] == "Ana Rao"
    assert record["qr_stamped"] is True
    assert client.get("/r/" + body["manifest_id"]).status_code == 200


@skip_no_exiftool
def test_signer_cannot_be_used_by_another_key(client, api_key):
    _, token = api_key
    _, other_token = db.create_api_key("thief", 100)
    signer = client.post(
        "/api/v1/signers", headers={"X-API-Key": token}, json={"name": "Owner Only"}
    ).get_json()
    r = client.post(
        "/api/v1/sign",
        headers={"X-API-Key": other_token},
        data={"image": (png_bytes(), "p.png"), "signer_id": signer["id"]},
        content_type=MULTIPART,
    )
    assert r.status_code == 404


@skip_no_exiftool
def test_revoked_signer_cannot_sign_but_old_images_verify_with_warning(client, api_key):
    _, token = api_key
    headers = {"X-API-Key": token}
    signer = client.post(
        "/api/v1/signers", headers=headers, json={"name": "Soon Revoked"}
    ).get_json()

    signed = client.post(
        "/api/v1/sign",
        headers=headers,
        data={"image": (png_bytes((3, 3, 3)), "p.png"), "signer_id": signer["id"]},
        content_type=MULTIPART,
    ).get_json()
    download = client.get(signed["download_url"], headers=headers)

    assert client.delete("/api/v1/signers/" + signer["id"], headers=headers).status_code == 200
    assert client.delete("/api/v1/signers/" + signer["id"], headers=headers).status_code == 404

    again = client.post(
        "/api/v1/sign",
        headers=headers,
        data={"image": (png_bytes(), "p.png"), "signer_id": signer["id"]},
        content_type=MULTIPART,
    )
    assert again.status_code == 404

    verified = client.post(
        "/api/v1/verify",
        headers=headers,
        data={"image": (io.BytesIO(download.data), "signed.png")},
        content_type=MULTIPART,
    ).get_json()
    assert verified["status"] == "VALID"
    assert verified["signer"]["revoked"] is True
    assert any("revoked" in w for w in verified["warnings"])


@skip_no_exiftool
def test_web_sign_is_unnamed_and_verify_shows_default_signer(client):
    r = client.post(
        "/sign",
        data={"image": (png_bytes((21, 22, 23)), "w.png"), "stamp_qr": "1"},
        content_type=MULTIPART,
    )
    assert r.status_code == 200
    body = r.get_json()
    assert body["signer"]["name"] is None
    assert body["qr_stamped"] is True

    download = client.get(body["download_url"])
    verified = client.post(
        "/verify",
        data={"image": (io.BytesIO(download.data), "signed.png")},
        content_type=MULTIPART,
    ).get_json()
    assert verified["status"] == "VALID"
    assert verified["signer"]["registered"] is False
    assert verified["signer"]["name"] is None
    assert "record_url" in verified

    items = client.get("/gallery").get_json()["items"]
    assert items[0]["record_url"].endswith(body["manifest_id"])


@skip_no_exiftool
def test_record_page_escapes_signer_name(client, api_key):
    _, token = api_key
    headers = {"X-API-Key": token}
    signer = client.post(
        "/api/v1/signers",
        headers=headers,
        json={"name": "<script>alert(1)</script>", "organisation": "<b>Org</b>"},
    ).get_json()
    body = client.post(
        "/api/v1/sign",
        headers=headers,
        data={"image": (png_bytes((50, 60, 70)), "p.png"), "signer_id": signer["id"]},
        content_type=MULTIPART,
    ).get_json()
    page = client.get("/r/" + body["manifest_id"])
    assert page.status_code == 200
    assert b"<script" not in page.data
    assert b"&lt;script&gt;" in page.data
    assert b"<b>Org</b>" not in page.data


@skip_no_exiftool
def test_batch_with_signer_and_qr(client, api_key, tmp_path):
    _, token = api_key
    headers = {"X-API-Key": token}
    signer = client.post(
        "/api/v1/signers", headers=headers, json={"name": "Batch Signer"}
    ).get_json()
    data = {
        "images": [
            (png_bytes((1, 1, 1)), "a.png"),
            (png_bytes((2, 2, 2)), "b.png"),
        ],
        "signer_id": signer["id"],
        "stamp_qr": "1",
    }
    r = client.post("/api/v1/sign/batch", headers=headers, data=data, content_type=MULTIPART)
    assert r.status_code == 201
    body = r.get_json()
    assert body["signed"] == 2
    assert all(item["record_url"] for item in body["results"] if item["ok"])
