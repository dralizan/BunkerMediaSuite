from core.audio_engine import AudioEngine

PISTAS = [
    {"id": 0, "type": "video"},
    {"id": 1, "type": "audio"},
    {"id": 2, "type": "audio"},
    {"id": 3, "type": "subtitles"},
]


def _motor(monkeypatch, tmp_path):
    base = tmp_path / "base.mkv"
    audio = tmp_path / "nuevo.ac3"
    base.write_bytes(b"x")
    audio.write_bytes(b"y")
    eng = AudioEngine("mkvmerge", "mkvextract")
    monkeypatch.setattr(eng, "escanear_pistas", lambda _r: {"tracks": PISTAS})
    capturado = {}
    monkeypatch.setattr(eng, "_ejecutar_comando_con_progreso", lambda cmd, *a, **k: capturado.setdefault("cmd", cmd) and {"success": True})
    return eng, str(base), str(audio), capturado


def test_reemplazo_aplica_al_mkv_base_y_conserva_posicion(monkeypatch, tmp_path):
    eng, base, audio, cap = _motor(monkeypatch, tmp_path)
    eng.inyectar_o_reemplazar_audio(base, audio, "out.mkv", reemplazar_track_id=1, set_default=True)
    cmd = cap["cmd"]
    # "!1" debe ir ANTES del MKV base (las opciones aplican al siguiente archivo)
    assert cmd.index("!1") < cmd.index(base) < cmd.index(audio)
    assert cmd[cmd.index("--track-order") + 1] == "0:0,1:0,0:2,0:3"
    # la otra pista de audio deja de ser predeterminada
    assert "2:0" in cmd[: cmd.index(base)]


def test_inyeccion_va_despues_de_los_audios(monkeypatch, tmp_path):
    eng, base, audio, cap = _motor(monkeypatch, tmp_path)
    eng.inyectar_o_reemplazar_audio(base, audio, "out.mkv")
    cmd = cap["cmd"]
    assert "--audio-tracks" not in cmd
    assert cmd[cmd.index("--track-order") + 1] == "0:0,0:1,0:2,1:0,0:3"


def test_modo_simulacion_no_ejecuta(monkeypatch, tmp_path):
    base = tmp_path / "base.mkv"
    base.write_bytes(b"x")
    eng = AudioEngine("no-existe-mkvmerge", "mkvextract")
    eng.simular = True
    logs = []
    res = eng.aplicar_delay(str(base), 1, -250, str(tmp_path / "out.mkv"), callback_log=logs.append)
    assert res["success"] and res["simulado"]
    assert not (tmp_path / "out.mkv").exists()
    assert "--sync" in logs[0] and "1:-250" in logs[0]
