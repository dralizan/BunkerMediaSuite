import os
import json
import re
import subprocess
import threading
import unicodedata
import csv
import time

import customtkinter as ctk
from tkinter import filedialog, messagebox

from core import tmdb_client
from core.file_utils import ruta_unica, sanear_nombre_archivo
from core.mkv_tools import perfil_dolby_vision


class FileBotKillerFrame(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color="transparent")
        self.controller = controller
        self.lista_archivos = []
        self.modo_contenido = ctk.StringVar(value="Películas")

        ctk.CTkLabel(
            self, text="🤖 FileBot Killer - API TMDB Scanner & ADN Extractor", font=("Arial", 22, "bold"), text_color="#c1121f"
        ).pack(pady=20, padx=30, anchor="w")

        panel = ctk.CTkFrame(self, fg_color="#1e293b")
        panel.pack(fill="x", padx=30, pady=10)
        panel.columnconfigure((0, 1), weight=1, uniform="equal")

        # Entrada 1: Archivos Sueltos
        f_izq = ctk.CTkFrame(panel, fg_color="transparent")
        f_izq.grid(row=0, column=0, padx=15, pady=15, sticky="nsew")
        ctk.CTkButton(
            f_izq, text="📂 Seleccionar Archivos MKV", fg_color="#1f538d", hover_color="#14375e", command=self.cargar_archivos
        ).pack(fill="x")
        self.lbl_archivos = ctk.CTkLabel(f_izq, text="0 archivos en cola", text_color="gray")
        self.lbl_archivos.pack(pady=5)

        # Entrada 2: Carpetas en Lote
        f_der = ctk.CTkFrame(panel, fg_color="transparent")
        f_der.grid(row=0, column=1, padx=15, pady=15, sticky="nsew")
        ctk.CTkButton(
            f_der, text="📁 Seleccionar Carpeta Completa", fg_color="#A66C00", hover_color="#784e00", command=self.cargar_carpeta
        ).pack(fill="x")
        self.lbl_carpeta = ctk.CTkLabel(f_der, text="Ninguna carpeta en lote", text_color="gray")
        self.lbl_carpeta.pack(pady=5)

        frame_modo = ctk.CTkFrame(self, fg_color="#0f172a")
        frame_modo.pack(fill="x", padx=30, pady=(0, 8))

        ctk.CTkLabel(frame_modo, text="Tipo de contenido:", font=("Arial", 12, "bold"), text_color="#94a3b8").pack(
            side="left", padx=(15, 8), pady=10
        )

        self.combo_modo = ctk.CTkOptionMenu(
            frame_modo, values=["Películas", "Series"], variable=self.modo_contenido, command=self._cambiar_modo_contenido, width=160
        )
        self.combo_modo.pack(side="left", padx=8, pady=10)

        self.lbl_modo_hint = ctk.CTkLabel(
            frame_modo,
            text="Películas: usa TMDB Movie y año desde el nombre del archivo.",
            text_color="#64748b",
            font=("Arial", 11, "italic"),
        )
        self.lbl_modo_hint.pack(side="left", padx=12, pady=10)

        self.btn_run = ctk.CTkButton(
            self,
            text="🔍 Analizar ADN y Consultar TMDB",
            state="disabled",
            fg_color="#2b7336",
            hover_color="#1e5325",
            height=40,
            font=("Arial", 13, "bold"),
            command=self.lanzar_escaneo,
        )
        self.btn_run.pack(fill="x", padx=30, pady=5)

        self.btn_manual = ctk.CTkButton(
            self,
            text="✏️ Búsqueda manual / Corregir coincidencia TMDB",
            state="disabled",
            fg_color="#7b2cbf",
            hover_color="#5a189a",
            height=36,
            font=("Arial", 13, "bold"),
            command=self.abrir_busqueda_manual,
        )
        self.btn_manual.pack(fill="x", padx=30, pady=5)

        self.txt_log = ctk.CTkTextbox(self, height=350, font=("Courier New", 12), fg_color="#0b0f17", text_color="#3a86ff")
        self.txt_log.pack(fill="both", expand=True, padx=30, pady=10)

        self.btn_rename = ctk.CTkButton(
            self,
            text="🚀 Aplicar Cambios Físicos Estructurales en Disco",
            state="disabled",
            fg_color="#10b981",
            hover_color="#059669",
            height=40,
            font=("Arial", 14, "bold"),
            command=self.ejecutar_renombrado,
        )
        self.btn_rename.pack(fill="x", padx=30, pady=(15, 5))

        self.btn_undo = ctk.CTkButton(
            self,
            text="↩️ Deshacer último renombrado",
            fg_color="#475569",
            hover_color="#334155",
            height=32,
            command=self.deshacer_ultimo_renombrado,
        )
        self.btn_undo.pack(fill="x", padx=30, pady=(0, 15))
        self.logs_renombrado_dir = os.path.join(controller.base_dir, "logs", "renombrados")

    def _modo_series(self):
        return str(self.modo_contenido.get()).strip().lower().startswith("series")

    def _cambiar_modo_contenido(self, *_):
        self.lista_archivos = []
        self.btn_run.configure(state="disabled")
        self.btn_manual.configure(state="disabled")
        self.btn_rename.configure(state="disabled")
        self.lbl_archivos.configure(text="0 archivos en cola", text_color="gray")
        self.lbl_carpeta.configure(text="Ninguna carpeta en lote", text_color="gray")
        self.txt_log.delete("1.0", "end")

        if self._modo_series():
            self.lbl_modo_hint.configure(text="Series: selecciona carpeta raíz o episodios; usa TMDB TV y detecta SxxExx/Episode 01.")
            self.txt_log.insert(
                "end",
                "Modo SERIES activo.\n"
                "Recomendado: selecciona la carpeta raíz de la serie, por ejemplo: Breaking Bad (2008).\n"
                "El sistema buscará MKV en subcarpetas como S01, Season 01, Temporada 1, etc.\n",
            )
        else:
            self.lbl_modo_hint.configure(text="Películas: usa TMDB Movie y año desde el nombre del archivo.")
            self.txt_log.insert("end", "Modo PELÍCULAS activo.\n")

    def _crear_item_archivo(self, ruta):
        return {
            "ruta": ruta,
            "original": os.path.basename(ruta),
            "nuevo": "",
            "estado": "Espera",
            "tipo_contenido": "serie" if self._modo_series() else "pelicula",
        }

    def _asignar_archivos_cargados(self, rutas, origen="archivos"):
        self.lista_archivos = []
        self.txt_log.delete("1.0", "end")
        self.btn_rename.configure(state="disabled")
        self.btn_manual.configure(state="disabled")

        for r in rutas:
            self.lista_archivos.append(self._crear_item_archivo(r))

        modo_txt = "SERIES" if self._modo_series() else "PELÍCULAS"
        self.txt_log.insert("end", f"--- COLA CARGADA EN MODO {modo_txt} DESDE {origen.upper()} ---\n")

        try:
            base_comun = os.path.commonpath(rutas) if len(rutas) > 1 else ""
        except Exception:
            base_comun = ""

        for item in self.lista_archivos[:200]:
            ruta = item["ruta"]
            if base_comun:
                try:
                    mostrar = os.path.relpath(ruta, base_comun)
                except Exception:
                    mostrar = os.path.basename(ruta)
            else:
                mostrar = os.path.basename(ruta)
            self.txt_log.insert("end", f"• En cola: {mostrar}\n")

        if len(self.lista_archivos) > 200:
            self.txt_log.insert(
                "end", f"... y {len(self.lista_archivos) - 200} archivos más. No hace falta tapizar el log como recibo del súper.\n"
            )

        self.btn_run.configure(state="normal" if self.lista_archivos else "disabled")

    def cargar_archivos(self):
        rutas = filedialog.askopenfilenames(filetypes=[("Archivos MKV", "*.mkv")])
        if rutas:
            self.lbl_archivos.configure(text=f"{len(rutas)} mkv cargados", text_color="white")
            self.lbl_carpeta.configure(text="Inactivo", text_color="gray")
            self._asignar_archivos_cargados(list(rutas), origen="archivos")

    def cargar_carpeta(self):
        r = filedialog.askdirectory()
        if not r:
            return

        self.lbl_carpeta.configure(text=os.path.basename(r), text_color="white")
        self.lbl_archivos.configure(text="Inactivo", text_color="gray")

        try:
            if self._modo_series():
                mkvs = []
                for root, _, files in os.walk(r):
                    for f in files:
                        if f.lower().endswith(".mkv"):
                            mkvs.append(os.path.join(root, f))
                mkvs = sorted(mkvs, key=lambda x: x.lower())
            else:
                mkvs = [os.path.join(r, f) for f in os.listdir(r) if f.lower().endswith(".mkv")]
                mkvs = sorted(mkvs, key=lambda x: x.lower())

            if not mkvs:
                self.lista_archivos = []
                self.btn_run.configure(state="disabled")
                self.btn_manual.configure(state="disabled")
                self.btn_rename.configure(state="disabled")
                self.txt_log.delete("1.0", "end")
                self.txt_log.insert("end", "❌ No se encontraron archivos .mkv en la carpeta.\n")
                return

            self._asignar_archivos_cargados(mkvs, origen="carpeta")
        except Exception as e:
            messagebox.showerror("Error I/O", str(e))

    def lanzar_escaneo(self):
        token = self.controller.cfg.get("api_keys", "tmdb_token")
        if not token:
            messagebox.showerror("Falta Credencial", "Por favor ingresa tu Token de TMDB en Configuración Global.")
            return
        if not self.controller.iniciar_trabajo("FileBot Killer"):
            return
        self.btn_run.configure(state="disabled")
        worker = self._worker_tmdb_series if self._modo_series() else self._worker_tmdb
        threading.Thread(target=self._worker_seguro, args=(worker, token), daemon=True).start()

    def _worker_seguro(self, worker, token):
        """Garantiza que el botón y el candado se liberen aunque el worker falle."""
        try:
            worker(token)
        except Exception as e:
            self.controller.log(f"\n🔴 Error inesperado en el análisis: {e}\n")
            self.controller.msg_queue.put({"tipo": "desbloquear_boton"})

    def _parsear_fps_numero(self, valor):
        """Convierte valores de FPS como 60, 59.94, 60000/1001 o 60/1 a float."""
        if valor is None:
            return None
        try:
            txt = str(valor).strip()
            if not txt or txt in ["0/0", "N/A"]:
                return None
            if "/" in txt:
                num, den = txt.split("/", 1)
                num = float(num)
                den = float(den)
                if den == 0:
                    return None
                return num / den
            return float(txt)
        except Exception:
            return None

    def _fps_numero_a_tag(self, fps_num):
        """Normaliza FPS real a etiqueta de nombre."""
        if fps_num is None:
            return ""

        # Tolerancias amplias para 59.94, 60.00, 60/1, 60000/1001, etc.
        if 117.0 <= fps_num <= 121.0:
            return " 120 fps"
        if 57.0 <= fps_num <= 61.0:
            return " 60 fps"
        if 47.0 <= fps_num <= 49.5:
            return " 48 fps"

        return ""

    def _parsear_fps_tag(self, props):
        """
        Convierte el FPS técnico que entrega mkvmerge a una etiqueta legible.
        mkvmerge puede devolver valores como:
        - frame_rate: "60", "59.940", "60000/1001"
        - default_duration: nanosegundos por frame, por ejemplo 16683333
        """
        fps_num = self._parsear_fps_numero(props.get("frame_rate"))

        if fps_num is None and props.get("default_duration"):
            try:
                # default_duration suele estar en nanosegundos por frame.
                dur_txt = str(props.get("default_duration")).strip()
                dur_num = float(re.sub(r"[^\d.]", "", dur_txt))
                if dur_num > 0:
                    fps_num = 1000000000 / dur_num
            except Exception:
                fps_num = None

        return self._fps_numero_a_tag(fps_num)

    def _detectar_fps_ffprobe(self, ruta):
        """
        Fallback para FPS cuando mkvmerge no lo expone bien.
        ffprobe suele reportar avg_frame_rate o r_frame_rate como fracción: 60000/1001.
        """
        ffprobe_path = getattr(self.controller, "ffprobe_path", "")
        if not ffprobe_path or not os.path.exists(ffprobe_path):
            return ""

        try:
            res = subprocess.run(
                [
                    ffprobe_path,
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=avg_frame_rate,r_frame_rate",
                    "-of",
                    "json",
                    ruta,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
            data = json.loads(res.stdout)
            streams = data.get("streams", [])
            if not streams:
                return ""

            stream = streams[0]
            for key in ["avg_frame_rate", "r_frame_rate"]:
                fps_num = self._parsear_fps_numero(stream.get(key))
                tag = self._fps_numero_a_tag(fps_num)
                if tag:
                    return tag
        except Exception as e:
            self.controller.msg_queue.put({"tipo": "log", "texto": f"   ⚠️ ffprobe no pudo leer FPS: {str(e)}\n"})

        return ""

    def _detectar_codec_video(self, track):
        codec_raw = " ".join(
            [
                str(track.get("codec", "")),
                str(track.get("properties", {}).get("codec_id", "")),
                str(track.get("properties", {}).get("codec_private_data", "")),
            ]
        ).lower()

        if any(x in codec_raw for x in ["hevc", "h.265", "h265", "x265", "v_mpegh/iso/hevc"]):
            return "x265"
        if any(x in codec_raw for x in ["avc", "h.264", "h264", "x264", "v_mpeg4/iso/avc"]):
            return "x264"
        if "av1" in codec_raw:
            return "AV1"
        if "vp9" in codec_raw:
            return "VP9"
        return ""

    def _normalizar_canales_audio(self, props):
        channels = props.get("audio_channels")
        try:
            channels = int(channels)
        except Exception:
            channels = 0

        if channels == 8:
            return " 7.1"
        if channels == 6:
            return " 5.1"
        if channels == 2:
            return " 2.0"
        if channels == 1:
            return " 1.0"
        return ""

    def _detectar_audio_tag(self, track):
        props = track.get("properties", {})
        audio_text = " ".join(
            [
                str(track.get("codec", "")),
                str(props.get("codec_id", "")),
                str(props.get("track_name", "")),
            ]
        ).lower()

        ch_suffix = self._normalizar_canales_audio(props)

        is_atmos = any(x in audio_text for x in ["atmos", "joc", "joint object coding", "dolby truehd with dolby atmos"])

        if any(x in audio_text for x in ["truehd", "a_truehd", "mlp fba"]):
            return f"TrueHD Atmos{ch_suffix}" if is_atmos else f"TrueHD{ch_suffix}"

        if any(x in audio_text for x in ["dts:x", "dtsx", "dts x"]):
            return f"DTS-X{ch_suffix}"

        if "dts" in audio_text and any(x in audio_text for x in ["ma", "master audio", "dts-hd ma", "dts_hd_ma"]):
            return f"DTS-HD MA{ch_suffix}"

        if "dts" in audio_text and any(x in audio_text for x in ["hra", "high resolution"]):
            return f"DTS-HD HRA{ch_suffix}"

        if "dts" in audio_text:
            return f"DTS{ch_suffix}"

        if any(x in audio_text for x in ["e-ac-3", "eac3", "a_eac3", "dolby digital plus", "dd+"]):
            return f"Dolby Digital Plus Atmos{ch_suffix}" if is_atmos else f"Dolby Digital Plus{ch_suffix}"

        if any(x in audio_text for x in ["ac-3", "ac3", "a_ac3", "dolby digital"]):
            return f"Dolby Digital{ch_suffix}"

        if "flac" in audio_text:
            return f"FLAC{ch_suffix}"

        if any(x in audio_text for x in ["pcm", "lpcm"]):
            return f"PCM{ch_suffix}"

        if "aac" in audio_text:
            return f"AAC{ch_suffix}"

        if "opus" in audio_text:
            return f"Opus{ch_suffix}"

        if "mp3" in audio_text or "mpeg audio" in audio_text:
            return f"MP3{ch_suffix}"

        return ""

    def _detectar_dolby_vision_ffprobe(self, ruta):
        """Perfil DV con la misma detección que el módulo Dolby Vision (todas las pistas de video)."""
        try:
            return perfil_dolby_vision(getattr(self.controller, "ffprobe_path", ""), ruta) or ""
        except Exception as e:
            self.controller.msg_queue.put({"tipo": "log", "texto": f"   ⚠️ ffprobe no pudo leer Dolby Vision: {str(e)}\n"})
            return ""

    def _normalizar_unicode_basico(self, texto):
        return tmdb_client.normalizar_unicode_basico(texto)

    def _normalizar_para_comparar(self, texto):
        return tmdb_client.normalizar_para_comparar(texto)

    def _limpiar_query_tmdb(self, nombre_base, ano=""):
        """Consulta limpia para TMDB (lógica compartida en core/tmdb_client.py)."""
        return tmdb_client.limpiar_query(nombre_base, ano)

    def _calcular_score_tmdb(self, movie, query_limpia, ano_detectado=""):
        """Puntúa resultados TMDB (lógica compartida en core/tmdb_client.py)."""
        return tmdb_client.calcular_score(movie, query_limpia, ano_detectado)

    def _elegir_mejor_resultado_tmdb(self, movies, query_limpia, ano_detectado=""):
        evaluados = []
        for m in movies:
            score, razon = self._calcular_score_tmdb(m, query_limpia, ano_detectado)
            evaluados.append((score, razon, m))
        evaluados.sort(key=lambda x: x[0], reverse=True)
        return evaluados

    def _sanear_titulo_archivo(self, titulo):
        return sanear_nombre_archivo(titulo)

    def _guardar_adn_item(self, item, resolution_tag, ediciones_str, is_3d_str, v_codec, fps_str, hdr_str, audio_str):
        item["adn"] = {
            "resolution_tag": resolution_tag,
            "ediciones_str": ediciones_str,
            "is_3d_str": is_3d_str,
            "v_codec": v_codec,
            "fps_str": fps_str,
            "hdr_str": hdr_str,
            "audio_str": audio_str,
        }

    def _construir_nombre_desde_tmdb(self, item, movie):
        adn = item.get("adn", {})
        titulo = self._sanear_titulo_archivo(movie.get("title") or movie.get("original_title") or "Titulo desconocido")
        release_year = (movie.get("release_date") or "0000").split("-")[0]
        base = f"{titulo} ({release_year})" if release_year and release_year != "0000" else titulo

        v_codec = adn.get("v_codec", "")
        v_codec_part = f" {v_codec}" if v_codec else ""
        nuevo = (
            f"{base} {adn.get('resolution_tag', 'SD')}"
            f"{adn.get('ediciones_str', '')}"
            f"{adn.get('is_3d_str', '')}"
            f"{v_codec_part}"
            f"{adn.get('fps_str', '')}"
            f"{adn.get('hdr_str', ' SDR')}"
            f"{adn.get('audio_str', '')}.mkv"
        )
        return re.sub(r"\s+", " ", nuevo).strip()

    def abrir_busqueda_manual(self):
        """Ventana para corregir coincidencias TMDB por búsqueda o ID directo."""
        if self._modo_series():
            self.abrir_busqueda_manual_series()
            return
        token = self.controller.cfg.get("api_keys", "tmdb_token")
        if not token:
            messagebox.showerror("Falta Credencial", "Configura tu Token de TMDB antes de usar búsqueda manual.")
            return
        if not self.lista_archivos:
            messagebox.showerror("Sin archivos", "Primero carga y analiza al menos un archivo MKV.")
            return

        import requests

        headers = {"accept": "application/json", "Authorization": f"Bearer {token}"}
        top = ctk.CTkToplevel(self)
        top.title("Corrección manual TMDB")
        top.geometry("820x620")
        top.grab_set()

        ctk.CTkLabel(top, text="✏️ Corrección manual de coincidencia TMDB", font=("Arial", 18, "bold")).pack(pady=15)

        opciones = [f"{i+1}. {it['original']}  [{it.get('estado', 'Espera')}]" for i, it in enumerate(self.lista_archivos)]
        seleccion = ctk.StringVar(value=opciones[0])
        combo = ctk.CTkOptionMenu(top, values=opciones, variable=seleccion)
        combo.pack(fill="x", padx=25, pady=5)

        frame_form = ctk.CTkFrame(top, fg_color="transparent")
        frame_form.pack(fill="x", padx=25, pady=10)
        frame_form.columnconfigure(1, weight=1)

        ctk.CTkLabel(frame_form, text="Buscar título:").grid(row=0, column=0, sticky="w", padx=5, pady=5)
        ent_query = ctk.CTkEntry(frame_form)
        ent_query.grid(row=0, column=1, sticky="ew", padx=5, pady=5)

        ctk.CTkLabel(frame_form, text="Año:").grid(row=1, column=0, sticky="w", padx=5, pady=5)
        ent_year = ctk.CTkEntry(frame_form, width=120)
        ent_year.grid(row=1, column=1, sticky="w", padx=5, pady=5)

        ctk.CTkLabel(frame_form, text="TMDB ID directo:").grid(row=2, column=0, sticky="w", padx=5, pady=5)
        ent_id = ctk.CTkEntry(frame_form, width=160)
        ent_id.grid(row=2, column=1, sticky="w", padx=5, pady=5)

        resultados_frame = ctk.CTkScrollableFrame(top, height=310)
        resultados_frame.pack(fill="both", expand=True, padx=25, pady=10)

        def item_actual():
            idx = opciones.index(seleccion.get())
            return self.lista_archivos[idx]

        def cargar_datos_item(*_):
            it = item_actual()
            ano = it.get("ano_detectado") or (
                re.search(r"(\b(19|20)\d{2}\b)", it["original"]).group(0) if re.search(r"(\b(19|20)\d{2}\b)", it["original"]) else ""
            )
            query = it.get("query_limpia") or self._limpiar_query_tmdb(it["original"], ano)
            ent_query.delete(0, "end")
            ent_query.insert(0, query)
            ent_year.delete(0, "end")
            ent_year.insert(0, ano)
            ent_id.delete(0, "end")

        def limpiar_resultados():
            for w in resultados_frame.winfo_children():
                w.destroy()

        def aplicar_movie(movie):
            it = item_actual()
            if not it.get("adn"):
                messagebox.showerror(
                    "Falta ADN técnico", "Primero ejecuta el análisis automático para extraer resolución, audio, HDR y FPS."
                )
                return
            it["nuevo"] = self._construir_nombre_desde_tmdb(it, movie)
            it["estado"] = "Listo"
            self.txt_log.insert("end", f"   ✅ Corrección manual aplicada: {it['nuevo']}\n")
            self.txt_log.see("end")
            self.btn_rename.configure(state="normal")
            top.destroy()

        def pintar_resultados(movies):
            limpiar_resultados()
            if not movies:
                ctk.CTkLabel(resultados_frame, text="Sin resultados.", text_color="orange").pack(anchor="w", pady=8)
                return
            ano = ent_year.get().strip()
            evaluados = self._elegir_mejor_resultado_tmdb(movies, ent_query.get().strip(), ano)
            for score, razon, m in evaluados[:10]:
                titulo = m.get("title") or m.get("original_title") or "Sin título"
                release = m.get("release_date") or "0000"
                tmdb_id = m.get("id", "")
                label = f"{titulo} ({release[:4]})  |  ID: {tmdb_id}  |  score: {score}  |  {razon}"
                ctk.CTkButton(
                    resultados_frame,
                    text=label,
                    anchor="w",
                    fg_color="#1f538d",
                    hover_color="#14375e",
                    command=lambda movie=m: aplicar_movie(movie),
                ).pack(fill="x", padx=5, pady=4)

        def buscar_manual():
            q = ent_query.get().strip()
            if not q:
                messagebox.showerror("Consulta vacía", "Escribe un título para buscar.")
                return
            params = {"query": q, "language": "en-US", "page": 1}
            if ent_year.get().strip():
                params["year"] = ent_year.get().strip()
            try:
                res = requests.get("https://api.themoviedb.org/3/search/movie", headers=headers, params=params, timeout=8)
                res.raise_for_status()
                pintar_resultados(res.json().get("results", []))
            except Exception as e:
                messagebox.showerror("Error TMDB", str(e))

        def buscar_por_id():
            tmdb_id = ent_id.get().strip()
            if not tmdb_id.isdigit():
                messagebox.showerror("ID inválido", "El TMDB ID debe ser numérico.")
                return
            try:
                res = requests.get(
                    f"https://api.themoviedb.org/3/movie/{tmdb_id}", headers=headers, params={"language": "en-US"}, timeout=8
                )
                res.raise_for_status()
                aplicar_movie(res.json())
            except Exception as e:
                messagebox.showerror("Error TMDB ID", str(e))

        frame_btn = ctk.CTkFrame(top, fg_color="transparent")
        frame_btn.pack(fill="x", padx=25, pady=8)
        ctk.CTkButton(frame_btn, text="🔍 Buscar", command=buscar_manual).pack(side="left", padx=5)
        ctk.CTkButton(frame_btn, text="🎯 Usar TMDB ID directo", command=buscar_por_id, fg_color="#10b981").pack(side="left", padx=5)
        ctk.CTkButton(frame_btn, text="Cerrar", command=top.destroy, fg_color="#444444").pack(side="right", padx=5)

        seleccion.trace_add("write", cargar_datos_item)
        cargar_datos_item()

    def _es_carpeta_temporada(self, nombre):
        nombre_norm = self._normalizar_para_comparar(nombre)
        patrones = [
            r"^s\s*0*\d{1,2}$",
            r"^season\s*0*\d{1,2}$",
            r"^temporada\s*0*\d{1,2}$",
            r"^temp\s*0*\d{1,2}$",
            r"^t\s*0*\d{1,2}$",
        ]
        return any(re.search(p, nombre_norm, flags=re.IGNORECASE) for p in patrones)

    def _limpiar_nombre_serie_desde_carpeta(self, nombre_carpeta):
        texto = self._normalizar_unicode_basico(nombre_carpeta or "")
        texto = re.sub(r"\((19|20)\d{2}\)", " ", texto)
        texto = re.sub(r"\b(19|20)\d{2}\b", " ", texto)
        texto = re.sub(r"[\[\]{}()]", " ", texto)
        basura = [
            r"\bcomplete\b",
            r"\bcompleta\b",
            r"\btemporada\b",
            r"\bseason\b",
            r"\b1080p\b",
            r"\b2160p\b",
            r"\b720p\b",
            r"\b4k\b",
            r"\bweb[-\s]?dl\b",
            r"\bblu[-\s]?ray\b",
            r"\bbdrip\b",
            r"\bremux\b",
            r"\bx264\b",
            r"\bx265\b",
            r"\bhevc\b",
            r"\bavc\b",
        ]
        for p in basura:
            texto = re.sub(p, " ", texto, flags=re.IGNORECASE)
        texto = re.sub(r"[._-]+", " ", texto)
        texto = re.sub(r"\s+", " ", texto).strip()
        return texto

    def _extraer_temporada_episodio(self, ruta):
        base = os.path.splitext(os.path.basename(ruta))[0]
        base_norm = self._normalizar_unicode_basico(base)
        base_cmp = self._normalizar_para_comparar(base_norm)

        temporada = None
        episodio = None

        patrones_completos = [
            r"\bs\s*0*(\d{1,2})\s*e\s*0*(\d{1,3})\b",
            r"\bt\s*0*(\d{1,2})\s*e\s*0*(\d{1,3})\b",
            r"\b0*(\d{1,2})\s*x\s*0*(\d{1,3})\b",
            r"\bseason\s*0*(\d{1,2})\s*episode\s*0*(\d{1,3})\b",
            r"\btemporada\s*0*(\d{1,2})\s*episodio\s*0*(\d{1,3})\b",
        ]

        for patron in patrones_completos:
            m = re.search(patron, base_cmp, flags=re.IGNORECASE)
            if m:
                temporada = int(m.group(1))
                episodio = int(m.group(2))
                return temporada, episodio, "archivo"

        partes = os.path.normpath(ruta).split(os.sep)
        for carpeta in reversed(partes[:-1]):
            carpeta_cmp = self._normalizar_para_comparar(carpeta)
            for patron in [
                r"\bs\s*0*(\d{1,2})\b",
                r"\bseason\s*0*(\d{1,2})\b",
                r"\btemporada\s*0*(\d{1,2})\b",
                r"\btemp\s*0*(\d{1,2})\b",
                r"\bt\s*0*(\d{1,2})\b",
            ]:
                m = re.search(patron, carpeta_cmp, flags=re.IGNORECASE)
                if m:
                    temporada = int(m.group(1))
                    break
            if temporada is not None:
                break

        patrones_ep = [
            r"\bepisode\s*0*(\d{1,3})\b",
            r"\bepisodio\s*0*(\d{1,3})\b",
            r"\bcapitulo\s*0*(\d{1,3})\b",
            r"\be\s*0*(\d{1,3})\b",
            r"^\s*0*(\d{1,3})\s*(?:$|[-._\s])",
        ]
        for patron in patrones_ep:
            m = re.search(patron, base_cmp, flags=re.IGNORECASE)
            if m:
                episodio = int(m.group(1))
                break

        if temporada is None and episodio is not None:
            temporada = 1

        origen = "archivo/carpeta" if temporada is not None and episodio is not None else "incompleto"
        return temporada, episodio, origen

    def _detectar_serie_desde_ruta(self, ruta):
        partes = os.path.normpath(ruta).split(os.sep)
        carpetas = partes[:-1]
        nombre_archivo = os.path.splitext(os.path.basename(ruta))[0]

        serie_carpeta = ""
        for i in range(len(carpetas) - 1, -1, -1):
            actual = carpetas[i]
            if self._es_carpeta_temporada(actual) and i > 0:
                serie_carpeta = carpetas[i - 1]
                break

        if not serie_carpeta and carpetas:
            for c in reversed(carpetas):
                if not self._es_carpeta_temporada(c):
                    serie_carpeta = c
                    break

        candidato = serie_carpeta or nombre_archivo
        match_year = re.search(r"\b(19|20)\d{2}\b", candidato)
        ano = match_year.group(0) if match_year else ""

        if not ano:
            for c in reversed(carpetas):
                m = re.search(r"\b(19|20)\d{2}\b", c)
                if m:
                    ano = m.group(0)
                    break

        query = self._limpiar_nombre_serie_desde_carpeta(candidato)

        if not query or len(query) < 2:
            tmp = re.sub(r"\bs\s*\d{1,2}\s*e\s*\d{1,3}\b", " ", nombre_archivo, flags=re.IGNORECASE)
            tmp = re.sub(r"\b\d{1,2}\s*x\s*\d{1,3}\b", " ", tmp, flags=re.IGNORECASE)
            query = self._limpiar_nombre_serie_desde_carpeta(tmp)

        return query, ano

    def _calcular_score_tv(self, tv, query_limpia, ano_detectado=""):
        name = tv.get("name") or ""
        original_name = tv.get("original_name") or ""
        first_year = (tv.get("first_air_date") or "0000").split("-")[0]

        query_norm = self._normalizar_para_comparar(query_limpia)
        name_norm = self._normalizar_para_comparar(name)
        original_norm = self._normalizar_para_comparar(original_name)
        candidates = [name_norm, original_norm]

        score = 0
        razones = []

        if ano_detectado:
            if first_year == ano_detectado:
                score += 100
                razones.append("año exacto")
            else:
                score -= 90
                razones.append(f"año distinto {first_year}")

        for cand in candidates:
            if not cand:
                continue
            if cand == query_norm:
                score += 90
                razones.append("serie exacta")
                break
            if query_norm and (query_norm in cand or cand in query_norm):
                score += 45
                razones.append("serie contenida")
                break

        q_words = set(query_norm.split())
        best_overlap = 0
        for cand in candidates:
            c_words = set(cand.split())
            if q_words and c_words:
                overlap = len(q_words & c_words) / max(len(q_words), 1)
                best_overlap = max(best_overlap, overlap)

        if best_overlap:
            score += int(best_overlap * 35)
            razones.append(f"similitud {int(best_overlap * 100)}%")

        try:
            score += min(int(float(tv.get("popularity", 0)) // 20), 5)
        except Exception:
            pass

        return score, ", ".join(razones) if razones else "sin señales fuertes"

    def _elegir_mejor_resultado_tv(self, shows, query_limpia, ano_detectado=""):
        evaluados = []
        for tv in shows:
            score, razon = self._calcular_score_tv(tv, query_limpia, ano_detectado)
            evaluados.append((score, razon, tv))
        evaluados.sort(key=lambda x: x[0], reverse=True)
        return evaluados

    def _extraer_adn_tecnico(self, ruta, nombre_base):
        has_dv = bool(re.search(r"\b(dv|dovi|dolby\s*vision)\b", nombre_base, re.IGNORECASE))
        has_hdr10_plus = bool(re.search(r"\bhdr10\+\b", nombre_base, re.IGNORECASE))
        has_hdr10 = bool(re.search(r"\bhdr10\b", nombre_base, re.IGNORECASE))
        has_hdr = bool(re.search(r"\bhdr\b", nombre_base, re.IGNORECASE))

        resolution_tag = "SD"
        v_codec = ""
        fps_str = ""
        audio_str = ""

        try:
            res = subprocess.run(
                [self.controller.mkvmerge_path, "-J", ruta], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True
            )
            datos = json.loads(res.stdout)
            peso_gb = os.path.getsize(ruta) / 1073741824
            duration_ns = datos.get("container", {}).get("properties", {}).get("duration", 0)
            bitrate = 0
            if duration_ns > 0:
                bitrate = int((os.path.getsize(ruta) * 8) / (duration_ns / 1000000000))

            ancho, alto = 0, 0
            audio_tags_colectados = []

            for track in datos.get("tracks", []):
                t_type = track.get("type")
                props = track.get("properties", {})

                if t_type == "video":
                    dim = props.get("pixel_dimensions", "")
                    if dim and "x" in dim:
                        try:
                            ancho, alto = int(dim.split("x")[0]), int(dim.split("x")[1])
                        except Exception:
                            pass

                    v_codec = self._detectar_codec_video(track) or v_codec
                    fps_str = fps_str or self._parsear_fps_tag(props)

                    hdr_fmt = props.get("hdr_format", "").lower()
                    if props.get("dolby_vision_profile") is not None or "dolby vision" in hdr_fmt:
                        has_dv = True
                    if "hdr10+" in hdr_fmt:
                        has_hdr10_plus = True
                    elif "hdr10" in hdr_fmt:
                        has_hdr10 = True
                    elif props.get("color_transfer_characteristics") == 16 or "hdr" in hdr_fmt:
                        has_hdr = True

                elif t_type == "audio":
                    audio_tag = self._detectar_audio_tag(track)
                    if audio_tag:
                        audio_tags_colectados.append(audio_tag)

            if ancho >= 3840 or alto >= 2160:
                resolution_tag = "4K UHDremux" if (peso_gb > 10 and bitrate >= 26000000) else "4K BDrip"
            elif ancho >= 1920 or alto >= 1080:
                if peso_gb > 15 and bitrate >= 18000000:
                    resolution_tag = "1080p BDremux"
                elif bitrate > 8000000:
                    resolution_tag = "1080p BDrip"
                else:
                    resolution_tag = "1080p BRrip"
            elif ancho >= 1280 or alto >= 720:
                resolution_tag = "720p"
            else:
                resolution_tag = "SD"

            unique_audios = []
            for tag_pattern in [
                "TrueHD Atmos",
                "TrueHD",
                "DTS-X",
                "DTS-HD MA",
                "DTS-HD HRA",
                "DTS",
                "Dolby Digital Plus Atmos",
                "Dolby Digital Plus",
                "Dolby Digital",
                "FLAC",
                "PCM",
                "AAC",
                "Opus",
                "MP3",
            ]:
                for colectado in audio_tags_colectados:
                    if colectado.startswith(tag_pattern) and colectado not in unique_audios:
                        unique_audios.append(colectado)
                        break
            if unique_audios:
                audio_str = " " + " ".join(unique_audios)

        except Exception as e:
            self.controller.msg_queue.put({"tipo": "log", "texto": f"   ⚠️ Fallo de mkvmerge al extraer ADN técnico: {str(e)}\n"})

        if not fps_str:
            fps_str = self._detectar_fps_ffprobe(ruta)
            if fps_str:
                self.controller.msg_queue.put({"tipo": "log", "texto": f"   🎞️ FPS detectado por ffprobe:{fps_str}\n"})

        dv_profile_ff = self._detectar_dolby_vision_ffprobe(ruta)
        if dv_profile_ff:
            has_dv = True
            self.controller.msg_queue.put({"tipo": "log", "texto": f"   🎞️ Dolby Vision detectado por ffprobe: Perfil {dv_profile_ff}\n"})

        hdr_parts = []
        if has_dv:
            hdr_parts.append("Dolby Vision")
        if has_hdr10_plus:
            hdr_parts.append("HDR10+")
        elif has_hdr10:
            hdr_parts.append("HDR10")
        elif has_hdr:
            hdr_parts.append("HDR")

        hdr_str = " " + " ".join(hdr_parts) if hdr_parts else " SDR"

        ediciones_found = []
        ediciones_keywords = [
            "extended",
            "uncensored",
            "open matte",
            "noir edition",
            "remastered",
            "unrated",
            "uncut",
            "directors cut",
            "special edition",
        ]
        for ed in ediciones_keywords:
            pattern = ed.replace(" ", r"[._\s]")
            if re.search(rf"\b{pattern}\b", nombre_base, re.IGNORECASE):
                ediciones_found.append(" ".join([w.capitalize() for w in ed.split()]))
        ediciones_str = f" ({', '.join(ediciones_found)})" if ediciones_found else ""
        is_3d_str = " 3D" if re.search(r"\b3D\b", nombre_base, re.IGNORECASE) else ""

        return {
            "resolution_tag": resolution_tag,
            "ediciones_str": ediciones_str,
            "is_3d_str": is_3d_str,
            "v_codec": v_codec,
            "fps_str": fps_str,
            "hdr_str": hdr_str,
            "audio_str": audio_str,
        }

    def _construir_nombre_episodio_desde_tmdb(self, item, tv, episodio_data=None):
        adn = item.get("adn", {})
        serie_info = item.get("serie_info", {})
        temporada = int(serie_info.get("temporada") or 0)
        episodio = int(serie_info.get("episodio") or 0)

        serie_titulo = self._sanear_titulo_archivo(
            tv.get("name") or tv.get("original_name") or serie_info.get("serie_query") or "Serie desconocida"
        )
        serie_year = (tv.get("first_air_date") or serie_info.get("ano") or "0000").split("-")[0]
        base = f"{serie_titulo} ({serie_year})" if serie_year and serie_year != "0000" else serie_titulo

        se_tag = f"S{temporada:02d}E{episodio:02d}"
        episodio_titulo = ""
        if episodio_data:
            episodio_titulo = self._sanear_titulo_archivo(episodio_data.get("name") or "")

        nombre_base = f"{base} - {se_tag}"
        if episodio_titulo:
            nombre_base += f" - {episodio_titulo}"

        v_codec = adn.get("v_codec", "")
        v_codec_part = f" {v_codec}" if v_codec else ""
        nuevo = (
            f"{nombre_base} {adn.get('resolution_tag', 'SD')}"
            f"{adn.get('ediciones_str', '')}"
            f"{adn.get('is_3d_str', '')}"
            f"{v_codec_part}"
            f"{adn.get('fps_str', '')}"
            f"{adn.get('hdr_str', ' SDR')}"
            f"{adn.get('audio_str', '')}.mkv"
        )
        return re.sub(r"\s+", " ", nuevo).strip()

    def _obtener_episodio_tmdb(self, tv_id, temporada, episodio, headers):
        import requests

        try:
            res = requests.get(
                f"https://api.themoviedb.org/3/tv/{tv_id}/season/{temporada}/episode/{episodio}",
                headers=headers,
                params={"language": "en-US"},
                timeout=8,
            )
            if res.status_code == 404:
                return None
            res.raise_for_status()
            return res.json()
        except Exception as e:
            self.controller.msg_queue.put(
                {"tipo": "log", "texto": f"   ⚠️ No se pudo obtener título de episodio S{temporada:02d}E{episodio:02d}: {str(e)}\n"}
            )
            return None

    def abrir_busqueda_manual_series(self):
        token = self.controller.cfg.get("api_keys", "tmdb_token")
        if not token:
            messagebox.showerror("Falta Credencial", "Configura tu Token de TMDB antes de usar búsqueda manual.")
            return
        if not self.lista_archivos:
            messagebox.showerror("Sin archivos", "Primero carga y analiza al menos un archivo MKV.")
            return

        import requests

        headers = {"accept": "application/json", "Authorization": f"Bearer {token}"}
        top = ctk.CTkToplevel(self)
        top.title("Corrección manual TMDB TV")
        top.geometry("860x660")
        top.grab_set()

        ctk.CTkLabel(top, text="📺 Corrección manual de serie TMDB TV", font=("Arial", 18, "bold")).pack(pady=15)

        opciones = [f"{i+1}. {it['original']}  [{it.get('estado', 'Espera')}]" for i, it in enumerate(self.lista_archivos)]
        seleccion = ctk.StringVar(value=opciones[0])
        combo = ctk.CTkOptionMenu(top, values=opciones, variable=seleccion)
        combo.pack(fill="x", padx=25, pady=5)

        aplicar_todos_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            top, text="Aplicar la serie seleccionada a todos los episodios compatibles de la cola", variable=aplicar_todos_var
        ).pack(anchor="w", padx=30, pady=5)

        frame_form = ctk.CTkFrame(top, fg_color="transparent")
        frame_form.pack(fill="x", padx=25, pady=10)
        frame_form.columnconfigure(1, weight=1)

        ctk.CTkLabel(frame_form, text="Buscar serie:").grid(row=0, column=0, sticky="w", padx=5, pady=5)
        ent_query = ctk.CTkEntry(frame_form)
        ent_query.grid(row=0, column=1, sticky="ew", padx=5, pady=5)

        ctk.CTkLabel(frame_form, text="Año inicio:").grid(row=1, column=0, sticky="w", padx=5, pady=5)
        ent_year = ctk.CTkEntry(frame_form, width=120)
        ent_year.grid(row=1, column=1, sticky="w", padx=5, pady=5)

        ctk.CTkLabel(frame_form, text="TMDB TV ID directo:").grid(row=2, column=0, sticky="w", padx=5, pady=5)
        ent_id = ctk.CTkEntry(frame_form, width=160)
        ent_id.grid(row=2, column=1, sticky="w", padx=5, pady=5)

        resultados_frame = ctk.CTkScrollableFrame(top, height=330)
        resultados_frame.pack(fill="both", expand=True, padx=25, pady=10)

        def item_actual():
            idx = opciones.index(seleccion.get())
            return self.lista_archivos[idx]

        def cargar_datos_item(*_):
            it = item_actual()
            info = it.get("serie_info") or {}
            if not info:
                serie_q, ano = self._detectar_serie_desde_ruta(it["ruta"])
                temp, ep, _ = self._extraer_temporada_episodio(it["ruta"])
                info = {"serie_query": serie_q, "ano": ano, "temporada": temp, "episodio": ep}
                it["serie_info"] = info

            ent_query.delete(0, "end")
            ent_query.insert(0, info.get("serie_query", ""))
            ent_year.delete(0, "end")
            ent_year.insert(0, info.get("ano", ""))
            ent_id.delete(0, "end")

        def limpiar_resultados():
            for w in resultados_frame.winfo_children():
                w.destroy()

        def aplicar_tv(tv):
            tv_id = tv.get("id")
            if not tv_id:
                return

            if aplicar_todos_var.get():
                objetivos = []
                serie_ref = self._normalizar_para_comparar(
                    (item_actual().get("serie_info") or {}).get("serie_query") or ent_query.get().strip()
                )
                for it in self.lista_archivos:
                    info = it.get("serie_info") or {}
                    if not info:
                        serie_q, ano = self._detectar_serie_desde_ruta(it["ruta"])
                        temp, ep, _ = self._extraer_temporada_episodio(it["ruta"])
                        info = {"serie_query": serie_q, "ano": ano, "temporada": temp, "episodio": ep}
                        it["serie_info"] = info
                    if self._normalizar_para_comparar(info.get("serie_query", "")) == serie_ref:
                        objetivos.append(it)
            else:
                objetivos = [item_actual()]

            aplicados = 0
            for it in objetivos:
                info = it.get("serie_info") or {}
                temporada = info.get("temporada")
                episodio = info.get("episodio")
                if not temporada or not episodio:
                    it["estado"] = "Revisión manual"
                    self.txt_log.insert("end", f"   ⚠️ {it['original']}: falta temporada/episodio. No se puede aplicar TV ID.\n")
                    continue

                if not it.get("adn"):
                    it["adn"] = self._extraer_adn_tecnico(it["ruta"], it["original"])

                ep_data = self._obtener_episodio_tmdb(tv_id, int(temporada), int(episodio), headers)
                it["nuevo"] = self._construir_nombre_episodio_desde_tmdb(it, tv, ep_data)
                it["estado"] = "Listo"
                self.txt_log.insert("end", f"   ✅ Serie aplicada: {it['nuevo']}\n")
                aplicados += 1

            self.txt_log.see("end")
            if any(i["estado"] == "Listo" and i.get("nuevo") for i in self.lista_archivos):
                self.btn_rename.configure(state="normal")
            messagebox.showinfo("Corrección aplicada", f"Se aplicó la serie TMDB a {aplicados} episodio(s).")
            top.destroy()

        def pintar_resultados(shows):
            limpiar_resultados()
            if not shows:
                ctk.CTkLabel(resultados_frame, text="Sin resultados.", text_color="orange").pack(anchor="w", pady=8)
                return
            ano = ent_year.get().strip()
            evaluados = self._elegir_mejor_resultado_tv(shows, ent_query.get().strip(), ano)
            for score, razon, tv in evaluados[:10]:
                titulo = tv.get("name") or tv.get("original_name") or "Sin título"
                release = tv.get("first_air_date") or "0000"
                tmdb_id = tv.get("id", "")
                label = f"{titulo} ({release[:4]})  |  TV ID: {tmdb_id}  |  score: {score}  |  {razon}"
                ctk.CTkButton(
                    resultados_frame,
                    text=label,
                    anchor="w",
                    fg_color="#1f538d",
                    hover_color="#14375e",
                    command=lambda show=tv: aplicar_tv(show),
                ).pack(fill="x", padx=5, pady=4)

        def buscar_manual():
            q = ent_query.get().strip()
            if not q:
                messagebox.showerror("Consulta vacía", "Escribe un título de serie para buscar.")
                return
            params = {"query": q, "language": "en-US", "page": 1}
            if ent_year.get().strip():
                params["first_air_date_year"] = ent_year.get().strip()
            try:
                res = requests.get("https://api.themoviedb.org/3/search/tv", headers=headers, params=params, timeout=8)
                res.raise_for_status()
                shows = res.json().get("results", [])
                if not shows and "first_air_date_year" in params:
                    del params["first_air_date_year"]
                    res = requests.get("https://api.themoviedb.org/3/search/tv", headers=headers, params=params, timeout=8)
                    res.raise_for_status()
                    shows = res.json().get("results", [])
                pintar_resultados(shows)
            except Exception as e:
                messagebox.showerror("Error TMDB TV", str(e))

        def buscar_por_id():
            tv_id = ent_id.get().strip()
            if not tv_id.isdigit():
                messagebox.showerror("ID inválido", "El TMDB TV ID debe ser numérico.")
                return
            try:
                res = requests.get(f"https://api.themoviedb.org/3/tv/{tv_id}", headers=headers, params={"language": "en-US"}, timeout=8)
                res.raise_for_status()
                aplicar_tv(res.json())
            except Exception as e:
                messagebox.showerror("Error TMDB TV ID", str(e))

        frame_btn = ctk.CTkFrame(top, fg_color="transparent")
        frame_btn.pack(fill="x", padx=25, pady=8)
        ctk.CTkButton(frame_btn, text="🔍 Buscar serie", command=buscar_manual).pack(side="left", padx=5)
        ctk.CTkButton(frame_btn, text="🎯 Usar TV ID directo", command=buscar_por_id, fg_color="#10b981").pack(side="left", padx=5)
        ctk.CTkButton(frame_btn, text="Cerrar", command=top.destroy, fg_color="#444444").pack(side="right", padx=5)

        seleccion.trace_add("write", cargar_datos_item)
        cargar_datos_item()

    def _worker_tmdb_series(self, token):
        import requests

        self.controller.msg_queue.put({"tipo": "limpiar"})
        headers = {"accept": "application/json", "Authorization": f"Bearer {token}"}
        url_search = "https://api.themoviedb.org/3/search/tv"
        cache_series = {}

        for idx, item in enumerate(self.lista_archivos, 1):
            ruta = item["ruta"]
            nombre_base = item["original"]
            self.controller.msg_queue.put(
                {"tipo": "log", "texto": f"📺 [{idx}/{len(self.lista_archivos)}] Analizando episodio: {nombre_base}\n"}
            )

            adn = self._extraer_adn_tecnico(ruta, nombre_base)
            item["adn"] = adn

            serie_query, ano = self._detectar_serie_desde_ruta(ruta)
            temporada, episodio, origen_ep = self._extraer_temporada_episodio(ruta)
            item["serie_info"] = {
                "serie_query": serie_query,
                "ano": ano,
                "temporada": temporada,
                "episodio": episodio,
                "origen": origen_ep,
            }

            self.controller.msg_queue.put(
                {
                    "tipo": "log",
                    "texto": (
                        f"   🧭 Serie detectada: \"{serie_query or '[sin detectar]'}\" "
                        f"(Año: {ano or 'No detectado'}) | "
                        f"Temporada: {temporada or '?'} | Episodio: {episodio or '?'}\n"
                    ),
                }
            )

            if not serie_query:
                item["estado"] = "Revisión manual"
                item["nuevo"] = ""
                self.controller.msg_queue.put(
                    {"tipo": "log", "texto": "   ⚠️ No se pudo detectar nombre de serie. Usa búsqueda manual.\n\n"}
                )
                continue

            if not temporada or not episodio:
                item["estado"] = "Revisión manual"
                item["nuevo"] = ""
                self.controller.msg_queue.put(
                    {
                        "tipo": "log",
                        "texto": (
                            "   ⚠️ No se pudo detectar temporada/episodio con seguridad.\n"
                            "   ➜ Si el archivo solo trae nombre de episodio sin número, requiere revisión manual.\n\n"
                        ),
                    }
                )
                continue

            cache_key = (self._normalizar_para_comparar(serie_query), ano)
            if cache_key not in cache_series:
                params = {"query": serie_query, "language": "en-US", "page": 1}
                if ano:
                    params["first_air_date_year"] = ano

                self.controller.msg_queue.put(
                    {"tipo": "log", "texto": f"   🔍 Query enviado a TMDB TV: \"{serie_query}\" (Año: {ano or 'No detectado'})\n"}
                )

                try:
                    res = requests.get(url_search, headers=headers, params=params, timeout=8)
                    res.raise_for_status()
                    shows = res.json().get("results", [])

                    if not shows and "first_air_date_year" in params:
                        del params["first_air_date_year"]
                        res = requests.get(url_search, headers=headers, params=params, timeout=8)
                        res.raise_for_status()
                        shows = res.json().get("results", [])

                    cache_series[cache_key] = shows
                except Exception as ex:
                    item["estado"] = "Error"
                    item["nuevo"] = ""
                    cache_series[cache_key] = []
                    self.controller.msg_queue.put({"tipo": "log", "texto": f"   🔴 Error de API TMDB TV: {str(ex)}\n\n"})
                    continue

            shows = cache_series.get(cache_key, [])
            if not shows:
                item["estado"] = "Nulo"
                item["nuevo"] = ""
                self.controller.msg_queue.put(
                    {"tipo": "log", "texto": "   ❌ Coincidencia nula en TMDB TV. Usa búsqueda manual o TV ID directo.\n\n"}
                )
                continue

            evaluados = self._elegir_mejor_resultado_tv(shows, serie_query, ano)
            score, razon, tv = evaluados[0]
            tv_year = (tv.get("first_air_date") or "0000").split("-")[0]

            if ano and tv_year != ano:
                item["estado"] = "Revisión manual"
                item["nuevo"] = ""
                self.controller.msg_queue.put(
                    {
                        "tipo": "log",
                        "texto": (
                            f"   ⚠️ Coincidencia dudosa. Año de carpeta: {ano}, TMDB TV: {tv_year}.\n"
                            f"   Resultado tentativo: {tv.get('name') or tv.get('original_name')} ({tv_year}) | score {score} | {razon}\n"
                            "   ➜ No se aceptó automáticamente. Usa búsqueda manual / TV ID directo.\n\n"
                        ),
                    }
                )
                continue

            if score < 80:
                item["estado"] = "Revisión manual"
                item["nuevo"] = ""
                self.controller.msg_queue.put(
                    {
                        "tipo": "log",
                        "texto": (
                            f"   ⚠️ Coincidencia débil: {tv.get('name') or tv.get('original_name')} ({tv_year}) | score {score} | {razon}\n"
                            "   ➜ No se aceptó automáticamente. Usa búsqueda manual.\n\n"
                        ),
                    }
                )
                continue

            ep_data = self._obtener_episodio_tmdb(tv.get("id"), int(temporada), int(episodio), headers)
            item["nuevo"] = self._construir_nombre_episodio_desde_tmdb(item, tv, ep_data)
            item["estado"] = "Listo"

            ep_titulo = ep_data.get("name") if ep_data else ""
            self.controller.msg_queue.put(
                {
                    "tipo": "log",
                    "texto": (
                        f"   👉 EPISODIO PROPUESTO: {item['nuevo']}\n"
                        f"      Serie: {tv.get('name') or tv.get('original_name')} ({tv_year}) | "
                        f"S{int(temporada):02d}E{int(episodio):02d}"
                        f"{' - ' + ep_titulo if ep_titulo else ''}\n"
                        f"      score {score} | {razon}\n\n"
                    ),
                }
            )

        self.controller.msg_queue.put({"tipo": "desbloquear_boton"})
        listos = [i for i in self.lista_archivos if i["estado"] == "Listo" and i.get("nuevo")]

        def actualizar_botones_finales():
            self.btn_manual.configure(state="normal")
            self.btn_run.configure(state="normal")
            self.btn_rename.configure(state="normal" if listos else "disabled")

        self.controller.en_ui(actualizar_botones_finales)

    def _worker_tmdb(self, token):
        import requests

        self.controller.msg_queue.put({"tipo": "limpiar"})
        url_search = "https://api.themoviedb.org/3/search/movie"
        headers = {"accept": "application/json", "Authorization": f"Bearer {token}"}

        for idx, item in enumerate(self.lista_archivos, 1):
            ruta = item["ruta"]
            nombre_base = item["original"]
            self.controller.msg_queue.put(
                {"tipo": "log", "texto": f"🧬 [{idx}/{len(self.lista_archivos)}] Extrayendo ADN de: {nombre_base}\n"}
            )

            # 1. DETECCIÓN DE FLAGS POR NOMBRE (MECANISMO DE RESPALDO / FALLBACK)
            has_dv = bool(re.search(r"\b(dv|dovi|dolby\s*vision)\b", nombre_base, re.IGNORECASE))
            has_hdr10_plus = bool(re.search(r"\bhdr10\+\b", nombre_base, re.IGNORECASE))
            has_hdr10 = bool(re.search(r"\bhdr10\b", nombre_base, re.IGNORECASE))
            has_hdr = bool(re.search(r"\bhdr\b", nombre_base, re.IGNORECASE))

            resolution_tag = "SD"
            v_codec = ""
            fps_str = ""
            audio_str = ""

            # 2. MOTOR DE ADN ESTRUCTURAL (EXTRACCIÓN BINARIA CON MKVMERGE)
            try:
                res = subprocess.run(
                    [self.controller.mkvmerge_path, "-J", ruta], capture_output=True, text=True, encoding="utf-8", check=True
                )
                datos = json.loads(res.stdout)

                peso_gb = os.path.getsize(ruta) / 1073741824
                duration_ns = datos.get("container", {}).get("properties", {}).get("duration", 0)
                bitrate = 0
                if duration_ns > 0:
                    bitrate = int((os.path.getsize(ruta) * 8) / (duration_ns / 1000000000))

                ancho, alto = 0, 0
                audio_tags_colectados = []

                for track in datos.get("tracks", []):
                    t_type = track.get("type")
                    props = track.get("properties", {})

                    if t_type == "video":
                        dim = props.get("pixel_dimensions", "")
                        if dim:
                            ancho, alto = int(dim.split("x")[0]), int(dim.split("x")[1])

                        v_codec = self._detectar_codec_video(track) or v_codec
                        fps_str = fps_str or self._parsear_fps_tag(props)

                        # Interrogación de Rango Dinámico Estructural
                        hdr_fmt = props.get("hdr_format", "").lower()
                        if props.get("dolby_vision_profile") is not None or "dolby vision" in hdr_fmt:
                            has_dv = True
                        if "hdr10+" in hdr_fmt:
                            has_hdr10_plus = True
                        elif "hdr10" in hdr_fmt:
                            has_hdr10 = True
                        elif props.get("color_transfer_characteristics") == 16 or "hdr" in hdr_fmt:
                            has_hdr = True

                    elif t_type == "audio":
                        audio_tag = self._detectar_audio_tag(track)
                        if audio_tag:
                            audio_tags_colectados.append(audio_tag)

                # Clasificación de resoluciones basadas en tu plantilla condicional
                if ancho >= 3840 or alto >= 2160:
                    resolution_tag = "4K UHDremux" if (peso_gb > 10 and bitrate >= 26000000) else "4K BDrip"
                elif ancho >= 1920 or alto >= 1080:
                    if peso_gb > 15 and bitrate >= 18000000:
                        resolution_tag = "1080p BDremux"
                    elif bitrate > 8000000:
                        resolution_tag = "1080p BDrip"
                    else:
                        resolution_tag = "1080p BRrip"
                elif ancho >= 1280 or alto >= 720:
                    resolution_tag = "720p"
                else:
                    resolution_tag = "SD"

                # Aplanado e inyección de audios sin repeticiones en el pool
                unique_audios = []
                for tag_pattern in [
                    "TrueHD Atmos",
                    "TrueHD",
                    "DTS-X",
                    "DTS-HD MA",
                    "DTS-HD HRA",
                    "DTS",
                    "Dolby Digital Plus Atmos",
                    "Dolby Digital Plus",
                    "Dolby Digital",
                    "FLAC",
                    "PCM",
                    "AAC",
                    "Opus",
                    "MP3",
                ]:
                    for colectado in audio_tags_colectados:
                        if colectado.startswith(tag_pattern) and colectado not in unique_audios:
                            unique_audios.append(colectado)
                            break
                if unique_audios:
                    audio_str = " " + " ".join(unique_audios)

            except Exception as e:
                self.controller.msg_queue.put({"tipo": "log", "texto": f"   ⚠️ Fallo de mkvmerge: {str(e)}\n"})

            # Fallback estructural con ffprobe: FPS y Dolby Vision pueden no venir en mkvmerge.
            if not fps_str:
                fps_str = self._detectar_fps_ffprobe(ruta)
                if fps_str:
                    self.controller.msg_queue.put({"tipo": "log", "texto": f"   🎞️ FPS detectado por ffprobe:{fps_str}\n"})

            dv_profile_ff = self._detectar_dolby_vision_ffprobe(ruta)
            if dv_profile_ff:
                has_dv = True
                self.controller.msg_queue.put(
                    {"tipo": "log", "texto": f"   🎞️ Dolby Vision detectado por ffprobe: Perfil {dv_profile_ff}\n"}
                )

            # Ensamblado del string HDR consolidado
            hdr_parts = []
            if has_dv:
                hdr_parts.append("Dolby Vision")
            if has_hdr10_plus:
                hdr_parts.append("HDR10+")
            elif has_hdr10:
                hdr_parts.append("HDR10")
            elif has_hdr:
                hdr_parts.append("HDR")

            hdr_str = " " + " ".join(hdr_parts) if hdr_parts else " SDR"

            # Parseo de Ediciones Especiales y 3D
            ediciones_found = []
            ediciones_keywords = [
                "extended",
                "uncensored",
                "open matte",
                "noir edition",
                "remastered",
                "unrated",
                "uncut",
                "directors cut",
                "special edition",
            ]
            for ed in ediciones_keywords:
                pattern = ed.replace(" ", r"[._\s]")
                if re.search(rf"\b{pattern}\b", nombre_base, re.IGNORECASE):
                    ediciones_found.append(" ".join([w.capitalize() for w in ed.split()]))
            ediciones_str = f" ({', '.join(ediciones_found)})" if ediciones_found else ""
            is_3d_str = " 3D" if re.search(r"\b3D\b", nombre_base, re.IGNORECASE) else ""

            # 3. ALGORITMO ULTRA-LIMPIEZA PARA QUERY TMDB
            match_a = re.search(r"(\b(19|20)\d{2}\b)", nombre_base)
            ano = match_a.group(0) if match_a else ""
            query_limpia = self._limpiar_query_tmdb(nombre_base, ano)
            item["query_limpia"] = query_limpia
            item["ano_detectado"] = ano
            self._guardar_adn_item(item, resolution_tag, ediciones_str, is_3d_str, v_codec, fps_str, hdr_str, audio_str)

            params = {"query": query_limpia, "language": "en-US", "page": 1}
            if ano:
                params["year"] = ano

            self.controller.msg_queue.put(
                {"tipo": "log", "texto": f"   🔍 Query enviado a TMDB: \"{query_limpia}\" (Año: {ano or 'No detectado'})\n"}
            )

            # 4. CONSULTA HTTP A SERVIDORES TMDB
            try:
                res = requests.get(url_search, headers=headers, params=params, timeout=5)
                res.raise_for_status()
                movies = res.json().get("results", [])

                if not movies and "year" in params:
                    del params["year"]
                    res = requests.get(url_search, headers=headers, params=params, timeout=5)
                    movies = res.json().get("results", [])

                if movies:
                    evaluados = self._elegir_mejor_resultado_tmdb(movies, query_limpia, ano)
                    score, razon, m = evaluados[0]
                    r_ano = (m.get("release_date") or "0000").split("-")[0]

                    # Regla dura: si el nombre trae año y TMDB devuelve otro año, no se acepta automático.
                    if ano and r_ano != ano:
                        item["estado"] = "Revisión manual"
                        item["nuevo"] = ""
                        self.controller.msg_queue.put(
                            {
                                "tipo": "log",
                                "texto": (
                                    f"   ⚠️ Coincidencia dudosa. Año del archivo: {ano}, TMDB: {r_ano}.\n"
                                    f"   Resultado tentativo: {m.get('title') or m.get('original_title')} ({r_ano}) | score {score} | {razon}\n"
                                    "   ➜ No se aceptó automáticamente. Usa 'Búsqueda manual / Corregir coincidencia TMDB'.\n\n"
                                ),
                            }
                        )
                    elif score < 80:
                        item["estado"] = "Revisión manual"
                        item["nuevo"] = ""
                        self.controller.msg_queue.put(
                            {
                                "tipo": "log",
                                "texto": (
                                    f"   ⚠️ Coincidencia débil: {m.get('title') or m.get('original_title')} ({r_ano}) | score {score} | {razon}\n"
                                    "   ➜ No se aceptó automáticamente. Usa búsqueda manual.\n\n"
                                ),
                            }
                        )
                    else:
                        item["nuevo"] = self._construir_nombre_desde_tmdb(item, m)
                        item["estado"] = "Listo"
                        self.controller.msg_queue.put(
                            {"tipo": "log", "texto": f"   👉 PROPUESTA ENCONTRADA: {item['nuevo']}\n      score {score} | {razon}\n\n"}
                        )
                else:
                    item["estado"] = "Nulo"
                    self.controller.msg_queue.put(
                        {"tipo": "log", "texto": "   ❌ Coincidencia nula en TMDB. Usa búsqueda manual o pega el TMDB ID directo.\n\n"}
                    )
            except Exception as ex:
                item["estado"] = "Error"
                self.controller.msg_queue.put({"tipo": "log", "texto": f"   🔴 Error de API: {str(ex)}\n\n"})

        self.controller.msg_queue.put({"tipo": "desbloquear_boton"})
        listos = [i for i in self.lista_archivos if i["estado"] == "Listo" and i.get("nuevo")]

        def actualizar_botones_finales():
            self.btn_manual.configure(state="normal")
            self.btn_run.configure(state="normal")
            self.btn_rename.configure(state="normal" if listos else "disabled")

        self.controller.en_ui(actualizar_botones_finales)

    def ejecutar_renombrado(self):
        """Renombra en disco y guarda un CSV para poder deshacer el lote."""
        simulacion = self.controller.modo_simulacion
        self.btn_rename.configure(state="disabled")
        os.makedirs(self.logs_renombrado_dir, exist_ok=True)
        csv_path = os.path.join(self.logs_renombrado_dir, f"renombrado_{time.strftime('%Y%m%d_%H%M%S')}.csv")
        hechos, errores = [], []
        destinos_usados = set()

        for item in self.lista_archivos:
            if item["estado"] != "Listo" or not item.get("nuevo"):
                continue
            origen = item["ruta"]
            destino = os.path.join(os.path.dirname(origen), sanear_nombre_archivo(item["nuevo"]))
            if os.path.normcase(destino) == os.path.normcase(origen):
                continue
            # Dos archivos con el mismo nombre propuesto, o uno que ya existe: no se pisa nada.
            if os.path.exists(destino) or os.path.normcase(destino) in destinos_usados:
                destino = ruta_unica(destino)
                while os.path.normcase(destino) in destinos_usados:
                    base, ext = os.path.splitext(destino)
                    destino = ruta_unica(f"{base}_{len(destinos_usados)}{ext}")
            if simulacion:
                destinos_usados.add(os.path.normcase(destino))
                hechos.append((origen, destino))
                continue
            try:
                os.rename(origen, destino)
            except OSError as e:
                errores.append(f"{os.path.basename(origen)}: {e}")
                continue
            destinos_usados.add(os.path.normcase(destino))
            hechos.append((origen, destino))
            item["ruta"] = destino
            item["original"] = os.path.basename(destino)
            item["estado"] = "Renombrado"

        if simulacion:
            self.controller.log("\n🧪 SIMULACIÓN DE RENOMBRADO (no se modifica ningún archivo)\n")
            for origen, destino in hechos:
                self.controller.log(f"   {os.path.basename(origen)}\n     → {os.path.basename(destino)}\n")
            self.controller.log(f"🏁 Se renombrarían {len(hechos)} archivos.\n")
            messagebox.showinfo(
                "Simulación", f"Se renombrarían {len(hechos)} archivos. La lista está en el registro.\n\nNo se modificó ningún archivo."
            )
            self.btn_rename.configure(state="normal")
            return

        if hechos:
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["original", "nuevo"])
                w.writerows(hechos)

        texto = f"Se renombraron {len(hechos)} archivos."
        if hechos:
            texto += f"\n\nRegistro para deshacer:\n{csv_path}"
        if errores:
            texto += f"\n\nNo se pudieron renombrar {len(errores)}:\n" + "\n".join(errores[:15])
            if len(errores) > 15:
                texto += f"\n... y {len(errores) - 15} más"
        (messagebox.showwarning if errores else messagebox.showinfo)("Renombrado", texto)
        self.controller.log(f"\n📝 {texto}\n")
        self.btn_run.configure(state="disabled")

    def deshacer_ultimo_renombrado(self):
        if not os.path.isdir(self.logs_renombrado_dir):
            messagebox.showinfo("Deshacer", "No hay renombrados registrados.")
            return
        registros = sorted(f for f in os.listdir(self.logs_renombrado_dir) if f.endswith(".csv"))
        if not registros:
            messagebox.showinfo("Deshacer", "No hay renombrados registrados.")
            return
        ultimo = os.path.join(self.logs_renombrado_dir, registros[-1])
        with open(ultimo, newline="", encoding="utf-8") as f:
            filas = list(csv.DictReader(f))
        if self.controller.modo_simulacion:
            self.controller.log(f"\n🧪 SIMULACIÓN DE DESHACER ({registros[-1]})\n")
            for fila in filas:
                self.controller.log(f"   {os.path.basename(fila['nuevo'])}\n     → {os.path.basename(fila['original'])}\n")
            messagebox.showinfo(
                "Simulación", f"Se revertirían {len(filas)} renombrados. La lista está en el registro.\n\nNo se modificó ningún archivo."
            )
            return
        if not messagebox.askyesno("Deshacer", f"Se revertirán {len(filas)} renombrados del lote:\n{registros[-1]}\n\n¿Continuar?"):
            return
        ok, errores = 0, []
        for fila in reversed(filas):
            try:
                if os.path.exists(fila["original"]):
                    raise FileExistsError("ya existe un archivo con el nombre original")
                os.rename(fila["nuevo"], fila["original"])
                ok += 1
            except OSError as e:
                errores.append(f"{os.path.basename(fila['nuevo'])}: {e}")
        if not errores:
            os.replace(ultimo, ultimo + ".deshecho")
        texto = f"Se revirtieron {ok} de {len(filas)} archivos."
        if errores:
            texto += "\n\nErrores:\n" + "\n".join(errores[:15])
        messagebox.showinfo("Deshacer", texto)
        self.controller.log(f"\n↩️ {texto}\n")
        self.lista_archivos = []
        self.btn_rename.configure(state="disabled")
