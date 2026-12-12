import os
import shutil
import subprocess
import json

from .builder import manifest_to_json, manifest_from_json


class ManifestNotFound(ValueError):
    pass


class ManifestCorrupt(ValueError):
    pass


def _exiftool(*args) -> subprocess.CompletedProcess:
    cmd = ["exiftool", *args]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        raise RuntimeError("exiftool is not installed")
    if result.returncode not in (0, 1):
        raise RuntimeError(f"exiftool error: {result.stderr.strip()}")
    return result


def read_manifest(image_path: str) -> dict:
    result = _exiftool("-XMP:Description", "-j", image_path)

    try:
        data = json.loads(result.stdout)
        raw = data[0].get("Description", "")
    except (json.JSONDecodeError, IndexError, KeyError, AttributeError):
        raise ManifestNotFound(f"No manifest found in {image_path}")

    if raw is None or raw == "":
        raise ManifestNotFound(f"No manifest found in {image_path}")

    if not isinstance(raw, str):
        raw = str(raw)

    try:
        manifest = manifest_from_json(raw)
    except json.JSONDecodeError:
        raise ManifestCorrupt(f"Manifest in {image_path} is not valid JSON")

    if not isinstance(manifest, dict):
        raise ManifestCorrupt(f"Manifest in {image_path} is not a JSON object")

    return manifest


def has_manifest(image_path: str) -> bool:
    try:
        read_manifest(image_path)
        return True
    except ValueError:
        return False


def embed_manifest(image_path: str, manifest: dict, output_path: str = None) -> str:
    if output_path is None:
        base, ext = os.path.splitext(image_path)
        output_path = f"{base}_signed{ext}"

    shutil.copy2(image_path, output_path)
    manifest_json = manifest_to_json(manifest)

    try:
        _exiftool(
            f"-XMP:Description={manifest_json}",
            "-overwrite_original",
            output_path,
        )
        read_manifest(output_path)
    except Exception as exc:
        if os.path.exists(output_path):
            os.remove(output_path)
        raise RuntimeError(f"Could not embed the manifest: {exc}") from exc

    print(f"[embed] Manifest embedded -> {output_path}")
    return output_path
