"""Cola secuencial: un solo subproceso a la vez, pausa y cancelación limpia."""
import ctypes
import subprocess
import threading
import time
from ctypes import wintypes

from . import engines, imaging

BELOW_NORMAL = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
GPU_ERRORS = ("vkAllocateMemory failed", "vkQueueSubmit failed", "vkWaitForFences failed")


def _create_job():
    """Job Object: si la app muere, Windows mata también el motor."""
    if not hasattr(ctypes, "WinDLL"):
        return None

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", wintypes.DWORD),
                    ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", wintypes.DWORD),
                    ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("Io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                               ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        return None
    info = Extended()
    info.Basic.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
    if not kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
        return None
    return lambda process: kernel.AssignProcessToJobObject(job, int(process._handle))


_assign_to_job = _create_job()


class Cancelled(Exception):
    pass


class Worker(threading.Thread):
    """Publica eventos (tipo, datos) con emit; la UI los lee en su hilo."""

    def __init__(self, pairs, settings, emit, command=engines.build_command):
        super().__init__(daemon=True)
        self.pairs = pairs
        self.settings = settings
        self.emit = emit
        self.command = command
        self.tile = engines.TILE
        self.paused = threading.Event()
        self.cancelled = threading.Event()
        self.counts = {"ok": 0, "skipped": 0, "failed": 0}

    def cancel(self):
        self.cancelled.set()

    def _wait_if_paused(self):
        """Antes de cada imagen. Devuelve los segundos que estuvo en pausa."""
        start = time.monotonic()
        if self.paused.is_set():
            self.emit("status", "En pausa")
        while self.paused.is_set() and not self.cancelled.is_set():
            self.cancelled.wait(0.2)
        if self.cancelled.is_set():
            raise Cancelled
        return time.monotonic() - start

    def _run_engine(self, source, raw):
        command = self.command(self.settings["model"], self.settings["denoise"], source, raw,
                               gpu=self.settings["gpu"], tile=self.tile)
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE,
                                   creationflags=engines.NO_WINDOW | BELOW_NORMAL)
        if _assign_to_job:
            _assign_to_job(process)
        try:
            while True:
                if self.cancelled.is_set():
                    raise Cancelled
                try:
                    _, errors = process.communicate(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
        text = errors.decode("utf-8", "replace")
        if process.returncode != 0 or any(e in text for e in GPU_ERRORS):
            lines = [line for line in text.strip().splitlines() if not line.startswith("[")]
            raise ValueError(lines[-1] if lines else f"motor terminó con código {process.returncode}")

    def _process(self, source, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = target.with_name(f"{target.stem}.raw.tmp.png")
        fixed = target.with_name(f"{target.stem}.in.tmp.png")
        try:
            engine_input, gray = imaging.prepare_input(source, fixed)
            model = engines.MODELS[self.settings["model"]]
            while True:
                try:
                    raw.unlink(missing_ok=True)
                    self._run_engine(engine_input, raw)
                    if model.scale != 2:
                        imaging.downscale_to_2x(raw, source)
                    return imaging.finalize(raw, target, source, gray, self.settings["format"])
                except ValueError as error:
                    if self.tile <= 100:
                        raise
                    self.tile //= 2  # suele ser falta de memoria de video
                    self.emit("log", f"{source.name}: {error}. Reintento con bloques más chicos.")
        finally:
            raw.unlink(missing_ok=True)
            fixed.unlink(missing_ok=True)

    def run(self):
        total, started, done_work, paused = len(self.pairs), time.monotonic(), 0, 0.0
        cancelled = False
        try:
            for index, (source, target) in enumerate(self.pairs):
                if self.settings["skip_done"] and imaging.is_valid_output(target, source):
                    self.counts["skipped"] += 1
                    self.emit("log", f"Omitida (ya existe): {source.name}")
                    self.emit("progress", (index + 1, total, None))
                    continue
                paused += self._wait_if_paused()
                self.emit("status", f"Procesando {index + 1}/{total}: {source.name}")
                try:
                    wanted = imaging.safe_target(target, source)
                    final, note = self._process(source, wanted)
                    self.counts["ok"] += 1
                    if note:
                        self.emit("log", f"{source.name}: {note}")
                    elif final != target:
                        self.emit("log", f"Guardada como {final.name} para no pisar otro archivo")
                except Cancelled:
                    raise
                except Exception as error:  # una página mala no detiene el lote
                    self.counts["failed"] += 1
                    self.emit("log", f"ERROR {source.name}: {error}")
                done_work += 1
                eta = (time.monotonic() - started - paused) / done_work * (total - index - 1)
                self.emit("progress", (index + 1, total, eta))
        except Cancelled:
            cancelled = True
        finally:
            self.emit("done", dict(self.counts, cancelled=cancelled))
