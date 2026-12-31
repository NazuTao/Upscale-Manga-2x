"""Construye dist/UpscaleManga.exe (un solo archivo con motores y modelos)."""
import sys
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import engines  # noqa: E402

problems = engines.verify()
if problems:
    sys.exit("\n".join(problems))

PyInstaller.__main__.run([
    str(ROOT / "main.py"), "--name", "UpscaleManga", "--onefile", "--windowed",
    "--noconfirm", "--clean",
    "--icon", str(ROOT / "icono.ico"), "--add-data", f"{ROOT / 'icono.ico'};.",
    "--collect-all", "customtkinter", "--collect-all", "tkinterdnd2",
    "--add-data", f"{ROOT / 'bin'};bin",
    "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build"),
    "--specpath", str(ROOT / "build"),
])
