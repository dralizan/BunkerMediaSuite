import copy
import json
import os
import shutil
import time

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(APP_DIR, "config", "config.json")

# Sin credenciales: los tokens se escriben desde la pestaña Configuración Global.
DEFAULT_CONFIG = {
    "api_keys": {"tmdb_token": ""},
    "plex": {
        "enabled": False,
        "ip": "",
        "token": "",
        "section_id": "1",
        "section_id_series": "",
        "refrescar_solo_carpeta": False,
    },
    "paths": {"staging_nvme_dir": ""},
    "seguridad": {"conservar_originales": False},
}


class ConfigManager:
    def __init__(self, config_path=CONFIG_PATH):
        # Ruta absoluta basada en la carpeta de la app, no en la carpeta de trabajo:
        # así un acceso directo nunca crea un config.json vacío en otro sitio.
        self.config_path = os.path.abspath(config_path)
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        self.aviso_carga = ""
        self.config = self._load_config()

    def _load_config(self):
        config = copy.deepcopy(DEFAULT_CONFIG)
        if not os.path.exists(self.config_path):
            return config
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                datos = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            # No se sobrescribe: se respalda el archivo dañado para recuperar los tokens a mano.
            respaldo = f"{self.config_path}.danado_{time.strftime('%Y%m%d_%H%M%S')}"
            try:
                shutil.copy2(self.config_path, respaldo)
            except OSError:
                respaldo = "(no se pudo respaldar)"
            self.aviso_carga = (
                f"config.json no se pudo leer ({e}).\nSe respaldó en: {respaldo}\n"
                "Se usarán valores vacíos hasta que guardes la configuración."
            )
            return config
        for seccion, valores in datos.items():
            if isinstance(valores, dict):
                config.setdefault(seccion, {}).update(valores)
            else:
                config[seccion] = valores
        return config

    def get(self, section, key=None):
        if key:
            return self.config.get(section, {}).get(key, "")
        return self.config.get(section)

    def update(self, section, key, value):
        self.config.setdefault(section, {})[key] = value

    def save(self):
        # Escritura atómica: primero a .tmp y luego reemplazo.
        tmp = self.config_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.config, f, indent=4, ensure_ascii=False)
        os.replace(tmp, self.config_path)
