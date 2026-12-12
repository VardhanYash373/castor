import os
from PIL import Image

MAX_PIXELS = 50_000_000
JPEG_MAGIC = b"\xff\xd8\xff"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


class ImageRejected(ValueError):
    pass


def detect_format(path: str):
    with open(path, "rb") as f:
        head = f.read(8)
    if head.startswith(JPEG_MAGIC):
        return "JPEG"
    if head.startswith(PNG_MAGIC):
        return "PNG"
    return None


def _warnings_for_mode(mode: str) -> list:
    if mode == "CMYK":
        return ["CMYK image detected. It is converted to RGB for hashing, so colours may differ slightly from the original, but signing and verifying use the same conversion."]
    if mode == "RGBA":
        return ["Transparency is flattened onto white for hashing."]
    if mode != "RGB":
        return [f"Image mode {mode} is converted to RGB for hashing."]
    return []


def validate_image(path: str) -> dict:
    if os.path.getsize(path) == 0:
        raise ImageRejected("The uploaded file is empty.")

    detected = detect_format(path)
    if detected is None:
        raise ImageRejected("File content is not a JPEG or PNG image. The file type is checked by content, not by extension.")

    try:
        with Image.open(path) as img:
            width, height = img.size
            mode = img.mode
            if width * height > MAX_PIXELS:
                raise ImageRejected(f"Image is too large to process (limit {MAX_PIXELS // 1_000_000} megapixels).")
            img.verify()
        with Image.open(path) as img:
            img.load()
    except ImageRejected:
        raise
    except Image.DecompressionBombError:
        raise ImageRejected("Image dimensions are too large to process.")
    except Exception:
        raise ImageRejected("The image is corrupted or incomplete and cannot be decoded.")

    return {
        "format": detected,
        "mode": mode,
        "width": width,
        "height": height,
        "warnings": _warnings_for_mode(mode),
    }
