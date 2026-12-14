import os
import re
import json
import time
import uuid
import zipfile
import logging
from datetime import datetime, timezone

from flask import request, has_request_context
from werkzeug.utils import secure_filename

from src import config, db, registry
from src.crypto.formats import ImageError
from src.ledger import client as ledger_client
from src.manifest.builder import source_type_label
from src.pipeline import sign_and_embed, verify_signed_image

log = logging.getLogger("castor.service")

MANIFEST_ID = re.compile(r"^[0-9a-fA-F-]{36}$")


def ensure_dirs():
    os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)
    os.makedirs(config.SIGNED_FOLDER, exist_ok=True)


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def public_base():
    if config.PUBLIC_BASE_URL:
        return config.PUBLIC_BASE_URL
    if has_request_context():
        return request.host_url.rstrip("/")
    return "http://localhost:5000"


def record_url(manifest_id, base=None):
    return f"{base or public_base()}/r/{manifest_id}"


def save_upload(file_storage):
    ensure_dirs()
    original_name = secure_filename(file_storage.filename or "") or "image"
    path = os.path.join(config.UPLOAD_FOLDER, f"{uuid.uuid4().hex[:12]}_{original_name}")
    file_storage.save(path)
    if os.path.getsize(path) > config.MAX_FILE_BYTES:
        _remove(path)
        limit = config.MAX_FILE_BYTES // (1024 * 1024)
        raise ImageError(f"{original_name} is larger than the {limit} MB per-file limit.")
    return original_name, path


def ledger_label(manifest):
    ledger = manifest["ledger"]
    if ledger["anchored"]:
        return f"{ledger['provider']} \u00b7 anchored"
    return "Not anchored"


def ledger_check(manifest, details):
    ledger = manifest.get("ledger")
    if not isinstance(ledger, dict):
        ledger = {}
    if not ledger.get("anchored"):
        return {"anchored": False, "confirmed": None, "label": "Not anchored"}

    provider = str(ledger.get("provider") or "ledger")[:40]
    digest = details.get("payload_digest")

    if not digest or details.get("payload_version") != 2:
        return {
            "anchored": True,
            "confirmed": None,
            "label": f"{provider} \u00b7 anchored, not independently confirmed",
        }

    try:
        found = ledger_client.lookup(digest, timeout=config.LEDGER_TIMEOUT)
    except Exception:
        return {
            "anchored": True,
            "confirmed": None,
            "label": f"{provider} \u00b7 ledger unreachable, not confirmed",
        }

    if found.get("status") == "found":
        stamp = str((found.get("record") or {}).get("timestamp", ""))
        return {
            "anchored": True,
            "confirmed": True,
            "label": f"{provider} \u00b7 confirmed {stamp}".strip(),
        }

    return {
        "anchored": True,
        "confirmed": False,
        "label": f"{provider} \u00b7 not found on the ledger",
    }


def sign_payload(result, row, signer, base):
    manifest = result["manifest"]
    return {
        "id": row["id"],
        "manifest_id": manifest["id"],
        "filename": row["filename"],
        "original_name": row["original_name"],
        "pixel_hash": manifest["integrity"]["pixelHash"],
        "timestamp": manifest["timestamp"],
        "author": manifest["author"],
        "signer": registry.view_of(signer),
        "source_type": source_type_label(manifest["image"]["digitalSourceType"]),
        "exif": manifest["exif"],
        "warnings": result["warnings"],
        "ledger": ledger_label(manifest),
        "anchored": manifest["ledger"]["anchored"],
        "qr_stamped": result["qr_stamped"],
        "record_url": record_url(manifest["id"], base),
        "expires_at": row["expires_at"],
        "expires_in": max(int(row["expires_at"] - time.time()), 0),
    }


def verify_payload(result):
    manifest = result.get("manifest") or {}
    source_uri = (manifest.get("image") or {}).get("digitalSourceType")
    status = result["status"]
    payload = {
        "status": status,
        "message": result["message"],
        "pixel_hash": (manifest.get("integrity") or {}).get("pixelHash", ""),
        "timestamp": manifest.get("timestamp", ""),
        "author": manifest.get("author", ""),
        "source_type": source_type_label(source_uri) if source_uri else "",
        "exif": manifest.get("exif"),
        "warnings": list(result.get("warnings", [])),
        "signer": None,
        "ledger": None,
    }

    if status in ("VALID", "TAMPERED"):
        fingerprint = (manifest.get("signature") or {}).get("keyFingerprint")
        identity = registry.identity_for(fingerprint) if fingerprint else None
        payload["signer"] = identity
        if identity and identity["revoked"]:
            payload["warnings"].append(
                "This signer's registration has been revoked. Treat the signature with caution."
            )
        manifest_id = manifest.get("id")
        if isinstance(manifest_id, str) and MANIFEST_ID.match(manifest_id) and db.get_record(manifest_id):
            payload["record_url"] = record_url(manifest_id)
        payload["ledger"] = ledger_check(manifest, result.get("details") or {})

    if status == "TAMPERED":
        details = result.get("details", {})
        payload["stored_hash"] = details.get("stored_hash", "")
        payload["current_hash"] = details.get("current_hash", "")
        payload["changed_tiles"] = details.get("changed_tiles", [])
        payload["grid"] = details.get("grid", 3)
    return payload


def record_view(manifest_id):
    if not manifest_id or not MANIFEST_ID.match(manifest_id):
        return None
    rec = db.get_record(manifest_id)
    if rec is None:
        return None
    signer = db.get_signer(rec["signer_id"]) if rec["signer_id"] else None
    return {
        "manifest_id": rec["manifest_id"],
        "named": bool(rec["signer_name"]),
        "signer_name": rec["signer_name"],
        "organisation": rec["organisation"],
        "role": rec["role"],
        "revoked": bool(signer and signer["revoked_at"]),
        "fingerprint": rec["fingerprint"],
        "signed_at": rec["signed_at"],
        "source_type": rec["source_type"],
        "pixel_hash": rec["pixel_hash"],
        "exif_score": rec["exif_score"],
        "ledger": rec["ledger"],
        "qr_stamped": bool(rec["qr_stamped"]),
    }


def sign_upload(
    file_storage,
    source_type,
    owner_type,
    owner_id,
    signer=None,
    stamp_qr=False,
    base_url=None,
):
    base = base_url or public_base()
    original_name, upload_path = save_upload(file_storage)
    key_path = signer["key_path"] if signer else config.PRIVATE_KEY
    author = signer["name"] if signer else "chain-of-trust"

    try:
        result = sign_and_embed(
            upload_path,
            key_path,
            source_type=source_type,
            original_name=original_name,
            output_dir=config.SIGNED_FOLDER,
            author=author,
            qr_base_url=base if stamp_qr else None,
            anchor=config.LEDGER_ANCHOR,
        )
    finally:
        _remove(upload_path)

    manifest = result["manifest"]
    output_path = result["output_path"]
    filename = os.path.basename(output_path)
    label = source_type_label(manifest["image"]["digitalSourceType"])

    try:
        row = db.add_file(
            kind="image",
            owner_type=owner_type,
            owner_id=owner_id,
            filename=filename,
            original_name=original_name,
            manifest_id=manifest["id"],
            source_type=label,
            pixel_hash=manifest["integrity"]["pixelHash"],
        )
        db.add_record({
            "manifest_id": manifest["id"],
            "signer_id": signer["id"] if signer else None,
            "signer_name": signer["name"] if signer else None,
            "organisation": signer["organisation"] if signer else "",
            "role": signer["role"] if signer else "",
            "fingerprint": manifest["signature"]["keyFingerprint"],
            "signed_at": manifest["timestamp"],
            "source_type": label,
            "pixel_hash": manifest["integrity"]["pixelHash"],
            "exif_score": manifest["exif"]["score"],
            "ledger": ledger_label(manifest),
            "qr_stamped": 1 if result["qr_stamped"] else 0,
            "original_name": original_name,
        })
    except Exception:
        _remove(output_path)
        raise
    return sign_payload(result, row, signer, base)


def _archive_name(signed_filename, used):
    name = signed_filename.split("_", 1)[1] if "_" in signed_filename else signed_filename
    stem, ext = os.path.splitext(name)
    candidate = name
    counter = 2
    while candidate in used:
        candidate = f"{stem}_{counter}{ext}"
        counter += 1
    used.add(candidate)
    return candidate


def sign_batch(
    file_storages,
    source_type,
    owner_type,
    owner_id,
    signer=None,
    stamp_qr=False,
    base_url=None,
):
    base = base_url or public_base()
    results = []
    signed = []

    for storage in file_storages:
        name = secure_filename(storage.filename or "") or "image"
        try:
            payload = sign_upload(
                storage, source_type, owner_type, owner_id,
                signer=signer, stamp_qr=stamp_qr, base_url=base,
            )
            signed.append(payload)
            results.append({
                "name": name,
                "ok": True,
                "filename": payload["filename"],
                "record_url": payload["record_url"],
            })
        except ImageError as exc:
            results.append({"name": name, "ok": False, "error": str(exc)})
        except Exception:
            log.exception("batch item failed: %s", name)
            results.append({"name": name, "ok": False, "error": "A server error occurred while signing this image."})

    failed = len(results) - len(signed)
    outcome = {
        "zip": None,
        "signed": len(signed),
        "failed": failed,
        "results": results,
        "expires_at": None,
    }

    if not signed:
        outcome["error"] = "None of the images could be signed."
        return outcome

    zip_name = f"batch_{uuid.uuid4().hex[:12]}.zip"
    zip_path = os.path.join(config.SIGNED_FOLDER, zip_name)
    used = set()
    report_files = []

    try:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for payload in signed:
                arc = _archive_name(payload["filename"], used)
                archive.write(os.path.join(config.SIGNED_FOLDER, payload["filename"]), arc)
                report_files.append({
                    "name": payload["original_name"],
                    "signed_name": arc,
                    "pixel_hash": payload["pixel_hash"],
                    "manifest_id": payload["manifest_id"],
                    "record_url": payload["record_url"],
                    "qr_stamped": payload["qr_stamped"],
                    "anchored": payload["anchored"],
                    "warnings": payload["warnings"],
                })
            for item in results:
                if not item["ok"]:
                    report_files.append({"name": item["name"], "error": item["error"]})
            report = {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "source_type": signed[0]["source_type"],
                "signer": signer["name"] if signer else None,
                "signed": len(signed),
                "failed": failed,
                "files": report_files,
            }
            archive.writestr("report.json", json.dumps(report, indent=2))
        row = db.add_file(
            kind="zip",
            owner_type=owner_type,
            owner_id=owner_id,
            filename=zip_name,
            original_name=zip_name,
        )
    except Exception:
        _remove(zip_path)
        raise

    outcome["zip"] = zip_name
    outcome["expires_at"] = row["expires_at"]
    return outcome


def verify_upload(file_storage):
    original_name, upload_path = save_upload(file_storage)
    try:
        result = verify_signed_image(
            upload_path,
            config.PUBLIC_KEY,
            original_name=original_name,
            key_resolver=registry.resolve_key,
            allow_legacy=config.ALLOW_LEGACY_SIGNATURES,
        )
    finally:
        _remove(upload_path)
    return verify_payload(result)


def verify_stored(row):
    path = os.path.join(config.SIGNED_FOLDER, row["filename"])
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    result = verify_signed_image(
        path,
        config.PUBLIC_KEY,
        original_name=row["filename"],
        key_resolver=registry.resolve_key,
        allow_legacy=config.ALLOW_LEGACY_SIGNATURES,
    )
    return verify_payload(result)

