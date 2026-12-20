"""Notificaciones a Plex Media Server."""

import requests


def refrescar_biblioteca(cfg, carpeta=None, log=None, section_key="section_id"):
    """Pide a Plex que reescanee la sección.

    Si 'carpeta' se indica y plex.refrescar_solo_carpeta es true, solo se
    reescanea esa carpeta (más rápido). La ruta debe ser la misma que ve el
    servidor de Plex.
    """
    log = log or (lambda _t: None)
    if not cfg.get("plex", "enabled"):
        return False
    ip = cfg.get("plex", "ip")
    token = cfg.get("plex", "token")
    seccion = cfg.get("plex", section_key) or cfg.get("plex", "section_id")
    if not (ip and token and seccion):
        log(" [Plex API] Falta IP, token o sección en Configuración Global.\n")
        return False

    params = {"X-Plex-Token": token}
    if carpeta and cfg.get("plex", "refrescar_solo_carpeta"):
        params["path"] = carpeta
    try:
        r = requests.get(
            f"http://{ip}:32400/library/sections/{seccion}/refresh",
            params=params,
            timeout=5,
        )
        r.raise_for_status()
        log(" [Plex API] Servidor notificado. Escaneo en cola de Plex. 🚀\n")
        return True
    except requests.HTTPError as e:
        codigo = e.response.status_code if e.response is not None else "?"
        motivo = "token inválido" if codigo == 401 else f"HTTP {codigo}"
        log(f" [Plex API] Plex rechazó la petición ({motivo}).\n")
    except requests.RequestException:
        log(" [Plex API] Servidor fuera de alcance.\n")
    return False
