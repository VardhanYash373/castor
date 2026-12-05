import os
import tempfile

from src.crypto.formats import inspect_image, output_extension, write_png
from src.crypto.sign import sign_image
from src.crypto.verify import verify_image, VerifyResult
from src.manifest.builder import build_manifest, DigitalSourceType, source_type_from_key
from src.manifest.embed import (
    embed_manifest,
    read_manifest,
    ManifestNotFound,
    ManifestCorrupt,
)
from src.manifest.exif_score import score_exif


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


def sign_and_embed(
    image_path: str,
    private_key_path: str,
    output_path: str = None,
    author: str = "chain-of-trust",
    source_type: str = DigitalSourceType.CAMERA_CAPTURE,
    original_name: str = None,
    output_dir: str = None,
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

    signed = sign_image(image_path, private_key_path, source_type, exif["score"])

    manifest = build_manifest(
        pixel_hash=signed["pixel_hash"],
        signature=signed["signature"],
        image_path=display_name,
        source_type=source_type,
        author=author,
        tiles=signed["tiles"],
        key_fingerprint=signed["key_fingerprint"],
        exif={"score": exif["score"], "grade": exif["grade"], "flags": exif["flags"]},
    )

    if info["native"]:
        out = embed_manifest(image_path, manifest, output_path=output_path)
    else:
        fd, intermediate = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        try:
            write_png(image_path, intermediate)
            out = embed_manifest(intermediate, manifest, output_path=output_path)
        finally:
            if os.path.exists(intermediate):
                os.remove(intermediate)

    print(f"[pipeline] Done. Signed image -> {out}")
    return {
        "output_path": out,
        "manifest": manifest,
        "warnings": info["warnings"] + conversion_warnings(info),
        "source_format": info["format"],
    }


def verify_signed_image(
    image_path: str,
    public_key_path: str,
    original_name: str = None,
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

    result = verify_image(image_path, manifest, public_key_path)
    result["manifest"] = manifest
    result["warnings"] = info["warnings"]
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
