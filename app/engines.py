"""Modelos disponibles, línea de comandos, verificación de bin/ y lista de GPU."""
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# Valores fijos y suaves: una imagen a la vez, bloques chicos (caben en 4 GB de VRAM).
TILE = 200
JOBS = "1:1:1"


@dataclass(frozen=True)
class Model:
    engine: str
    folder: str
    denoise: dict  # etiqueta -> (valor -n, nombre del archivo de modelo)
    scale: int = 2  # escala del motor; la salida final siempre es 2x


def _waifu(folder):
    return Model("waifu2x", folder, {
        "0": (0, "noise0_scale2.0x_model"),
        "1": (1, "noise1_scale2.0x_model"),
        "2": (2, "noise2_scale2.0x_model"),
        "Sin denoise": (-1, "scale2.0x_model"),
    })


MODELS = {
    "Waifu2x rápido (recomendado)": _waifu("models-upconv_7_anime_style_art_rgb"),
    "Waifu2x CUNet (tinta más limpia)": _waifu("models-cunet"),
    "Real-CUGAN Pro (líneas limpias)": Model("realcugan", "models-pro", {
        "Conservador": (-1, "up2x-conservative"),
        "0": (0, "up2x-no-denoise"),
    }),
    "Baja calidad: suave (conserva grises)": Model("realcugan", "models-se", {
        "3": (3, "up2x-denoise3x"),
    }),
    "Baja calidad: fuerte (líneas nítidas)": Model("realesrgan", "models", {
        "Auto": (None, "realesrgan-x4plus-anime"),
    }, scale=4),
}


def base_dir():
    """Raíz de recursos: carpeta temporal del .exe o raíz del proyecto."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def exe_path(engine):
    return base_dir() / "bin" / engine / f"{engine}-ncnn-vulkan.exe"


def required_files(engine):
    files = [f"{engine}-ncnn-vulkan.exe", "vcomp140.dll"]
    for model in MODELS.values():
        if model.engine == engine:
            for _, stem in model.denoise.values():
                files += [f"{model.folder}/{stem}.bin", f"{model.folder}/{stem}.param"]
    return files


def verify():
    """Devuelve lista de problemas legibles; vacía si todo está bien."""
    problems = []
    for engine in sorted({m.engine for m in MODELS.values()}):
        folder = base_dir() / "bin" / engine
        missing = [f for f in required_files(engine) if not (folder / f).is_file()]
        problems += [f"Falta: bin/{engine}/{f}" for f in missing]
        if missing:
            continue
        try:
            run = subprocess.run([str(exe_path(engine)), "-h"], capture_output=True,
                                 timeout=20, creationflags=NO_WINDOW)
            if b"Usage" not in run.stdout + run.stderr:
                problems.append(f"{engine}: no arranca (código {run.returncode}). "
                                "Revisa el antivirus o actualiza el driver de la GPU.")
        except (OSError, subprocess.TimeoutExpired) as error:
            problems.append(f"{engine}: no se pudo ejecutar: {error}")
    return problems


def build_command(model_name, denoise, source, target, *, gpu=None, tile=TILE):
    model = MODELS[model_name]
    level = model.denoise[denoise][0]
    exe = exe_path(model.engine)
    name = str(level)
    if level is None:  # Real-ESRGAN: -n es el nombre del modelo
        name = model.denoise[denoise][1]
    command = [str(exe), "-i", str(source), "-o", str(target), "-s", str(model.scale), "-n", name,
               "-m", str(exe.parent / model.folder), "-t", str(tile), "-j", JOBS, "-f", "png"]
    if gpu is not None:
        command += ["-g", str(gpu)]
    return command


def parse_gpus(text):
    found = {int(i): name for i, name in re.findall(r"^\[(\d+) (.+?)\]\s+queue", text, re.M)}
    return sorted(found.items())


def list_gpus():
    """El motor imprime las GPU Vulkan al procesar; se usa una imagen diminuta."""
    from PIL import Image

    name = next(iter(MODELS))
    with tempfile.TemporaryDirectory() as tmp:
        source, target = Path(tmp, "in.png"), Path(tmp, "out.png")
        Image.new("RGB", (32, 32), "white").save(source)
        command = build_command(name, "0", source, target, tile=32)
        try:
            run = subprocess.run(command, capture_output=True, timeout=60, creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            return []
    return parse_gpus(run.stderr.decode("utf-8", "replace"))


def preferred_gpu(gpus):
    """Prefiere la gráfica dedicada sobre la integrada."""
    for pattern in (r"nvidia|geforce|rtx|gtx", r"radeon rx|arc a\d"):
        for index, name in gpus:
            if re.search(pattern, name, re.I):
                return index
    return gpus[0][0] if gpus else None
