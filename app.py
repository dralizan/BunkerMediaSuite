import os
import queue
import time
import traceback
from tkinter import messagebox

import customtkinter as ctk

from core.config_manager import APP_DIR, ConfigManager
from core.file_utils import copiar_con_progreso
from core.mkv_tools import verificar_herramientas
from ui.audio_frame import AudioModuleFrame
from ui.clonacion_frame import ClonacionFrame
from ui.config_frame import ConfigModuleFrame
from ui.dovi_frame import DolbyVisionFrame
from ui.filebot_frame import FileBotKillerFrame
from ui.mover_frame import MoverFrame
from ui.sanitizer_frame import SanitizerFrame
from ui.storage_optimizer_frame import StorageOptimizerFrame

VERSION = "10.8"

MODULOS = [
    ("✨ Dolby Vision P7 a P8", "Dolby Vision", DolbyVisionFrame),
    ("🛡️ Sanitizador In-Place", "Sanitizer", SanitizerFrame),
    ("📦 Optimizador de Audio", "StorageOptimizer", StorageOptimizerFrame),
    ("🤖 FileBot Killer TMDB", "FileBot", FileBotKillerFrame),
    ("📂 Clonar Carpetas", "Clonacion", ClonacionFrame),
    ("🚚 Mover UHD Remuxes", "Mover", MoverFrame),
    ("🎵 Módulo Gestión Audio", "Audio", AudioModuleFrame),
    ("⚙️ Configuración Global", "Config", ConfigModuleFrame),
]


class BunkerMediaSuiteApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(f"Bunker Media Suite v{VERSION}")
        self.geometry("1150x820")

        self.cfg = ConfigManager()
        self.msg_queue = queue.Queue()
        self.active_frame = None
        self.trabajo_activo = None  # nombre del módulo con un proceso en curso
        # Modo simulación: los módulos muestran lo que harían sin modificar ningún archivo.
        self.modo_simulacion = False
        self._linea_inline = False

        self.base_dir = APP_DIR
        self.tools_dir = os.path.join(self.base_dir, "tools")
        ff_bin = os.path.join(self.tools_dir, "ffmpeg-8.1-full_build", "bin")
        self.ffmpeg_path = os.path.join(ff_bin, "ffmpeg.exe")
        self.ffprobe_path = os.path.join(ff_bin, "ffprobe.exe")
        self.ffplay_path = os.path.join(ff_bin, "ffplay.exe")
        self.dovi_tool_path = os.path.join(self.tools_dir, "dovi_tool.exe")
        self.mkvmerge_path = os.path.join(self.tools_dir, "mkvmerge.exe")
        self.mkvpropedit_path = os.path.join(self.tools_dir, "mkvpropedit.exe")
        self.mkvextract_path = os.path.join(self.tools_dir, "mkvextract.exe")

        # Log persistente: un archivo por día en logs/
        self.logs_dir = os.path.join(self.base_dir, "logs")
        os.makedirs(self.logs_dir, exist_ok=True)
        self.log_path = os.path.join(self.logs_dir, f"bms_{time.strftime('%Y%m%d')}.log")

        self.sidebar = ctk.CTkFrame(self, width=240, corner_radius=0, fg_color="#111622")
        self.sidebar.pack(side="left", fill="y")
        self.main_container = ctk.CTkFrame(self, corner_radius=0, fg_color="#181f2f")
        self.main_container.pack(side="right", fill="both", expand=True)

        self.construir_sidebar()
        self.load_module("Dolby Vision")

        self.protocol("WM_DELETE_WINDOW", self.al_cerrar)
        self.after(100, self.procesar_cola_ui)
        self.after(400, self.avisos_de_arranque)

    # ------------------------------------------------------------------
    # Arranque
    # ------------------------------------------------------------------
    def avisos_de_arranque(self):
        if self.cfg.aviso_carga:
            messagebox.showwarning("Configuración", self.cfg.aviso_carga)
        faltantes = verificar_herramientas(self)
        if faltantes:
            lista = "\n".join(f"• {n}: {r}" for n, r in faltantes)
            messagebox.showwarning(
                "Herramientas faltantes",
                "No se encontraron estas herramientas en la carpeta tools. " f"Los módulos que las usan fallarán:\n\n{lista}",
            )

    def construir_sidebar(self):
        ctk.CTkLabel(self.sidebar, text="BUNKER SUITE", font=("Arial", 22, "bold"), text_color="#3a86ff").pack(pady=30)
        for text, name, _cls in MODULOS:
            ctk.CTkButton(
                self.sidebar,
                text=text,
                anchor="w",
                fg_color="transparent",
                text_color="#a2a9b4",
                hover_color="#1e293b",
                height=45,
                command=lambda n=name: self.load_module(n),
            ).pack(fill="x", padx=15, pady=5)

        # Interruptor global de simulación (abajo del menú)
        self.var_simulacion = ctk.BooleanVar(value=False)
        self.lbl_simulacion = ctk.CTkLabel(
            self.sidebar,
            text="",
            font=("Arial", 12, "bold"),
            text_color="#111622",
            fg_color="#facc15",
            corner_radius=6,
            justify="center",
        )
        self.switch_simulacion = ctk.CTkSwitch(
            self.sidebar,
            text="🧪 Modo simulación",
            variable=self.var_simulacion,
            command=self.cambiar_simulacion,
            progress_color="#facc15",
        )
        self.switch_simulacion.pack(side="bottom", padx=20, pady=(5, 20), anchor="w")

    def cambiar_simulacion(self):
        if self.trabajo_activo:
            # No se cambia de modo con un proceso corriendo.
            self.var_simulacion.set(self.modo_simulacion)
            messagebox.showwarning("Proceso en curso", "Espera a que termine el proceso actual para cambiar de modo.")
            return
        self.modo_simulacion = bool(self.var_simulacion.get())
        if self.modo_simulacion:
            self.lbl_simulacion.configure(text="MODO SIMULACIÓN\nno se modifica\nningún archivo")
            self.lbl_simulacion.pack(side="bottom", fill="x", padx=15, pady=5, before=self.switch_simulacion)
            self.title(f"[SIMULACIÓN] Bunker Media Suite v{VERSION}")
        else:
            self.lbl_simulacion.pack_forget()
            self.title(f"Bunker Media Suite v{VERSION}")
        self.escribir_log_archivo(f"\n--- Modo simulación {'ACTIVADO' if self.modo_simulacion else 'desactivado'} ---\n")

    def load_module(self, name):
        # Mientras haya un proceso en marcha no se destruye su pantalla:
        # así los logs y botones nunca acaban en el módulo equivocado.
        if self.trabajo_activo:
            messagebox.showwarning(
                "Proceso en curso",
                f"Hay un proceso activo en '{self.trabajo_activo}'.\n" "Espera a que termine o cancélalo antes de cambiar de módulo.",
            )
            return
        if self.active_frame is not None and hasattr(self.active_frame, "al_salir"):
            self.active_frame.al_salir()
        for w in self.main_container.winfo_children():
            w.destroy()
        cls = next(c for _t, n, c in MODULOS if n == name)
        self.active_frame = cls(self.main_container, self)
        self.active_frame.pack(fill="both", expand=True)
        self._linea_inline = False

    # ------------------------------------------------------------------
    # Control de trabajos (un solo proceso pesado a la vez)
    # ------------------------------------------------------------------
    def iniciar_trabajo(self, nombre):
        if self.trabajo_activo:
            messagebox.showwarning("Proceso en curso", f"Ya hay un proceso activo en '{self.trabajo_activo}'.")
            return False
        self.trabajo_activo = nombre
        etiqueta = " [SIMULACIÓN]" if self.modo_simulacion else ""
        self.escribir_log_archivo(f"\n===== INICIO: {nombre}{etiqueta} ({time.strftime('%Y-%m-%d %H:%M:%S')}) =====\n")
        return True

    def terminar_trabajo(self):
        if self.trabajo_activo:
            self.escribir_log_archivo(f"===== FIN: {self.trabajo_activo} ({time.strftime('%H:%M:%S')}) =====\n")
        self.trabajo_activo = None

    def al_cerrar(self):
        if self.trabajo_activo and not messagebox.askyesno(
            "Proceso en curso",
            f"Hay un proceso activo en '{self.trabajo_activo}'. Si cierras ahora quedará a medias "
            "(los originales no se tocan, pero pueden quedar temporales en staging).\n\n¿Cerrar de todos modos?",
        ):
            return
        if self.active_frame is not None and hasattr(self.active_frame, "al_salir"):
            self.active_frame.al_salir()
        self.destroy()

    # ------------------------------------------------------------------
    # Cola de mensajes: ÚNICO despachador para todos los módulos.
    # Los hilos nunca tocan widgets: siempre mandan un mensaje aquí.
    # ------------------------------------------------------------------
    def en_ui(self, fn, *args):
        """Ejecuta fn(*args) en el hilo principal de Tkinter (seguro desde hilos)."""
        self.msg_queue.put({"tipo": "ui", "fn": fn, "args": args})

    def log(self, texto):
        self.msg_queue.put({"tipo": "log", "texto": texto})

    def log_inline(self, texto):
        self.msg_queue.put({"tipo": "log_inline", "texto": texto})

    def escribir_log_archivo(self, texto):
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(texto)
        except OSError:
            pass

    def _txt_log(self):
        frame = self.active_frame
        if frame is not None and hasattr(frame, "txt_log"):
            try:
                if frame.txt_log.winfo_exists():
                    return frame.txt_log
            except Exception:
                return None
        return None

    def _procesar_mensaje(self, msg):
        m_type = msg.get("tipo")
        texto = msg.get("texto", "")
        txt = self._txt_log()

        if m_type == "log":
            self.escribir_log_archivo(texto)
            if txt is not None:
                if self._linea_inline and not texto.startswith("\n"):
                    txt.insert("end", "\n")
                txt.insert("end", texto)
                txt.see("end")
            self._linea_inline = False
        elif m_type == "log_inline":
            # Línea de progreso que se sobrescribe a sí misma.
            if txt is not None:
                if self._linea_inline:
                    txt.delete("end-1c linestart", "end-1c")
                elif txt.get("end-2c", "end-1c") not in ("", "\n"):
                    txt.insert("end", "\n")
                txt.insert("end", texto.strip("\r\n"))
                txt.see("end")
            self._linea_inline = True
        elif m_type == "limpiar":
            if txt is not None:
                txt.delete("1.0", "end")
            self._linea_inline = False
        elif m_type == "info_box":
            messagebox.showinfo(msg["titulo"], msg["texto"])
        elif m_type == "error_box":
            self.escribir_log_archivo(f"[ERROR] {msg['titulo']}: {msg['texto']}\n")
            messagebox.showerror(msg["titulo"], msg["texto"])
        elif m_type == "desbloquear_boton":
            # Todos los workers terminan con este mensaje: libera el candado global.
            self.terminar_trabajo()
            if self.active_frame is not None and hasattr(self.active_frame, "btn_run"):
                self.active_frame.btn_run.configure(state="normal")
            if hasattr(self.active_frame, "al_terminar_trabajo"):
                self.active_frame.al_terminar_trabajo()
        elif m_type == "activar_rename":
            if self.active_frame is not None and hasattr(self.active_frame, "btn_rename"):
                self.active_frame.btn_rename.configure(state="normal")
        elif m_type == "ui":
            msg["fn"](*msg.get("args", ()))

    def procesar_cola_ui(self):
        try:
            for _ in range(500):  # evita congelar la ventana con colas enormes
                try:
                    msg = self.msg_queue.get_nowait()
                except queue.Empty:
                    break
                try:
                    self._procesar_mensaje(msg)
                except Exception:
                    # Un mensaje roto no debe detener la cola: se registra y se sigue.
                    self.escribir_log_archivo(f"[ERROR COLA UI]\n{traceback.format_exc()}\n")
        finally:
            self.after(100, self.procesar_cola_ui)

    def copiar_con_progreso_interno(self, origen, destino, etiqueta, cancelado=None):
        copiar_con_progreso(origen, destino, etiqueta, self.log_inline, cancelado)
        self.log("\n")


if __name__ == "__main__":
    app = BunkerMediaSuiteApp()
    app.mainloop()
