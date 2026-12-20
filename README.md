# Bunker Media Suite v10.8

Suite de escritorio (Windows) para administrar una biblioteca de remuxes UHD: conversión Dolby Vision P7 → P8.1,
limpieza de metadatos, optimización de pistas de audio, renombrado con TMDB y utilidades de copia.

## Instalación

1. Python 3.11 o superior.
2. `pip install -r requirements.txt`
3. Copia los binarios en `tools/` (ver `tools/INSTRUCCIONES_ENTORNO.txt`).
4. Copia `config/config.example.json` a `config/config.json`, o abre la app y llena **Configuración Global**.
5. `python app.py`

## Reglas de seguridad de archivos

- Ningún módulo reemplaza un original sin **verificar** antes el archivo nuevo (duración ±2 s, número de pistas
  por tipo y, en Dolby Vision, que el resultado sea perfil 8).
- En discos locales el original va a la **papelera**. Si Windows no puede mandarlo, el original no se toca.
- En **unidades de red** (NAS) Windows no tiene papelera, así que el original se aparta a la carpeta oculta
  `.bms_originales` junto a la película. Bórrala tú cuando hayas comprobado el resultado.
- Con *Conservar originales* activado en Configuración, eso mismo se hace también en discos locales.
- Dolby Vision y el Optimizador **conservan todos los idiomas** por defecto: DV solo cambia la pista de video y el
  Optimizador no marca ninguna pista para borrar; tú eliges y ves una simulación del lote antes de empezar.

## Modo simulación

Interruptor **🧪 Modo simulación** abajo del menú. Mientras está activo, ningún módulo modifica archivos: cada uno
muestra lo que haría (Dolby Vision analiza el lote, el Optimizador lista las pistas que quitaría, Gestión de Audio
muestra el comando de mkvmerge, FileBot la lista de renombrados, Mover/Clonar qué copiarían). El título de la ventana
dice [SIMULACIÓN]. No se puede cambiar de modo con un proceso corriendo.

## Reporte FEL/MEL

En Dolby Vision, **🔍 Analizar lote** lee el perfil y el tipo de capa de cada película sin tocarla y guarda un CSV en
`logs/reportes/`. MEL se convierte a P8 sin pérdida; FEL pierde la capa de mejora. Con **Saltar FEL al convertir** la
conversión deja las FEL intactas.

## Estructura

```
app.py                  Ventana principal, cola única de mensajes, candado de trabajos y log a archivo
core/
  config_manager.py     Carga/guardado de config (ruta fija junto a la app, respaldo si se daña)
  file_utils.py         Papelera segura, reemplazo verificado, espacio libre, nombres válidos en Windows
  mkv_tools.py          mkvmerge -J, perfil DV con ffprobe, verificar_salida()
  tmdb_client.py        Búsqueda y puntuación TMDB compartida
  plex_client.py        Refresco de biblioteca Plex
  dovi_analysis.py      Detección FEL/MEL con dovi_tool (extract-rpu + info --summary)
  audio_engine.py       Operaciones de audio con mkvmerge/mkvextract
ui/                     Una pantalla por módulo (solo interfaz y orquestación)
tests/                  Pruebas unitarias de la lógica de core
logs/                   Log diario y registros CSV de renombrados (se crea solo)
```

## Pruebas

```
pip install -r requirements-dev.txt
python -m pytest tests
```
