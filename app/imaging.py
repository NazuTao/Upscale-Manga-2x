"""Orden natural, rutas de salida, validación, conversión y espacio en disco."""
import os
import re
import shutil
from pathlib import Path

from PIL import Image, ImageChops, ImageOps

Image.MAX_IMAGE_PIXELS = 500_000_000  # páginas grandes legítimas

EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
OUTPUT_DIR = "_upscaled_2x"
WEBP_LIMIT = 16383
MIN_FREE = 3 * 1024 ** 3


def natural_key(path):
    return [[(1, int(t), "") if t.isdecimal() else (0, 0, t)
             for t in re.split(r"(\d+)", part.casefold())]
            for part in Path(path).parts]


def is_image(path):
    path = Path(path)
    return (path.suffix.lower() in EXTENSIONS and ".tmp" not in path.name.lower()
            and path.is_file())


def collect(paths, recursive=False):
    """Devuelve [(origen, raíz)] en orden natural, sin duplicados ni salidas previas."""
    found = {}
    for path in map(Path, paths):
        path = path.resolve()
        if path.is_dir():
            walk = path.rglob("*") if recursive else path.glob("*")
            for item in walk:
                if is_image(item) and OUTPUT_DIR not in item.relative_to(path).parts:
                    found.setdefault(item, path)
        elif is_image(path):
            found.setdefault(path, path.parent)
    return sorted(found.items(), key=lambda pair: natural_key(pair[0]))


def plan_outputs(items, out_dir, fmt):
    """[(origen, destino)]. Los nombres repetidos se distinguen, nunca se pisan."""
    suffix = ".webp" if fmt == "webp" else ".png"
    planned = []
    for source, root in items:
        folder = Path(out_dir) if out_dir else root / OUTPUT_DIR
        folder = folder / source.parent.relative_to(root)
        planned.append((source, folder, source.stem))
    stems = {}
    for _, folder, stem in planned:
        key = (str(folder).casefold(), stem.casefold())
        stems[key] = stems.get(key, 0) + 1
    used, result = set(), []
    originals = {str(source).casefold() for source, _ in items}
    for source, folder, stem in planned:
        if stems[(str(folder).casefold(), stem.casefold())] > 1:
            stem = f"{stem}_{source.suffix[1:].lower()}"
        if folder.resolve() == source.parent:
            stem = f"{stem}_2x"
        target, number = folder / f"{stem}{suffix}", 2
        while str(target).casefold() in used or str(target).casefold() in originals:
            target, number = folder / f"{stem}_{number}{suffix}", number + 1
        used.add(str(target).casefold())
        result.append((source, target))
    return result


def oriented_size(path):
    with Image.open(path) as image:
        width, height = image.size
        if image.getexif().get(0x0112) in (5, 6, 7, 8):
            width, height = height, width
    return width, height


def is_valid_output(target, source):
    """Existe, no está vacío, decodifica completo y mide 2x."""
    try:
        if Path(target).stat().st_size == 0:
            return False
        width, height = oriented_size(source)
        with Image.open(target) as image:
            if image.size != (width * 2, height * 2):
                return False
            image.load()
        return True
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return False


def safe_target(target, source):
    """Solo se reemplaza una salida anterior (2x); un archivo ajeno se respeta."""
    target = Path(target)
    candidate, number = target, 2
    while candidate.exists() and not is_valid_output(candidate, source):
        candidate = target.with_name(f"{target.stem}_{number}{target.suffix}")
        number += 1
    return candidate


def is_gray(image):
    """Tolera el leve tinte de capturas y JPEG; una página a color lo supera."""
    red, green, blue = image.convert("RGB").split()
    return all(ImageChops.difference(a, b).getextrema()[1] <= 16
               for a, b in ((red, green), (green, blue)))


def downscale_to_2x(raw, source):
    """Reduce a 2x la salida de motores que solo trabajan a 4x."""
    if not Path(raw).is_file():
        raise ValueError("el motor no produjo imagen")
    width, height = oriented_size(source)
    size = (width * 2, height * 2)
    with Image.open(raw) as image:
        if image.size == size:
            return
        fixed = image.resize(size, Image.Resampling.LANCZOS)
    fixed.save(raw, "PNG")


def prepare_input(source, temp):
    """Devuelve (ruta para el motor, es_gris). Solo crea temporal si hace falta."""
    with Image.open(source) as image:
        gray = image.mode in ("1", "L", "LA", "I", "I;16")
        rotated = image.getexif().get(0x0112, 1) != 1
        if not rotated and image.mode == "L":
            return Path(source), gray
        fixed = ImageOps.exif_transpose(image)
        if fixed.mode.startswith("I"):
            fixed = fixed.point(lambda v: v / 256).convert("L")
        alpha = "A" in fixed.getbands() or "transparency" in fixed.info
        if alpha:
            fixed = fixed.convert("RGBA")
            alpha = fixed.getchannel("A").getextrema()[0] < 255  # opaca: sobra
        fixed = fixed.convert("RGBA" if alpha else "RGB")
        gray = gray or is_gray(fixed)
        if not rotated and image.mode == "RGB" and fixed.mode == "RGB":
            return Path(source), gray
        fixed.save(temp, "PNG", compress_level=1)
    return Path(temp), gray


def finalize(raw, target, source, gray, fmt):
    """Convierte la salida del motor y la mueve al destino de forma atómica.

    Devuelve (ruta final, aviso o None).
    """
    raw, target = Path(raw), Path(target)
    if not is_valid_output(raw, source):
        raise ValueError("el motor no produjo una imagen 2x válida")
    note = None
    with Image.open(raw) as image:
        image.load()
    if fmt == "webp" and max(image.size) > WEBP_LIMIT:
        fmt, note = "png", "muy grande para WebP; guardada como PNG"
        target = safe_target(target.with_suffix(".png"), source)
    part = target.with_name(target.name + ".tmp")
    try:
        converted = None
        if gray and image.mode in ("RGB", "RGBA"):
            converted = image.convert("LA" if image.mode == "RGBA" else "L")
        if fmt == "webp":
            output = converted or image
            output.save(part, "WEBP", lossless=True, exact=True, quality=80, method=4)
            mode = "RGBA" if "A" in output.getbands() else "RGB"
            with Image.open(part) as check:
                difference = ImageChops.difference(check.convert(mode), output.convert(mode))
                if any(high for _, high in difference.getextrema()):
                    raise ValueError("la conversión WebP no resultó sin pérdida")
            os.replace(part, target)
        elif converted:
            converted.save(part, "PNG")
            os.replace(part, target)
        else:
            os.replace(raw, target)
    finally:
        part.unlink(missing_ok=True)
        raw.unlink(missing_ok=True)
    return target, note


def check_space(pairs, fmt):
    """Devuelve un aviso o None. Estimación conservadora por píxeles de salida."""
    per_pixel = 1.0 if fmt == "webp" else 1.6
    needed = {}
    for source, target in pairs:
        try:
            width, height = oriented_size(source)
        except (OSError, ValueError, Image.DecompressionBombError):
            continue
        folder = target.parent
        while not folder.exists() and folder != folder.parent:
            folder = folder.parent
        total, _ = needed.get(folder.anchor, (0, folder))
        needed[folder.anchor] = (total + width * height * 4 * per_pixel, folder)
    for drive, (total, folder) in needed.items():
        try:
            free = shutil.disk_usage(folder).free
        except OSError:
            continue
        if free < MIN_FREE or total > free:
            return (f"Poco espacio en {drive}\n\nLibre: {free / 1024 ** 3:.1f} GB\n"
                    f"Estimado del lote: {total / 1024 ** 3:.1f} GB")
    return None
