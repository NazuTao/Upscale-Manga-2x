# Upscale Manga 2x

Programa de escritorio para Windows que reescala a 2x páginas de manga (carpetas o imágenes
sueltas), sin tocar los originales. Funciona con GPU AMD y NVIDIA mediante Vulkan; no necesita
PyTorch ni CUDA.

## Instalar desde el código

Necesitas:

- Windows 10 u 11 de 64 bits
- [Python](https://www.python.org/downloads/) 3.11 a 3.15 (marca **Add python.exe to PATH**)
- GPU con driver actualizado (Vulkan)
- Internet la primera vez

Pasos:

1. Descarga el repositorio (`Code` > `Download ZIP` y descomprime, o `git clone`).
2. Doble clic en `iniciar.bat`.

La primera vez crea un entorno local (`.venv`), instala las dependencias y descarga los motores
desde sus releases oficiales, verificando su SHA-256. Después abre directo.

Si algo falla, ejecuta a mano desde la carpeta del proyecto:

```bat
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python tools\get_engines.py
.venv\Scripts\python main.py
```

## Crear el .exe

Después de instalar:

```bat
.venv\Scripts\python tools\build.py
```

Queda en `dist\UpscaleManga.exe`: un solo archivo, sin instalación. Al no tener firma digital,
Windows puede avisar; elige *Más información* > *Ejecutar de todas formas*.

## Usar

1. Arrastra imágenes o una carpeta (`.png`, `.jpg`, `.jpeg`, `.webp`).
2. Elige un perfil:
   - **Reescalado básico**: ligero y rápido.
   - **Mejor calidad**: para páginas borrosas. Puede deformar el dibujo si está muy borroso.
3. Pulsa **Iniciar**. El resultado queda en la subcarpeta `_upscaled_2x`.

Los ajustes y perfiles propios se guardan en `config.json`, junto al programa.

## Pruebas

```bat
.venv\Scripts\python -m unittest discover -s tests
```

Usan los motores reales, así que necesitan la GPU.

## Estructura

| Ruta | Contenido |
|---|---|
| `app/` | Interfaz, cola de proceso, motores, imágenes, perfiles y ajustes |
| `tools/get_engines.py` | Descarga y verifica los motores en `bin/` |
| `tools/build.py` | Genera el `.exe` |
| `tests/` | Pruebas |

## Componentes de terceros

No están en el repositorio; se descargan al instalar y van dentro del `.exe`.

| Componente | Licencia |
|---|---|
| [waifu2x-ncnn-vulkan](https://github.com/nihui/waifu2x-ncnn-vulkan) | MIT |
| [realcugan-ncnn-vulkan](https://github.com/nihui/realcugan-ncnn-vulkan) | MIT |
| [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN) y su versión ncnn | BSD-3-Clause / MIT |
| CustomTkinter, tkinterdnd2 | MIT |
| Pillow | MIT-CMU |
