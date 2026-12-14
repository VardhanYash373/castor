import os
import uuid
import logging
import tempfile
import subprocess
from datetime import datetime, timezone

from src import config
from src.crypto.formats import NATIVE_FORMATS, inspect_image, output_extension, write_png
from src.crypto.sign import sign_image
from src.crypto.verify import verify_image, VerifyResult, LEGACY_WARNING
from src.ledger import client as ledger_client
from src.manifest.builder import (
    DigitalSourceType,
    manifest_from_signed,
    source_type_from_key,
    update_ledger_info,
)
from src.manifest.embed import (
    embed_manifest,
    read_manifest,
    ManifestNotFound,
    ManifestCorrupt,
)
from src.manifest.exif_score import score_exif
from src.manifest.qr import prepare_canvas, stamp_qr

log = logging.getLogger("castor.pipeline")

QR_TOO_SMALL = "The image is too small for a QR code (shortest side under 240 px), so none was stamped."
RESIGN_WARNING = (
    "This image already carried a Castor signature. It was replaced by a new one with a new ID and timestamp."
)
RESIGN_CORRUPT_WARNING = "This image carried a damaged Castor manifest, which was replaced."
LEDGER_DOWN = "The ledger could not be reached, so the signature was not anchored."
LEDGER_UNSUPPORTED = (
    "Ledger anchoring is not available for the configured ledger mode, so the signature was not anchored."
)


def conversion_warnings(info: dict) -> list:
    if info["animated"]:
        return [
            "Multi-frame image: only the first frame is signed and the output is a PNG."
        ]
    if not info["native"]:
        return [
            f"{info['format']} cannot carry embedded metadata, so the output was saved as a lossless PNG."
        ]
    return []


def existing_signature_warning(image_path: str):
    try:
        existing = read_manifest(image_path)
    except ManifestNotFound:
        return None
    except ManifestCorrupt:
        return RESIGN_CORRUPT_WARNING
    except (RuntimeError, OSError):
        return None
    schema = existing.get("schema")
    if isinstance(schema, str) and schema.startswith("chain-of-trust/"):
        return RESIGN_WARNING
    return None


def anchor_manifest(manifest: dict, digest: str):
    try:
        data = ledger_client.anchor(digest, timeout=config.LEDGER_TIMEOUT)
        record = data["record"]
        updated = update_ledger_info(
            manifest,
            record["hash"],
            record["provider"],
            anchored_at=record["timestamp"],
        )
        return updated, None
    except NotImplementedError:
        return manifest, LEDGER_UNSUPPORTED
    except Exception as exc:
        log.warning("ledger anchoring failed: %s", exc)
        return manifest, LEDGER_DOWN


def _temp_path(suffix: str, temp_paths: list) -> str:
    fd, path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    temp_paths.append(path)
    return path


def _save_stamped(canvas, fmt: str, path: str):
    if fmt == "JPEG":
        canvas.convert("RGB").save(path, "JPEG", quality=95, subsampling=0)
    elif fmt == "TIFF":
        canvas.save(path, "TIFF", compression="tiff_lzw")
    elif fmt == "WEBP":
        canvas.save(path, "WEBP", lossless=True)
    else:
        canvas.save(path, "PNG")


def _copy_exif(source: str, target: str):
    try:
        subprocess.run(
            [
                "exiftool",
                "-TagsFromFile",
                source,
                "-EXIF:All",
                "-Orientation#=1",
                "-ThumbnailImage=",
                "-overwrite_original",
                target,
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def _prepare_work_file(image_path: str, info: dict, qr_url, temp_paths: list):
    warning = None

    if qr_url:
        canvas = prepare_canvas(image_path)
        stamped, ok = stamp_qr(canvas, qr_url)
        if ok:
            fmt = info["format"] if info["native"] else "PNG"
            suffix = NATIVE_FORMATS[fmt] if info["native"] else ".png"
            path = _temp_path(suffix, temp_paths)
            _save_stamped(stamped, fmt, path)
            _copy_exif(image_path, path)
            return path, True, None
        warning = QR_TOO_SMALL

    if not info["native"]:
        path = _temp_path(".png", temp_paths)
        write_png(image_path, path)
        return path, False, warning

    return image_path, False, warning


def sign_and_embed(
    image_path: str,
    private_key_path: str,
    output_path: str = None,
    author: str = "chain-of-trust",
    source_type: str = DigitalSourceType.CAMERA_CAPTURE,
    original_name: str = None,
    output_dir: str = None,
    qr_base_url: str = None,
    anchor: bool = False,
) -> dict:
    image_path = os.path.abspath(image_path)
    private_key_path = os.path.abspath(private_key_path)
    display_name = original_name or os.path.basename(image_path)

    print(f"[pipeline] Signing: {image_path}")

    info = inspect_image(image_path, display_name)

    if output_path is None:
        stem = os.path.splitext(os.path.basename(image_path))[0]
        directory = output_dir or os.path.dirname(image_path)
        output_path = os.path.join(
            directory, f"{stem}_signed{output_extension(info, display_name)}"
        )

    exif = score_exif(image_path)
    resign_warning = existing_signature_warning(image_path)

    manifest_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()
    qr_url = f"{qr_base_url.rstrip('/')}/r/{manifest_id}" if qr_base_url else None

    temp_paths = []
    ledger_warning = None
    try:
        work_path, stamped, qr_warning = _prepare_work_file(
            image_path, info, qr_url, temp_paths
        )

        signed = sign_image(
            work_path,
            private_key_path,
            source_type,
            exif["score"],
            manifest_id=manifest_id,
            timestamp=timestamp,
            author=author,
        )

        manifest = manifest_from_signed(
            signed,
            display_name,
            exif={"score": exif["score"], "grade": exif["grade"], "flags": exif["flags"]},
            qr={"stamped": stamped, "url": qr_url if stamped else None},
        )

        if anchor:
            manifest, ledger_warning = anchor_manifest(manifest, signed["payload_digest"])

        out = embed_manifest(work_path, manifest, output_path=output_path)
    finally:
        for path in temp_paths:
            if os.path.exists(path):
                os.remove(path)

    warnings = info["warnings"] + conversion_warnings(info)
    for extra in (resign_warning, qr_warning, ledger_warning):
        if extra:
            warnings.append(extra)

    print(f"[pipeline] Done. Signed image -> {out}")
    return {
        "output_path": out,
        "manifest": manifest,
        "warnings": warnings,
        "source_format": info["format"],
        "qr_stamped": stamped,
        "anchored": manifest["ledger"]["anchored"],
    }


def verify_signed_image(
    image_path: str,
    public_key_path: str,
    original_name: str = None,
    key_resolver=None,
    allow_legacy: bool = True,
) -> dict:
    image_path = os.path.abspath(image_path)
    public_key_path = os.path.abspath(public_key_path)

    print(f"[pipeline] Verifying: {image_path}")

    info = inspect_image(image_path, original_name)

    try:
        manifest = read_manifest(image_path)
    except ManifestNotFound:
        return {
            "status": VerifyResult.NO_MANIFEST,
            "message": (
                "No authenticity manifest was found in this image. It was never signed, "
                "or its metadata was stripped by an editor or platform."
            ),
            "manifest": None,
            "warnings": info["warnings"],
        }
    except ManifestCorrupt:
        return {
            "status": VerifyResult.MANIFEST_CORRUPT,
            "message": "The manifest embedded in this image is damaged and cannot be read.",
            "manifest": None,
            "warnings": info["warnings"],
        }

    result = verify_image(image_path, manifest, public_key_path, key_resolver, allow_legacy)

    warnings = list(info["warnings"])
    if (
        result["status"] in (VerifyResult.VALID, VerifyResult.TAMPERED)
        and result["details"].get("payload_version") == 1
    ):
        warnings.append(LEGACY_WARNING)

    result["manifest"] = manifest
    result["warnings"] = warnings
    print(f"[pipeline] Result: {result['status']} - {result['message']}")
    return result


if __name__ == "__main__":
    import sys
    import json

    if len(sys.argv) < 2:
        print("Usage:")
        print("  Sign:   python -m src.pipeline sign <image> <keys/private.pem> [camera_capture|digitised_from_film|composite|ai_generated]")
        print("  Verify: python -m src.pipeline verify <image> <keys/public.pem>")
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "sign":
        if len(sys.argv) < 4:
            print("Usage: python -m src.pipeline sign <image> <keys/private.pem> [source_type]")
            sys.exit(1)
        key = sys.argv[4] if len(sys.argv) > 4 else "camera_capture"
        result = sign_and_embed(
            sys.argv[2], sys.argv[3], source_type=source_type_from_key(key)
        )
        print(json.dumps({"output": result["output_path"], "warnings": result["warnings"]}, indent=2))

    elif cmd == "verify":
        if len(sys.argv) < 4:
            print("Usage: python -m src.pipeline verify <image> <keys/public.pem>")
            sys.exit(1)
        result = verify_signed_image(sys.argv[2], sys.argv[3])
        print(json.dumps({
            "status": result["status"],
            "message": result["message"],
        }, indent=2))

    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)
