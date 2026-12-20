import os
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk

from core.file_utils import hay_espacio, reemplazar_original, verificar_integridad_disco
from core.mkv_tools import contar_pistas, leer_porcentaje, mkv_info, popen, verificar_salida
from core.plex_client import refrescar_biblioteca

PALABRAS_COMENTARIO = ("comment", "comentario", "commentary", "director")


class StorageOptimizerFrame(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color="transparent")
        self.controller = controller
        self.archivos_pool = []
        self.ruta_seleccionada = ""
        self.lote_config = {}
        self.botones_lista = {}
        self.reproductor_actual = None

        ctk.CTkLabel(
            self,
            text="📦 Optimizador Masivo de Almacenamiento (Gestión de Ingesta Manual en Lote)",
            font=("Arial", 22, "bold"),
            text_color="#3a86ff",
        ).pack(pady=15, padx=30, anchor="w")

        frame_top = ctk.CTkFrame(self, fg_color="#1e293b")
        frame_top.pack(fill="x", padx=30, pady=10)

        ctk.CTkButton(
            frame_top, text="📂 Cargar Lote de Películas", fg_color="#3a86ff", hover_color="#2563eb", command=self.cargar_lote_mkv
        ).pack(side="left", padx=15, pady=15)
        self.lbl_conteo = ctk.CTkLabel(
            frame_top, text="0 películas listas para configuración en el Pool", font=("Arial", 12, "italic"), text_color="#94a3b8"
        )
        self.lbl_conteo.pack(side="left", padx=15)

        self.paned_container = ctk.CTkFrame(self, fg_color="transparent")
        self.paned_container.pack(fill="both", expand=True, padx=30, pady=5)

        # LADO IZQUIERDO: Panel Maestro
        self.frame_izq = ctk.CTkFrame(self.paned_container, width=260, fg_color="#0f172a", border_color="#1e293b", border_width=1)
        self.frame_izq.pack(side="left", fill="y", padx=(0, 10))
        self.frame_izq.pack_propagate(False)

        ctk.CTkLabel(self.frame_izq, text="🎬 Selección de Cola", font=("Arial", 12, "bold"), text_color="#a2a9b4").pack(
            pady=8, anchor="w", padx=15
        )
        # Contenedor de cola con scroll vertical y horizontal.
        # CustomTkinter solo ofrece una orientación a la vez en CTkScrollableFrame;
        # por eso usamos un Canvas de Tkinter para permitir ver nombres largos completos.
        self.frame_scroll_cola = ctk.CTkFrame(self.frame_izq, fg_color="transparent")
        self.frame_scroll_cola.pack(fill="both", expand=True, padx=5, pady=5)
        self.frame_scroll_cola.grid_rowconfigure(0, weight=1)
        self.frame_scroll_cola.grid_columnconfigure(0, weight=1)

        self.canvas_peliculas = tk.Canvas(self.frame_scroll_cola, bg="#0f172a", highlightthickness=0)
        self.scrollbar_peliculas_y = ctk.CTkScrollbar(self.frame_scroll_cola, orientation="vertical", command=self.canvas_peliculas.yview)
        self.scrollbar_peliculas_x = ctk.CTkScrollbar(self.frame_scroll_cola, orientation="horizontal", command=self.canvas_peliculas.xview)

        self.scroll_peliculas = ctk.CTkFrame(self.canvas_peliculas, fg_color="transparent")
        self.scroll_peliculas_window = self.canvas_peliculas.create_window((0, 0), window=self.scroll_peliculas, anchor="nw")

        self.canvas_peliculas.configure(yscrollcommand=self.scrollbar_peliculas_y.set, xscrollcommand=self.scrollbar_peliculas_x.set)

        self.canvas_peliculas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar_peliculas_y.grid(row=0, column=1, sticky="ns")
        self.scrollbar_peliculas_x.grid(row=1, column=0, sticky="ew")

        self.scroll_peliculas.bind(
            "<Configure>", lambda event: self.canvas_peliculas.configure(scrollregion=self.canvas_peliculas.bbox("all"))
        )

        # LADO DERECHO: Panel Detalle
        self.frame_der = ctk.CTkFrame(self.paned_container, fg_color="transparent")
        self.frame_der.pack(side="right", fill="both", expand=True)

        self.lbl_matriz_titulo = ctk.CTkLabel(
            self.frame_der,
            text="📊 Matriz de Control de Flujos (Configura la película seleccionada a la izquierda):",
            font=("Arial", 13, "bold"),
            text_color="#a2a9b4",
        )
        self.lbl_matriz_titulo.pack(pady=(0, 5), anchor="w")

        self.scroll_matriz = ctk.CTkScrollableFrame(self.frame_der, height=180, fg_color="#0b0f17", border_color="#1e293b", border_width=1)
        self.scroll_matriz.pack(fill="x", pady=5)

        self.lbl_vacio = ctk.CTkLabel(
            self.scroll_matriz,
            text="Selecciona un archivo de la cola izquierda para mapear su bitstream...",
            text_color="#64748b",
            font=("Arial", 12, "italic"),
        )
        self.lbl_vacio.pack(pady=35)

        frame_btn = ctk.CTkFrame(self, fg_color="transparent")
        frame_btn.pack(fill="x", padx=30, pady=10)
        self.btn_run = ctk.CTkButton(
            frame_btn,
            text="⚡ Revisar y Procesar Lote (1 a la vez)",
            state="disabled",
            fg_color="#10b981",
            height=40,
            font=("Arial", 14, "bold"),
            command=self.lanzar_purga_lote,
        )
        self.btn_run.pack(side="left", fill="x", expand=True)
        self.btn_cancel = ctk.CTkButton(
            frame_btn,
            text="⛔ Cancelar",
            state="disabled",
            width=130,
            height=40,
            fg_color="#c1121f",
            hover_color="#8d0e17",
            command=self.cancelar,
        )
        self.btn_cancel.pack(side="left", padx=(10, 0))
        self.cancelado = False
        self.proceso_actual = None

        self.txt_log = ctk.CTkTextbox(self, height=160, fg_color="#0b0f17", text_color="#3a86ff", font=("Courier New", 12))
        self.txt_log.pack(fill="both", expand=True, padx=30, pady=(5, 15))

    # ------------------------------------------------------------------
    # Carga y análisis (hilo principal)
    # ------------------------------------------------------------------
    def cargar_lote_mkv(self):
        rutas = filedialog.askopenfilenames(filetypes=[("Video MKV", "*.mkv")])
        if not rutas:
            return

        self.archivos_pool = list(rutas)
        self.lote_config.clear()
        self.botones_lista.clear()
        self.ruta_seleccionada = ""
        self.detener_audio_inmediato()

        for widget in self.scroll_peliculas.winfo_children():
            widget.destroy()
        for widget in self.scroll_matriz.winfo_children():
            widget.destroy()

        self.lbl_conteo.configure(text=f"{len(self.archivos_pool)} películas en el Pool", text_color="#ffffff")
        self.btn_run.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.insert(
            "end",
            "--- COLA CARGADA. Por defecto se CONSERVAN todas las pistas (todos los idiomas). ---\n"
            "Marca 'Eliminar' solo en las pistas que quieras quitar.\n",
        )

        for idx, r in enumerate(self.archivos_pool):
            btn = ctk.CTkButton(
                self.scroll_peliculas,
                text=f"{idx+1}. {os.path.basename(r)}",
                anchor="w",
                width=900,
                fg_color="#1e293b",
                text_color="#ffffff",
                hover_color="#334155",
                height=32,
                command=lambda path=r: self.seleccionar_pelicula_detalle(path),
            )
            btn.pack(anchor="w", pady=2, padx=2)
            self.botones_lista[r] = btn

        self.seleccionar_pelicula_detalle(self.archivos_pool[0])

    def seleccionar_pelicula_detalle(self, ruta):
        self.ruta_seleccionada = ruta
        self.detener_audio_inmediato()
        for r_path, btn in self.botones_lista.items():
            sel = r_path == ruta
            btn.configure(fg_color="#3a86ff" if sel else "#1e293b", hover_color="#2563eb" if sel else "#334155")
        for widget in self.scroll_matriz.winfo_children():
            widget.destroy()
        if ruta not in self.lote_config:
            try:
                self.lote_config[ruta] = self.analizar_mkv(ruta)
            except Exception as e:
                self.txt_log.insert("end", f" ❌ Error de lectura en {os.path.basename(ruta)}: {e}\n")
                return
        self.renderizar_matriz_detalle(ruta)

    def analizar_mkv(self, ruta):
        """Lee las pistas de un MKV. Función pura: no toca widgets (segura en hilos)."""
        info = mkv_info(self.controller.mkvmerge_path, ruta)
        pistas = []
        audio_idx = 0
        for pista in info.get("tracks", []):
            if pista.get("type") != "audio":
                continue
            props = pista.get("properties", {})
            nombre = props.get("track_name", "")
            canales = props.get("audio_channels") or 0
            codec = pista.get("codec", "Desconocido")
            if canales == 2:
                codec_txt = f"{codec} (2.0)"
            elif canales == 1:
                codec_txt = f"{codec} (1.0)"
            elif canales > 2:
                codec_txt = f"{codec} ({canales-1}.1)"
            else:
                codec_txt = codec
            es_comentario = any(k in nombre.lower() for k in PALABRAS_COMENTARIO)
            pistas.append(
                {
                    "id": pista.get("id"),
                    "lang": props.get("language", "und").upper(),
                    "codec": codec_txt,
                    "name": nombre or "(sin nombre)",
                    "motivo": "Posible comentario: revísala" if es_comentario else "Se conserva",
                    "audio_idx": audio_idx,
                }
            )
            audio_idx += 1
        return {
            "info": info,
            "pistas": pistas,
            # Política del usuario: conservar todos los idiomas. Nada se marca por defecto.
            "eliminar": {p["id"]: False for p in pistas},
        }

    def renderizar_matriz_detalle(self, ruta):
        config = self.lote_config[ruta]
        frame_header = ctk.CTkFrame(self.scroll_matriz, fg_color="#111622")
        frame_header.pack(fill="x", pady=2)
        for texto, ancho in (("ID", 40), ("Idioma", 70), ("Códec", 160), ("Nombre / Nota", 260)):
            ctk.CTkLabel(frame_header, text=texto, width=ancho, anchor="w", font=("Arial", 11, "bold"), text_color="#a2a9b4").pack(
                side="left", padx=5
            )
        ctk.CTkLabel(frame_header, text="Acción", font=("Arial", 11, "bold"), text_color="#3a86ff").pack(side="right", padx=15)

        if not config["pistas"]:
            ctk.CTkLabel(self.scroll_matriz, text="Este contenedor no tiene pistas de audio.", text_color="red").pack(pady=20)
            return

        for i, p in enumerate(config["pistas"]):
            marcado = config["eliminar"][p["id"]]
            row = ctk.CTkFrame(self.scroll_matriz, fg_color="#1e293b" if i % 2 == 0 else "#131b26")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=str(p["id"]), width=40, font=("Arial", 12, "bold"), text_color="#10b981").pack(side="left", padx=5)
            ctk.CTkLabel(row, text=p["lang"], width=70, anchor="w", text_color="#ffffff").pack(side="left", padx=5)
            ctk.CTkLabel(row, text=p["codec"], width=160, anchor="w", text_color="#ffffff").pack(side="left", padx=5)
            lbl = ctk.CTkLabel(
                row, text=f"{p['name']}  ·  {p['motivo']}", width=260, anchor="w", text_color="#f97316" if marcado else "#ffffff"
            )
            lbl.pack(side="left", padx=5)
            ctk.CTkButton(
                row,
                text="🔊 Oír",
                width=60,
                font=("Arial", 11, "bold"),
                fg_color="#0f172a",
                hover_color="#3a86ff",
                command=lambda idx=p["audio_idx"]: self.reproducir_solo_audio(idx),
            ).pack(side="left", padx=5)
            var = ctk.BooleanVar(value=marcado)
            ctk.CTkCheckBox(
                row, text="Eliminar", variable=var, text_color="#c1121f", command=lambda pid=p["id"], v=var, l=lbl: self._marcar(pid, v, l)
            ).pack(side="right", padx=15)

    def _marcar(self, p_id, var, label):
        self.lote_config[self.ruta_seleccionada]["eliminar"][p_id] = bool(var.get())
        label.configure(text_color="#f97316" if var.get() else "#ffffff")

    # ------------------------------------------------------------------
    # Monitor de audio
    # ------------------------------------------------------------------
    def reproducir_solo_audio(self, audio_idx):
        self.detener_audio_inmediato()
        ffplay_path = self.controller.ffplay_path
        if not os.path.exists(ffplay_path):
            self.txt_log.insert("end", f" ❌ No se encontró ffplay.exe en tools ({ffplay_path})\n")
            return
        stream_spec = f"a:{audio_idx}"
        cmd = [
            ffplay_path,
            "-v",
            "error",
            "-vn",
            "-sn",
            "-autoexit",
            "-ss",
            "00:05:00",  # salta los logos iniciales
            "-x",
            "450",
            "-y",
            "250",
            "-af",
            "aformat=channel_layouts=stereo",
            "-showmode",
            "1",
            "-window_title",
            f"Bunker Monitor - Canal {audio_idx}",
            "-ast",
            stream_spec,
            self.ruta_seleccionada,
        ]
        try:
            # ffplay necesita su propia ventana, así que aquí no se usa CREATE_NO_WINDOW.
            self.reproductor_actual = subprocess.Popen(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace"
            )
        except Exception as e:
            self.txt_log.insert("end", f" 🔴 Falló el lanzamiento de ffplay: {e}\n")
            return
        self.txt_log.insert("end", f" 🔊 Reproduciendo [{stream_spec}] desde el minuto 5 (◄ / ► para moverte)...\n")
        self.txt_log.see("end")

        def despachar_logs(proc):
            for line in proc.stderr:
                if line.strip():
                    self.controller.log(f"   [ffplay]: {line.strip()}\n")

        threading.Thread(target=despachar_logs, args=(self.reproductor_actual,), daemon=True).start()

    def detener_audio_inmediato(self):
        if self.reproductor_actual and self.reproductor_actual.poll() is None:
            try:
                self.reproductor_actual.terminate()
                self.reproductor_actual.wait(timeout=1)
            except Exception:
                pass
        self.reproductor_actual = None

    def al_salir(self):
        self.detener_audio_inmediato()

    # ------------------------------------------------------------------
    # Lanzamiento con simulación previa
    # ------------------------------------------------------------------
    def lanzar_purga_lote(self):
        self.detener_audio_inmediato()

        # Asegura que todas las películas estén analizadas (también las que no abriste).
        errores = []
        for ruta in self.archivos_pool:
            if ruta not in self.lote_config:
                try:
                    self.lote_config[ruta] = self.analizar_mkv(ruta)
                except Exception as e:
                    errores.append(f"{os.path.basename(ruta)}: {e}")

        plan = []
        lineas = []
        for ruta in self.archivos_pool:
            cfg = self.lote_config.get(ruta)
            if not cfg:
                continue
            quitar = [p for p in cfg["pistas"] if cfg["eliminar"][p["id"]]]
            if not quitar:
                continue
            if len(quitar) == len(cfg["pistas"]):
                lineas.append(f"• {os.path.basename(ruta)}: SE SALTA (no se puede quitar el 100% del audio)")
                continue
            plan.append(ruta)
            detalle = ", ".join(f"#{p['id']} {p['lang']} {p['codec']}" for p in quitar)
            lineas.append(f"• {os.path.basename(ruta)}: quitar {detalle}")

        if errores:
            lineas.append("\nNo se pudieron leer:\n" + "\n".join(errores))
        if self.controller.modo_simulacion:
            self.txt_log.insert("end", "\n🧪 SIMULACIÓN DEL LOTE (no se modifica ningún archivo)\n")
            for ruta in self.archivos_pool:
                cfg = self.lote_config.get(ruta)
                if not cfg:
                    continue
                quedan = [p for p in cfg["pistas"] if not cfg["eliminar"][p["id"]]]
                self.txt_log.insert("end", f"• {os.path.basename(ruta)}: quedarían {len(quedan)} de {len(cfg['pistas'])} pistas de audio\n")
            self.txt_log.insert("end", "\n".join(lineas) + ("\n" if lineas else "") + "🏁 Simulación terminada.\n")
            self.txt_log.see("end")
            self.controller.escribir_log_archivo("[SIMULACIÓN Optimizador]\n" + "\n".join(lineas) + "\n")
            messagebox.showinfo(
                "Simulación",
                f"{len(plan)} película(s) se modificarían.\nEl detalle está en el registro de abajo.\n\nNo se tocó ningún archivo.",
            )
            return
        if not plan:
            messagebox.showinfo("Nada que hacer", "No marcaste ninguna pista para eliminar.\n\n" + "\n".join(lineas))
            return

        texto_plan = "\n".join(lineas[:25]) + (f"\n... y {len(lineas) - 25} más" if len(lineas) > 25 else "")
        if not messagebox.askyesno("Simulación del lote", f"Esto es lo que se hará:\n\n{texto_plan}\n\n¿Continuar?"):
            return

        stg_defecto = self.controller.cfg.get("paths", "staging_nvme_dir")
        usar_buffer = False
        if stg_defecto and os.path.isdir(stg_defecto):
            res = messagebox.Message(
                title="Estrategia Masiva I/O",
                message=f"¿Usar el búfer NVMe ({stg_defecto})?\n\n"
                "[Sí] - Copiar al NVMe y procesar allí [recomendado para HDD]\n"
                "[No] - Procesar junto al archivo original\n[Cancelar] - Abortar.",
                icon=messagebox.QUESTION,
                type=messagebox.YESNOCANCEL,
            ).show()
            if res == "cancel":
                return
            usar_buffer = res == "yes"

        if not self.controller.iniciar_trabajo("Optimizador de Audio"):
            return
        self.cancelado = False
        self.btn_run.configure(state="disabled")
        self.btn_cancel.configure(state="normal")
        threading.Thread(target=self._worker_secuencial_lote, args=(plan, usar_buffer, stg_defecto), daemon=True).start()

    def cancelar(self):
        self.cancelado = True
        self.btn_cancel.configure(state="disabled")
        self.controller.log("\n ⛔ Cancelación solicitada...\n")
        p = self.proceso_actual
        if p and p.poll() is None:
            try:
                p.kill()
            except Exception:
                pass

    def al_terminar_trabajo(self):
        self.btn_cancel.configure(state="disabled")

    # ------------------------------------------------------------------
    # Worker (hilo secundario)
    # ------------------------------------------------------------------
    def _worker_secuencial_lote(self, plan, usar_buffer, stg):
        log = self.controller.log
        exitos = 0
        carpetas_ok = set()
        try:
            for idx, pelicula in enumerate(plan, 1):
                if self.cancelado:
                    break
                if not verificar_integridad_disco(pelicula):
                    self.controller.msg_queue.put(
                        {
                            "tipo": "error_box",
                            "titulo": "Unidad Desconectada",
                            "texto": f"Se perdió la conexión con: {os.path.basename(pelicula)}",
                        }
                    )
                    break
                log(f"\n==================================================\n[{idx}/{len(plan)}] {os.path.basename(pelicula)}\n")
                try:
                    if self._procesar(pelicula, usar_buffer, stg):
                        exitos += 1
                        carpetas_ok.add(os.path.dirname(pelicula))
                except Exception as e:
                    log(f" 🔴 Error inesperado: {e}. El original no se tocó.\n")

            if exitos:
                for carpeta in sorted(carpetas_ok) if self.controller.cfg.get("plex", "refrescar_solo_carpeta") else [None]:
                    refrescar_biblioteca(self.controller.cfg, carpeta, log)
        finally:
            log(f"\n🏁 LOTE FINALIZADO. {exitos} de {len(plan)} optimizados." + (" (cancelado)" if self.cancelado else "") + "\n")
            self.controller.msg_queue.put({"tipo": "desbloquear_boton"})

    def _procesar(self, pelicula, usar_buffer, stg):
        log = self.controller.log
        cfg = self.lote_config[pelicula]
        nombre = os.path.basename(pelicula)
        tam = os.path.getsize(pelicula)
        conservar = [str(p["id"]) for p in cfg["pistas"] if not cfg["eliminar"][p["id"]]]

        local_mkv = pelicula
        copia = None
        carpeta_trabajo = os.path.dirname(pelicula)
        if usar_buffer:
            if hay_espacio(stg, tam * 2):
                copia = os.path.join(stg, f"bms_stage_{nombre}")
                carpeta_trabajo = stg
            else:
                log(" ⚠️ Sin espacio en el NVMe (se necesita ~2×). Procesando junto al original...\n")
        if not copia and not hay_espacio(carpeta_trabajo, tam):
            log(" ❌ No hay espacio para el archivo nuevo. Película saltada.\n")
            return False
        salida = os.path.join(carpeta_trabajo, f"bms_purged_{nombre}")

        try:
            if copia:
                log(" ➔ Copiando al buffer NVMe...\n")
                self.controller.copiar_con_progreso_interno(pelicula, copia, "LOTE OPT-AUDIO", cancelado=lambda: self.cancelado)
                local_mkv = copia

            # Subtítulos, capítulos y adjuntos se conservan todos.
            cmd = [self.controller.mkvmerge_path, "--gui-mode", "-o", salida, "--audio-tracks", ",".join(conservar), local_mkv]
            log(" ➔ [mkvmerge] Quitando las pistas marcadas...\n")
            p = popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
            self.proceso_actual = p
            for line in p.stdout:
                pct = leer_porcentaje(line)
                if pct is not None:
                    self.controller.log_inline(f"   ➔ Progreso: {int(pct)}%")
            p.wait()
            self.proceso_actual = None
            log("\n")
            if self.cancelado:
                log(" ⛔ Cancelado. El original no se tocó.\n")
                return False
            if p.returncode not in (0, 1):
                log(f" ❌ mkvmerge falló (código {p.returncode}). El original no se tocó.\n")
                return False

            orig = contar_pistas(cfg["info"])
            esperado = {"video": orig["video"], "audio": len(conservar), "subtitles": orig["subtitles"]}
            ok, motivo = verificar_salida(self.controller.mkvmerge_path, cfg["info"], salida, esperado)
            if not ok:
                log(f" ❌ Verificación falló: {motivo} El original no se tocó.\n")
                return False

            ok, msg, _final = reemplazar_original(
                pelicula,
                salida,
                conservar_originales=bool(self.controller.cfg.get("seguridad", "conservar_originales")),
                log=log,
                log_inline=self.controller.log_inline,
            )
            if not ok:
                log(f" ❌ {msg}\n")
                return False
            log(f" ✔ COMPLETADO: {nombre}\n")
            return True
        finally:
            for r in (copia, salida):
                if r and os.path.exists(r):
                    try:
                        os.remove(r)
                    except OSError:
                        pass
