import os

from core import file_utils
from core.file_utils import reemplazar_original, ruta_unica, sanear_nombre_archivo


def test_sanear_quita_caracteres_prohibidos():
    assert sanear_nombre_archivo('Star Wars: Episode IV "A New Hope" <1977>?') == "Star Wars - Episode IV A New Hope 1977"
    assert sanear_nombre_archivo("Who Framed Roger Rabbit?...") == "Who Framed Roger Rabbit"
    assert sanear_nombre_archivo("AC/DC | Live \\ 1991") == "ACDC Live 1991"
    assert sanear_nombre_archivo("CON") == "_CON"


def test_ruta_unica(tmp_path):
    f = tmp_path / "a.mkv"
    assert ruta_unica(str(f)) == str(f)
    f.write_text("x")
    assert ruta_unica(str(f)) == str(tmp_path / "a (1).mkv")


def _crear(tmp_path, nombre, contenido):
    p = tmp_path / nombre
    p.write_bytes(contenido)
    return str(p)


def test_si_la_papelera_falla_el_original_no_se_toca(tmp_path, monkeypatch):
    original = _crear(tmp_path, "peli.mkv", b"original")
    nuevo = _crear(tmp_path, "nuevo.mkv", b"nuevo")
    monkeypatch.setattr(file_utils, "mandar_a_papelera_windows", lambda _r: False)
    monkeypatch.setattr(file_utils, "es_unidad_red", lambda _r: False)
    ok, msg, final = reemplazar_original(original, nuevo)
    assert not ok and final is None
    assert open(original, "rb").read() == b"original"
    assert os.path.exists(nuevo)


def test_papelera_ok_reemplaza(tmp_path, monkeypatch):
    original = _crear(tmp_path, "peli.mkv", b"original")
    nuevo = _crear(tmp_path, "nuevo.mkv", b"nuevo")

    def papelera(ruta):
        os.remove(ruta)
        return True

    monkeypatch.setattr(file_utils, "mandar_a_papelera_windows", papelera)
    monkeypatch.setattr(file_utils, "es_unidad_red", lambda _r: False)
    ok, _msg, final = reemplazar_original(original, nuevo)
    assert ok and final == original
    assert open(original, "rb").read() == b"nuevo"


def test_unidad_red_aparta_original_en_vez_de_borrar(tmp_path, monkeypatch):
    original = _crear(tmp_path, "peli.mkv", b"original")
    nuevo = _crear(tmp_path, "nuevo.mkv", b"nuevo")
    llamado = []
    monkeypatch.setattr(file_utils, "mandar_a_papelera_windows", lambda r: llamado.append(r) or True)
    monkeypatch.setattr(file_utils, "es_unidad_red", lambda _r: True)
    destino = str(tmp_path / "Peli (2020).mkv")
    ok, _msg, final = reemplazar_original(original, nuevo, destino)
    assert ok and final == destino and not llamado
    apartado = tmp_path / file_utils.CARPETA_ORIGINALES / "peli.mkv"
    assert apartado.read_bytes() == b"original"
    assert open(destino, "rb").read() == b"nuevo"


def test_no_pisa_un_archivo_existente_con_el_nombre_final(tmp_path, monkeypatch):
    original = _crear(tmp_path, "peli.mkv", b"original")
    nuevo = _crear(tmp_path, "nuevo.mkv", b"nuevo")
    otro = _crear(tmp_path, "Peli (2020).mkv", b"otro")
    monkeypatch.setattr(file_utils, "es_unidad_red", lambda _r: False)
    ok, _msg, final = reemplazar_original(original, nuevo, otro, conservar_originales=True)
    assert ok and final == str(tmp_path / "Peli (2020) (1).mkv")
    assert open(otro, "rb").read() == b"otro"


def test_copia_archivo_vacio_no_divide_entre_cero(tmp_path):
    origen = _crear(tmp_path, "vacio.bin", b"")
    destino = str(tmp_path / "copia.bin")
    vistos = []
    file_utils.copiar_con_progreso(origen, destino, "T", vistos.append)
    assert os.path.exists(destino) and vistos
