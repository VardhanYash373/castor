import qrcode
from qrcode.constants import ERROR_CORRECT_M
from PIL import Image, ImageOps

from src.crypto.formats import ALPHA_MODES, normalise_image

MIN_SIDE = 240


def prepare_canvas(path: str) -> Image.Image:
    with Image.open(path) as img:
        img.load()
        oriented = ImageOps.exif_transpose(img)
        mode = oriented.mode
        if mode == "I" or mode.startswith("I;16"):
            return normalise_image(path)
        if mode in ALPHA_MODES or (mode == "P" and "transparency" in oriented.info):
            return oriented.convert("RGBA")
        return oriented.convert("RGB")


def render_code(url: str, target: int) -> Image.Image:
    code = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECT_M,
        box_size=1,
        border=2,
    )
    code.add_data(url)
    code.make(fit=True)
    matrix = code.get_matrix()
    modules = len(matrix)
    base = Image.new("L", (modules, modules), 255)
    base.putdata([0 if cell else 255 for row in matrix for cell in row])
    scale = max(target // modules, 2)
    size = modules * scale
    return base.resize((size, size), Image.Resampling.NEAREST).convert("RGB")


def stamp_qr(canvas: Image.Image, url: str):
    width, height = canvas.size
    shortest = min(width, height)
    if shortest < MIN_SIDE:
        return canvas, False

    code = render_code(url, max(int(shortest * 0.2), 110))
    size = code.size[0]
    if size > shortest // 2:
        return canvas, False

    margin = max(int(shortest * 0.03), 8)
    position = (width - size - margin, height - size - margin)

    stamped = canvas.copy()
    stamped.paste(code.convert(canvas.mode), position)
    return stamped, True

