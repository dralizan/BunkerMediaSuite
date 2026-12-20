# Cambios v10.7 → v10.8

## El reporte muestra el formato completo
- Columna **formato** en pantalla y en el CSV: `Dolby Vision P7 FEL`, `Dolby Vision P7 MEL`, `Dolby Vision P8.1`
  (o P8.2 / P8.4), `Dolby Vision P5`, `HDR10 (sin Dolby Vision)`, `HLG (sin Dolby Vision)` o `SDR (sin Dolby Vision)`.
- El resumen final cuenta por formato, por ejemplo: `DV P7 FEL: 3 | DV P7 MEL: 5 | DV P8.1: 2 | HDR10: 4`.
- La conversión también escribe el formato de cada película en el log.

## Detección más robusta
- ffprobe ahora revisa **todas** las pistas de video e ignora portadas guardadas como adjunto (antes solo veía la primera
  pista y pedía un subconjunto de datos que algunas versiones de ffprobe no devuelven).
- Si ffprobe no ve Dolby Vision, se **confirma leyendo el RPU** con dovi_tool. Si lo encuentra, el reporte lo dice
  ("ffprobe no lo vio; se confirmó leyendo el RPU") y la película se trata como Dolby Vision. Columna `detectado_por` en el CSV.
- La verificación final (que el resultado sea P8) usa el mismo respaldo.
- FileBot usa la misma detección que el módulo Dolby Vision.

## Pruebas
- 26 pruebas unitarias y prueba de interfaz con los 7 casos: P7 FEL, P7 MEL (con ffprobe sin ver DV), P8.1, P5, HDR10, SDR
  y P8 con portada como primera pista de video.

---

# Cambios v10.6 → v10.7

## Reporte FEL/MEL (Dolby Vision)
- Botón **🔍 Analizar lote (FEL/MEL) sin modificar**: por película muestra perfil DV, tipo de capa (FEL, MEL o ambas),
  pistas que se conservarían, si alcanza el espacio en el NVMe, el nombre final y una recomendación.
- Guarda un CSV (separado por `;`, se abre directo en Excel) en `logs/reportes/dolby_vision_FECHA.csv`.
- Cómo se detecta: `dovi_tool extract-rpu -l 240` lee solo los primeros ~10 s del MKV y `dovi_tool info -s` dice
  "Profile: 7 (FEL)" o "(MEL)". Si tu dovi_tool no acepta MKV directo, se usa ffmpeg por pipe. Tarda unos segundos por película.
- Casilla **Saltar FEL al convertir** (apagada por defecto): la conversión deja intactas las películas FEL.
- La conversión normal ahora también escribe en el log qué capa tenía cada película.

## Modo simulación (toda la app)
- Interruptor **🧪 Modo simulación** abajo del menú, con aviso amarillo y "[SIMULACIÓN]" en el título.
  No se puede cambiar de modo con un proceso corriendo.
- Qué hace cada módulo en simulación:
  - **Dolby Vision**: "Iniciar conversión" hace el análisis completo y genera el reporte; no copia ni convierte.
  - **Optimizador**: lista por película qué pistas quitaría y cuántas quedarían.
  - **Gestión de Audio** (delay, sample, extraer, inyectar/reemplazar, gestor): muestra el comando exacto de
    mkvmerge/mkvextract y el resultado esperado, sin ejecutarlo.
  - **FileBot**: lista los renombrados (y lo que revertiría "Deshacer") sin tocar nada.
  - **Mover**: qué se movería y qué se saltaría.
  - **Clonar**: cuántos archivos se copiarían o actualizarían y cuántos GB.
  - **Sanitizador**: resume los cambios de la previsualización sin escribirlos.
- El log diario marca los procesos hechos en simulación.

## Pruebas
- 24 pruebas unitarias (nuevas: lectura del resumen de dovi_tool y simulación del motor de audio).
- Prueba completa de la interfaz con herramientas simuladas: análisis FEL/MEL, conversión con "Saltar FEL" y
  todos los módulos en simulación comprobando que ningún archivo cambió.

---

# Cambios v10.5 → v10.6

Correcciones de la revisión del 20/12/2026, en el mismo orden. Política aplicada: **conservar todos los idiomas**.

## P0 · Críticos

1. **Credenciales fuera del código.** `config_manager.py` ya no trae token ni IP de Plex. El zip no incluye
   `config.json`; se incluye `config/config.example.json` vacío y un `.gitignore`. Los tokens se ocultan con ••• en pantalla.
   → Conserva tu `config/config.json` actual al copiar esta versión.
2. **Nada se reemplaza sin verificar.** Nueva `verificar_salida()` (duración ±2 s, pistas por tipo, perfil DV 8) y
   `reemplazar_original()`: si la papelera falla, el original no se toca; en unidades de red el original se aparta a
   `.bms_originales` en lugar de borrarse. Aplica a Dolby Vision, Optimizador, Delay, Inyectar/Reemplazar y Gestor de pistas.
   Nueva opción *Conservar originales* en Configuración.
3. **Todos los idiomas se conservan.** Dolby Vision ya no filtra audio ni subtítulos: solo cambia el video.
   El Optimizador no marca nada por defecto (solo señala posibles comentarios) y conserva todos los subtítulos.
4. **Espacio.** Dolby Vision exige ~3× el tamaño para copiar al NVMe y ~2× para los temporales en modo directo;
   si no hay, salta la película. Gestión de Audio ahora sí mide el espacio libre.
5. **Errores por película.** Cada archivo va en `try/finally`: un fallo afecta solo a esa película, se limpian los
   temporales y el botón siempre se reactiva.

## P1 · Estabilidad

6. **Una sola cola de mensajes** en `app.py` (se quitó el reemplazo que hacía Dolby Vision). Registra errores en el
   log en vez de ocultarlos y nunca se detiene. Maneja `log_inline` y `activar_rename`.
7. **Tkinter solo en el hilo principal.** Los hilos usan `controller.en_ui()`. Afecta a DV (aviso final), Optimizador
   (el análisis ya no crea widgets), FileBot y Gestión de Audio.
8. **Candado de trabajos.** Con un proceso activo no se puede cambiar de módulo ni lanzar otro. Al cerrar la ventana
   se pide confirmación.
9. **Reemplazar audio funciona.** `--audio-tracks !ID` se aplica al MKV base; la pista nueva ocupa el lugar de la
   reemplazada (o va después de los audios) y, si se marca como predeterminada, se apaga en las demás.
10. **HDR** se detecta por la curva de transferencia (PQ/HLG), no por `num_index_entries`.
11. **Nombres válidos en Windows** con una sola función `sanear_nombre_archivo()` (quita `\ " < > | ? *`, puntos finales
    y nombres reservados). Se corrigió `replace("CN")`, que cortaba palabras.
12. **DV usa la puntuación de FileBot** (`core/tmdb_client.py`). Si la coincidencia es dudosa usa "Título (Año)" del
    nombre del archivo. Se mantuvo tu plantilla "4K UHD Remux x265".
13. **Configuración robusta.** Ruta fija junto a la app, respaldo automático si el JSON se daña y guardado atómico.
14. **Mover** nunca sobrescribe (avisa y salta repetidos). **Clonar** usa Robocopy en Windows (`/E /J /XO`, nunca borra
    en el destino) con respaldo a `copytree`. La copia con progreso ya no falla con archivos de 0 bytes.
15. **FileBot** guarda un CSV por lote en `logs/renombrados/` y tiene botón **Deshacer último renombrado**. No pisa
    archivos existentes ni dos propuestas iguales, y junta los errores en un solo aviso.

## P2 · Mantenibilidad

16. Se quitaron los duplicados de la raíz (`audio_engine.py`, `audio_frame.py`, `dovi_frame.py`), los `__pycache__`
    y el archivo `SansungNVMEBios`.
17. Lógica compartida en `core/`: `tmdb_client.py`, `plex_client.py`, `mkv_tools.py`, `file_utils.py`.
    Delay usa `engine.aplicar_delay`.
18. `requirements.txt`, `README.md`, pruebas en `tests/` (21), log diario en `logs/`, aviso de herramientas faltantes
    al arrancar, indentación uniforme (black, 4 espacios). En Gestión de Audio cada pestaña tiene su propio archivo
    (antes cargar un MKV en una pestaña cambiaba el de las demás).
19. Botón **Cancelar** en Dolby Vision y Optimizador; **simulación del lote** en el Optimizador antes de empezar;
    refresco de Plex opcional solo por carpeta y campo para la sección de Series.

## Pendiente

- Reporte FEL/MEL antes de convertir: necesita extraer el RPU con dovi_tool por película. Lo dejé fuera para no
  alargar el proceso.
- FileBot aún hace sus propias llamadas HTTP a TMDB (la puntuación ya es compartida).
