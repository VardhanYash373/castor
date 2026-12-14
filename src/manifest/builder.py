import json
import uuid
from datetime import datetime, timezone

SCHEMA = "chain-of-trust/v2"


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
    timestamp: str = None,
    payload_version: int = None,
) -> dict:
    return {
        "schema": SCHEMA,
        "id": manifest_id or str(uuid.uuid4()),
        "timestamp": timestamp or datetime.now(timezone.utc).isoformat(),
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
            "payloadVersion": payload_version,
            "value": signature,
        },
        "ledger": {
            "anchored": False,
            "txHash": None,
            "provider": None,
            "anchoredAt": None,
        },
    }


def manifest_from_signed(signed: dict, image_path: str, exif: dict = None, qr: dict = None) -> dict:
    return build_manifest(
        pixel_hash=signed["pixel_hash"],
        signature=signed["signature"],
        image_path=image_path,
        source_type=signed["source_type"],
        author=signed["author"],
        tiles=signed["tiles"],
        key_fingerprint=signed["key_fingerprint"],
        exif=exif or {"score": signed["exif_score"], "grade": None, "flags": []},
        manifest_id=signed["manifest_id"],
        qr=qr,
        timestamp=signed["timestamp"],
        payload_version=signed["payload_version"],
    )


def manifest_to_json(manifest: dict) -> str:
    return json.dumps(manifest, separators=(",", ":"))


def manifest_from_json(raw: str) -> dict:
    return json.loads(raw)


def update_ledger_info(manifest: dict, tx_hash: str, provider: str, anchored_at: str = None) -> dict:
    updated = dict(manifest)
    updated["ledger"] = {
        "anchored": True,
        "txHash": tx_hash,
        "provider": provider,
        "anchoredAt": anchored_at,
    }
    return updated

