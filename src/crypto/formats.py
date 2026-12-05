import os
import shutil

from PIL import Image, UnidentifiedImageError

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

NATIVE_FORMATS = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "TIFF": ".tif",
    "WEBP": ".webp",
}

EXTENSION_FORMATS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".jpe": "JPEG",
    ".jfif": "JPEG",
    ".png": "PNG",
    ".gif": "GIF",
    ".webp": "WEBP",
    ".bmp": "BMP",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".heic": "HEIF",
    ".heif": "HEIF",
    ".avif": "AVIF",
    ".ico": "ICO",
    ".jp2": "JPEG2000",
    ".ppm": "PPM",
    ".pgm": "PPM",
    ".pbm": "PPM",
    ".dds": "DDS",
}

HEIF_BRANDS = (b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1")
STANDARD_MODES = ("RGB", "L", "1", "P", "RGBA", "LA")
ALPHA_MODES = ("RGBA", "LA", "PA", "RGBa", "La")


class ImageError(ValueError):
    pass


def sniff(head: bytes):
    if head[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "GIF"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "WEBP"
    if head[:2] == b"BM":
        return "BMP"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "TIFF"
    if head[:4] == b"\x00\x00\x01\x00":
        return "ICO"
    if head[:4] == b"DDS ":
        return "DDS"
    if head[:12] == b"\x00\x00\x00\x0cjP  \r\n\x87\n":
        return "JPEG2000"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"avif", b"avis"):
            return "AVIF"
        if brand in HEIF_BRANDS:
            return "HEIF"
    if head[:2] in (b"P1", b"P2", b"P3", b"P4", b"P5", b"P6", b"P7"):
        return "PPM"
    return None


def inspect_image(path: str, filename: str = None) -> dict:
    if os.path.getsize(path) == 0:
        raise ImageError("The uploaded file is empty.")

    with open(path, "rb") as f:
        head = f.read(32)
    if len(head) < 8:
        raise ImageError("The uploaded file is too small to be an image.")

    sniffed = sniff(head)

    try:
        with Image.open(path) as probe:
            probe.verify()
        with Image.open(path) as img:
            fmt = img.format
            mode = img.mode
            width, height = img.size
            frames = getattr(img, "n_frames", 1)
            img.load()
    except UnidentifiedImageError:
        if sniffed:
            raise ImageError(
                f"The file looks like {sniffed}, but this server cannot decode that format."
            )
        raise ImageError(
            "The file is not a recognised image. Its leading bytes do not match any supported image format."
        )
    except Image.DecompressionBombError:
        raise ImageError("The image has too many pixels to be processed safely.")
    except (OSError, SyntaxError, ValueError, EOFError):
        raise ImageError("The image file is corrupted or incomplete.")

    if fmt == "MPO":
        fmt = "JPEG"
        frames = 1

    warnings = []

    ext = os.path.splitext(filename or path)[1].lower()
    declared = EXTENSION_FORMATS.get(ext)
    if declared and declared != fmt:
        warnings.append(
            f"The file extension {ext} does not match the actual content ({fmt}). The content was used."
        )

    if mode == "CMYK":
        warnings.append(
            "CMYK colour data was converted to RGB for hashing. The stored image itself is unchanged."
        )
    elif mode not in STANDARD_MODES:
        warnings.append(f"The {mode} colour mode was converted to RGB for hashing.")

    return {
        "format": fmt,
        "mode": mode,
        "width": width,
        "height": height,
        "frames": frames,
        "animated": frames > 1,
        "native": fmt in NATIVE_FORMATS and frames == 1,
        "warnings": warnings,
    }


def output_extension(info: dict, filename: str = None) -> str:
    if not info["native"]:
        return ".png"
    ext = os.path.splitext(filename or "")[1].lower()
    if EXTENSION_FORMATS.get(ext) == info["format"]:
        return ext
    return NATIVE_FORMATS[info["format"]]


def normalise_image(path: str) -> Image.Image:
    try:
        with Image.open(path) as img:
            mode = img.mode
            has_alpha = mode in ALPHA_MODES or (mode == "P" and "transparency" in img.info)
            if has_alpha:
                rgba = img.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.split()[3])
                return background
            if mode == "I" or mode.startswith("I;16"):
                base = img.convert("I")
                return base.point(lambda v: v * (1 / 256)).convert("L").convert("RGB")
            return img.convert("RGB")
    except (OSError, ValueError, SyntaxError, EOFError):
        raise ImageError("The image could not be converted for hashing.")


def write_png(src_path: str, dst_path: str) -> str:
    normalise_image(src_path).save(dst_path, "PNG")
    return dst_path


def copy_native(src_path: str, dst_path: str) -> str:
    shutil.copy2(src_path, dst_path)
    return dst_path
