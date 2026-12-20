import os
import json
import re
import time
import subprocess

from core.mkv_tools import CREATE_NO_WINDOW, es_hdr


class AudioEngine:
    def __init__(self, mkvmerge_path, mkvextract_path):
        self.mkvmerge_path = mkvmerge_path
        self.mkvextract_path = mkvextract_path
        self.current_process = None
        self._cancel_requested = False
        # Modo simulación: arma el comando pero no lo ejecuta.
        self.simular = False

    def generar_sample(self, ruta_mkv, tiempo_inicio, tiempo_fin, ruta_salida, callback_progreso=None, callback_log=None):
        """
        Genera una muestra ligera (sample) de un rango específico de tiempo
        usando mkvmerge para probar el delay en PotPlayer sin saturar la CPU.
        """
        if not os.path.exists(ruta_mkv):
            return {"success": False, "error": "El archivo de origen no existe"}

        cmd = [self.mkvmerge_path, "--gui-mode", "-o", ruta_salida, "--split", f"parts:{tiempo_inicio}-{tiempo_fin}", ruta_mkv]

        # Llama al ejecutor de subprocesos existente
        return self._ejecutar_comando_con_progreso(cmd, 0, callback_progreso, callback_log)

    def cancelar(self):
        """Mata el proceso activo de mkvmerge o mkvextract inmediatamente."""
        self._cancel_requested = True
        if self.current_process and self.current_process.poll() is None:
            try:
                self.current_process.kill()
            except Exception as e:
                print(f"[AudioEngine] Error al cancelar proceso: {e}")

    def escanear_pistas(self, ruta_mkv):
        """
        Escanea todas las pistas del archivo MKV utilizando mkvmerge -J (JSON).
        Devuelve un diccionario detallado con las pistas, metadatos HDR/DV, capítulos y adjuntos.
        """
        if not os.path.exists(ruta_mkv):
            return {"error": "El archivo no existe", "tracks": [], "chapters": False, "attachments": []}

        try:
            cmd = [self.mkvmerge_path, "-J", ruta_mkv]
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=True,
                creationflags=CREATE_NO_WINDOW,
            )
            datos = json.loads(res.stdout)

            pistas = []
            for track in datos.get("tracks", []):
                p_id = track.get("id")
                p_type = track.get("type")
                codec = track.get("codec", "Desconocido")
                props = track.get("properties", {})

                lang = props.get("language", "und")
                track_name = props.get("track_name", "")
                default_track = props.get("default_track", False)
                forced_track = props.get("forced_track", False)

                channels = props.get("audio_channels")
                samplerate = props.get("audio_sampling_frequency")

                hdr_info = ""
                if p_type == "video":
                    # mkvmerge no reporta Dolby Vision de forma fiable; para eso se usa ffprobe.
                    # HDR se detecta por la curva de transferencia real (16 = PQ, 18 = HLG).
                    if es_hdr(props):
                        hdr_info = "HDR (PQ)" if props.get("color_transfer_characteristics") == 16 else "HDR (HLG)"

                pistas.append(
                    {
                        "id": p_id,
                        "type": p_type,
                        "codec": codec,
                        "language": lang,
                        "name": track_name,
                        "default": default_track,
                        "forced": forced_track,
                        "channels": channels,
                        "samplerate": samplerate,
                        "hdr_info": hdr_info,
                        "properties": props,
                    }
                )

            chapters = len(datos.get("chapters", [])) > 0
            attachments = datos.get("attachments", [])

            return {
                "tracks": pistas,
                "container": datos.get("container", {}),
                "chapters": chapters,
                "attachments": attachments,
                "file_name": os.path.basename(ruta_mkv),
                "file_size": os.path.getsize(ruta_mkv),
            }

        except Exception as e:
            return {"error": str(e), "tracks": [], "chapters": False, "attachments": []}

    def _ejecutar_comando_con_progreso(self, cmd, total_bytes=0, callback_progreso=None, callback_log=None):
        """
        Ejecuta subproceso capturando stdout/stderr línea por línea.
        Calcula el % de progreso, velocidad (MB/s) y tiempo restante (ETA).
        """
        if self.simular:
            if callback_log:
                callback_log("🧪 SIMULACIÓN: este es el comando que se ejecutaría (no se ejecuta):\n" + subprocess.list2cmdline(cmd) + "\n")
            return {"success": True, "canceled": False, "simulado": True, "cmd": cmd}

        self._cancel_requested = False
        start_time = time.time()

        if callback_log:
            callback_log(f"Ejecutando comando: {' '.join(cmd)}\n")

        try:
            self.current_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=CREATE_NO_WINDOW,
            )

            pct_pattern = re.compile(r"(?:Progress:|#GUI#progress)\s*(\d+)%")

            for line in iter(self.current_process.stdout.readline, ""):
                if self._cancel_requested:
                    break

                line_str = line.strip()
                if not line_str:
                    continue

                if callback_log:
                    callback_log(f"{line_str}\n")

                match = pct_pattern.search(line_str)
                if match:
                    pct = float(match.group(1))
                    elapsed = time.time() - start_time

                    processed_bytes = (pct / 100.0) * total_bytes if total_bytes > 0 else 0
                    speed_mbs = (processed_bytes / (1024 * 1024)) / elapsed if elapsed > 0 else 0.0

                    if pct > 0 and elapsed > 0:
                        total_estimated_time = elapsed / (pct / 100.0)
                        eta_seconds = max(0, int(total_estimated_time - elapsed))
                    else:
                        eta_seconds = 0

                    if callback_progreso:
                        callback_progreso(
                            {
                                "porcentaje": pct,
                                "speed_mbs": speed_mbs,
                                "processed_mb": processed_bytes / (1024 * 1024),
                                "total_mb": total_bytes / (1024 * 1024),
                                "eta_seconds": eta_seconds,
                                "elapsed_seconds": int(elapsed),
                            }
                        )

            self.current_process.stdout.close()
            return_code = self.current_process.wait()

            if self._cancel_requested:
                if callback_log:
                    callback_log("⚠️ Operación cancelada por el usuario.\n")
                return {"success": False, "canceled": True, "error": "Cancelado por el usuario"}

            if return_code in (0, 1):  # Code 1 en mkvmerge indica éxito con advertencias menores
                if callback_progreso:
                    callback_progreso(
                        {
                            "porcentaje": 100.0,
                            "speed_mbs": 0,
                            "processed_mb": total_bytes / (1024 * 1024) if total_bytes else 0,
                            "total_mb": total_bytes / (1024 * 1024) if total_bytes else 0,
                            "eta_seconds": 0,
                            "elapsed_seconds": int(time.time() - start_time),
                        }
                    )
                return {"success": True, "canceled": False, "warnings": return_code == 1}
            else:
                return {"success": False, "canceled": False, "error": f"El proceso terminó con código de error {return_code}"}

        except Exception as e:
            return {"success": False, "canceled": False, "error": str(e)}
        finally:
            self.current_process = None

    def aplicar_delay(self, ruta_mkv, track_id, delay_ms, ruta_salida, callback_progreso=None, callback_log=None):
        """
        Aplica un retardo (+/- ms) preservando intactas las pistas de video, audio, subs, caps y adjuntos.
        """
        if not os.path.exists(ruta_mkv):
            return {"success": False, "error": "El archivo de origen no existe"}

        total_bytes = os.path.getsize(ruta_mkv)
        cmd = [self.mkvmerge_path, "--gui-mode", "-o", ruta_salida]

        if track_id == "TODAS":
            scan = self.escanear_pistas(ruta_mkv)
            pistas_audio = [t for t in scan.get("tracks", []) if t.get("type") == "audio"]
            for p in pistas_audio:
                cmd.extend(["--sync", f"{p['id']}:{delay_ms}"])
        else:
            cmd.extend(["--sync", f"{track_id}:{delay_ms}"])

        cmd.append(ruta_mkv)
        return self._ejecutar_comando_con_progreso(cmd, total_bytes, callback_progreso, callback_log)

    def extraer_pista(self, ruta_mkv, track_id, ruta_salida, callback_progreso=None, callback_log=None):
        """
        Extrae una pista específica usando mkvextract.
        """
        if not os.path.exists(ruta_mkv):
            return {"success": False, "error": "El archivo MKV no existe"}

        total_bytes = os.path.getsize(ruta_mkv)
        cmd = [self.mkvextract_path, ruta_mkv, "tracks", f"{track_id}:{ruta_salida}"]
        return self._ejecutar_comando_con_progreso(cmd, total_bytes, callback_progreso, callback_log)

    def inyectar_o_reemplazar_audio(
        self,
        ruta_mkv_base,
        ruta_audio_ext,
        ruta_salida,
        reemplazar_track_id=None,
        track_name=None,
        language="spa",
        set_default=False,
        set_forced=False,
        callback_progreso=None,
        callback_log=None,
    ):
        """
        Inyecta o reemplaza una pista de audio en un MKV manteniendo todo el contenido y metadatos intactos.
        """
        if not os.path.exists(ruta_mkv_base) or not os.path.exists(ruta_audio_ext):
            return {"success": False, "error": "Archivo de origen no encontrado"}

        total_bytes = os.path.getsize(ruta_mkv_base) + os.path.getsize(ruta_audio_ext)
        scan = self.escanear_pistas(ruta_mkv_base)
        if scan.get("error"):
            return {"success": False, "error": scan["error"]}
        pistas = scan.get("tracks", [])
        reemplazo = None if reemplazar_track_id in (None, "") else int(reemplazar_track_id)

        cmd = [self.mkvmerge_path, "--gui-mode", "-o", ruta_salida]

        # --- Archivo 0: el MKV base. En mkvmerge las opciones se aplican al
        # archivo que viene DESPUÉS, por eso van antes de ruta_mkv_base.
        if reemplazo is not None:
            cmd.extend(["--audio-tracks", f"!{reemplazo}"])
        if set_default:
            # Solo una pista de audio por defecto: se apaga en las demás.
            for t in pistas:
                if t["type"] == "audio" and t["id"] != reemplazo:
                    cmd.extend(["--default-track-flag", f"{t['id']}:0"])
        cmd.append(ruta_mkv_base)

        # --- Archivo 1: el audio externo (pista 0 dentro de ese archivo).
        if language:
            cmd.extend(["--language", f"0:{language}"])
        if track_name:
            cmd.extend(["--track-name", f"0:{track_name}"])
        cmd.extend(["--default-track-flag", f"0:{'1' if set_default else '0'}"])
        cmd.extend(["--forced-display-flag", f"0:{'1' if set_forced else '0'}"])
        cmd.append(ruta_audio_ext)

        # Orden final: video, audios (la nueva ocupa el lugar de la reemplazada o va
        # al final de los audios), subtítulos y el resto.
        orden = []
        nueva_colocada = False
        for tipo in ("video", "audio", "subtitles"):
            for t in pistas:
                if t["type"] != tipo:
                    continue
                if t["id"] == reemplazo:
                    orden.append("1:0")
                    nueva_colocada = True
                    continue
                orden.append(f"0:{t['id']}")
            if tipo == "audio" and not nueva_colocada:
                orden.append("1:0")
                nueva_colocada = True
        cmd.extend(["--track-order", ",".join(orden)])

        return self._ejecutar_comando_con_progreso(cmd, total_bytes, callback_progreso, callback_log)

    def inyectar_audio(self, ruta_mkv_base, ruta_audio_ext, ruta_salida, callback_progreso=None, callback_log=None):
        """Alias para mantener compatibilidad hacia atrás con el código existente."""
        return self.inyectar_o_reemplazar_audio(
            ruta_mkv_base=ruta_mkv_base,
            ruta_audio_ext=ruta_audio_ext,
            ruta_salida=ruta_salida,
            callback_progreso=callback_progreso,
            callback_log=callback_log,
        )

    def remux_avanzado_pistas(
        self,
        ruta_mkv,
        ruta_salida,
        pistas_a_incluir=None,
        modificaciones_pistas=None,
        orden_pistas=None,
        callback_progreso=None,
        callback_log=None,
    ):
        """
        Reorganiza pistas, elimina no seleccionadas, modifica flags/nombres/idiomas y ajusta orden.
        """
        if not os.path.exists(ruta_mkv):
            return {"success": False, "error": "El archivo de origen no existe"}

        total_bytes = os.path.getsize(ruta_mkv)
        cmd = [self.mkvmerge_path, "--gui-mode", "-o", ruta_salida]

        if modificaciones_pistas:
            for tid, mods in modificaciones_pistas.items():
                if "lang" in mods and mods["lang"]:
                    cmd.extend(["--language", f"{tid}:{mods['lang']}"])
                if "name" in mods and mods["name"] is not None:
                    cmd.extend(["--track-name", f"{tid}:{mods['name']}"])
                if "default" in mods:
                    cmd.extend(["--default-track-flag", f"{tid}:{'1' if mods['default'] else '0'}"])
                if "forced" in mods:
                    cmd.extend(["--forced-display-flag", f"{tid}:{'1' if mods['forced'] else '0'}"])

        if pistas_a_incluir is not None:
            videos = [str(p) for p in pistas_a_incluir.get("video", [])]
            audios = [str(p) for p in pistas_a_incluir.get("audio", [])]
            subs = [str(p) for p in pistas_a_incluir.get("subtitles", [])]

            if videos:
                cmd.extend(["--video-tracks", ",".join(videos)])
            else:
                cmd.append("--no-video")

            if audios:
                cmd.extend(["--audio-tracks", ",".join(audios)])
            else:
                cmd.append("--no-audio")

            if subs:
                cmd.extend(["--subtitle-tracks", ",".join(subs)])
            else:
                cmd.append("--no-subtitles")

        if orden_pistas:
            cmd.extend(["--track-order", ",".join(orden_pistas)])

        cmd.append(ruta_mkv)

        return self._ejecutar_comando_con_progreso(cmd, total_bytes, callback_progreso, callback_log)


def obtener_extension_audio(codec_str):
    """Mapea el nombre del codec a su extensión de archivo recomendada."""
    codec_lower = str(codec_str).lower()
    if "e-ac-3" in codec_lower or "eac3" in codec_lower:
        return ".eac3"
    elif "ac-3" in codec_lower or "ac3" in codec_lower:
        return ".ac3"
    elif "dts" in codec_lower:
        return ".dts"
    elif "truehd" in codec_lower:
        return ".thd"
    elif "flac" in codec_lower:
        return ".flac"
    elif "aac" in codec_lower:
        return ".m4a"
    elif "opus" in codec_lower:
        return ".opus"
    elif "pcm" in codec_lower:
        return ".wav"
    elif "mp3" in codec_lower:
        return ".mp3"
    return ".mka"
