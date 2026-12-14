import os
import json
import uuid
import base64
import hashlib
from datetime import datetime, timezone

from PIL import Image
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from src.manifest.builder import DigitalSourceType, SCHEMA
from .formats import normalise_image
from .keygen import load_private_key, public_key_fingerprint

GRID = 3
PAYLOAD_VERSION = 2


def pixel_hash_of(img: Image.Image) -> str:
    digest = hashlib.sha256()
    digest.update(f"{img.size[0]}x{img.size[1]}".encode())
    digest.update(img.tobytes())
    return digest.hexdigest()


def tile_hashes(img: Image.Image, grid: int = GRID) -> list:
    width, height = img.size
    xs = [width * i // grid for i in range(grid + 1)]
    ys = [height * i // grid for i in range(grid + 1)]
    hashes_out = []
    for row in range(grid):
        for col in range(grid):
            tile = img.crop((xs[col], ys[row], xs[col + 1], ys[row + 1]))
            digest = hashlib.sha256()
            digest.update(f"{tile.size[0]}x{tile.size[1]}".encode())
            digest.update(tile.tobytes())
            hashes_out.append(digest.hexdigest())
    return hashes_out


def analyse_pixels(image_path: str) -> tuple:
    img = normalise_image(image_path)
    return pixel_hash_of(img), tile_hashes(img)


def hash_pixels(image_path: str) -> str:
    return pixel_hash_of(normalise_image(image_path))


def build_payload_v1(
    pixel_hash: str,
    tiles: list,
    source_type: str,
    key_fingerprint: str,
    exif_score,
) -> bytes:
    payload = {
        "pixelHash": pixel_hash,
        "tiles": tiles,
        "sourceType": source_type,
        "keyFingerprint": key_fingerprint,
        "exifScore": exif_score,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def build_payload_v2(
    pixel_hash: str,
    tiles: list,
    source_type: str,
    key_fingerprint: str,
    exif_score,
    manifest_id: str,
    timestamp: str,
    author: str,
    schema: str = SCHEMA,
) -> bytes:
    payload = {
        "payloadVersion": PAYLOAD_VERSION,
        "schema": schema,
        "id": manifest_id,
        "timestamp": timestamp,
        "author": author,
        "pixelHash": pixel_hash,
        "tiles": tiles,
        "sourceType": source_type,
        "keyFingerprint": key_fingerprint,
        "exifScore": exif_score,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def payload_digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sign_image(
    image_path: str,
    private_key_path: str,
    source_type: str = DigitalSourceType.CAMERA_CAPTURE,
    exif_score=None,
    manifest_id: str = None,
    timestamp: str = None,
    author: str = "chain-of-trust",
) -> dict:
    with Image.open(image_path) as img:
        fmt = img.format

    pixel_hash, tiles = analyse_pixels(image_path)

    private_key = load_private_key(private_key_path)
    fingerprint = public_key_fingerprint(private_key.public_key())

    manifest_id = manifest_id or str(uuid.uuid4())
    timestamp = timestamp or datetime.now(timezone.utc).isoformat()

    payload = build_payload_v2(
        pixel_hash,
        tiles,
        source_type,
        fingerprint,
        exif_score,
        manifest_id,
        timestamp,
        author,
    )
    signature = base64.b64encode(
        private_key.sign(payload, ec.ECDSA(hashes.SHA256()))
    ).decode()

    print(f"[sign] Image      : {image_path}")
    print(f"[sign] Format     : {fmt}")
    print(f"[sign] Pixel hash : {pixel_hash}")
    print(f"[sign] Key        : {fingerprint[:16]}...")

    return {
        "pixel_hash": pixel_hash,
        "tiles": tiles,
        "signature": signature,
        "format": fmt,
        "key_fingerprint": fingerprint,
        "source_type": source_type,
        "exif_score": exif_score,
        "manifest_id": manifest_id,
        "timestamp": timestamp,
        "author": author,
        "payload_version": PAYLOAD_VERSION,
        "payload_digest": payload_digest(payload),
    }


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 3:
        print("Usage: python -m src.crypto.sign <image> <keys/private.pem>")
        sys.exit(1)

    result = sign_image(os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]))
    print(result)

