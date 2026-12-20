import os
import sys
import threading
import time

# Asegurar la resolución del paquete core si se ejecuta de forma independiente
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tkinter import filedialog, messagebox
import customtkinter as ctk

from core.audio_engine import AudioEngine, obtener_extension_audio
from core.file_utils import hay_espacio, reemplazar_original
from core.mkv_tools import contar_pistas, mkv_info, verificar_salida


class AudioModuleFrame(ctk.CTkFrame):

    def __init__(self, parent, controller):
        super().__init__(parent, fg_color="transparent")
        self.controller = controller
        self.engine = AudioEngine(controller.mkvmerge_path, controller.mkvextract_path)

        # Cada pestaña tiene su propio archivo: cargar uno en "Inyectar" ya no cambia el de "Delay".
        self.mkv_tab = {"delay": "", "extract": "", "inject": "", "editor": ""}
        self.archivo_audio_ext = ""
        self.mapa_pistas_delay = {}
        self.mapa_pistas_extract = {}
        self.mapa_pistas_inject = {}
        self.pistas_gestor_actuales = []

        self.is_running = False

        # 1. Título principal
        ctk.CTkLabel(
            self,
            text="🎵 Módulo Maestro de Gestión de Audio",
            font=("Arial", 22, "bold"),
            text_color="#7b2cbf",
        ).pack(pady=(10, 5), padx=20, anchor="w")

        # 2. PANEL DE PROGRESO INFERIOR (Se empaqueta abajo primero para anclarse)
        self.construir_panel_progreso_inferior()

        # 3. Pestañas del módulo
        self.tabview = ctk.CTkTabview(self, segmented_button_selected_color="#7b2cbf")
        self.tabview.pack(side="top", fill="both", expand=True, padx=20, pady=5)

        self.tab_delay = self.tabview.add("⏱️ Reparar Delay")
        self.tab_extract = self.tabview.add("📤 Extraer Audio")
        self.tab_inject = self.tabview.add("📥 Inyectar / Reemplazar")
        self.tab_editor = self.tabview.add("🎛️ Gestor & Reordenar Pistas")

        # Construir cada pestaña
        self.construir_tab_delay()
        self.construir_tab_extract()
        self.construir_tab_inject()
        self.construir_tab_editor()

    # ==========================================
    # HELPER: NORMALIZADOR DE PISTAS
    # ==========================================
    def _obtener_pistas_normalizadas(self, ruta_mkv):
        res = self.engine.escanear_pistas(ruta_mkv)
        if isinstance(res, dict):
            return res.get("tracks", [])
        elif isinstance(res, list):
            return res
        return []

    # ==========================================
    # PESTAÑA 1: REPARAR DELAY (REMUX EXPRESS VIA MKVMERGE)
    # ==========================================
    def construir_tab_delay(self):
        ctk.CTkButton(
            self.tab_delay,
            text="📂 Cargar Película (.mkv)",
            fg_color="#7b2cbf",
            command=self.cargar_mkv_delay,
        ).pack(pady=10, anchor="w")

        self.lbl_mkv_delay = ctk.CTkLabel(
            self.tab_delay,
            text="Ningún archivo seleccionado",
            text_color="#94a3b8",
        )
        self.lbl_mkv_delay.pack(anchor="w")

        self.btn_sample = ctk.CTkButton(
            self.tab_delay,
            text="🎬 Crear Muestra de 1 Min (Para PotPlayer)",
            fg_color="#3a86ff",
            hover_color="#1d4ed8",
            state="disabled",
            command=self.ejecutar_crear_sample,
        )
        self.btn_sample.pack(pady=8, anchor="w")

        ctk.CTkLabel(
            self.tab_delay,
            text="Selecciona la pista de audio a reparar:",
            text_color="#ffffff",
        ).pack(pady=(10, 2), anchor="w")

        self.opt_tracks = ctk.CTkOptionMenu(
            self.tab_delay,
            values=["Carga un archivo primero..."],
            width=620,
            button_color="#7b2cbf",
            dropdown_hover_color="#7b2cbf",
            fg_color="#1e293b",
            text_color="#ffffff",
            dropdown_fg_color="#1e293b",
            dropdown_text_color="#ffffff",
        )
        self.opt_tracks.pack(anchor="w", pady=5)

        ctk.CTkLabel(
            self.tab_delay,
            text="Delay en milisegundos (ms):",
            text_color="#ffffff",
        ).pack(pady=(10, 2), anchor="w")
        self.ent_ms = ctk.CTkEntry(
            self.tab_delay,
            width=180,
            placeholder_text="Ej: -250 ó +500",
            fg_color="#1e293b",
            text_color="#ffffff",
        )
        self.ent_ms.insert(0, "0")
        self.ent_ms.pack(anchor="w")

        self.btn_sync = ctk.CTkButton(
            self.tab_delay,
            text="⚡ Aplicar Desfase Temporal",
            fg_color="#2b9348",
            hover_color="#1b4332",
            state="disabled",
            command=self.ejecutar_delay,
        )
        self.btn_sync.pack(pady=15, fill="x")

    def cargar_mkv_delay(self):
        if r := filedialog.askopenfilename(filetypes=[("Video MKV", "*.mkv")]):
            self.mkv_tab["delay"] = r
            self.lbl_mkv_delay.configure(text=os.path.basename(r), text_color="#ffffff")
            self.btn_sample.configure(state="normal")

            pistas = self._obtener_pistas_normalizadas(r)
            pistas_audio = [p for p in pistas if p.get("type", "audio") == "audio"]

            self.mapa_pistas_delay = {"APLICAR A TODAS LAS PISTAS": "TODAS"}
            lista_menu = ["APLICAR A TODAS LAS PISTAS"]

            for p in pistas_audio:
                p_id = p.get("id")
                props = p.get("properties") or p.get("propiedades") or {}
                lang = (p.get("language") or props.get("language") or "und").upper()
                codec = p.get("codec", "Audio")
                nombre = p.get("name") or props.get("track_name") or "Pista sin nombre"

                label_visual = f"ID {p_id}: [{lang}] {codec} ({nombre})"
                self.mapa_pistas_delay[label_visual] = p_id
                lista_menu.append(label_visual)

            if len(lista_menu) == 1:
                lista_menu = ["⚠️ No se detectaron pistas de audio"]
                self.btn_sync.configure(state="disabled")
            else:
                self.btn_sync.configure(state="normal")

            self.opt_tracks.configure(values=lista_menu)
            self.opt_tracks.set(lista_menu[0])

    def ejecutar_crear_sample(self):
        mkv = self.mkv_tab["delay"]
        if not mkv:
            return
        stg = self.controller.cfg.get("paths", "staging_nvme_dir")
        if not stg or not os.path.isdir(stg):
            messagebox.showerror("Staging", "Define una carpeta de staging válida en Configuración Global.")
            return
        ruta_salida = os.path.join(stg, "SAMPLE_" + os.path.basename(mkv))
        if not self._iniciar():
            return
        threading.Thread(target=self._worker_sample, args=(mkv, "00:10:00", "00:11:00", ruta_salida), daemon=True).start()

    def _worker_sample(self, mkv, inicio, fin, ruta_salida):
        self.bloquear_ui()
        self.cambiar_estado_ui("Generando sample ligero de 1 minuto...", "#3a86ff")
        self.limpiar_log_ui()
        try:
            res = self.engine.generar_sample(
                mkv,
                inicio,
                fin,
                ruta_salida,
                callback_progreso=self.actualizar_progreso_ui,
                callback_log=self.agregar_log_ui,
            )
            if res.get("simulado"):
                self._simulacion_terminada()
            elif res.get("success"):
                self.cambiar_estado_ui("Sample generado correctamente", "#2b9348")
                self.mostrar_info(
                    "Muestra Creada con Éxito",
                    f"Se creó el archivo de prueba en:\n\n{ruta_salida}\n\nÁbrelo en PotPlayer para medir el delay.",
                )
            else:
                self.cambiar_estado_ui("Error al generar sample", "#e63946")
                self.mostrar_error("Error", res.get("error", "No se pudo cortar el sample."))
        finally:
            self.desbloquear_ui()

    def ejecutar_delay(self):
        mkv = self.mkv_tab["delay"]
        if not mkv:
            return
        try:
            delay_ms = int(self.ent_ms.get().strip())
        except ValueError:
            messagebox.showerror("Error", "El valor de delay debe ser un número entero en ms (ej. -250).")
            return
        track_target = self.mapa_pistas_delay.get(self.opt_tracks.get(), "TODAS")
        if not self._iniciar():
            return
        threading.Thread(target=self._worker_delay, args=(mkv, track_target, delay_ms), daemon=True).start()

    def _worker_delay(self, mkv, track_target, delay_ms):
        self.bloquear_ui()
        self.cambiar_estado_ui("Ajustando sincronización de audio con mkvmerge...", "#3a86ff")
        self.limpiar_log_ui()
        salida_tmp = None
        try:
            info, salida_tmp = self._preparar_salida(mkv, "delay")
            if not salida_tmp:
                return
            res = self.engine.aplicar_delay(
                mkv,
                track_target,
                delay_ms,
                salida_tmp,
                callback_progreso=self.actualizar_progreso_ui,
                callback_log=self.agregar_log_ui,
            )
            # El delay puede alargar el contenedor exactamente lo que se desplaza el audio.
            tolerancia = 2.0 + abs(delay_ms) / 1000
            if self._finalizar(res, mkv, info, salida_tmp, contar_pistas(info), tolerancia):
                self.cambiar_estado_ui("Delay aplicado correctamente", "#2b9348")
                self.mostrar_info("Éxito", f"El desfase de {delay_ms} ms se aplicó y el archivo nuevo fue verificado.")
        except Exception as e:
            self.cambiar_estado_ui("Error de ejecución", "#e63946")
            self.mostrar_error("Error de Ejecución", str(e))
        finally:
            self._borrar(salida_tmp)
            self.desbloquear_ui()

    # ==========================================
    # PESTAÑA 2: EXTRAER AUDIO
    # ==========================================
    def construir_tab_extract(self):
        ctk.CTkButton(
            self.tab_extract,
            text="📂 Cargar Película (.mkv)",
            fg_color="#7b2cbf",
            command=self.cargar_mkv_extract,
        ).pack(pady=10, anchor="w")
        self.lbl_mkv_extract = ctk.CTkLabel(
            self.tab_extract,
            text="Ningún archivo seleccionado",
            text_color="#94a3b8",
        )
        self.lbl_mkv_extract.pack(anchor="w")

        ctk.CTkLabel(
            self.tab_extract,
            text="Selecciona la pista a extraer:",
            text_color="#ffffff",
        ).pack(pady=(15, 2), anchor="w")

        self.opt_extract = ctk.CTkOptionMenu(
            self.tab_extract,
            values=["Carga un archivo primero..."],
            width=620,
            button_color="#7b2cbf",
            dropdown_hover_color="#7b2cbf",
            fg_color="#1e293b",
            text_color="#ffffff",
            dropdown_fg_color="#1e293b",
            dropdown_text_color="#ffffff",
        )
        self.opt_extract.pack(anchor="w", pady=5)

        self.btn_extract = ctk.CTkButton(
            self.tab_extract,
            text="📤 Extraer Pista de Audio",
            fg_color="#2b9348",
            hover_color="#1b4332",
            state="disabled",
            command=self.ejecutar_extraccion,
        )
        self.btn_extract.pack(pady=20, fill="x")

    def cargar_mkv_extract(self):
        if r := filedialog.askopenfilename(filetypes=[("Video MKV", "*.mkv")]):
            self.mkv_tab["extract"] = r
            self.lbl_mkv_extract.configure(text=os.path.basename(r), text_color="#ffffff")

            pistas = self._obtener_pistas_normalizadas(r)
            pistas_audio = [p for p in pistas if p.get("type", "audio") == "audio"]

            self.mapa_pistas_extract = {}
            lista_menu = []

            for p in pistas_audio:
                p_id = p.get("id")
                props = p.get("properties") or p.get("propiedades") or {}
                lang = (p.get("language") or props.get("language") or "und").upper()
                codec = p.get("codec", "Audio")
                nombre = p.get("name") or props.get("track_name") or "Pista sin nombre"
                label_visual = f"ID {p_id}: [{lang}] {codec} ({nombre})"

                self.mapa_pistas_extract[label_visual] = p
                lista_menu.append(label_visual)

            if not lista_menu:
                lista_menu = ["⚠️ No se encontraron pistas de audio"]
                self.btn_extract.configure(state="disabled")
            else:
                self.btn_extract.configure(state="normal")

            self.opt_extract.configure(values=lista_menu)
            self.opt_extract.set(lista_menu[0])

    def ejecutar_extraccion(self):
        mkv = self.mkv_tab["extract"]
        pista_data = self.mapa_pistas_extract.get(self.opt_extract.get())
        if not mkv or not pista_data:
            return
        ext = obtener_extension_audio(pista_data.get("codec", ""))
        nombre_sugerido = f"{os.path.splitext(os.path.basename(mkv))[0]}_track{pista_data.get('id')}{ext}"
        dest = filedialog.asksaveasfilename(
            initialfile=nombre_sugerido,
            defaultextension=ext,
            filetypes=[("Audio Stream", f"*{ext}"), ("Todos los archivos", "*.*")],
        )
        if not dest or not self._iniciar():
            return
        threading.Thread(target=self._worker_extract, args=(mkv, pista_data.get("id"), dest), daemon=True).start()

    def _worker_extract(self, mkv, track_id, ruta_salida):
        self.bloquear_ui()
        self.cambiar_estado_ui("Extrayendo pista de audio...", "#3a86ff")
        self.limpiar_log_ui()
        try:
            res = self.engine.extraer_pista(
                mkv,
                track_id,
                ruta_salida,
                callback_progreso=self.actualizar_progreso_ui,
                callback_log=self.agregar_log_ui,
            )
            if res.get("simulado"):
                self._simulacion_terminada()
            elif res.get("success"):
                self.cambiar_estado_ui("Extracción finalizada con éxito", "#2b9348")
                self.mostrar_info("Éxito", f"Pista extraída correctamente en:\n{ruta_salida}")
            else:
                self._borrar(ruta_salida)
                if res.get("canceled"):
                    self.cambiar_estado_ui("Extracción cancelada", "#e63946")
                else:
                    self.cambiar_estado_ui("Error en extracción", "#e63946")
                    self.mostrar_error("Error de mkvextract", res.get("error", "Fallo al extraer"))
        finally:
            self.desbloquear_ui()

    # ==========================================
    # PESTAÑA 3: INYECTAR / REEMPLAZAR
    # ==========================================
    def construir_tab_inject(self):
        ctk.CTkButton(
            self.tab_inject,
            text="1. 📂 Cargar MKV Base",
            fg_color="#7b2cbf",
            command=self.cargar_mkv_inject,
        ).pack(pady=5, anchor="w")
        self.lbl_mkv_inject = ctk.CTkLabel(self.tab_inject, text="Ningún archivo seleccionado", text_color="#94a3b8")
        self.lbl_mkv_inject.pack(anchor="w")

        ctk.CTkButton(
            self.tab_inject,
            text=("2. 🎵 Cargar Audio Externo (.ac3, .dts, .eac3, .thd, .mka," " .flac)"),
            fg_color="#7b2cbf",
            command=self.cargar_audio_inject,
        ).pack(pady=(10, 5), anchor="w")
        self.lbl_audio_inject = ctk.CTkLabel(self.tab_inject, text="Ningún archivo seleccionado", text_color="#94a3b8")
        self.lbl_audio_inject.pack(anchor="w")

        frame_opts = ctk.CTkFrame(self.tab_inject, fg_color="#1e293b")
        frame_opts.pack(fill="x", pady=10)

        ctk.CTkLabel(
            frame_opts,
            text="Modo de Inyección:",
            font=("Arial", 12, "bold"),
            text_color="#ffffff",
        ).grid(row=0, column=0, padx=10, pady=5, sticky="w")
        self.opt_modo_inject = ctk.CTkOptionMenu(
            frame_opts,
            values=["Añadir como nueva pista", "Reemplazar pista existente"],
            command=self._toggle_modo_inject,
            fg_color="#0f172a",
            text_color="#ffffff",
            dropdown_fg_color="#0f172a",
            dropdown_text_color="#ffffff",
        )
        self.opt_modo_inject.grid(row=0, column=1, padx=10, pady=5, sticky="w")

        self.lbl_reemplazar = ctk.CTkLabel(frame_opts, text="Pista a reemplazar:", text_color="#ffffff")
        self.opt_reemplazar_track = ctk.CTkOptionMenu(
            frame_opts,
            values=["-- Sin seleccionar --"],
            fg_color="#0f172a",
            text_color="#ffffff",
            dropdown_fg_color="#0f172a",
            dropdown_text_color="#ffffff",
        )

        ctk.CTkLabel(frame_opts, text="Idioma:", text_color="#ffffff").grid(row=1, column=0, padx=10, pady=5, sticky="w")
        self.ent_lang_inject = ctk.CTkEntry(
            frame_opts,
            width=120,
            placeholder_text="spa / eng",
            fg_color="#0f172a",
            text_color="#ffffff",
        )
        self.ent_lang_inject.insert(0, "spa")
        self.ent_lang_inject.grid(row=1, column=1, padx=10, pady=5, sticky="w")

        ctk.CTkLabel(frame_opts, text="Nombre de Pista:", text_color="#ffffff").grid(row=2, column=0, padx=10, pady=5, sticky="w")
        self.ent_name_inject = ctk.CTkEntry(
            frame_opts,
            width=250,
            placeholder_text="Ej: Audio Latino 5.1",
            fg_color="#0f172a",
            text_color="#ffffff",
        )
        self.ent_name_inject.grid(row=2, column=1, padx=10, pady=5, sticky="w")

        self.chk_default_inject = ctk.CTkCheckBox(
            frame_opts,
            text="Pista Default",
            text_color="#ffffff",
            fg_color="#7b2cbf",
            hover_color="#5a189a",
        )
        self.chk_default_inject.grid(row=3, column=0, padx=10, pady=5, sticky="w")

        self.chk_forced_inject = ctk.CTkCheckBox(
            frame_opts,
            text="Pista Forced",
            text_color="#ffffff",
            fg_color="#7b2cbf",
            hover_color="#5a189a",
        )
        self.chk_forced_inject.grid(row=3, column=1, padx=10, pady=5, sticky="w")

        self.btn_inject = ctk.CTkButton(
            self.tab_inject,
            text="📥 Ejecutar Inyección / Reemplazo",
            fg_color="#2b9348",
            hover_color="#1b4332",
            state="disabled",
            command=self.ejecutar_inyeccion,
        )
        self.btn_inject.pack(pady=15, fill="x")

    def _toggle_modo_inject(self, choice):
        if choice == "Reemplazar pista existente":
            self.lbl_reemplazar.grid(row=0, column=2, padx=10, pady=5, sticky="w")
            self.opt_reemplazar_track.grid(row=0, column=3, padx=10, pady=5, sticky="w")
        else:
            self.lbl_reemplazar.grid_remove()
            self.opt_reemplazar_track.grid_remove()

    def cargar_mkv_inject(self):
        if r := filedialog.askopenfilename(filetypes=[("Video MKV", "*.mkv")]):
            self.mkv_tab["inject"] = r
            self.lbl_mkv_inject.configure(text=os.path.basename(r), text_color="#ffffff")

            pistas = self._obtener_pistas_normalizadas(r)
            pistas_audio = [p for p in pistas if p.get("type", "audio") == "audio"]

            self.mapa_pistas_inject = {}
            lista_menu = []
            for p in pistas_audio:
                p_id = p.get("id")
                props = p.get("properties") or p.get("propiedades") or {}
                lang = (p.get("language") or props.get("language") or "und").upper()
                codec = p.get("codec", "Audio")
                label_visual = f"ID {p_id}: [{lang}] {codec}"
                self.mapa_pistas_inject[label_visual] = p_id
                lista_menu.append(label_visual)

            if lista_menu:
                self.opt_reemplazar_track.configure(values=lista_menu)
                self.opt_reemplazar_track.set(lista_menu[0])

            self._evaluar_boton_inject()

    def cargar_audio_inject(self):
        if r := filedialog.askopenfilename(
            filetypes=[
                (
                    "Audio Tracks",
                    "*.ac3 *.eac3 *.dts *.thd *.flac *.m4a *.aac *.opus *.wav *.mka",
                )
            ]
        ):
            self.archivo_audio_ext = r
            self.lbl_audio_inject.configure(text=os.path.basename(r), text_color="#ffffff")
            self._evaluar_boton_inject()

    def _evaluar_boton_inject(self):
        if self.mkv_tab["inject"] and self.archivo_audio_ext:
            self.btn_inject.configure(state="normal")

    def ejecutar_inyeccion(self):
        mkv = self.mkv_tab["inject"]
        if not mkv or not self.archivo_audio_ext:
            return
        reemplazar_id = None
        if self.opt_modo_inject.get() == "Reemplazar pista existente":
            reemplazar_id = self.mapa_pistas_inject.get(self.opt_reemplazar_track.get())
            if reemplazar_id is None:
                messagebox.showerror("Sin pista", "Elige la pista que quieres reemplazar.")
                return
        lang = self.ent_lang_inject.get().strip() or "spa"
        name = self.ent_name_inject.get().strip()
        is_def = self.chk_default_inject.get() == 1
        is_frc = self.chk_forced_inject.get() == 1
        if not self._iniciar():
            return
        threading.Thread(
            target=self._worker_inject,
            args=(mkv, self.archivo_audio_ext, reemplazar_id, lang, name, is_def, is_frc),
            daemon=True,
        ).start()

    def _worker_inject(self, mkv, audio_ext, reemplazar_id, lang, name, is_def, is_frc):
        self.bloquear_ui()
        self.cambiar_estado_ui("Inyectando / Reemplazando pista de audio...", "#3a86ff")
        self.limpiar_log_ui()
        salida_tmp = None
        try:
            info, salida_tmp = self._preparar_salida(mkv, "inject", extra_bytes=os.path.getsize(audio_ext))
            if not salida_tmp:
                return
            res = self.engine.inyectar_o_reemplazar_audio(
                ruta_mkv_base=mkv,
                ruta_audio_ext=audio_ext,
                ruta_salida=salida_tmp,
                reemplazar_track_id=reemplazar_id,
                track_name=name,
                language=lang,
                set_default=is_def,
                set_forced=is_frc,
                callback_progreso=self.actualizar_progreso_ui,
                callback_log=self.agregar_log_ui,
            )
            esperado = contar_pistas(info)
            if reemplazar_id is None:
                esperado["audio"] += 1
            if self._finalizar(res, mkv, info, salida_tmp, esperado):
                self.cambiar_estado_ui("Inyección finalizada correctamente", "#2b9348")
                self.mostrar_info("Éxito", "La pista de audio se integró y el archivo nuevo fue verificado.")
        except Exception as e:
            self.cambiar_estado_ui("Error en inyección", "#e63946")
            self.mostrar_error("Error de Muxer", str(e))
        finally:
            self._borrar(salida_tmp)
            self.desbloquear_ui()

    # ==========================================
    # PESTAÑA 4: GESTOR & REORDENAR PISTAS
    # ==========================================
    def construir_tab_editor(self):
        ctk.CTkButton(
            self.tab_editor,
            text="📂 Cargar MKV a Gestionar",
            fg_color="#7b2cbf",
            command=self.cargar_mkv_editor,
        ).pack(pady=5, anchor="w")
        self.lbl_mkv_editor = ctk.CTkLabel(self.tab_editor, text="Ningún archivo seleccionado", text_color="#94a3b8")
        self.lbl_mkv_editor.pack(anchor="w")

        self.scroll_tracks = ctk.CTkScrollableFrame(self.tab_editor, fg_color="#1e293b", height=230)
        self.scroll_tracks.pack(fill="both", expand=True, pady=10)

        self.btn_remux = ctk.CTkButton(
            self.tab_editor,
            text="🚀 Aplicar Remux Avanzado (Reordenar/Eliminar/Flags)",
            fg_color="#2b9348",
            hover_color="#1b4332",
            state="disabled",
            command=self.ejecutar_remux_editor,
        )
        self.btn_remux.pack(pady=10, fill="x")

    def cargar_mkv_editor(self):
        if r := filedialog.askopenfilename(filetypes=[("Video MKV", "*.mkv")]):
            self.mkv_tab["editor"] = r
            self.lbl_mkv_editor.configure(text=os.path.basename(r), text_color="#ffffff")

            self.pistas_gestor_actuales = self._obtener_pistas_normalizadas(r)
            self.renderizar_pistas_editor()

            if self.pistas_gestor_actuales:
                self.btn_remux.configure(state="normal")

    def renderizar_pistas_editor(self):
        for widget in self.scroll_tracks.winfo_children():
            widget.destroy()

        for idx, p in enumerate(self.pistas_gestor_actuales):
            row = ctk.CTkFrame(self.scroll_tracks, fg_color="#0f172a")
            row.pack(fill="x", pady=2, padx=5)

            p["var_keep"] = ctk.BooleanVar(value=True)
            ctk.CTkCheckBox(
                row,
                text="",
                variable=p["var_keep"],
                width=24,
                fg_color="#7b2cbf",
                hover_color="#5a189a",
            ).pack(side="left", padx=5)

            hdr = f" - {p.get('hdr_info')}" if p.get("hdr_info") else ""
            p_type = str(p.get("type", "track")).upper()
            p_id = p.get("id", "?")
            codec = p.get("codec", "Desconocido")
            lbl_info = f"[{p_type}] ID {p_id}: {codec}{hdr}"

            ctk.CTkLabel(
                row,
                text=lbl_info,
                width=220,
                anchor="w",
                font=("Arial", 11, "bold"),
                text_color="#ffffff",
            ).pack(side="left", padx=5)

            p["ent_lang"] = ctk.CTkEntry(row, width=60, fg_color="#1e293b", text_color="#ffffff")
            props = p.get("properties") or p.get("propiedades") or {}
            lang = p.get("language") or props.get("language") or "und"
            p["ent_lang"].insert(0, lang)
            p["ent_lang"].pack(side="left", padx=5)

            p["ent_name"] = ctk.CTkEntry(
                row,
                width=180,
                placeholder_text="Nombre Pista",
                fg_color="#1e293b",
                text_color="#ffffff",
            )
            name = p.get("name") or props.get("track_name") or ""
            if name:
                p["ent_name"].insert(0, name)
            p["ent_name"].pack(side="left", padx=5)

            p["var_def"] = ctk.BooleanVar(value=bool(p.get("default", False)))
            p["var_frc"] = ctk.BooleanVar(value=bool(p.get("forced", False)))
            ctk.CTkCheckBox(
                row,
                text="Def",
                variable=p["var_def"],
                width=50,
                text_color="#ffffff",
                fg_color="#7b2cbf",
                hover_color="#5a189a",
            ).pack(side="left", padx=2)
            ctk.CTkCheckBox(
                row,
                text="Frc",
                variable=p["var_frc"],
                width=50,
                text_color="#ffffff",
                fg_color="#7b2cbf",
                hover_color="#5a189a",
            ).pack(side="left", padx=2)

            btn_up = ctk.CTkButton(
                row,
                text="▲",
                width=25,
                fg_color="#334155",
                hover_color="#475569",
                command=lambda i=idx: self.mover_pista_orden(i, -1),
            )
            btn_up.pack(side="right", padx=2)
            btn_down = ctk.CTkButton(
                row,
                text="▼",
                width=25,
                fg_color="#334155",
                hover_color="#475569",
                command=lambda i=idx: self.mover_pista_orden(i, 1),
            )
            btn_down.pack(side="right", padx=2)

    def mover_pista_orden(self, index, direccion):
        nuevo_index = index + direccion
        if 0 <= nuevo_index < len(self.pistas_gestor_actuales):
            (
                self.pistas_gestor_actuales[index],
                self.pistas_gestor_actuales[nuevo_index],
            ) = (
                self.pistas_gestor_actuales[nuevo_index],
                self.pistas_gestor_actuales[index],
            )
            self.renderizar_pistas_editor()

    def ejecutar_remux_editor(self):
        mkv = self.mkv_tab["editor"]
        if not mkv:
            return
        pistas_incluir = {"video": [], "audio": [], "subtitles": []}
        modificaciones = {}
        orden = []
        for p in self.pistas_gestor_actuales:
            if p["var_keep"].get():
                p_type = p.get("type")
                p_id = p.get("id")
                if p_type in pistas_incluir:
                    pistas_incluir[p_type].append(p_id)
                orden.append(f"0:{p_id}")
                modificaciones[p_id] = {
                    "lang": p["ent_lang"].get().strip(),
                    "name": p["ent_name"].get().strip(),
                    "default": p["var_def"].get(),
                    "forced": p["var_frc"].get(),
                }
        if not pistas_incluir["video"] and not pistas_incluir["audio"]:
            messagebox.showerror("Selección vacía", "Debes conservar al menos una pista de video o audio.")
            return
        if not self._iniciar():
            return
        threading.Thread(target=self._worker_remux_editor, args=(mkv, pistas_incluir, modificaciones, orden), daemon=True).start()

    def _worker_remux_editor(self, mkv, pistas_incluir, modificaciones, orden):
        self.bloquear_ui()
        self.cambiar_estado_ui("Ejecutando Remux Avanzado...", "#3a86ff")
        self.limpiar_log_ui()
        salida_tmp = None
        try:
            info, salida_tmp = self._preparar_salida(mkv, "remux")
            if not salida_tmp:
                return
            res = self.engine.remux_avanzado_pistas(
                ruta_mkv=mkv,
                ruta_salida=salida_tmp,
                pistas_a_incluir=pistas_incluir,
                modificaciones_pistas=modificaciones,
                orden_pistas=orden,
                callback_progreso=self.actualizar_progreso_ui,
                callback_log=self.agregar_log_ui,
            )
            esperado = {k: len(v) for k, v in pistas_incluir.items()}
            if self._finalizar(res, mkv, info, salida_tmp, esperado):
                self.cambiar_estado_ui("Remux finalizado correctamente", "#2b9348")
                self.mostrar_info("Éxito", "El remux terminó y el archivo nuevo fue verificado.")
        except Exception as e:
            self.cambiar_estado_ui("Error en remux", "#e63946")
            self.mostrar_error("Error", str(e))
        finally:
            self._borrar(salida_tmp)
            self.desbloquear_ui()

    # ==========================================
    # HELPERS DE REEMPLAZO SEGURO
    # ==========================================
    def _iniciar(self):
        """Reserva el candado global (hilo principal). False si ya hay otro proceso."""
        if self.is_running:
            return False
        self.engine.simular = self.controller.modo_simulacion
        return self.controller.iniciar_trabajo("Gestión de Audio")

    def _preparar_salida(self, mkv, prefijo, extra_bytes=0):
        """Lee el original y elige la ruta temporal en staging. Devuelve (info, ruta) o (None, None)."""
        stg = self.controller.cfg.get("paths", "staging_nvme_dir")
        if not stg or not os.path.isdir(stg):
            self.mostrar_error("Staging", "La carpeta de staging no existe. Revísala en Configuración Global.")
            return None, None
        if not hay_espacio(stg, os.path.getsize(mkv) + extra_bytes):
            self.mostrar_error("Espacio en Disco", "No hay espacio suficiente en el buffer NVMe para este archivo.")
            return None, None
        info = mkv_info(self.controller.mkvmerge_path, mkv)
        salida = os.path.join(stg, f"bms_{prefijo}_{int(time.time())}_" + os.path.basename(mkv))
        return info, salida

    def _finalizar(self, res, mkv, info, salida_tmp, esperado, tolerancia=2.0):
        """Verifica el resultado y solo entonces reemplaza el original."""
        if res.get("canceled"):
            self.cambiar_estado_ui("Proceso cancelado", "#e63946")
            return False
        if res.get("simulado"):
            resumen = ", ".join(f"{n} {t}" for t, n in esperado.items())
            self.agregar_log_ui(
                f"🧪 Resultado esperado: {resumen}.\n"
                f"🧪 El original se verificaría y reemplazaría: {mkv}\n"
                "🧪 No se modificó ningún archivo.\n"
            )
            self._simulacion_terminada()
            return False
        if not res.get("success"):
            self.cambiar_estado_ui("Error en mkvmerge", "#e63946")
            self.mostrar_error("Error", res.get("error", "No se pudo procesar el archivo."))
            return False
        self.cambiar_estado_ui("Verificando archivo nuevo...", "#3a86ff")
        ok, motivo = verificar_salida(self.controller.mkvmerge_path, info, salida_tmp, esperado, tolerancia)
        if not ok:
            self.cambiar_estado_ui("Verificación fallida", "#e63946")
            self.mostrar_error("Verificación fallida", f"{motivo}\n\nEl original no se tocó.")
            return False
        ok, msg, _ruta = reemplazar_original(
            mkv,
            salida_tmp,
            conservar_originales=bool(self.controller.cfg.get("seguridad", "conservar_originales")),
            log=self.agregar_log_ui,
        )
        if not ok:
            self.cambiar_estado_ui("No se pudo reemplazar", "#e63946")
            self.mostrar_error("Reemplazo cancelado", msg)
            return False
        return True

    def _simulacion_terminada(self):
        self.cambiar_estado_ui("Simulación completada: no se modificó nada", "#facc15")
        self.controller.en_ui(self._mostrar_log)
        self.mostrar_info(
            "Simulación",
            "Simulación completada. El comando y el resultado esperado están en el Console Log.\n\nNo se modificó ningún archivo.",
        )

    def _mostrar_log(self):
        if not self.txt_log.winfo_ismapped():
            self.toggle_log_visibility()

    def _borrar(self, ruta):
        if ruta and os.path.exists(ruta):
            try:
                os.remove(ruta)
            except OSError:
                pass

    # ==========================================
    # PANEL INFERIOR FIJO
    # ==========================================
    def construir_panel_progreso_inferior(self):
        panel = ctk.CTkFrame(self, fg_color="#1e293b")
        panel.pack(side="bottom", fill="x", padx=20, pady=(5, 10))

        frame_status = ctk.CTkFrame(panel, fg_color="transparent")
        frame_status.pack(fill="x", padx=10, pady=5)

        self.lbl_estado = ctk.CTkLabel(
            frame_status,
            text="Estado: Esperando acción del usuario...",
            font=("Arial", 12, "bold"),
            text_color="#38bdf8",
        )
        self.lbl_estado.pack(side="left")

        self.btn_cancel = ctk.CTkButton(
            frame_status,
            text="🛑 Cancelar Proceso",
            fg_color="gray",
            state="disabled",
            width=140,
            command=self.cancelar_operacion,
        )
        self.btn_cancel.pack(side="right")

        self.progress_bar = ctk.CTkProgressBar(panel, progress_color="#7b2cbf")
        self.progress_bar.pack(fill="x", padx=10, pady=5)
        self.progress_bar.set(0)

        frame_metrics = ctk.CTkFrame(panel, fg_color="transparent")
        frame_metrics.pack(fill="x", padx=10, pady=(0, 5))

        self.lbl_pct = ctk.CTkLabel(
            frame_metrics,
            text="0.0%",
            font=("Arial", 11, "bold"),
            text_color="#ffffff",
        )
        self.lbl_pct.pack(side="left", padx=5)

        self.lbl_speed = ctk.CTkLabel(frame_metrics, text="0.0 MB/s", text_color="#38bdf8")
        self.lbl_speed.pack(side="left", padx=15)

        self.lbl_size = ctk.CTkLabel(frame_metrics, text="0.0 MB / 0.0 MB", text_color="#94a3b8")
        self.lbl_size.pack(side="left", padx=15)

        self.lbl_time = ctk.CTkLabel(
            frame_metrics,
            text="Transcurrido: 00:00 | Restante: 00:00",
            text_color="#94a3b8",
        )
        self.lbl_time.pack(side="right", padx=5)

        self.btn_toggle_log = ctk.CTkButton(
            panel,
            text="▼ Ver Console Log en vivo",
            fg_color="transparent",
            text_color="#cbd5e1",
            command=self.toggle_log_visibility,
        )
        self.btn_toggle_log.pack(anchor="w", padx=10)

        self.txt_log = ctk.CTkTextbox(
            panel,
            height=110,
            fg_color="#0f172a",
            text_color="#38bdf8",
            font=("Consolas", 10),
        )
        self.txt_log.pack(fill="x", padx=10, pady=(0, 5))
        self.txt_log.configure(state="disabled")
        self.txt_log.pack_forget()

    def toggle_log_visibility(self):
        if self.txt_log.winfo_ismapped():
            self.txt_log.pack_forget()
            self.btn_toggle_log.configure(text="▼ Ver Console Log en vivo")
        else:
            self.txt_log.pack(fill="x", padx=10, pady=(0, 5))
            self.btn_toggle_log.configure(text="▲ Ocultar Console Log")

    # ==========================================
    # MÉTODOS THREAD-SAFE DE UI
    # ==========================================
    def actualizar_progreso_ui(self, datos):
        def _update():
            pct = datos.get("porcentaje", 0.0)
            speed = datos.get("speed_mbs", 0.0)
            proc_mb = datos.get("processed_mb", 0.0)
            tot_mb = datos.get("total_mb", 0.0)
            eta = datos.get("eta_seconds", 0)
            elapsed = datos.get("elapsed_seconds", 0)

            self.progress_bar.set(pct / 100.0)
            self.lbl_pct.configure(text=f"{pct:.1f}%")
            self.lbl_speed.configure(text=f"{speed:.1f} MB/s")

            if tot_mb > 1024:
                self.lbl_size.configure(text=f"{proc_mb/1024:.2f} GB / {tot_mb/1024:.2f} GB")
            else:
                self.lbl_size.configure(text=f"{proc_mb:.1f} MB / {tot_mb:.1f} MB")

            ela_m, ela_s = divmod(elapsed, 60)
            eta_m, eta_s = divmod(eta, 60)
            self.lbl_time.configure(text=f"Transcurrido: {ela_m:02d}:{ela_s:02d} | Restante:" f" {eta_m:02d}:{eta_s:02d}")

        self.controller.en_ui(_update)

    def agregar_log_ui(self, texto):
        def _update():
            self.txt_log.configure(state="normal")
            self.txt_log.insert("end", texto)
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")

        self.controller.en_ui(_update)

    def limpiar_log_ui(self):
        def _update():
            self.txt_log.configure(state="normal")
            self.txt_log.delete("1.0", "end")
            self.txt_log.configure(state="disabled")

        self.controller.en_ui(_update)

    def cambiar_estado_ui(self, texto, color="#38bdf8"):
        def _update():
            self.lbl_estado.configure(text=f"Estado: {texto}", text_color=color)

        self.controller.en_ui(_update)

    def bloquear_ui(self):
        self.is_running = True

        def _update():
            self.btn_cancel.configure(state="normal", fg_color="#e63946", hover_color="#c1121f")
            self.btn_sync.configure(state="disabled")
            self.btn_extract.configure(state="disabled")
            self.btn_inject.configure(state="disabled")
            self.btn_remux.configure(state="disabled")

        self.controller.en_ui(_update)

    def desbloquear_ui(self):
        def _update():
            self.is_running = False
            self.controller.terminar_trabajo()
            self.btn_cancel.configure(state="disabled", fg_color="gray")
            self.btn_sync.configure(state="normal")
            self.btn_extract.configure(state="normal")
            self.btn_inject.configure(state="normal")
            self.btn_remux.configure(state="normal")

        self.controller.en_ui(_update)

    def cancelar_operacion(self):
        if self.is_running:
            self.cambiar_estado_ui("Cancelando proceso activo...", "#e63946")
            self.engine.cancelar()

    def mostrar_info(self, titulo, mensaje):
        self.controller.en_ui(messagebox.showinfo, titulo, mensaje)

    def mostrar_error(self, titulo, mensaje):
        self.controller.en_ui(messagebox.showerror, titulo, mensaje)
