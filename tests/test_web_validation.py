import io
import os
import pytest
from PIL import Image

from src.web.app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True
    return app.test_client()


def post(client, route, data, name):
    return client.post(
        route,
        data={"image": (io.BytesIO(data), name)},
        content_type="multipart/form-data",
    )


def gif_bytes():
    buffer = io.BytesIO()
    Image.new("P", (16, 16)).save(buffer, "GIF")
    return buffer.getvalue()


def truncated_jpeg_bytes():
    buffer = io.BytesIO()
    Image.frombytes("RGB", (200, 200), os.urandom(200 * 200 * 3)).save(buffer, "JPEG")
    data = buffer.getvalue()
    return data[: len(data) // 2]


@pytest.mark.parametrize("route", ["/sign", "/verify"])
def test_empty_file_is_rejected(client, route):
    resp = post(client, route, b"", "empty.jpg")
    assert resp.status_code == 400
    assert "empty" in resp.get_json()["error"].lower()


@pytest.mark.parametrize("route", ["/sign", "/verify"])
def test_text_disguised_as_jpeg_is_rejected(client, route):
    resp = post(client, route, b"not an image at all", "fake.jpg")
    assert resp.status_code == 400
    assert "not a recognised image" in resp.get_json()["error"]



@pytest.mark.parametrize("route", ["/sign", "/verify"])
def test_gif_disguised_as_jpeg_is_accepted(client, route):
    resp = post(client, route, gif_bytes(), "animated.jpg")
    assert resp.status_code == 200
    assert "error" not in resp.get_json()

def test_gif_disguised_as_jpeg_is_signed_as_png(client):
    resp = post(client, "/sign", gif_bytes(), "animated.jpg")
    assert resp.get_json()["filename"].endswith(".png")


@pytest.mark.parametrize("route", ["/sign", "/verify"])
def test_corrupt_jpeg_returns_clean_error(client, route):
    resp = post(client, route, truncated_jpeg_bytes(), "broken.jpg")
    assert resp.status_code == 400
    assert "corrupted" in resp.get_json()["error"]


@pytest.mark.parametrize("route", ["/sign", "/verify"])
def test_oversized_upload_returns_json_413(client, route, monkeypatch):
    monkeypatch.setitem(app.config, "MAX_CONTENT_LENGTH", 100)
    resp = post(client, route, b"x" * 1000, "big.jpg")
    assert resp.status_code == 413
    assert "too large" in resp.get_json()["error"].lower()
