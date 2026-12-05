import json
import subprocess

SUSPECT_SOFTWARE = (
    "photoshop",
    "gimp",
    "stable diffusion",
    "midjourney",
    "dall-e",
    "dalle",
    "firefly",
    "comfyui",
    "canva",
    "krita",
    "paint.net",
    "generative",
)

TAGS = [
    "-Make",
    "-Model",
    "-DateTimeOriginal",
    "-GPSLatitude",
    "-GPSLongitude",
    "-ExposureTime",
    "-FNumber",
    "-ISO",
    "-ThumbnailImage",
    "-Software",
]


def _read_tags(path: str) -> dict:
    result = subprocess.run(
        ["exiftool", "-j", "-n", *TAGS, path],
        capture_output=True,
        text=True,
    )
    data = json.loads(result.stdout)
    return data[0] if data else {}


def _present(value) -> bool:
    return value is not None and value != ""


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def grade_for(score: int) -> str:
    if score >= 80:
        return "High"
    if score >= 50:
        return "Medium"
    if score >= 25:
        return "Low"
    return "Very low"


def score_exif(path: str) -> dict:
    try:
        tags = _read_tags(path)
    except (OSError, ValueError, IndexError):
        return {
            "score": None,
            "grade": "Unavailable",
            "flags": ["Metadata could not be read"],
            "details": {},
        }

    score = 0
    flags = []

    make = tags.get("Make")
    model = tags.get("Model")
    has_camera = _present(make) and _present(model)
    if has_camera:
        score += 25
    else:
        flags.append("No camera metadata - possible synthetic or stripped origin")

    has_timestamp = _present(tags.get("DateTimeOriginal"))
    if has_timestamp:
        score += 15
    else:
        flags.append("No capture timestamp")

    exposure = _number(tags.get("ExposureTime"))
    aperture = _number(tags.get("FNumber"))
    iso = _number(tags.get("ISO"))
    has_exposure = None not in (exposure, aperture, iso)
    plausible = False
    if has_exposure:
        score += 15
        plausible = (
            1 / 32000 <= exposure <= 3600
            and 0.7 <= aperture <= 64
            and 25 <= iso <= 6553600
        )
        if plausible:
            score += 15
        else:
            flags.append("Exposure settings are physically implausible")
    else:
        flags.append("No exposure settings")

    has_gps = _present(tags.get("GPSLatitude")) and _present(tags.get("GPSLongitude"))
    if has_gps:
        score += 10

    has_thumbnail = _present(tags.get("ThumbnailImage"))
    if has_thumbnail:
        score += 10

    software = str(tags.get("Software") or "").lower()
    suspect = any(name in software for name in SUSPECT_SOFTWARE)
    software_clean = (_present(make) or _present(model)) and not suspect
    if suspect:
        flags.append(f"Editing or generation software recorded: {tags.get('Software')}")
    elif software_clean:
        score += 10

    return {
        "score": score,
        "grade": grade_for(score),
        "flags": flags,
        "details": {
            "camera": has_camera,
            "timestamp": has_timestamp,
            "exposure": has_exposure,
            "plausible": plausible,
            "gps": has_gps,
            "thumbnail": has_thumbnail,
            "software_clean": software_clean,
        },
    }
