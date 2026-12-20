"""Cliente TMDB compartido (búsqueda + puntuación de coincidencias).

Antes existían tres búsquedas distintas (Dolby Vision, Optimizador y FileBot).
Ahora todas usan este módulo y el mismo sistema de puntuación de FileBot.
"""

import os
import re
import unicodedata

import requests

URL_BASE = "https://api.themoviedb.org/3"
SCORE_MINIMO = 80

_PALABRAS_BASURA = [
    r"\bUHD\s*remux\b",
    r"\bBDremux\b",
    r"\bremux\b",
    r"\bBDrip\b",
    r"\bBRrip\b",
    r"\bBluRay\b",
    r"\bUHD\b",
    r"\b4K\b",
    r"\b2160p\b",
    r"\b1080p\b",
    r"\b720p\b",
    r"\bSD\b",
    r"\bx265\b",
    r"\bx264\b",
    r"\bHEVC\b",
    r"\bAVC\b",
    r"\bAV1\b",
    r"\bVP9\b",
    r"\bDolby\b",
    r"\bVision\b",
    r"\bDV\b",
    r"\bDoVi\b",
    r"\bAtmos\b",
    r"\bTrueHD\b",
    r"\bDTS-HD\b",
    r"\bDTS-X\b",
    r"\bDTS\b",
    r"\bMA\b",
    r"\bDigital\b",
    r"\bPlus\b",
    r"\bDDP\b",
    r"\bEAC3\b",
    r"\bFLAC\b",
    r"\bPCM\b",
    r"\bAAC\b",
    r"\bOpus\b",
    r"\bMP3\b",
    r"\bHDR\b",
    r"\bHDR10\b",
    r"\bHDR10\+",
    r"\b120\s*fps\b",
    r"\b60\s*fps\b",
    r"\b48\s*fps\b",
    r"\b3D\b",
    r"\bExtended\b",
    r"\bUncensored\b",
    r"\bOpen\s*Matte\b",
    r"\bNoir\s*Edition\b",
    r"\bRemastered\b",
    r"\bUnrated\b",
    r"\bUncut\b",
    r"\bDirectors\s*Cut\b",
    r"\bSpecial\s*Edition\b",
    r"\bspa\b",
    r"\beng\b",
    r"\blatino\b",
    r"\bdual\b",
    r"\bCN\b",
]


def normalizar_unicode_basico(texto):
    """Convierte símbolos comunes de nombres de película a texto buscable."""
    if texto is None:
        return ""
    reemplazos = {
        "¹": "1",
        "²": "2",
        "³": "3",
        "⁴": "4",
        "⁵": "5",
        "⁶": "6",
        "⁷": "7",
        "⁸": "8",
        "⁹": "9",
        "⁰": "0",
        "Ⅲ": "3",
        "Ⅱ": "2",
        "Ⅳ": "4",
        "Ⅴ": "5",
        "：": ":",
        "–": "-",
        "—": "-",
        "_": " ",
        ".": " ",
    }
    for viejo, nuevo in reemplazos.items():
        texto = texto.replace(viejo, nuevo)
    return texto


def normalizar_para_comparar(texto):
    texto = normalizar_unicode_basico(str(texto or ""))
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = texto.lower()
    texto = re.sub(r"[^a-z0-9]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def detectar_ano(nombre):
    m = re.search(r"\b(19|20)\d{2}\b", nombre or "")
    return m.group(0) if m else ""


def limpiar_query(nombre_archivo, ano=""):
    """Consulta limpia para TMDB sin destruir títulos raros como [REC]²."""
    base = os.path.splitext(nombre_archivo)[0]
    base = normalizar_unicode_basico(base)
    if ano:
        base = base.split(ano)[0]
    base = re.sub(r"[\[\]\(\)]", " ", base)
    base = re.sub(r"^[A-Za-z\s]+'s\s+", "", base)
    for p in _PALABRAS_BASURA:
        base = re.sub(p, "", base, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", base).strip(" -")


def calcular_score(item, query_limpia, ano_detectado="", es_tv=False):
    """Puntúa un resultado de TMDB (película o serie). Devuelve (score, razón)."""
    title = item.get("name" if es_tv else "title") or ""
    original = item.get("original_name" if es_tv else "original_title") or ""
    fecha = item.get("first_air_date" if es_tv else "release_date") or "0000"
    ano_r = fecha.split("-")[0]

    q = normalizar_para_comparar(query_limpia)
    candidatos = [normalizar_para_comparar(title), normalizar_para_comparar(original)]
    score = 0
    razones = []

    if ano_detectado:
        if ano_r == ano_detectado:
            score += 100
            razones.append("año exacto")
        else:
            score -= 120
            razones.append(f"año distinto {ano_r}")

    for cand in candidatos:
        if not cand:
            continue
        if cand == q:
            score += 90
            razones.append("título exacto")
            break
        if q and (q in cand or cand in q):
            score += 45
            razones.append("título contenido")
            break

    q_words = set(q.split())
    mejor = 0.0
    for cand in candidatos:
        c_words = set(cand.split())
        if q_words and c_words:
            mejor = max(mejor, len(q_words & c_words) / len(q_words))
    if mejor:
        score += int(mejor * 35)
        razones.append(f"similitud {int(mejor * 100)}%")

    try:
        score += min(int(float(item.get("popularity", 0)) // 20), 5)
    except (TypeError, ValueError):
        pass

    return score, ", ".join(razones) if razones else "sin señales fuertes"


def ordenar_resultados(items, query_limpia, ano_detectado="", es_tv=False):
    evaluados = []
    for it in items:
        score, razon = calcular_score(it, query_limpia, ano_detectado, es_tv)
        evaluados.append((score, razon, it))
    evaluados.sort(key=lambda x: x[0], reverse=True)
    return evaluados


def _headers(token):
    return {"accept": "application/json", "Authorization": f"Bearer {token}"}


def buscar(token, query, ano="", es_tv=False, idioma="en-US", timeout=5):
    """Busca en TMDB. Reintenta sin año si no hay resultados."""
    url = f"{URL_BASE}/search/{'tv' if es_tv else 'movie'}"
    params = {"query": query, "language": idioma, "page": 1}
    if ano:
        params["first_air_date_year" if es_tv else "year"] = ano
    r = requests.get(url, headers=_headers(token), params=params, timeout=timeout)
    r.raise_for_status()
    resultados = r.json().get("results", [])
    if not resultados and ano:
        params.pop("first_air_date_year" if es_tv else "year", None)
        r = requests.get(url, headers=_headers(token), params=params, timeout=timeout)
        r.raise_for_status()
        resultados = r.json().get("results", [])
    return resultados


def identificar_pelicula(token, nombre_archivo, idioma="en-US"):
    """Identifica una película a partir del nombre de archivo.

    Devuelve dict con: movie (o None), score, razon, estado
    ('Listo', 'Revisión manual', 'Nulo').
    """
    ano = detectar_ano(nombre_archivo)
    query = limpiar_query(nombre_archivo, ano)
    resultados = buscar(token, query, ano, idioma=idioma)
    if not resultados:
        return {"movie": None, "score": 0, "razon": "sin resultados", "estado": "Nulo", "query": query, "ano": ano}
    score, razon, m = ordenar_resultados(resultados, query, ano)[0]
    ano_r = (m.get("release_date") or "0000").split("-")[0]
    if (ano and ano_r != ano) or score < SCORE_MINIMO:
        estado = "Revisión manual"
    else:
        estado = "Listo"
    return {"movie": m, "score": score, "razon": razon, "estado": estado, "query": query, "ano": ano}
