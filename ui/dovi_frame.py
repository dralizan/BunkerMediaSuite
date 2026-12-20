import csv
import os
import re
import time
import subprocess
import threading
from tkinter import filedialog, messagebox

import customtkinter as ctk

from core import tmdb_client
from core.dovi_analysis import describir_formato, detectar_dolby_vision, recomendacion
from core.file_utils import (
    hay_espacio,
    reemplazar_original,
    sanear_nombre_archivo,
    verificar_integridad_disco,
)
from core.mkv_tools import (
    contar_pistas,
    mkv_info,
    popen,
    verificar_salida,
)
from core.plex_client import refrescar_biblioteca


class CanceladoPorUsuario(Exception):
    pass


class DolbyVisionFrame(ctk.CTkFrame):
    """Pipeline Dolby Vision P7 -> P8.1.

    Conserva TODAS las pistas de audio y subtítulos del original (todos los
    idiomas). Solo se reemplaza la pista de video.
    """

    def __init__(self, parent, controller):
        super().__init__(parent, fg_color="transparent")
        self.controller = controller
        self.archivos = []
        self.cancelado = False
        self.saltar_fel = False
        self.procesos = []

        ctk.CTkLabel(
            self,
            text="✨ Pipeline Automatizado Dolby Vision P7 a P8",
            font=("Arial", 22, "bold"),
            text_color="#10b981",
        ).pack(pady=20, padx=30, anchor="w")

        frame_top = ctk.CTkFrame(self, fg_color="#1e293b")
        frame_top.pack(fill="x", padx=30, pady=10)
        ctk.CTkButton(
            frame_top,
            text="📂 Cargar Lote MKV",
            fg_color="#3a86ff",
            hover_color="#2563eb",
            command=self.seleccionar_peliculas,
        ).pack(side="left", padx=15, pady=15)
        self.lbl_conteo = ctk.CTkLabel(frame_top, text="0 archivos en el Pool", text_color="#ffffff")
        self.lbl_conteo.pack(side="left", padx=15)
        self.btn_analizar = ctk.CTkButton(
            frame_top,
            text="🔍 Analizar lote (FEL/MEL) sin modificar",
            state="disabled",
            fg_color="#7b2cbf",
            hover_color="#5a189a",
            command=self.lanzar_analisis,
        )
        self.btn_analizar.pack(side="right", padx=15)
        self.var_saltar_fel = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(frame_top, text="Saltar FEL al convertir", variable=self.var_saltar_fel).pack(side="right", padx=5)

        frame_btn = ctk.CTkFrame(self, fg_color="transparent")
        frame_btn.pack(fill="x", padx=30, pady=10)
        self.btn_run = ctk.CTkButton(
            frame_btn,
            text="⚡ Iniciar Conversión Secuencial Masiva",
            state="disabled",
            fg_color="#10b981",
            height=40,
            font=("Arial", 14, "bold"),
            command=self.lanzar_pipeline,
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

        self.txt_log = ctk.CTkTextbox(
            self,
            height=400,
            fg_color="#0b0f17",
            text_color="#10b981",
            font=("Courier New", 12),
        )
        self.txt_log.pack(fill="both", expand=True, padx=30, pady=10)

    # ------------------------------------------------------------------
    # UI (hilo principal)
    # ------------------------------------------------------------------
    def seleccionar_peliculas(self):
        if r := filedialog.askopenfilenames(filetypes=[("Video MKV", "*.mkv")]):
            self.archivos = list(r)
            self.lbl_conteo.configure(text=f"{len(r)} archivos cargados")
            self.btn_run.configure(state="normal")
            self.btn_analizar.configure(state="normal")
            self.txt_log.delete("1.0", "end")
            self.txt_log.insert("end", "--- ARCHIVOS LISTOS EN EL POOL ---\n")
            for f in r:
                self.txt_log.insert("end", f"• listo para ingesta: {os.path.basename(f)}\n")

    def lanzar_analisis(self, simulacion=False):
        stg = self.controller.cfg.get("paths", "staging_nvme_dir")
        if not stg or not os.path.isdir(stg):
            messagebox.showerror(
                "Staging", "Define una carpeta de staging válida en Configuración Global (se usa para archivos temporales del análisis)."
            )
            return
        if not self.controller.iniciar_trabajo("Dolby Vision (análisis)"):
            return
        self.cancelado = False
        self.saltar_fel = bool(self.var_saltar_fel.get())
        self.btn_run.configure(state="disabled")
        self.btn_analizar.configure(state="disabled")
        self.btn_cancel.configure(state="normal")
        threading.Thread(target=self._worker_analisis, args=(stg, simulacion), daemon=True).start()

    def lanzar_pipeline(self):
        if self.controller.modo_simulacion:
            # En modo simulación la conversión se reemplaza por el análisis completo.
            self.lanzar_analisis(simulacion=True)
            return
        stg_defecto = self.controller.cfg.get("paths", "staging_nvme_dir")
        if not stg_defecto:
            messagebox.showerror("Error", "Por favor define la ruta del buffer NVMe en Configuración Global.")
            return

        res = messagebox.Message(
            title="Estrategia de Ingesta I/O",
            message=(
                f"¿Cómo deseas gestionar el Staging del lote?\n\n"
                f"[Sí] - Copiar cada película al NVMe ({stg_defecto}) antes de procesar\n"
                f"[No] - Leer directo del origen (los temporales igual van al NVMe)\n"
                f"[Cancelar] - Elegir otra unidad NVMe/SSD ahora."
            ),
            icon=messagebox.QUESTION,
            type=messagebox.YESNOCANCEL,
        ).show()

        stg_final = stg_defecto
        if res == "yes":
            usar_buffer = True
        elif res == "no":
            usar_buffer = False
        else:
            r_nueva = filedialog.askdirectory(title="Selecciona unidad NVMe/SSD de Staging Temporal")
            if not r_nueva:
                return
            stg_final, usar_buffer = r_nueva, True

        if not os.path.isdir(stg_final):
            messagebox.showerror("Staging inválido", f"La carpeta de staging no existe:\n{stg_final}")
            return
        if not self.controller.iniciar_trabajo("Dolby Vision"):
            return

        self.cancelado = False
        self.saltar_fel = bool(self.var_saltar_fel.get())
        self.btn_run.configure(state="disabled")
        self.btn_analizar.configure(state="disabled")
        self.btn_cancel.configure(state="normal")
        threading.Thread(target=self._worker_pipeline, args=(usar_buffer, stg_final), daemon=True).start()

    def cancelar(self):
        self.cancelado = True
        self.btn_cancel.configure(state="disabled")
        self.controller.log("\n ⛔ Cancelación solicitada. Deteniendo el proceso actual...\n")
        for p in list(self.procesos):
            try:
                if p.poll() is None:
                    p.kill()
            except Exception:
                pass

    def al_terminar_trabajo(self):
        self.btn_cancel.configure(state="disabled")
        if self.archivos:
            self.btn_analizar.configure(state="normal")

    # ------------------------------------------------------------------
    # Worker (hilo secundario: nunca toca widgets directamente)
    # ------------------------------------------------------------------
    def _log(self, texto):
        self.controller.log(texto)

    def _inline(self, texto):
        self.controller.log_inline(texto)

    def _check_cancel(self):
        if self.cancelado:
            raise CanceladoPorUsuario()

    def _ejecutar(self, cmd, filtro, sangria="   "):
        """Ejecuta un proceso mostrando solo líneas de progreso. Devuelve returncode."""
        self._check_cancel()
        p = popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        self.procesos.append(p)
        ultimas = []
        try:
            for line in p.stdout:
                line = line.strip()
                if not line:
                    continue
                ultimas = (ultimas + [line])[-5:]
                if filtro(line):
                    self._inline(f"{sangria}➔ {line}")
            p.wait()
        finally:
            self.procesos.remove(p)
        self._log("\n")
        self._check_cancel()
        if p.returncode not in (0, 1):
            self._log(f"{sangria}⚠️ Código {p.returncode}. Últimas líneas:\n" + "".join(f"{sangria}   {u}\n" for u in ultimas))
        return p.returncode

    def _worker_pipeline(self, usar_buffer, stg):
        exitos, fallos, ignorados = 0, 0, 0
        carpetas_ok = set()
        try:
            for idx, pelicula in enumerate(self.archivos, 1):
                if self.cancelado:
                    break
                if not verificar_integridad_disco(pelicula):
                    self.controller.msg_queue.put(
                        {
                            "tipo": "error_box",
                            "titulo": "Disco Desconectado",
                            "texto": f"La unidad de {pelicula} no es accesible. Lote detenido.",
                        }
                    )
                    break
                self._log(
                    "\n--------------------------------------------------\n"
                    f"[{idx}/{len(self.archivos)}] Procesando: {os.path.basename(pelicula)}\n"
                )
                try:
                    resultado = self._procesar_pelicula(pelicula, usar_buffer, stg)
                except CanceladoPorUsuario:
                    self._log(" ⛔ Película cancelada. El original no se tocó.\n")
                    break
                except Exception as e:
                    # Cualquier fallo inesperado afecta solo a esta película.
                    resultado = "fallo"
                    self._log(f" 🔴 Error inesperado: {e}. El original no se tocó.\n")
                if resultado == "ok":
                    exitos += 1
                    carpetas_ok.add(os.path.dirname(pelicula))
                elif resultado == "ignorado":
                    ignorados += 1
                else:
                    fallos += 1

            if exitos and self.controller.cfg.get("plex", "enabled"):
                self._log("\n[Plex API] Enviando pulso de escaneo...\n")
                for carpeta in sorted(carpetas_ok) if self.controller.cfg.get("plex", "refrescar_solo_carpeta") else [None]:
                    refrescar_biblioteca(self.controller.cfg, carpeta, self._log)
        finally:
            resumen = (
                f"Convertidas: {exitos}\nIgnoradas (no P7 o FEL saltado): {ignorados}\nCon error: {fallos}\n"
                f"Total en lote: {len(self.archivos)}" + ("\n\nEl lote se canceló antes de terminar." if self.cancelado else "")
            )
            self._log(
                f"\n🏁 ==================================================\n{resumen}\n"
                " ==================================================\n"
            )
            self.controller.msg_queue.put({"tipo": "info_box", "titulo": "Lote Terminado", "texto": resumen})
            self.controller.msg_queue.put({"tipo": "desbloquear_boton"})

    def _procesar_pelicula(self, pelicula, usar_buffer, stg):
        nombre = os.path.basename(pelicula)
        nombre_sin_ext = os.path.splitext(nombre)[0]
        pool_origen = os.path.dirname(pelicula)
        mkvmerge = self.controller.mkvmerge_path

        # PASO 0: auditoría previa (ffprobe + lectura del RPU si hace falta)
        det = self._detectar(pelicula, stg)
        formato = describir_formato(det["perfil"], det["compat"], det["capa"], det["transfer"])
        self._log(f"   Formato: {formato}" + (" (detectado leyendo el RPU)" if det["fuente"] == "rpu" else "") + "\n")
        if det["perfil"] != "7":
            motivo = recomendacion(det["perfil"], det["capa"])
            if det["perfil"] == "5":
                motivo = "Perfil 5 (streaming): incompatible con este pipeline"
            self._log(f" ➔ [IGNORADO]: {motivo}.\n")
            return "ignorado"
        if not det["capa"]:
            self._log(f"   ⚠️ No se pudo leer el tipo de capa: {det['error']}\n")
        if self.saltar_fel and det["capa"] in ("FEL", "FEL+MEL"):
            self._log(" ➔ [IGNORADO]: es FEL y elegiste saltar FEL.\n")
            return "ignorado"
        self._check_cancel()

        info_original = mkv_info(mkvmerge, pelicula)
        pistas = contar_pistas(info_original)
        tam = os.path.getsize(pelicula)
        video_duration_ns = None
        for t in info_original.get("tracks", []):
            if t.get("type") == "video" and t.get("properties", {}).get("default_duration"):
                video_duration_ns = f"{t['properties']['default_duration']}ns"
                break
        self._log(f"   Pistas originales: {pistas['audio']} audio, {pistas['subtitles']} subtítulos " "(se conservan todas).\n")

        # Espacio: copia (1x) + HEVC temporal (~1x) + MKV nuevo (1x) = 3x en staging.
        local_mkv = pelicula
        copia_staging = None
        if usar_buffer and os.path.abspath(os.path.dirname(pelicula)) != os.path.abspath(stg):
            if hay_espacio(stg, tam * 3):
                copia_staging = os.path.join(stg, f"bms_stage_{nombre}")
            else:
                self._log(" ⚠️ Sin espacio para copiar al NVMe (se necesitan ~3× el tamaño). Leyendo directo del origen.\n")
        if not copia_staging and not hay_espacio(stg, tam * 2):
            self._log(" ❌ Staging sin espacio ni para los temporales (~2× el tamaño). Película saltada.\n")
            return "fallo"

        tmp_pipe = os.path.join(stg, f"bms_tmp_{nombre_sin_ext}.hevc")
        tmp_mkv = os.path.join(stg, f"bms_tmp_{nombre_sin_ext}_P8.mkv")
        tmp_raw = os.path.join(stg, f"bms_tmp_{nombre_sin_ext}_raw.hevc")
        temporales = [tmp_pipe, tmp_mkv, tmp_raw]
        if copia_staging:
            temporales.append(copia_staging)

        try:
            if copia_staging:
                self._log(f" -> Copia intermedia hacia el buffer: {stg}\n")
                self.controller.copiar_con_progreso_interno(pelicula, copia_staging, "INGESTA NVMe", cancelado=lambda: self.cancelado)
                local_mkv = copia_staging

            esperado = {"video": 1, "audio": pistas["audio"], "subtitles": pistas["subtitles"]}
            ok = self._convertir_pipe(local_mkv, tmp_pipe, tmp_mkv, video_duration_ns)
            if ok:
                ok, motivo = verificar_salida(mkvmerge, info_original, tmp_mkv, esperado)
                if not ok:
                    self._log(f" ⚠️ Verificación del modo pipe falló: {motivo}\n")
            if not ok:
                self._log(" ⚠️ [FALLBACK ACTIVADO]: proceso largo en disco...\n")
                self._borrar(tmp_pipe, tmp_mkv)
                ok = self._convertir_disco(local_mkv, tmp_raw, tmp_pipe, tmp_mkv, video_duration_ns)
                if ok:
                    ok, motivo = verificar_salida(mkvmerge, info_original, tmp_mkv, esperado)
                    if not ok:
                        self._log(f" ❌ Verificación falló: {motivo}\n")
            if ok:
                perfil_nuevo = self._detectar(tmp_mkv, stg)["perfil"]
                if perfil_nuevo != "8":
                    ok = False
                    self._log(f" ❌ El archivo nuevo no es perfil 8 (se leyó: {perfil_nuevo}).\n")
            if not ok:
                self._log(" ❌ No se pudo generar un P8 válido. El original no se tocó.\n")
                return "fallo"
            self._log(" ✔ Verificado: duración, pistas y perfil DV 8 correctos.\n")

            # PASO 3: nombre final y retorno seguro
            nombre_final = self._nombre_final(nombre_sin_ext, tmp_mkv)
            destino_final = os.path.join(pool_origen, nombre_final)
            self._log(" -> Devolviendo archivo final al Pool de almacenamiento...\n")
            ok, msg, ruta_final = reemplazar_original(
                pelicula,
                tmp_mkv,
                destino_final,
                conservar_originales=bool(self.controller.cfg.get("seguridad", "conservar_originales")),
                log=self._log,
                log_inline=self._inline,
            )
            if not ok:
                self._log(f" ❌ {msg}\n")
                return "fallo"
            self._log(f" ✔ COMPLETADO CON ÉXITO: {os.path.basename(ruta_final)}\n")
            return "ok"
        finally:
            for p in list(self.procesos):
                try:
                    p.kill()
                except Exception:
                    pass
            self.procesos.clear()
            self._borrar(*temporales)

    def _detectar(self, ruta, stg):
        c = self.controller
        return detectar_dolby_vision(c.ffprobe_path, c.dovi_tool_path, c.ffmpeg_path, ruta, stg)

    def _worker_analisis(self, stg, simulacion):
        """Analiza el lote sin modificar nada: perfil, capa FEL/MEL, pistas, espacio y nombre final."""
        titulo = "SIMULACIÓN DE CONVERSIÓN" if simulacion else "ANÁLISIS DEL LOTE"
        self.controller.msg_queue.put({"tipo": "limpiar"})
        self._log(f"🔍 {titulo} (no se modifica ningún archivo)\n")
        filas = []
        try:
            for idx, pelicula in enumerate(self.archivos, 1):
                if self.cancelado:
                    break
                nombre = os.path.basename(pelicula)
                self._inline(f"   [{idx}/{len(self.archivos)}] Analizando {nombre}...")
                fila = {
                    "archivo": nombre,
                    "formato": "",
                    "perfil": "",
                    "capa": "",
                    "audio": "",
                    "subtitulos": "",
                    "tamano_gb": "",
                    "espacio": "",
                    "nombre_final": "",
                    "recomendacion": "",
                    "detectado_por": "",
                    "detalle": "",
                }
                try:
                    fila["tamano_gb"] = f"{os.path.getsize(pelicula) / 1024**3:.1f}"
                    det = self._detectar(pelicula, stg)
                    perfil, capa = det["perfil"], det["capa"]
                    fila["formato"] = describir_formato(perfil, det["compat"], capa, det["transfer"])
                    fila["perfil"] = perfil or "-"
                    fila["capa"] = capa or ""
                    fila["detectado_por"] = {"ffprobe": "ffprobe", "rpu": "RPU (dovi_tool)"}.get(det["fuente"], "-")
                    fila["detalle"] = det["resumen"] or (det["error"] or "")
                    if perfil == "7":
                        info = mkv_info(self.controller.mkvmerge_path, pelicula)
                        pistas = contar_pistas(info)
                        fila["audio"], fila["subtitulos"] = pistas["audio"], pistas["subtitles"]
                        tam = os.path.getsize(pelicula)
                        if hay_espacio(stg, tam * 3):
                            fila["espacio"] = "OK (copia al NVMe)"
                        elif hay_espacio(stg, tam * 2):
                            fila["espacio"] = "Solo modo directo"
                        else:
                            fila["espacio"] = "INSUFICIENTE"
                        fila["nombre_final"] = self._nombre_final(os.path.splitext(nombre)[0], pelicula)
                    fila["recomendacion"] = recomendacion(perfil, capa)
                    if perfil == "7" and capa in ("FEL", "FEL+MEL") and self.saltar_fel:
                        fila["recomendacion"] += " (se saltará: 'Saltar FEL' activo)"
                except Exception as e:
                    fila["recomendacion"] = "Error al analizar"
                    fila["detalle"] = str(e)
                filas.append(fila)
            self._log("\n")

            for f in filas:
                self._log(f"\n• {f['archivo']}\n")
                self._log(f"   Formato: {f['formato'] or '?'} | {f['tamano_gb']} GB\n")
                if f["detectado_por"] == "RPU (dovi_tool)":
                    self._log("   (ffprobe no lo vio; se confirmó leyendo el RPU con dovi_tool)\n")
                if f["audio"] != "":
                    self._log(f"   Pistas que se conservan: {f['audio']} audio, {f['subtitulos']} subtítulos | Espacio: {f['espacio']}\n")
                if f["nombre_final"]:
                    self._log(f"   Nombre final: {f['nombre_final']}\n")
                self._log(f"   ➔ {f['recomendacion']}\n")
                if f["detalle"] and f["recomendacion"] == "Error al analizar":
                    self._log(f"   {f['detalle']}\n")

            conteo = {}
            for f in filas:
                clave = f["formato"].replace(" (sin Dolby Vision)", "").replace("Dolby Vision ", "DV ") or "Error"
                conteo[clave] = conteo.get(clave, 0) + 1
            resumen = " | ".join(f"{k}: {v}" for k, v in sorted(conteo.items()))

            carpeta = os.path.join(self.controller.logs_dir, "reportes")
            os.makedirs(carpeta, exist_ok=True)
            csv_path = os.path.join(carpeta, f"dolby_vision_{time.strftime('%Y%m%d_%H%M%S')}.csv")
            with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()) if filas else ["archivo"], delimiter=";")
                w.writeheader()
                w.writerows(filas)
            self._log(f"\n🏁 {titulo} TERMINADO. {resumen}\n   Reporte CSV (se abre en Excel): {csv_path}\n")
            self.controller.msg_queue.put(
                {
                    "tipo": "info_box",
                    "titulo": titulo.capitalize(),
                    "texto": f"{len(filas)} archivos analizados.\n{resumen}\n\nNo se modificó ningún archivo.\nReporte: {csv_path}",
                }
            )
        finally:
            self.controller.msg_queue.put({"tipo": "desbloquear_boton"})

    def _borrar(self, *rutas):
        for r in rutas:
            try:
                if r and os.path.exists(r):
                    os.remove(r)
            except OSError as e:
                self._log(f"   ⚠️ No se pudo borrar el temporal {r}: {e}\n")

    @staticmethod
    def _es_progreso(line):
        low = line.lower()
        return "frame" in low or "progress" in low or "progreso" in low or "%" in line

    def _cmd_merge(self, hevc, local_mkv, salida, video_duration_ns):
        # Se reemplaza solo el video (-D sobre el original): TODO el audio, subtítulos,
        # capítulos y adjuntos del original se conservan tal cual, en todos los idiomas.
        cmd = [self.controller.mkvmerge_path, "-o", salida]
        if video_duration_ns:
            cmd += ["--default-duration", f"0:{video_duration_ns}"]
        cmd += [hevc, "-D", local_mkv]
        return cmd

    def _convertir_pipe(self, local_mkv, tmp_pipe, tmp_mkv, video_duration_ns):
        self._log(" [1/3] dovi_tool: recalculando RPU (modo pipe en RAM)...\n")
        try:
            p1 = popen(
                [
                    self.controller.ffmpeg_path,
                    "-y",
                    "-nostdin",
                    "-loglevel",
                    "error",
                    "-i",
                    local_mkv,
                    "-map",
                    "0:v:0",
                    "-c:v",
                    "copy",
                    "-bsf:v",
                    "hevc_mp4toannexb",
                    "-f",
                    "hevc",
                    "-",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            self.procesos.append(p1)
            p2 = popen(
                [self.controller.dovi_tool_path, "-m", "2", "convert", "--discard", "-", "-o", tmp_pipe],
                stdin=p1.stdout,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.procesos.append(p2)
            p1.stdout.close()
            for line in p2.stderr:
                if line.strip() and self._es_progreso(line):
                    self._inline(f"   ➔ {line.strip()}")
            p2.wait()
            p1.wait()
            self.procesos.remove(p1)
            self.procesos.remove(p2)
            self._log("\n")
        except OSError as e:
            self._log(f" ❌ No se pudo lanzar ffmpeg/dovi_tool: {e}\n")
            return False
        self._check_cancel()
        if p1.returncode != 0 or p2.returncode != 0 or not os.path.exists(tmp_pipe):
            self._log(f" ⚠️ Modo pipe falló (ffmpeg={p1.returncode}, dovi_tool={p2.returncode}).\n")
            return False

        self._log(" [2/3] mkvmerge: re-multiplexando MKV P8 (conservando todas las pistas)...\n")
        rc = self._ejecutar(self._cmd_merge(tmp_pipe, local_mkv, tmp_mkv, video_duration_ns), self._es_progreso)
        return rc in (0, 1)

    def _convertir_disco(self, local_mkv, tmp_raw, tmp_mutado, tmp_mkv, video_duration_ns):
        # Se busca el ID real de la pista de video (no siempre es 0).
        try:
            info = mkv_info(self.controller.mkvmerge_path, local_mkv)
            vid = next(t["id"] for t in info.get("tracks", []) if t.get("type") == "video")
        except Exception as e:
            self._log(f"   ❌ No se pudo identificar la pista de video: {e}\n")
            return False

        self._log("   ➔ [Fallback 1/3] mkvextract: extrayendo pista HEVC...\n")
        rc = self._ejecutar([self.controller.mkvextract_path, "tracks", local_mkv, f"{vid}:{tmp_raw}"], self._es_progreso, "     ")
        if rc != 0 or not os.path.exists(tmp_raw):
            return False

        self._log("   ➔ [Fallback 2/3] dovi_tool: convirtiendo RPU a Perfil 8...\n")
        rc = self._ejecutar(
            [self.controller.dovi_tool_path, "-m", "2", "convert", "--discard", tmp_raw, "-o", tmp_mutado], self._es_progreso, "     "
        )
        self._borrar(tmp_raw)
        if rc != 0 or not os.path.exists(tmp_mutado):
            return False

        self._log("   ➔ [Fallback 3/3] mkvmerge: ensamblando contenedor nuevo...\n")
        rc = self._ejecutar(self._cmd_merge(tmp_mutado, local_mkv, tmp_mkv, video_duration_ns), self._es_progreso, "     ")
        self._borrar(tmp_mutado)
        return rc in (0, 1)

    def _nombre_final(self, nombre_sin_ext, tmp_mkv):
        """Nombre Plex: 'Título (Año) 4K UHD Remux x265 <audio> Dolby Vision.mkv'."""
        # Sin coincidencia segura en TMDB se usa el nombre limpio: "Titulo (Año)".
        ano_archivo = tmdb_client.detectar_ano(nombre_sin_ext)
        limpio = sanear_nombre_archivo(tmdb_client.limpiar_query(nombre_sin_ext, ano_archivo)) or nombre_sin_ext
        base = f"{limpio} ({ano_archivo})" if ano_archivo else limpio
        token = self.controller.cfg.get("api_keys", "tmdb_token")
        if token:
            try:
                r = tmdb_client.identificar_pelicula(token, nombre_sin_ext, idioma="es-MX")
                m = r["movie"]
                if r["estado"] == "Listo" and m:
                    ano = (m.get("release_date") or "").split("-")[0]
                    titulo = sanear_nombre_archivo(m.get("title") or m.get("original_title"))
                    base = f"{titulo} ({ano})" if ano else titulo
                    self._log(f"   🎬 TMDB: {titulo} ({ano}) | score {r['score']}\n")
                elif m:
                    self._log(f"   ⚠️ TMDB dudoso ({m.get('title')} | score {r['score']}). Se usa el nombre del archivo.\n")
            except Exception as e:
                self._log(f"   ⚠️ TMDB no disponible ({e}). Se usa el nombre del archivo.\n")

        tags = []
        try:
            for pista in mkv_info(self.controller.mkvmerge_path, tmp_mkv).get("tracks", []):
                if pista.get("type") != "audio":
                    continue
                codec = (pista.get("codec", "") + " " + pista.get("properties", {}).get("codec_id", "")).lower()
                nombre_p = pista.get("properties", {}).get("track_name", "").lower()
                if "truehd" in codec:
                    tags.append("TrueHD Atmos" if "atmos" in nombre_p or "atmos" in codec else "TrueHD")
                elif "dts" in codec and ("ma" in codec or "hd" in codec or "ma" in nombre_p):
                    tags.append("DTS-HD MA")
        except Exception:
            pass
        audio = " ".join(dict.fromkeys(tags))  # sin duplicados, en orden

        partes = [base, "4K UHD Remux x265", audio, "Dolby Vision"]
        nombre = re.sub(r"\s+", " ", " ".join(p for p in partes if p)).strip()
        return sanear_nombre_archivo(nombre) + ".mkv"
