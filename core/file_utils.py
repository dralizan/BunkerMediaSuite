"""Utilidades de sistema de archivos compartidas por todos los módulos.

Regla de oro de la suite: un archivo original solo se toca cuando el archivo
nuevo ya fue verificado, y nunca se borra de forma permanente sin querer.
"""

import os
import re
import shutil
import sys

ES_WINDOWS = sys.platform.startswith("win")
CARPETA_ORIGINALES = ".bms_originales"


def verificar_integridad_disco(ruta):
    """True si la unidad (o el recurso de red) de la ruta está accesible."""
    if not ruta:
        return False
    drive = os.path.splitdrive(os.path.abspath(ruta))[0]
    if not drive:
        return os.path.exists(os.path.dirname(os.path.abspath(ruta)) or "/")
    return os.path.exists(drive + os.sep)


def es_unidad_red(ruta):
    """True si la ruta está en un recurso de red (UNC o unidad mapeada).

    En recursos de red Windows NO tiene papelera: enviar a la papelera allí
    equivale a borrar para siempre.
    """
    if not ruta:
        return False
    ruta_abs = os.path.abspath(ruta)
    if ruta_abs.startswith("\\\\") or ruta_abs.startswith("//"):
        return True
    if not ES_WINDOWS:
        return False
    try:
        import ctypes

        drive = os.path.splitdrive(ruta_abs)[0] + "\\"
        DRIVE_REMOTE = 4
        return ctypes.windll.kernel32.GetDriveTypeW(drive) == DRIVE_REMOTE
    except Exception:
        return False


def mandar_a_papelera_windows(ruta_archivo):
    """Envía un archivo a la papelera. Devuelve True solo si realmente se movió."""
    if not os.path.exists(ruta_archivo) or not ES_WINDOWS:
        return False
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR),
            ("pTo", wintypes.LPCWSTR),
            ("fFlags", wintypes.UINT),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    FO_DELETE = 3
    FOF_SILENT = 0x4
    FOF_NOCONFIRMATION = 0x10
    FOF_ALLOWUNDO = 0x40
    FOF_NOERRORUI = 0x400

    p_from = os.path.abspath(ruta_archivo) + "\0\0"
    fileop = SHFILEOPSTRUCTW(
        wFunc=FO_DELETE,
        pFrom=p_from,
        fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI,
    )
    res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(fileop))
    return res == 0 and not fileop.fAnyOperationsAborted and not os.path.exists(ruta_archivo)


def apartar_original(ruta_archivo):
    """Mueve el original a una carpeta oculta '.bms_originales' junto a él.

    Se usa en unidades de red (sin papelera) o cuando el usuario pide conservar
    originales. Es un rename dentro del mismo volumen: instantáneo y reversible.
    Devuelve la ruta nueva o None si falló.
    """
    carpeta = os.path.join(os.path.dirname(ruta_archivo), CARPETA_ORIGINALES)
    try:
        os.makedirs(carpeta, exist_ok=True)
        if ES_WINDOWS:
            try:
                import ctypes

                FILE_ATTRIBUTE_HIDDEN = 0x2
                ctypes.windll.kernel32.SetFileAttributesW(carpeta, FILE_ATTRIBUTE_HIDDEN)
            except Exception:
                pass
        destino = ruta_unica(os.path.join(carpeta, os.path.basename(ruta_archivo)))
        os.replace(ruta_archivo, destino)
        return destino
    except OSError:
        return None


def ruta_unica(ruta):
    """Si la ruta existe, devuelve 'nombre (1).ext', 'nombre (2).ext', etc."""
    if not os.path.exists(ruta):
        return ruta
    base, ext = os.path.splitext(ruta)
    n = 1
    while os.path.exists(f"{base} ({n}){ext}"):
        n += 1
    return f"{base} ({n}){ext}"


def espacio_libre(ruta):
    try:
        return shutil.disk_usage(ruta).free
    except OSError:
        return 0


def hay_espacio(ruta_dir, bytes_necesarios, margen=1.05):
    return espacio_libre(ruta_dir) >= int(bytes_necesarios * margen)


def mismo_volumen(ruta_a, ruta_b):
    """True si un os.replace entre ambas rutas sería un simple rename."""
    try:
        dir_a = ruta_a if os.path.isdir(ruta_a) else os.path.dirname(os.path.abspath(ruta_a))
        dir_b = ruta_b if os.path.isdir(ruta_b) else os.path.dirname(os.path.abspath(ruta_b))
        return os.stat(dir_a).st_dev == os.stat(dir_b).st_dev
    except OSError:
        return False


def copiar_con_progreso(origen, destino, etiqueta="COPIA", log_inline=None, cancelado=None):
    """Copia por bloques informando el progreso cada 1 %.

    log_inline(texto): callback opcional para mostrar el progreso.
    cancelado(): callback opcional; si devuelve True se aborta y se borra el parcial.
    """
    total = os.path.getsize(origen)
    escrito = 0
    ultimo_pct = -1
    try:
        with open(origen, "rb") as fsrc, open(destino, "wb") as fdst:
            while True:
                if cancelado and cancelado():
                    raise InterruptedError("Copia cancelada por el usuario")
                buf = fsrc.read(64 * 1024 * 1024)
                if not buf:
                    break
                fdst.write(buf)
                escrito += len(buf)
                pct = 100 if total == 0 else int(escrito * 100 / total)
                if log_inline and pct != ultimo_pct:
                    ultimo_pct = pct
                    log_inline(f"   ➔ [{etiqueta}]: {pct}% completado...")
        shutil.copystat(origen, destino)
    except BaseException:
        if os.path.exists(destino):
            try:
                os.remove(destino)
            except OSError:
                pass
        raise
    if total == 0 and log_inline:
        log_inline(f"   ➔ [{etiqueta}]: 100% completado...")


def reemplazar_original(original, nuevo, destino_final=None, conservar_originales=False, log=None, log_inline=None):
    """Sustituye 'original' por 'nuevo' (ya verificado) de forma segura.

    1. Si 'nuevo' está en otro volumen, primero se copia junto al destino como
       '.bms_tmp' (si la copia falla, el original sigue intacto).
    2. El original se manda a la papelera (disco local) o se aparta a
       '.bms_originales' (unidad de red o conservar_originales=True). Si eso
       falla, se aborta y el original queda intacto.
    3. El temporal se renombra al nombre final, sin pisar otros archivos.

    Devuelve (ok, mensaje, ruta_final).
    """
    log = log or (lambda _t: None)
    destino_final = destino_final or original
    dir_destino = os.path.dirname(os.path.abspath(destino_final))

    # Paso 1: dejar el archivo nuevo en el mismo volumen que el destino.
    if mismo_volumen(nuevo, dir_destino):
        temporal = nuevo
    else:
        temporal = ruta_unica(destino_final + ".bms_tmp")
        if not hay_espacio(dir_destino, os.path.getsize(nuevo)):
            return False, "No hay espacio en el destino para devolver el archivo.", None
        try:
            copiar_con_progreso(nuevo, temporal, "RETORNO", log_inline)
        except Exception as e:
            return False, f"Falló la copia de retorno ({e}). El original no se tocó.", None
        if os.path.getsize(temporal) != os.path.getsize(nuevo):
            os.remove(temporal)
            return False, "La copia de retorno quedó incompleta. El original no se tocó.", None

    # Paso 2: retirar el original.
    if os.path.exists(original):
        if conservar_originales or es_unidad_red(original):
            apartado = apartar_original(original)
            if not apartado:
                return False, f"No se pudo apartar el original. El archivo nuevo quedó en: {temporal}", None
            log(f"   🗂️ Original apartado en: {apartado}\n")
        else:
            if not mandar_a_papelera_windows(original):
                return (
                    False,
                    ("Windows no pudo mandar el original a la papelera, así que no se tocó. " f"El archivo nuevo quedó en: {temporal}"),
                    None,
                )
            log("   🗑️ Original enviado a la papelera de reciclaje.\n")

    # Paso 3: nombre final sin pisar otro archivo.
    final = destino_final if not os.path.exists(destino_final) else ruta_unica(destino_final)
    try:
        os.replace(temporal, final)
    except OSError as e:
        return False, f"No se pudo renombrar al nombre final ({e}). El archivo nuevo quedó en: {temporal}", None
    return True, "OK", final


_INVALIDOS_WINDOWS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVADOS_WINDOWS = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanear_nombre_archivo(texto):
    """Convierte un título en un nombre de archivo válido en Windows.

    ':' se convierte en ' -' (estilo Plex); el resto de caracteres prohibidos
    se elimina. También quita puntos/espacios finales y nombres reservados.
    """
    texto = str(texto or "").strip()
    texto = texto.replace(":", " -")
    texto = _INVALIDOS_WINDOWS.sub("", texto)
    texto = re.sub(r"\s+", " ", texto).strip().rstrip(". ")
    if texto.upper() in _RESERVADOS_WINDOWS:
        texto = f"_{texto}"
    return texto
