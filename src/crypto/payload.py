import json

SCHEMA_V2 = "chain-of-trust/v2"


def build_payload(
    manifest_id: str,
    timestamp: str,
    author: str,
    source_type: str,
    pixel_hash: str,
    key_id: str,
) -> bytes:
    body = {
        "schema": SCHEMA_V2,
        "id": manifest_id,
        "timestamp": timestamp,
        "author": author,
        "digitalSourceType": source_type,
        "pixelHash": pixel_hash,
        "keyId": key_id,
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def payload_from_manifest(manifest: dict) -> bytes:
    return build_payload(
        manifest["id"],
        manifest["timestamp"],
        manifest["author"],
        manifest["image"]["digitalSourceType"],
        manifest["integrity"]["pixelHash"],
        manifest["signature"]["keyId"],
    )
