import json
import uuid
from datetime import datetime, timezone


class DigitalSourceType:
    CAMERA_CAPTURE = "http://cv.iptc.org/newscodes/digitalsourcetype/cameraCapture"
    DIGITISED_FROM_FILM = "http://cv.iptc.org/newscodes/digitalsourcetype/digitisedFromFilm"
    COMPOSITE = "http://cv.iptc.org/newscodes/digitalsourcetype/composite"
    AI_GENERATED = "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"


SOURCE_TYPE_CHOICES = {
    "camera_capture": DigitalSourceType.CAMERA_CAPTURE,
    "digitised_from_film": DigitalSourceType.DIGITISED_FROM_FILM,
    "composite": DigitalSourceType.COMPOSITE,
    "ai_generated": DigitalSourceType.AI_GENERATED,
}

SOURCE_TYPE_LABELS = {
    DigitalSourceType.CAMERA_CAPTURE: "Camera Capture",
    DigitalSourceType.DIGITISED_FROM_FILM: "Digitised from Film",
    DigitalSourceType.COMPOSITE: "Composite",
    DigitalSourceType.AI_GENERATED: "AI Generated",
}


def source_type_from_key(key: str) -> str:
    try:
        return SOURCE_TYPE_CHOICES[key]
    except KeyError:
        raise ValueError(f"Unknown source type: {key}")


def source_type_label(uri: str) -> str:
    return SOURCE_TYPE_LABELS.get(uri, "Unknown")


def build_manifest(
    pixel_hash: str,
    signature: str,
    image_path: str,
    source_type: str = DigitalSourceType.CAMERA_CAPTURE,
    author: str = "chain-of-trust",
    tiles: list = None,
    key_fingerprint: str = None,
    exif: dict = None,
    manifest_id: str = None,
    qr: dict = None,
) -> dict:
    return {
        "schema": "chain-of-trust/v2",
        "id": manifest_id or str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "author": author,
        "image": {
            "path": image_path,
            "digitalSourceType": source_type,
        },
        "integrity": {
            "algorithm": "sha256",
            "pixelHash": pixel_hash,
            "tileGrid": "3x3",
            "tiles": tiles or [],
        },
        "exif": exif or {"score": None, "grade": None, "flags": []},
        "qr": qr or {"stamped": False, "url": None},
        "signature": {
            "algorithm": "ecdsa-p256",
            "keyFingerprint": key_fingerprint,
            "value": signature,
        },
        "ledger": {
            "anchored": False,
            "txHash": None,
            "provider": None,
        },
    }


def manifest_to_json(manifest: dict) -> str:
    return json.dumps(manifest, separators=(",", ":"))


def manifest_from_json(raw: str) -> dict:
    return json.loads(raw)


def update_ledger_info(manifest: dict, tx_hash: str, provider: str) -> dict:
    updated = dict(manifest)
    updated["ledger"] = {
        "anchored": True,
        "txHash": tx_hash,
        "provider": provider,
    }
    return updated
