"""Ajustes persistentes en config.json junto al programa."""
import json
import os
import sys
from pathlib import Path

DEFAULTS = {
    "model": "Waifu2x rápido (recomendado)",
    "denoise": "0",
    "format": "png",
    "gpu": None,
    "recursive": False,
    "skip_done": True,
    "open_when_done": False,
    "out_dir": "",
    "presets": {},
}


def path():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "config.json"
    return Path(__file__).resolve().parent.parent / "config.json"


def load(file=None):
    config = dict(DEFAULTS)
    try:
        saved = json.loads(Path(file or path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return config
    if not isinstance(saved, dict):
        return config
    for key, default in DEFAULTS.items():
        value = saved.get(key)
        if key == "gpu":
            config[key] = value if isinstance(value, int) else None
        elif type(value) is type(default):
            config[key] = value
    return config


def save(config, file=None):
    """Devuelve False si la carpeta no permite escribir."""
    target = Path(file or path())
    part = target.with_name(target.name + ".tmp")
    try:
        part.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(part, target)
        return True
    except OSError:
        return False
