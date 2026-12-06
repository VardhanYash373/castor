import os
import json
import time
import uuid
import zipfile
import logging
from datetime import datetime, timezone

from werkzeug.utils import secure_filename

from src import config, db
from src.crypto.formats import ImageError
from src.manifest.builder import source_type_label
from src.pipeline import sign_and_embed, verify_signed_image

log = logging.getLogger("castor.service")


def ensure_dirs():
    os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)
    os.makedirs(config.SIGNED_FOLDER, exist_ok=True)


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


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


def sign_payload(result, row):
    manifest = result["manifest"]
    return {
        "id": row["id"],
        "manifest_id": manifest["id"],
        "filename": row["filename"],
        "original_name": row["original_name"],
        "pixel_hash": manifest["integrity"]["pixelHash"],
        "timestamp": manifest["timestamp"],
        "author": manifest["author"],
        "source_type": source_type_label(manifest["image"]["digitalSourceType"]),
        "exif": manifest["exif"],
        "warnings": result["warnings"],
        "ledger": ledger_label(manifest),
        "expires_at": row["expires_at"],
        "expires_in": max(int(row["expires_at"] - time.time()), 0),
    }


def verify_payload(result):
    manifest = result.get("manifest") or {}
    source_uri = (manifest.get("image") or {}).get("digitalSourceType")
    payload = {
        "status": result["status"],
        "message": result["message"],
        "pixel_hash": (manifest.get("integrity") or {}).get("pixelHash", ""),
        "timestamp": manifest.get("timestamp", ""),
        "author": manifest.get("author", ""),
        "source_type": source_type_label(source_uri) if source_uri else "",
        "exif": manifest.get("exif"),
        "warnings": result.get("warnings", []),
    }
    if result["status"] == "TAMPERED":
        details = result.get("details", {})
        payload["stored_hash"] = details.get("stored_hash", "")
        payload["current_hash"] = details.get("current_hash", "")
        payload["changed_tiles"] = details.get("changed_tiles", [])
        payload["grid"] = details.get("grid", 3)
    return payload


def sign_upload(file_storage, source_type, owner_type, owner_id):
    original_name, upload_path = save_upload(file_storage)
    try:
        result = sign_and_embed(
            upload_path,
            config.PRIVATE_KEY,
            source_type=source_type,
            original_name=original_name,
            output_dir=config.SIGNED_FOLDER,
        )
    finally:
        _remove(upload_path)

    manifest = result["manifest"]
    filename = os.path.basename(result["output_path"])
    try:
        row = db.add_file(
            kind="image",
            owner_type=owner_type,
            owner_id=owner_id,
            filename=filename,
            original_name=original_name,
            manifest_id=manifest["id"],
            source_type=source_type_label(manifest["image"]["digitalSourceType"]),
            pixel_hash=manifest["integrity"]["pixelHash"],
        )
    except Exception:
        _remove(result["output_path"])
        raise
    return sign_payload(result, row)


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


def sign_batch(file_storages, source_type, owner_type, owner_id):
    results = []
    signed = []

    for storage in file_storages:
        name = secure_filename(storage.filename or "") or "image"
        try:
            payload = sign_upload(storage, source_type, owner_type, owner_id)
            signed.append(payload)
            results.append({"name": name, "ok": True, "filename": payload["filename"]})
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
                    "warnings": payload["warnings"],
                })
            for item in results:
                if not item["ok"]:
                    report_files.append({"name": item["name"], "error": item["error"]})
            report = {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "source_type": signed[0]["source_type"],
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
        result = verify_signed_image(upload_path, config.PUBLIC_KEY, original_name=original_name)
    finally:
        _remove(upload_path)
    return verify_payload(result)


def verify_stored(row):
    path = os.path.join(config.SIGNED_FOLDER, row["filename"])
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    result = verify_signed_image(path, config.PUBLIC_KEY, original_name=row["filename"])
    return verify_payload(result)
