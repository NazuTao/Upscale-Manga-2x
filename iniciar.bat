@echo off
rem Solo para ejecutar desde el codigo. El amigo usa UpscaleManga.exe.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto :error
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :error
)
".venv\Scripts\python.exe" -c "import sys; from app import engines; sys.exit(bool(engines.verify()))" || ".venv\Scripts\python.exe" tools\get_engines.py || goto :error
start "" ".venv\Scripts\pythonw.exe" main.py
exit /b 0
:error
echo Algo fallo. Revisa el mensaje de arriba.
pause
exit /b 1
