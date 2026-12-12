import io
import os
import time
import uuid
import shutil
import zipfile

import pytest
from PIL import Image

from src import config, db, cleanup
from src.web.app import app
from src.pipeline import verify_signed_image
from src.crypto.verify import VerifyResult

skip_no_exiftool = pytest.mark.skipif(
    shutil.which("exiftool") is None, reason="exiftool not installed"
)

MULTIPART = "multipart/form-data"


@pytest.fixture
def client():
    return app.test_client()


@pytest.fixture
def api_key():
    return db.create_api_key("test-" + uuid.uuid4().hex[:6], 1000)


@pytest.fixture
def clock(monkeypatch):
    state = {"now": 1_900_000_030.0}
    monkeypatch.setattr(db.time, "time", lambda: state["now"])
    return state


def png_bytes(color=(34, 139, 34), size=(64, 64)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    buf.seek(0)
    return buf


def make_signed_file(name, content=b"x"):
    os.makedirs(config.SIGNED_FOLDER, exist_ok=True)
    path = os.path.join(config.SIGNED_FOLDER, name)
    with open(path, "wb") as f:
        f.write(content)
    return path


def test_api_key_lifecycle():
    key_id, token = db.create_api_key("lifecycle", 5)
    assert token.startswith("ck_")
    assert db.authenticate(token)["id"] == key_id
    assert db.authenticate(token + "x") is None
    assert db.revoke_api_key(key_id) is True
    assert db.authenticate(token) is None
    assert db.revoke_api_key(key_id) is False


def test_api_key_is_stored_hashed():
    key_id, token = db.create_api_key("hashed", 5)
    with db.connection() as conn:
        row = conn.execute("SELECT key_hash, prefix FROM api_keys WHERE id = ?", (key_id,)).fetchone()
    assert row["key_hash"] != token
    assert token not in row["key_hash"]
    assert token.startswith(row["prefix"])


def test_rate_limit_blocks_after_limit(clock):
    subject = "test:" + uuid.uuid4().hex
    assert db.rate_limit_hit(subject, 3, 1, 60)["remaining"] == 2
    assert db.rate_limit_hit(subject, 3, 1, 60)["remaining"] == 1
    assert db.rate_limit_hit(subject, 3, 1, 60)["remaining"] == 0
    blocked = db.rate_limit_hit(subject, 3, 1, 60)
    assert blocked["allowed"] is False
    assert blocked["retry_after"] >= 1


def test_rate_limit_resets_in_next_window(clock):
    subject = "test:" + uuid.uuid4().hex
    db.rate_limit_hit(subject, 1, 1, 60)
    assert db.rate_limit_hit(subject, 1, 1, 60)["allowed"] is False
    clock["now"] += 61
    assert db.rate_limit_hit(subject, 1, 1, 60)["allowed"] is True


def test_rate_limit_cost_and_isolation(clock):
    a = "test:" + uuid.uuid4().hex
    b = "test:" + uuid.uuid4().hex
    assert db.rate_limit_hit(a, 5, 4, 60)["allowed"] is True
    assert db.rate_limit_hit(a, 5, 2, 60)["allowed"] is False
    assert db.rate_limit_hit(b, 5, 5, 60)["allowed"] is True


def test_file_registry_roundtrip():
    name = uuid.uuid4().hex + ".png"
    owner = uuid.uuid4().hex
    row = db.add_file("image", "session", owner, name, "orig.png", "mid", "Composite", "h" * 64)
    assert db.get_file(row["id"])["filename"] == name
    assert db.get_file_by_name(name)["id"] == row["id"]
    assert [r["id"] for r in db.list_files("session", owner)] == [row["id"]]
    assert db.list_files("session", uuid.uuid4().hex) == []
    db.delete_file(row["id"])
    assert db.get_file(row["id"]) is None


def test_list_files_excludes_expired_and_other_kinds():
    owner = uuid.uuid4().hex
    db.add_file("image", "session", owner, uuid.uuid4().hex + ".png", "a.png", ttl=-5)
    db.add_file("zip", "session", owner, uuid.uuid4().hex + ".zip", "b.zip")
    live = db.add_file("image", "session", owner, uuid.uuid4().hex + ".png", "c.png")
    assert [r["id"] for r in db.list_files("session", owner)] == [live["id"]]


def test_purge_removes_expired_rows_and_files():
    name = uuid.uuid4().hex + ".png"
    path = make_signed_file(name)
    db.add_file("image", "session", "owner", name, "a.png", ttl=-10)
    stats = cleanup.purge()
    assert not os.path.exists(path)
    assert db.get_file_by_name(name) is None
    assert stats["expired"] >= 1


def test_purge_keeps_live_files():
    name = uuid.uuid4().hex + ".png"
    path = make_signed_file(name)
    db.add_file("image", "session", "owner", name, "a.png")
    cleanup.purge()
    assert os.path.exists(path)
    assert db.get_file_by_name(name) is not None


def test_purge_removes_only_old_orphans():
    old = make_signed_file(uuid.uuid4().hex + "_old.png")
    fresh = make_signed_file(uuid.uuid4().hex + "_fresh.png")
    past = time.time() - config.ORPHAN_GRACE - 60
    os.utime(old, (past, past))
    cleanup.purge()
    assert not os.path.exists(old)
    assert os.path.exists(fresh)


def test_purge_clears_stale_uploads():
    os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)
    stale = os.path.join(config.UPLOAD_FOLDER, uuid.uuid4().hex + "_stale.png")
    recent = os.path.join(config.UPLOAD_FOLDER, uuid.uuid4().hex + "_recent.png")
    for path in (stale, recent):
        with open(path, "wb") as f:
            f.write(b"x")
    past = time.time() - config.UPLOAD_MAX_AGE - 60
    os.utime(stale, (past, past))
    cleanup.purge()
    assert not os.path.exists(stale)
    assert os.path.exists(recent)


def test_purge_drops_rows_whose_file_is_gone():
    name = uuid.uuid4().hex + ".png"
    row = db.add_file("image", "session", "owner", name, "a.png")
    with db.connection() as conn:
        conn.execute(
            "UPDATE signed_files SET created_at = ? WHERE id = ?", (time.time() - 300, row["id"])
        )
    stats = cleanup.purge()
    assert db.get_file(row["id"]) is None
    assert stats["missing"] >= 1


def test_api_health_is_open(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.get_json()["status"] == "ok"


def test_api_requires_key(client):
    assert client.post("/api/v1/verify").status_code == 401


def test_api_rejects_unknown_key(client):
    r = client.post("/api/v1/verify", headers={"X-API-Key": "ck_bogus"})
    assert r.status_code == 401


def test_api_rejects_revoked_key(client):
    key_id, token = db.create_api_key("revoked", 10)
    db.revoke_api_key(key_id)
    r = client.post("/api/v1/verify", headers={"X-API-Key": token})
    assert r.status_code == 401


def test_api_accepts_bearer_token(client, api_key):
    _, token = api_key
    r = client.post("/api/v1/verify", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 400


def test_api_rate_limit_and_headers(client, clock):
    _, token = db.create_api_key("limited", 2)
    headers = {"X-API-Key": token}
    first = client.post("/api/v1/verify", headers=headers)
    assert first.status_code == 400
    assert first.headers["X-RateLimit-Remaining"] == "1"
    second = client.post("/api/v1/verify", headers=headers)
    assert second.headers["X-RateLimit-Remaining"] == "0"
    third = client.post("/api/v1/verify", headers=headers)
    assert third.status_code == 429
    assert "Retry-After" in third.headers
    clock["now"] += config.RATE_WINDOW + 1
    assert client.post("/api/v1/verify", headers=headers).status_code == 400


def test_api_batch_over_limit_is_rejected(client, clock):
    _, token = db.create_api_key("tiny", 2)
    data = {"images": [(png_bytes(), f"{i}.png") for i in range(3)]}
    r = client.post(
        "/api/v1/sign/batch", headers={"X-API-Key": token}, data=data, content_type=MULTIPART
    )
    assert r.status_code == 429
    assert "3 units" in r.get_json()["error"]


def test_api_batch_all_invalid_returns_400(client, api_key):
    _, token = api_key
    data = {"images": [(io.BytesIO(b"not an image at all"), "a.jpg"), (io.BytesIO(b""), "b.jpg")]}
    r = client.post(
        "/api/v1/sign/batch", headers={"X-API-Key": token}, data=data, content_type=MULTIPART
    )
    assert r.status_code == 400
    body = r.get_json()
    assert body["signed"] == 0
    assert body["failed"] == 2


def test_web_ip_rate_limit(client, clock, monkeypatch):
    monkeypatch.setattr(config, "WEB_RATE_LIMIT", 2)
    env = {"REMOTE_ADDR": "10.9.9." + str(uuid.uuid4().int % 200 + 1)}
    assert client.post("/verify", environ_overrides=env).status_code == 400
    assert client.post("/verify", environ_overrides=env).status_code == 400
    blocked = client.post("/verify", environ_overrides=env)
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_download_requires_session(client):
    r = client.get("/download/nonexistent.png")
    assert r.status_code == 404


@skip_no_exiftool
def test_api_sign_download_verify(client, api_key):
    _, token = api_key
    headers = {"X-API-Key": token}
    r = client.post(
        "/api/v1/sign",
        headers=headers,
        data={"image": (png_bytes(), "photo.png"), "source_type": "composite"},
        content_type=MULTIPART,
    )
    assert r.status_code == 201
    body = r.get_json()
    assert body["source_type"] == "Composite"

    dl = client.get(body["download_url"], headers=headers)
    assert dl.status_code == 200

    ver = client.post(
        "/api/v1/verify",
        headers=headers,
        data={"image": (io.BytesIO(dl.data), "signed.png")},
        content_type=MULTIPART,
    )
    assert ver.get_json()["status"] == "VALID"


@skip_no_exiftool
def test_api_file_download_is_owner_only(client, api_key):
    _, token = api_key
    _, other_token = db.create_api_key("other", 100)
    r = client.post(
        "/api/v1/sign",
        headers={"X-API-Key": token},
        data={"image": (png_bytes(), "photo.png")},
        content_type=MULTIPART,
    )
    url = r.get_json()["download_url"]
    assert client.get(url, headers={"X-API-Key": other_token}).status_code == 404
    assert client.get(url).status_code == 401


@skip_no_exiftool
def test_api_batch_zip_contains_verifiable_files(client, api_key, tmp_path):
    _, token = api_key
    headers = {"X-API-Key": token}
    data = {
        "images": [
            (png_bytes((1, 2, 3)), "a.png"),
            (png_bytes((4, 5, 6)), "b.png"),
            (io.BytesIO(b"not an image at all"), "c.jpg"),
        ],
        "source_type": "composite",
    }
    r = client.post("/api/v1/sign/batch", headers=headers, data=data, content_type=MULTIPART)
    assert r.status_code == 201
    body = r.get_json()
    assert body["signed"] == 2
    assert body["failed"] == 1

    z = client.get(body["download_url"], headers=headers)
    archive = zipfile.ZipFile(io.BytesIO(z.data))
    names = archive.namelist()
    assert "report.json" in names
    images = [n for n in names if n != "report.json"]
    assert len(images) == 2

    for name in images:
        path = tmp_path / name
        path.write_bytes(archive.read(name))
        assert verify_signed_image(str(path), config.PUBLIC_KEY)["status"] == VerifyResult.VALID


@skip_no_exiftool
def test_gallery_is_scoped_to_session():
    a = app.test_client()
    b = app.test_client()

    urls = []
    for color in ((10, 20, 30), (40, 50, 60)):
        r = a.post(
            "/sign",
            data={"image": (png_bytes(color), "pic.png")},
            content_type=MULTIPART,
        )
        assert r.status_code == 200
        urls.append(r.get_json()["download_url"])

    items = a.get("/gallery").get_json()["items"]
    assert len(items) == 2
    assert b.get("/gallery").get_json()["items"] == []
    assert b.get(urls[0]).status_code == 404
    assert a.get(urls[0]).status_code == 200

    verdict = a.post(f"/gallery/{items[0]['id']}/verify").get_json()
    assert verdict["status"] == "VALID"
    assert b.post(f"/gallery/{items[0]['id']}/verify").status_code == 404

    assert a.delete(f"/gallery/{items[0]['id']}").status_code == 200
    assert len(a.get("/gallery").get_json()["items"]) == 1


@skip_no_exiftool
def test_expired_gallery_items_disappear():
    c = app.test_client()
    r = c.post("/sign", data={"image": (png_bytes(), "pic.png")}, content_type=MULTIPART)
    url = r.get_json()["download_url"]
    item = c.get("/gallery").get_json()["items"][0]
    with db.connection() as conn:
        conn.execute(
            "UPDATE signed_files SET expires_at = ? WHERE id = ?", (time.time() - 5, item["id"])
        )
    assert c.get("/gallery").get_json()["items"] == []
    assert c.get(url).status_code == 404


@skip_no_exiftool
def test_web_batch_produces_zip_and_gallery_entries():
    c = app.test_client()
    data = {
        "images": [(png_bytes((7, 7, 7)), "x.png"), (png_bytes((8, 8, 8)), "y.png")],
        "source_type": "ai_generated",
    }
    r = c.post("/sign-batch", data=data, content_type=MULTIPART)
    assert r.status_code == 200
    body = r.get_json()
    assert body["signed"] == 2
    z = c.get(body["download_url"])
    assert z.status_code == 200
    assert zipfile.ZipFile(io.BytesIO(z.data)).testzip() is None
    assert len(c.get("/gallery").get_json()["items"]) == 2
