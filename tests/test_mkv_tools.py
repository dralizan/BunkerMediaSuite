import json
import os
import stat
import sys
import textwrap

import pytest

from core import mkv_tools


def test_leer_porcentaje():
    assert mkv_tools.leer_porcentaje("#GUI#progress 45%") == 45
    assert mkv_tools.leer_porcentaje("Progress: 7%") == 7
    assert mkv_tools.leer_porcentaje("Progreso: 100%") == 100
    assert mkv_tools.leer_porcentaje("algo 50% sin prefijo") is None


def test_es_hdr():
    assert mkv_tools.es_hdr({"color_transfer_characteristics": 16})
    assert mkv_tools.es_hdr({"color_transfer_characteristics": 18})
    assert not mkv_tools.es_hdr({"color_transfer_characteristics": 1, "num_index_entries": 5000})
    assert not mkv_tools.es_hdr({})


@pytest.fixture
def falso_mkvmerge(tmp_path):
    """Script que imita 'mkvmerge -J' leyendo un .json junto al archivo pedido."""
    if sys.platform.startswith("win"):
        pytest.skip("el falso mkvmerge usa shebang")
    script = tmp_path / "mkvmerge"
    script.write_text(textwrap.dedent(f"""\
        #!{sys.executable}
        import sys
        print(open(sys.argv[2] + ".json").read())
    """))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def _info(duracion_s, audio=2, subs=3, video=1):
    tracks = [{"type": "video"}] * video + [{"type": "audio"}] * audio + [{"type": "subtitles"}] * subs
    return {"container": {"properties": {"duration": int(duracion_s * 1e9)}}, "tracks": tracks}


def _mkv(tmp_path, nombre, info):
    p = tmp_path / nombre
    p.write_bytes(b"\0" * (2 * 1024 * 1024))
    (tmp_path / (nombre + ".json")).write_text(json.dumps(info))
    return str(p)


def test_verificar_ok(tmp_path, falso_mkvmerge):
    nuevo = _mkv(tmp_path, "n.mkv", _info(7200.5))
    ok, motivo = mkv_tools.verificar_salida(falso_mkvmerge, _info(7200), nuevo)
    assert ok, motivo


def test_verificar_detecta_duracion_corta(tmp_path, falso_mkvmerge):
    nuevo = _mkv(tmp_path, "n.mkv", _info(3600))
    ok, motivo = mkv_tools.verificar_salida(falso_mkvmerge, _info(7200), nuevo)
    assert not ok and "Duración" in motivo


def test_verificar_detecta_audio_perdido(tmp_path, falso_mkvmerge):
    nuevo = _mkv(tmp_path, "n.mkv", _info(7200, audio=1))
    ok, motivo = mkv_tools.verificar_salida(falso_mkvmerge, _info(7200), nuevo)
    assert not ok and "audio" in motivo


def test_verificar_archivo_vacio(tmp_path, falso_mkvmerge):
    p = tmp_path / "vacio.mkv"
    p.write_bytes(b"")
    ok, motivo = mkv_tools.verificar_salida(falso_mkvmerge, _info(7200), str(p))
    assert not ok
