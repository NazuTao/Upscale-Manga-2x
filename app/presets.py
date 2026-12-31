"""Perfiles: dos fijos más los que guarde el usuario."""
from .engines import MODELS

BUILTIN = {
    "Reescalado básico": {"model": "Waifu2x rápido (recomendado)", "denoise": "0"},
    "Mejor calidad": {"model": "Baja calidad: suave (conserva grises)", "denoise": "3"},
}
HINTS = {
    "Reescalado básico": "Ligero y rápido",
    "Mejor calidad": "Aviso: puede deformar el dibujo si está muy borroso",
}
KEYS = ("model", "denoise", "format")


def is_valid(preset):
    if not isinstance(preset, dict):
        return False
    model = preset.get("model")
    return (isinstance(model, str) and model in MODELS
            and preset.get("denoise") in MODELS[model].denoise
            and preset.get("format", "png") in ("png", "webp"))


def all_presets(settings):
    custom = {name: preset for name, preset in settings["presets"].items()
              if name not in BUILTIN and is_valid(preset)}
    return {**BUILTIN, **custom}


def active(settings):
    """Nombre del perfil que coincide con los ajustes actuales, o None."""
    matches = [name for name, preset in all_presets(settings).items()
               if all(settings[key] == preset[key] for key in KEYS if key in preset)]
    # Un perfil guardado (con formato) es más específico que uno fijo.
    return max(matches, key=lambda n: len(all_presets(settings)[n]), default=None)
