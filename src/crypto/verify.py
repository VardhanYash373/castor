import os
import base64

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.exceptions import InvalidSignature

from .keygen import load_public_key, public_key_fingerprint
from .sign import analyse_pixels, build_payload, GRID

SCHEMA = "chain-of-trust/v2"


class VerifyResult:
    VALID = "VALID"
    TAMPERED = "TAMPERED"
    INVALID_SIGNATURE = "INVALID_SIGNATURE"
    KEY_MISMATCH = "KEY_MISMATCH"
    NO_MANIFEST = "NO_MANIFEST"
    MANIFEST_CORRUPT = "MANIFEST_CORRUPT"


def verify_image(
    image_path: str,
    manifest: dict,
    public_key_path: str,
    key_resolver=None,
) -> dict:
    try:
        if manifest["schema"] != SCHEMA:
            raise KeyError("schema")
        stored_hash = manifest["integrity"]["pixelHash"]
        stored_tiles = manifest["integrity"]["tiles"]
        source_type = manifest["image"]["digitalSourceType"]
        signature = manifest["signature"]["value"]
        stored_fingerprint = manifest["signature"]["keyFingerprint"]
        exif_score = (manifest.get("exif") or {}).get("score")
    except (KeyError, TypeError):
        return {
            "status": VerifyResult.MANIFEST_CORRUPT,
            "message": "The manifest is incomplete or uses an unsupported schema version.",
            "details": {},
        }

    default_key = load_public_key(public_key_path)
    local_fingerprint = public_key_fingerprint(default_key)

    if stored_fingerprint == local_fingerprint:
        signing_key = default_key
    else:
        signing_key = key_resolver(stored_fingerprint) if key_resolver else None

    if signing_key is None:
        return {
            "status": VerifyResult.KEY_MISMATCH,
            "message": "This image was signed with a key that is neither this verifier's key nor a registered signer.",
            "details": {
                "manifest_key": stored_fingerprint,
                "verifier_key": local_fingerprint,
            },
        }

    payload = build_payload(
        stored_hash, stored_tiles, source_type, stored_fingerprint, exif_score
    )

    try:
        signing_key.verify(
            base64.b64decode(signature),
            payload,
            ec.ECDSA(hashes.SHA256()),
        )
    except (InvalidSignature, ValueError):
        return {
            "status": VerifyResult.INVALID_SIGNATURE,
            "message": "The signature is invalid. The manifest was altered or forged.",
            "details": {"stored_hash": stored_hash},
        }

    current_hash, current_tiles = analyse_pixels(image_path)

    if current_hash != stored_hash:
        changed = [
            index
            for index, (old, new) in enumerate(zip(stored_tiles, current_tiles))
            if old != new
        ]
        return {
            "status": VerifyResult.TAMPERED,
            "message": "Pixel data has been modified since signing.",
            "details": {
                "stored_hash": stored_hash,
                "current_hash": current_hash,
                "changed_tiles": changed,
                "grid": GRID,
            },
        }

    return {
        "status": VerifyResult.VALID,
        "message": "Image is authentic. Pixels and signature both verified.",
        "details": {"pixel_hash": stored_hash},
    }


if __name__ == "__main__":
    import sys
    import json

    from src.manifest.embed import read_manifest

    if len(sys.argv) < 3:
        print("Usage: python -m src.crypto.verify <image> <keys/public.pem>")
        sys.exit(1)

    image_path = os.path.abspath(sys.argv[1])
    key_path = os.path.abspath(sys.argv[2])

    result = verify_image(image_path, read_manifest(image_path), key_path)
    print(json.dumps(result, indent=2))
