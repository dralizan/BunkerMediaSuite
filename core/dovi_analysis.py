"""Análisis de capas Dolby Vision (FEL / MEL) sin modificar el archivo.

Perfil 7 trae una capa de mejora (EL):
- MEL (Minimal Enhancement Layer): la capa no aporta imagen. Convertir a P8 no pierde nada.
- FEL (Full Enhancement Layer): la capa sí aporta información (hasta 12 bits). Convertir a P8
  la descarta; la imagen sigue siendo Dolby Vision válido, pero no idéntica al disco.

Se extrae el RPU de los primeros cuadros con dovi_tool y se lee su resumen.
"""

import os
import re
import subprocess
import time

from core.mkv_tools import formato_video, popen, run

FRAMES_ANALISIS = 240  # ~10 s de video: suficiente para leer el tipo de capa


def parsear_resumen(texto):
    """Lee la línea 'Profile: 7 (FEL)' del resumen de 'dovi_tool info -s'.

    Devuelve 'FEL', 'MEL', 'FEL+MEL' o None si no hay perfil 7.
    """
    m = re.search(r"Profiles?:\s*([^\n]+)", texto or "")
    if not m:
        return None
    linea = m.group(1)
    tipos = set(re.findall(r"\b(FEL|MEL)\b", linea))
    if tipos == {"FEL", "MEL"}:
        return "FEL+MEL"
    return tipos.pop() if tipos else None


def parsear_perfil(texto):
    """Primer perfil que aparece en 'Profile: 7 (FEL)' / 'Profiles: 8, 7 (MEL)'."""
    m = re.search(r"Profiles?:\s*(\d+)", texto or "")
    return m.group(1) if m else None


def analizar_capa(dovi_tool, ffmpeg, mkv, carpeta_tmp, frames=FRAMES_ANALISIS):
    """Devuelve {'tipo': 'FEL'|'MEL'|'FEL+MEL'|None, 'resumen': str, 'error': str|None}."""
    rpu = os.path.join(carpeta_tmp, f"bms_rpu_{os.getpid()}_{int(time.time() * 1000)}.bin")
    try:
        # 1) dovi_tool lee el MKV directamente.
        res = run([dovi_tool, "extract-rpu", "-l", str(frames), mkv, "-o", rpu])
        if res.returncode != 0 or not os.path.exists(rpu) or os.path.getsize(rpu) == 0:
            # 2) Respaldo: ffmpeg entrega el HEVC por pipe (versiones viejas de dovi_tool).
            p1 = popen(
                [
                    ffmpeg,
                    "-nostdin",
                    "-loglevel",
                    "error",
                    "-i",
                    mkv,
                    "-map",
                    "0:v:0",
                    "-frames:v",
                    str(frames),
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
            res = run([dovi_tool, "extract-rpu", "-", "-o", rpu], stdin=p1.stdout)
            p1.stdout.close()
            p1.wait()
            if res.returncode != 0 or not os.path.exists(rpu):
                return {"tipo": None, "resumen": "", "error": (res.stderr or res.stdout or "extract-rpu falló").strip()[-300:]}

        info = run([dovi_tool, "info", "-i", rpu, "-s"])
        if info.returncode != 0:
            return {"tipo": None, "resumen": "", "error": (info.stderr or "dovi_tool info falló").strip()[-300:]}
        m = re.search(r"Profiles?:[^\n]*", info.stdout)
        return {
            "tipo": parsear_resumen(info.stdout),
            "perfil": parsear_perfil(info.stdout),
            "resumen": m.group(0).strip() if m else "",
            "error": None,
        }
    except OSError as e:
        return {"tipo": None, "resumen": "", "error": str(e)}
    finally:
        if os.path.exists(rpu):
            try:
                os.remove(rpu)
            except OSError:
                pass


def detectar_dolby_vision(ffprobe, dovi_tool, ffmpeg, ruta, carpeta_tmp):
    """Detección completa: ffprobe primero y, si no ve Dolby Vision o es P7, se lee el RPU.

    Devuelve dict: perfil, compat, capa, transfer, fuente ('ffprobe'|'rpu'|''), resumen, error.
    """
    r = {"perfil": None, "compat": None, "capa": None, "transfer": "", "fuente": "", "resumen": "", "error": None}
    try:
        fv = formato_video(ffprobe, ruta)
        r.update(perfil=fv["dv_profile"], compat=fv["dv_compat"], transfer=fv["transfer"])
        if r["perfil"]:
            r["fuente"] = "ffprobe"
    except Exception as e:
        r["error"] = f"ffprobe: {e}"

    # Si ffprobe no ve DV (o es P7, para saber FEL/MEL), se confirma leyendo el RPU del bitstream.
    if r["perfil"] in (None, "7"):
        capa = analizar_capa(dovi_tool, ffmpeg, ruta, carpeta_tmp)
        if capa.get("perfil"):
            if r["perfil"] is None:
                r["fuente"] = "rpu"
            r["perfil"] = r["perfil"] or capa["perfil"]
            r["capa"] = capa["tipo"]
            r["resumen"] = capa["resumen"]
        elif r["perfil"] == "7":
            r["error"] = capa.get("error")
    return r


def describir_formato(perfil, compat=None, capa=None, transfer=""):
    """Texto legible: 'Dolby Vision P7 FEL', 'Dolby Vision P8.1', 'HDR10 (sin Dolby Vision)', 'SDR'..."""
    if perfil:
        texto = f"Dolby Vision P{perfil}"
        if perfil == "8" and compat in (1, 2, 4):
            texto += f".{compat}"
        if perfil == "7":
            texto += f" {capa}" if capa else " (capa sin leer)"
        return texto
    t = (transfer or "").lower()
    if t == "smpte2084":
        return "HDR10 (sin Dolby Vision)"
    if t == "arib-std-b67":
        return "HLG (sin Dolby Vision)"
    return "SDR (sin Dolby Vision)"


def recomendacion(perfil, capa):
    if perfil is None:
        return "No se toca (no tiene Dolby Vision)"
    if perfil == "8":
        return "Ya es perfil 8: no se toca"
    if perfil != "7":
        return f"Perfil {perfil}: no soportado"
    if capa == "MEL":
        return "Convertir: sin pérdida (MEL)"
    if capa in ("FEL", "FEL+MEL"):
        return "Convertir descarta la capa FEL: decide tú"
    return "Perfil 7: no se pudo leer la capa"
