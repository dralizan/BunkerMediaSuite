import json
import os

from core.config_manager import ConfigManager


def test_sin_credenciales_por_defecto(tmp_path):
    cfg = ConfigManager(str(tmp_path / "config.json"))
    assert cfg.get("plex", "token") == ""
    assert cfg.get("api_keys", "tmdb_token") == ""


def test_json_danado_se_respalda_y_no_se_pierde(tmp_path):
    ruta = tmp_path / "config.json"
    ruta.write_text("{ roto")
    cfg = ConfigManager(str(ruta))
    assert cfg.aviso_carga
    respaldos = [f for f in os.listdir(tmp_path) if ".danado_" in f]
    assert respaldos and (tmp_path / respaldos[0]).read_text() == "{ roto"


def test_mezcla_con_valores_nuevos(tmp_path):
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps({"plex": {"token": "abc", "enabled": True}}))
    cfg = ConfigManager(str(ruta))
    assert cfg.get("plex", "token") == "abc"
    assert cfg.get("seguridad", "conservar_originales") is False
    cfg.update("plex", "ip", "1.2.3.4")
    cfg.save()
    assert json.loads(ruta.read_text())["plex"]["ip"] == "1.2.3.4"
