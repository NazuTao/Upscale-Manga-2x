"""Interfaz en 3 pasos."""
import os
import queue
import threading
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from tkinterdnd2 import DND_FILES, TkinterDnD

from . import config, engines, imaging, presets
from .worker import Worker

FORMATS = {"PNG sin pérdida": "png", "WebP (ahorra disco)": "webp"}
GREY = "gray60"


class App(ctk.CTk, TkinterDnD.DnDWrapper):
    def __init__(self, initial=()):
        ctk.set_appearance_mode("dark")
        super().__init__()
        self.TkdndVersion = TkinterDnD._require(self)
        self.title("Upscale Manga 2x")
        icon = engines.base_dir() / "icono.ico"
        if icon.is_file():
            self.iconbitmap(str(icon))  # CustomTkinter respeta el icono propio
        self.geometry("890x720")
        self.minsize(830, 660)
        self.settings = config.load()
        if self.settings["model"] not in engines.MODELS:
            self.settings["model"] = config.DEFAULTS["model"]
        self.paths = []
        self.gpus = []
        self.worker = None
        self.last_output = None
        self.events = queue.Queue()
        self._build()
        self.drop_target_register(DND_FILES)
        self.dnd_bind("<<Drop>>", lambda e: self.add_paths(self.tk.splitlist(e.data)))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.add_paths(initial)
        self.after(100, self._poll)
        threading.Thread(target=self._startup, daemon=True).start()

    # ---------- construcción ----------
    def _section(self, title):
        frame = ctk.CTkFrame(self.main)
        frame.pack(fill="x", padx=14, pady=(10, 0))
        ctk.CTkLabel(frame, text=title, font=ctk.CTkFont(size=15, weight="bold")).pack(
            anchor="w", padx=12, pady=(8, 2))
        return frame

    def _row(self, parent):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=4)
        return row

    def _button(self, parent, text, command, **options):
        button = ctk.CTkButton(parent, text=text, command=command, **options)
        button.pack(side="left", padx=(0, 8))
        return button

    def _check(self, parent, text, key, command=None):
        variable = ctk.BooleanVar(value=self.settings[key])

        def changed():
            self.settings[key] = variable.get()
            if command:
                command()

        ctk.CTkCheckBox(parent, text=text, variable=variable, command=changed).pack(
            side="left", padx=(0, 16))

    def _build(self):
        self.sidebar = ctk.CTkFrame(self, width=200, corner_radius=0)
        self.sidebar.pack(side="left", fill="y")
        ctk.CTkLabel(self.sidebar, text="Perfiles", width=200,
                     font=ctk.CTkFont(size=16, weight="bold")).pack(pady=(14, 6))
        self.preset_list = ctk.CTkScrollableFrame(self.sidebar, width=176,
                                                  fg_color="transparent")
        self.preset_list.pack(fill="both", expand=True)
        ctk.CTkButton(self.sidebar, text="Guardar actual...", fg_color="gray30",
                      command=self.save_preset).pack(fill="x", padx=12, pady=(6, 4))
        self.delete_button = ctk.CTkButton(self.sidebar, text="Borrar perfil",
                                           fg_color="gray30", command=self.delete_preset)
        self.delete_button.pack(fill="x", padx=12, pady=(0, 12))
        self.main = ctk.CTkFrame(self, fg_color="transparent")
        self.main.pack(side="left", fill="both", expand=True)

        pages = self._section("1. Páginas")
        self.drop = ctk.CTkLabel(pages, height=80, corner_radius=8, fg_color="gray20",
                                 text="Arrastra aquí imágenes o carpetas")
        self.drop.pack(fill="x", padx=12, pady=4)
        row = self._row(pages)
        self._button(row, "Seleccionar imágenes", self.pick_files)
        self._button(row, "Seleccionar carpeta", self.pick_folder)
        self._button(row, "Limpiar", self.clear, width=80, fg_color="gray30")
        row = self._row(pages)
        self._check(row, "Incluir subcarpetas", "recursive", self.refresh)
        self._check(row, "Omitir páginas ya procesadas", "skip_done")
        row = self._row(pages)
        self._button(row, "Guardar en...", self.pick_output, width=110, fg_color="gray30")
        self._button(row, "Junto al original", self.reset_output, width=120, fg_color="gray30")
        self.output_label = ctk.CTkLabel(pages, anchor="w", text_color=GREY)
        self.output_label.pack(fill="x", padx=12, pady=(0, 6))
        self._show_output()

        quality = self._section("2. Calidad")
        grid = ctk.CTkFrame(quality, fg_color="transparent")
        grid.pack(fill="x", padx=12, pady=(2, 8))
        grid.columnconfigure(1, weight=1)
        for line, text in enumerate(("Modelo", "Quitar ruido", "Formato", "Tarjeta gráfica")):
            ctk.CTkLabel(grid, text=text).grid(row=line, column=0, sticky="w", padx=(0, 12), pady=3)
        self.model_menu = ctk.CTkOptionMenu(grid, values=list(engines.MODELS),
                                            command=self.set_model)
        self.model_menu.set(self.settings["model"])
        self.model_menu.grid(row=0, column=1, sticky="ew", pady=3)
        self.denoise_menu = ctk.CTkSegmentedButton(grid, command=self.set_denoise)
        self.denoise_menu.grid(row=1, column=1, sticky="ew", pady=3)
        self.set_model(self.settings["model"])
        formats = self.format_menu = ctk.CTkSegmentedButton(
            grid, values=list(FORMATS), command=self.set_format)
        self._show_format()
        formats.grid(row=2, column=1, sticky="ew", pady=3)
        self.gpu_menu = ctk.CTkOptionMenu(grid, values=["Detectando..."], command=self.set_gpu)
        self.gpu_menu.grid(row=3, column=1, sticky="ew", pady=3)

        run = self._section("3. Procesar")
        row = self._row(run)
        self.start_button = self._button(row, "Iniciar", self.start, height=42, width=220,
                                         font=ctk.CTkFont(size=17, weight="bold"))
        self.pause_button = self._button(row, "Pausar", self.toggle_pause, height=42,
                                         width=100, state="disabled")
        self.cancel_button = self._button(row, "Cancelar", self.cancel, height=42, width=100,
                                          state="disabled", fg_color="#8b2e2e")
        self.bar = ctk.CTkProgressBar(run)
        self.bar.set(0)
        self.bar.pack(fill="x", padx=12, pady=(6, 2))
        self.status = ctk.CTkLabel(run, anchor="w", text="Listo")
        self.status.pack(fill="x", padx=12)
        row = self._row(run)
        self._button(row, "Abrir carpeta de salida", self.open_output, fg_color="gray30")
        self._check(row, "Abrirla al terminar", "open_when_done")
        ctk.CTkButton(row, text="Verificar motores", width=130, fg_color="gray30",
                      command=self.verify).pack(side="right")

        self.log_box = ctk.CTkTextbox(self.main, height=90, state="disabled")
        self.log_box.pack(fill="both", expand=True, padx=14, pady=10)
        self._show_presets()

    # ---------- acciones ----------
    def log(self, text):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def add_paths(self, paths):
        if self.worker:
            return
        for path in map(str, paths):
            if path not in self.paths:
                self.paths.append(path)
        self.refresh()

    def refresh(self):
        if not self.paths:
            self.drop.configure(text="Arrastra aquí imágenes o carpetas")
            return
        items = imaging.collect(self.paths, self.settings["recursive"])
        names = ", ".join(source.name for source, _ in items[:4])
        more = "..." if len(items) > 4 else ""
        self.drop.configure(text=f"{len(items)} página(s) listas\n{names}{more}")

    def clear(self):
        if not self.worker:
            self.paths.clear()
            self.bar.set(0)
            self.status.configure(text="Listo")
            self.refresh()

    def pick_files(self):
        self.add_paths(filedialog.askopenfilenames(
            filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.webp")]))

    def pick_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.add_paths([folder])

    def pick_output(self):
        folder = filedialog.askdirectory()
        if folder:
            self.settings["out_dir"] = folder
            self._show_output()

    def reset_output(self):
        self.settings["out_dir"] = ""
        self._show_output()

    def _show_output(self):
        folder = self.settings["out_dir"] or f"subcarpeta {imaging.OUTPUT_DIR} junto al original"
        self.output_label.configure(text=f"Salida: {folder}")

    def set_model(self, name):
        self.settings["model"] = name
        options = list(engines.MODELS[name].denoise)
        self.denoise_menu.configure(values=options)
        if self.settings["denoise"] not in options:
            self.settings["denoise"] = options[0]
        self.denoise_menu.set(self.settings["denoise"])
        self._mark_preset()

    def set_denoise(self, value):
        self.settings["denoise"] = value
        self._mark_preset()

    def set_format(self, label):
        self.settings["format"] = FORMATS[label]
        self._mark_preset()

    def _show_format(self):
        self.format_menu.set(next((k for k, v in FORMATS.items() if v == self.settings["format"]),
                                  next(iter(FORMATS))))

    # ---------- perfiles ----------
    def _show_presets(self):
        for child in self.preset_list.winfo_children():
            child.destroy()
        self.preset_buttons = {}
        for name in presets.all_presets(self.settings):
            button = ctk.CTkButton(self.preset_list, text=name, height=36,
                                   command=lambda n=name: self.apply_preset(n))
            button.pack(fill="x", pady=(8, 0))
            self.preset_buttons[name] = button
            if name in presets.HINTS:
                ctk.CTkLabel(self.preset_list, text=presets.HINTS[name], text_color=GREY,
                             wraplength=160).pack()
        self._mark_preset()

    def _mark_preset(self):
        if not hasattr(self, "preset_buttons"):
            return  # todavía se está construyendo la ventana
        current = presets.active(self.settings)
        for name, button in self.preset_buttons.items():
            button.configure(fg_color="#1f6aa5" if name == current else "gray25")
        custom = current is not None and current not in presets.BUILTIN
        self.delete_button.configure(state="normal" if custom else "disabled")

    def apply_preset(self, name):
        preset = presets.all_presets(self.settings)[name]
        self.settings.update(preset)
        self.model_menu.set(self.settings["model"])
        self.set_model(self.settings["model"])
        self._show_format()

    def save_preset(self):
        name = (ctk.CTkInputDialog(title="Guardar perfil",
                                   text="Nombre del perfil:").get_input() or "").strip()[:24]
        if not name:
            return
        if name in presets.BUILTIN:
            messagebox.showinfo("Perfil", "Ese nombre es de un perfil fijo; usa otro.")
            return
        self.settings["presets"] = {**self.settings["presets"],
                                    name: {key: self.settings[key] for key in presets.KEYS}}
        config.save(self.settings)
        self._show_presets()

    def delete_preset(self):
        name = presets.active(self.settings)
        if name in self.settings["presets"] and messagebox.askyesno(
                "Borrar perfil", f"¿Borrar el perfil '{name}'?"):
            self.settings["presets"] = {k: v for k, v in self.settings["presets"].items()
                                        if k != name}
            config.save(self.settings)
            self._show_presets()

    def set_gpu(self, label):
        for index, name in self.gpus:
            if label == f"{index}: {name}":
                self.settings["gpu"] = index

    def open_output(self):
        folder = self.last_output or self.settings["out_dir"]
        if folder and Path(folder).is_dir():
            os.startfile(folder)
        else:
            self.log("Todavía no hay carpeta de salida.")

    def verify(self):
        problems = engines.verify()
        if problems:
            messagebox.showerror("Motores", "\n".join(problems[:15]))
        else:
            messagebox.showinfo("Motores", "Todo está completo y arranca bien.")

    def start(self):
        items = imaging.collect(self.paths, self.settings["recursive"])
        if not items:
            messagebox.showinfo("Sin páginas", "Primero agrega imágenes o una carpeta.")
            return
        problems = engines.verify()
        if problems:
            messagebox.showerror("Motores", "\n".join(problems[:15]))
            return
        try:
            pairs = imaging.plan_outputs(items, self.settings["out_dir"], self.settings["format"])
            warning = imaging.check_space(pairs, self.settings["format"])
        except (OSError, ValueError) as error:
            messagebox.showerror("Error", str(error))
            return
        if warning and not messagebox.askyesno("Espacio en disco", warning + "\n\n¿Continuar?"):
            return
        settings = dict(self.settings)
        if settings["skip_done"]:
            done = sum(imaging.is_valid_output(target, source) for source, target in pairs)
            if done:
                redo = messagebox.askyesnocancel(
                    "Páginas ya procesadas",
                    f"{done} página(s) ya existen en la salida.\n\n"
                    "Sí: rehacerlas con los ajustes actuales.\nNo: omitirlas.")
                if redo is None:
                    return
                settings["skip_done"] = not redo
        config.save(self.settings)
        out_dir = self.settings["out_dir"]
        self.last_output = out_dir or str(pairs[0][1].parent)
        self.bar.set(0)
        self.worker = Worker(pairs, settings,
                             lambda kind, data: self.events.put((kind, data)))
        self.start_button.configure(state="disabled")
        self.pause_button.configure(state="normal", text="Pausar")
        self.cancel_button.configure(state="normal")
        self.worker.start()

    def toggle_pause(self):
        if not self.worker:
            return
        if self.worker.paused.is_set():
            self.worker.paused.clear()
            self.pause_button.configure(text="Pausar")
        else:
            self.worker.paused.set()
            self.pause_button.configure(text="Reanudar")
            self.log("Se pausará al terminar la página actual.")

    def cancel(self):
        if self.worker:
            self.worker.cancel()
            self.status.configure(text="Cancelando...")

    def close(self):
        if self.worker:
            if not messagebox.askyesno("Salir", "Hay un lote en proceso. ¿Cancelar y salir?"):
                return
            if self.worker:
                self.worker.cancel()
                self.worker.join(10)
        config.save(self.settings)
        self.destroy()

    # ---------- eventos de fondo ----------
    def _startup(self):
        problems = engines.verify()
        self.events.put(("gpus", [] if problems else engines.list_gpus()))
        for problem in problems[:5]:
            self.events.put(("log", problem))

    def _poll(self):
        while True:
            try:
                kind, data = self.events.get_nowait()
            except queue.Empty:
                break
            getattr(self, f"_on_{kind}")(data)
        self.after(100, self._poll)

    def _on_gpus(self, gpus):
        self.gpus = gpus
        if not gpus:
            self.gpu_menu.configure(values=["Automática"])
            self.gpu_menu.set("Automática")
            self.settings["gpu"] = None
            self.log("No se pudo listar la GPU; se usará la automática.")
            return
        if self.settings["gpu"] not in dict(gpus):
            self.settings["gpu"] = engines.preferred_gpu(gpus)
        self.gpu_menu.configure(values=[f"{i}: {n}" for i, n in gpus])
        self.gpu_menu.set(f"{self.settings['gpu']}: {dict(gpus)[self.settings['gpu']]}")

    def _on_log(self, text):
        self.log(text)

    def _on_status(self, text):
        self.status.configure(text=text)

    def _on_progress(self, data):
        done, total, eta = data
        self.bar.set(done / total)
        if eta:
            minutes, seconds = divmod(int(eta), 60)
            self.status.configure(text=f"{done} / {total} — faltan {minutes}:{seconds:02d}")
        else:
            self.status.configure(text=f"{done} / {total}")

    def _on_done(self, counts):
        self.worker = None
        self.start_button.configure(state="normal")
        self.pause_button.configure(state="disabled", text="Pausar")
        self.cancel_button.configure(state="disabled")
        summary = (f"{'Cancelado' if counts['cancelled'] else 'Terminado'}: {counts['ok']} listas, "
                   f"{counts['skipped']} omitidas, {counts['failed']} con error")
        self.status.configure(text=summary)
        self.log(summary)
        if self.settings["open_when_done"] and not counts["cancelled"]:
            self.open_output()
