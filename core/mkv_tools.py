"""Acceso a mkvmerge/ffprobe y verificación de archivos resultantes.

Ningún módulo debe reemplazar un original sin pasar antes por verificar_salida().
"""

import json
import os
import re
import subprocess
import sys

# En Windows evita que cada subproceso abra una consola negra.
CREATE_NO_WINDOW = 0x08000000 if sys.platform.startswith("win") else 0

_PCT = re.compile(r"(?:#GUI#progress|Progress:|Progreso:)\s*(\d+)%")


def run(cmd, **kwargs):
    kwargs.setdefault("capture_output", True)
    kwargs.setdefault("text", True)
    kwargs.setdefault("encoding", "utf-8")
    kwargs.setdefault("errors", "replace")
    kwargs.setdefault("creationflags", CREATE_NO_WINDOW)
    return subprocess.run(cmd, **kwargs)


def popen(cmd, **kwargs):
    kwargs.setdefault("creationflags", CREATE_NO_WINDOW)
    return subprocess.Popen(cmd, **kwargs)


def leer_porcentaje(linea):
    """Extrae el % de una línea de progreso de mkvmerge/mkvextract (o None)."""
    m = _PCT.search(linea or "")
    return float(m.group(1)) if m else None


def mkv_info(mkvmerge_path, ruta):
    """Devuelve el JSON de 'mkvmerge -J'. Lanza RuntimeError si falla."""
    res = run([mkvmerge_path, "-J", ruta])
    if res.returncode not in (0, 1):
        raise RuntimeError((res.stderr or res.stdout or "mkvmerge -J falló").strip())
    try:
        return json.loads(res.stdout)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"Salida de mkvmerge ilegible: {e}") from e


def duracion_segundos(info):
    ns = (info or {}).get("container", {}).get("properties", {}).get("duration") or 0
    return ns / 1_000_000_000


def contar_pistas(info):
    conteo = {"video": 0, "audio": 0, "subtitles": 0}
    for t in (info or {}).get("tracks", []):
        if t.get("type") in conteo:
            conteo[t["type"]] += 1
    return conteo


def es_hdr(props):
    """HDR real según la curva de transferencia (16 = PQ/HDR10, 18 = HLG)."""
    try:
        return int(props.get("color_transfer_characteristics", -1)) in (16, 18)
    except (TypeError, ValueError):
        return False


def formato_video(ffprobe_path, ruta):
    """Lee el formato de la pista de video principal con ffprobe.

    Revisa TODAS las pistas de video (ignora portadas/adjuntos) y devuelve:
    {'dv_profile': '7'|'8'|'5'|None, 'dv_compat': int|None, 'transfer': str}
    'dv_compat' es dv_bl_signal_compatibility_id (1 = P8.1, 2 = P8.2, 4 = P8.4).
    """
    resultado = {"dv_profile": None, "dv_compat": None, "transfer": ""}
    if not ffprobe_path or not os.path.exists(ffprobe_path):
        return resultado
    res = run([ffprobe_path, "-v", "error", "-select_streams", "v", "-show_streams", "-of", "json", ruta])
    if res.returncode != 0:
        raise RuntimeError((res.stderr or "ffprobe falló").strip())
    datos = json.loads(res.stdout or "{}")
    principal = None
    for stream in datos.get("streams", []):
        if (stream.get("disposition") or {}).get("attached_pic"):
            continue  # portada guardada como adjunto
        if principal is None:
            principal = stream
        for side in stream.get("side_data_list", []) or []:
            if side.get("dv_profile") is not None and resultado["dv_profile"] is None:
                resultado["dv_profile"] = str(side.get("dv_profile")).strip()
                try:
                    resultado["dv_compat"] = int(side.get("dv_bl_signal_compatibility_id"))
                except (TypeError, ValueError):
                    pass
    if principal is not None:
        resultado["transfer"] = principal.get("color_transfer", "") or ""
    return resultado


def perfil_dolby_vision(ffprobe_path, ruta):
    """Perfil DV según ffprobe ('7', '8', '5', ...) o None."""
    return formato_video(ffprobe_path, ruta)["dv_profile"]


def verificar_salida(mkvmerge_path, info_original, ruta_nueva, esperado=None, tolerancia_s=2.0, ffprobe_path=None, perfil_dv_esperado=None):
    """Comprueba que un MKV recién generado es utilizable antes de reemplazar.

    - existe y no está vacío
    - mkvmerge puede leerlo
    - la duración coincide con el original (± tolerancia_s)
    - el número de pistas por tipo coincide con 'esperado'
      (por defecto: las mismas que el original)
    - opcional: el perfil Dolby Vision es el esperado

    Devuelve (ok, motivo).
    """
    if not os.path.exists(ruta_nueva):
        return False, "El archivo nuevo no existe."
    if os.path.getsize(ruta_nueva) < 1024 * 1024:
        return False, "El archivo nuevo pesa menos de 1 MB."

    try:
        info_nueva = mkv_info(mkvmerge_path, ruta_nueva)
    except Exception as e:
        return False, f"mkvmerge no pudo leer el archivo nuevo: {e}"

    dur_o = duracion_segundos(info_original)
    dur_n = duracion_segundos(info_nueva)
    if dur_o > 0 and abs(dur_o - dur_n) > tolerancia_s:
        return False, f"Duración distinta: original {dur_o:.1f}s, nuevo {dur_n:.1f}s."

    esperado = esperado or contar_pistas(info_original)
    actual = contar_pistas(info_nueva)
    for tipo, n in esperado.items():
        if n is not None and actual.get(tipo, 0) != n:
            return False, f"Pistas de {tipo}: se esperaban {n} y hay {actual.get(tipo, 0)}."

    if perfil_dv_esperado is not None:
        try:
            perfil = perfil_dolby_vision(ffprobe_path, ruta_nueva)
        except Exception as e:
            return False, f"No se pudo leer el perfil Dolby Vision del nuevo archivo: {e}"
        if perfil != str(perfil_dv_esperado):
            return False, f"El nuevo archivo es perfil DV {perfil}, se esperaba {perfil_dv_esperado}."

    return True, "OK"


def verificar_herramientas(controller):
    """Lista de herramientas faltantes en tools/ (nombre, ruta)."""
    requeridas = [
        ("ffmpeg", controller.ffmpeg_path),
        ("ffprobe", controller.ffprobe_path),
        ("ffplay", controller.ffplay_path),
        ("dovi_tool", controller.dovi_tool_path),
        ("mkvmerge", controller.mkvmerge_path),
        ("mkvextract", controller.mkvextract_path),
        ("mkvpropedit", controller.mkvpropedit_path),
    ]
    return [(n, r) for n, r in requeridas if not os.path.exists(r)]
