"""Descarga los motores oficiales (github.com/nihui y xinntao), verifica SHA-256 y extrae solo lo usado."""
import hashlib
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.engines import required_files  # noqa: E402

ENGINES = {
    "waifu2x": (
        "https://github.com/nihui/waifu2x-ncnn-vulkan/releases/download/20250915/"
        "waifu2x-ncnn-vulkan-20250915-windows.zip",
        "7425be94b94e4c8f37a1e433ac0e0100c43790e2c37418f4b65d8235adfbdc87",
    ),
    "realcugan": (
        "https://github.com/nihui/realcugan-ncnn-vulkan/releases/download/20220728/"
        "realcugan-ncnn-vulkan-20220728-windows.zip",
        "c6e08d46c11704b1e3a1ada9ddd591cb5005f52f132136c8633ba25def400e01",
    ),
    "realesrgan": (
        "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/"
        "realesrgan-ncnn-vulkan-20220424-windows.zip",
        "abc02804e17982a3be33675e4d471e91ea374e65b70167abc09e31acb412802d",
    ),
}


def main(local_dir=None):
    for engine, (url, sha) in ENGINES.items():
        name = url.rsplit("/", 1)[1]
        local = Path(local_dir, name) if local_dir else None
        if local and local.is_file():
            data = local.read_bytes()
        else:
            print("Descargando", url)
            with urllib.request.urlopen(url, timeout=120) as response:
                data = response.read()
        if hashlib.sha256(data).hexdigest() != sha:
            sys.exit(f"SHA-256 no coincide: {name}. No se extrae nada.")
        wanted = set(required_files(engine)) | {"LICENSE"}
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = [i.filename for i in archive.infolist() if not i.is_dir()]
            # Algunos zips traen una carpeta raíz y otros no.
            nested = all(n.startswith(name[:-4] + "/") for n in names)
            members = {n.split("/", 1)[1] if nested else n: n for n in names}
            wanted &= set(members) | set(required_files(engine))
            for relative in sorted(wanted):
                target = ROOT / "bin" / engine / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(members[relative]))
        print(f"{engine}: {len(wanted)} archivos listos")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
