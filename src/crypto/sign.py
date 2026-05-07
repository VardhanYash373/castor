"""Stage 1 — Sign a JPEG/PNG: hash pixels, sign with private key."""

import os
import hashlib
import base64
from PIL import Image
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from .keygen import load_private_key

SUPPORTED_FORMATS = {"JPEG", "PNG"}


def normalise_image(image_path: str) -> Image.Image:
    """
    Load and normalise an image to RGB ready for hashing.

    - JPEG: convert to RGB (handles CMYK cameras)
    - PNG RGBA: composite transparency onto white then convert to RGB
      so the hash is stable regardless of background rendering
    - PNG RGB: convert directly
    """
    with Image.open(image_path) as img:
        fmt = img.format
        if fmt not in SUPPORTED_FORMATS:
            raise ValueError(f"Unsupported format: {fmt}. Only JPEG and PNG are supported.")

        if img.mode == "RGBA":
            # Composite onto white — alpha channel would otherwise
            # be filled with black by convert("RGB"), changing pixel values
            background = Image.new("RGB", img.size, (255, 255, 255))
            background.paste(img, mask=img.split()[3])
            return background

        return img.convert("RGB")


def hash_pixels(image_path: str) -> str:
    """
    Extract normalised pixel bytes and return a SHA-256 hex digest.
    Handles JPEG (including CMYK), PNG (including RGBA transparency).
    Hash is purely a function of visual content — metadata is ignored.
    """
    img = normalise_image(image_path)
    return hashlib.sha256(img.tobytes()).hexdigest()


def sign_hash(pixel_hash: str, private_key_path: str) -> str:
    """
    Sign a hex pixel hash with the ECDSA private key.

    Returns:
        Base64-encoded DER signature string.
    """
    private_key = load_private_key(private_key_path)
    signature_bytes = private_key.sign(
        pixel_hash.encode(),
        ec.ECDSA(hashes.SHA256()),
    )
    return base64.b64encode(signature_bytes).decode()


def sign_image(image_path: str, private_key_path: str) -> dict:
    """
    Hash the pixel data of a JPEG or PNG and sign it.

    Returns a dict with:
        pixel_hash  — SHA-256 hex digest of normalised pixel bytes
        signature   — base64 ECDSA signature over the hash
        format      — detected image format (JPEG / PNG)
    """
    with Image.open(image_path) as img:
        fmt = img.format

    pixel_hash = hash_pixels(image_path)
    signature  = sign_hash(pixel_hash, private_key_path)

    print(f"[sign] Image      : {image_path}")
    print(f"[sign] Format     : {fmt}")
    print(f"[sign] Pixel hash : {pixel_hash}")
    print(f"[sign] Signature  : {signature[:40]}...")

    return {"pixel_hash": pixel_hash, "signature": signature, "format": fmt}


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 3:
        print("Usage: python -m src.crypto.sign <image.jpg|png> <keys/private.pem>")
        sys.exit(1)

    image_path = os.path.abspath(sys.argv[1])
    key_path   = os.path.abspath(sys.argv[2])
    result = sign_image(image_path, key_path)
    print(result)
