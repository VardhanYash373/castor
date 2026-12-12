import os
import json
import base64
import hashlib

from PIL import Image
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from src.manifest.builder import DigitalSourceType
from .formats import normalise_image
from .keygen import load_private_key, public_key_fingerprint

GRID = 3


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


def build_payload(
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


def sign_image(
    image_path: str,
    private_key_path: str,
    source_type: str = DigitalSourceType.CAMERA_CAPTURE,
    exif_score=None,
) -> dict:
    with Image.open(image_path) as img:
        fmt = img.format

    pixel_hash, tiles = analyse_pixels(image_path)

    private_key = load_private_key(private_key_path)
    fingerprint = public_key_fingerprint(private_key.public_key())

    payload = build_payload(pixel_hash, tiles, source_type, fingerprint, exif_score)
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
    }


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 3:
        print("Usage: python -m src.crypto.sign <image> <keys/private.pem>")
        sys.exit(1)

    result = sign_image(os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]))
    print(result)
