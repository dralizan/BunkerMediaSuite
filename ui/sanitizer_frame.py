import os
import json
import re
import subprocess
import threading
import queue
import customtkinter as ctk
from tkinter import filedialog, messagebox


class SanitizerFrame(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color="transparent")
        self.controller = controller
        self.archivos = []
        self.preview_items = []
        self.sugerencias_limpieza = []
        self.ui_queue = queue.Queue()

        ctk.CTkLabel(self, text="🛡️ Sanitizador In-Place de Metadatos MKV", font=("Arial", 22, "bold"), text_color="#3a86ff").pack(
            pady=20, padx=30, anchor="w"
        )

        frame_top = ctk.CTkFrame(self, fg_color="#1e293b")
        frame_top.pack(fill="x", padx=30, pady=10)

        ctk.CTkButton(
            frame_top, text="📄 Cargar Archivos MKV", fg_color="#3a86ff", hover_color="#2563eb", command=self.cargar_archivos
        ).pack(side="left", padx=(15, 5), pady=15)

        ctk.CTkButton(frame_top, text="📁 Cargar Carpeta", fg_color="#A66C00", hover_color="#784e00", command=self.cargar_carpeta).pack(
            side="left", padx=5, pady=15
        )

        self.lbl_conteo = ctk.CTkLabel(frame_top, text="0 archivos seleccionados", text_color="#ffffff")
        self.lbl_conteo.pack(side="left", padx=15)

        frame_config = ctk.CTkFrame(self, fg_color="#0f172a")
        frame_config.pack(fill="x", padx=30, pady=10)

        ctk.CTkLabel(frame_config, text="Texto exacto a eliminar:", text_color="#94a3b8", font=("Arial", 12, "bold")).pack(
            anchor="w", padx=20, pady=(15, 5)
        )

        self.entry_spam = ctk.CTkEntry(
            frame_config, placeholder_text="Ej: www.paginadedescargas.com", width=560, fg_color="#1e293b", text_color="#ffffff"
        )
        self.entry_spam.pack(anchor="w", padx=20, pady=(0, 8))

        frame_sugerencias = ctk.CTkFrame(frame_config, fg_color="transparent")
        frame_sugerencias.pack(fill="x", padx=20, pady=(0, 12))

        ctk.CTkLabel(frame_sugerencias, text="Sugerencias detectadas en metadata:", text_color="#94a3b8", font=("Arial", 11, "bold")).pack(
            side="left", padx=(0, 8)
        )

        self.combo_sugerencias = ctk.CTkComboBox(
            frame_sugerencias,
            values=["Primero usa 👁️ Mostrar nombres internos"],
            width=380,
            state="disabled",
            fg_color="#1e293b",
            text_color="#ffffff",
        )
        self.combo_sugerencias.pack(side="left", padx=(0, 8))
        self.combo_sugerencias.set("Primero usa 👁️ Mostrar nombres internos")

        self.btn_usar_sugerencia = ctk.CTkButton(
            frame_sugerencias,
            text="Usar",
            width=70,
            state="disabled",
            fg_color="#10b981",
            hover_color="#059669",
            command=self.usar_sugerencia_actual,
        )
        self.btn_usar_sugerencia.pack(side="left")

        self.chk_global = ctk.CTkCheckBox(
            frame_config, text="Limpiar título global del contenedor", text_color="#ffffff", fg_color="#3a86ff"
        )
        self.chk_global.pack(anchor="w", padx=25, pady=4)
        self.chk_global.select()

        self.chk_tracks = ctk.CTkCheckBox(
            frame_config, text="Limpiar nombres de pistas: video, audio y subtítulos", text_color="#ffffff", fg_color="#3a86ff"
        )
        self.chk_tracks.pack(anchor="w", padx=25, pady=4)
        self.chk_tracks.select()

        self.chk_case_insensitive = ctk.CTkCheckBox(
            frame_config, text="Ignorar mayúsculas/minúsculas", text_color="#ffffff", fg_color="#3a86ff"
        )
        self.chk_case_insensitive.pack(anchor="w", padx=25, pady=4)
        self.chk_case_insensitive.select()

        self.chk_limpieza_residuos = ctk.CTkCheckBox(
            frame_config, text="Limpiar espacios y separadores sobrantes (- | / [] () {})", text_color="#ffffff", fg_color="#3a86ff"
        )
        self.chk_limpieza_residuos.pack(anchor="w", padx=25, pady=4)
        self.chk_limpieza_residuos.select()

        self.chk_recursivo = ctk.CTkCheckBox(
            frame_config, text="Al cargar carpeta, buscar MKV también en subcarpetas", text_color="#ffffff", fg_color="#3a86ff"
        )
        self.chk_recursivo.pack(anchor="w", padx=25, pady=(4, 18))
        self.chk_recursivo.select()

        self.btn_inspect = ctk.CTkButton(
            self,
            text="👁️ Mostrar nombres internos de video, audio y subtítulos",
            state="disabled",
            fg_color="#7c3aed",
            hover_color="#5b21b6",
            height=36,
            font=("Arial", 13, "bold"),
            command=self.lanzar_inspeccion_metadata,
        )
        self.btn_inspect.pack(fill="x", padx=30, pady=(0, 8))

        frame_acciones = ctk.CTkFrame(self, fg_color="transparent")
        frame_acciones.pack(fill="x", padx=30, pady=8)

        self.btn_preview = ctk.CTkButton(
            frame_acciones,
            text="🔍 Escanear / Previsualizar Cambios",
            state="disabled",
            fg_color="#3a86ff",
            hover_color="#2563eb",
            height=40,
            font=("Arial", 13, "bold"),
            command=self.lanzar_previsualizacion,
        )
        self.btn_preview.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.btn_apply = ctk.CTkButton(
            frame_acciones,
            text="⚡ Aplicar Limpieza In-Place",
            state="disabled",
            fg_color="#ef4444",
            hover_color="#dc2626",
            height=40,
            font=("Arial", 13, "bold"),
            command=self.confirmar_y_lanzar_aplicacion,
        )
        self.btn_apply.pack(side="right", fill="x", expand=True, padx=(8, 0))

        self.txt_log = ctk.CTkTextbox(self, height=350, fg_color="#0b0f17", text_color="#3a86ff", font=("Courier New", 12))
        self.txt_log.pack(fill="both", expand=True, padx=30, pady=10)

        self.after(100, self.procesar_cola_local)

    def procesar_cola_local(self):
        try:
            while True:
                msg = self.ui_queue.get_nowait()
                tipo = msg.get("tipo")

                if tipo == "log":
                    self.txt_log.insert("end", msg.get("texto", ""))
                    self.txt_log.see("end")

                elif tipo == "limpiar":
                    self.txt_log.delete("1.0", "end")

                elif tipo == "botones":
                    if "inspect" in msg:
                        self.btn_inspect.configure(state=msg["inspect"])
                    if "preview" in msg:
                        self.btn_preview.configure(state=msg["preview"])
                    if "apply" in msg:
                        self.btn_apply.configure(state=msg["apply"])

                elif tipo == "sugerencias":
                    valores = msg.get("valores", [])
                    if valores:
                        self.combo_sugerencias.configure(values=valores, state="normal")
                        self.combo_sugerencias.set(valores[0])
                        self.btn_usar_sugerencia.configure(state="normal")
                    else:
                        self.combo_sugerencias.configure(values=["Sin sugerencias detectadas"], state="disabled")
                        self.combo_sugerencias.set("Sin sugerencias detectadas")
                        self.btn_usar_sugerencia.configure(state="disabled")

                elif tipo == "conteo":
                    self.lbl_conteo.configure(text=msg.get("texto", ""), text_color=msg.get("color", "#ffffff"))

                elif tipo == "info":
                    messagebox.showinfo(msg.get("titulo", "Información"), msg.get("texto", ""))

                elif tipo == "error":
                    messagebox.showerror(msg.get("titulo", "Error"), msg.get("texto", ""))

        except queue.Empty:
            pass
        finally:
            # Si el módulo ya se cerró, el ciclo se detiene en lugar de lanzar errores.
            if self.winfo_exists():
                self.after(100, self.procesar_cola_local)

    def _ui_log(self, texto):
        self.ui_queue.put({"tipo": "log", "texto": texto})

    def usar_sugerencia_actual(self):
        valor = self.combo_sugerencias.get().strip()
        if not valor or valor.startswith("Primero usa") or valor.startswith("Sin sugerencias"):
            return
        self.entry_spam.delete(0, "end")
        self.entry_spam.insert(0, valor)

    def _validar_mkvmerge(self):
        mkvmerge_path = getattr(self.controller, "mkvmerge_path", "")
        if not mkvmerge_path or not os.path.exists(mkvmerge_path):
            return False, "No se encontró mkvmerge.exe. Revisa la ruta configurada en tools."
        return True, ""

    def _extraer_sugerencias_de_texto(self, texto):
        if not texto:
            return []
        texto = str(texto)
        patrones = [
            r"(?:https?://)?(?:www\.)?[A-Za-z0-9][A-Za-z0-9._-]*\.[A-Za-z]{2,}(?:/[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]*)?",
            r"@[A-Za-z0-9._-]{3,}",
        ]
        encontrados = []
        for patron in patrones:
            for match in re.findall(patron, texto, flags=re.IGNORECASE):
                valor = str(match).strip().strip(" ,;:-_|[](){}<>")

                # Extracción e inyección automatizada de dominios base limpios
                if "." in valor and not valor.startswith("@"):
                    match_dominio = re.match(r"^(?:https?://)?(?:www\.)?[A-Za-z0-9._-]+\.[A-Za-z]{2,}", valor, flags=re.IGNORECASE)
                    if match_dominio:
                        dom_base = match_dominio.group(0).strip()
                        if len(dom_base) >= 4 and dom_base not in encontrados:
                            encontrados.append(dom_base)

                if len(valor) >= 4 and valor not in encontrados:
                    encontrados.append(valor)
        return encontrados

    def _track_label(self, tipo):
        return {
            "video": "Video",
            "audio": "Audio",
            "subtitles": "Subtítulo",
        }.get(tipo, tipo or "Desconocido")

    def _selector_track_propedit(self, tipo, contador):
        prefijos = {"video": "v", "audio": "a", "subtitles": "s"}
        return f"{prefijos.get(tipo, '?')}{contador}"

    def lanzar_inspeccion_metadata(self):
        if not self.archivos:
            messagebox.showerror("Sin archivos", "Primero carga archivos MKV o una carpeta.")
            return

        ok, error = self._validar_mkvmerge()
        if not ok:
            messagebox.showerror("Herramienta faltante", error)
            return

        self.btn_inspect.configure(state="disabled")
        self.btn_apply.configure(state="disabled")
        self.preview_items = []
        self.txt_log.delete("1.0", "end")
        self.txt_log.insert("end", "--- INSPECTOR DE NOMBRES INTERNOS MKV ---\n")
        self.txt_log.insert("end", "Aquí verás título global, nombres de video, audio y subtítulos.\n")
        self.txt_log.insert("end", "Copia una URL o usa una sugerencia para llenar el campo de limpieza.\n\n")
        threading.Thread(target=self._worker_inspeccionar_metadata, daemon=True).start()

    def _worker_inspeccionar_metadata(self):
        mkvmerge_path = getattr(self.controller, "mkvmerge_path", "")
        sugerencias = []

        for idx, pelicula in enumerate(self.archivos, 1):
            nombre_archivo = os.path.basename(pelicula)
            self._ui_log(f"\n[{idx}/{len(self.archivos)}] {nombre_archivo}\n")

            try:
                res_j = subprocess.run(
                    [mkvmerge_path, "-J", pelicula], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True
                )
                estructura = json.loads(res_j.stdout)
            except Exception as e:
                self._ui_log(f"  ❌ Error leyendo estructura EBML: {str(e)}\n")
                continue

            titulo_global = estructura.get("container", {}).get("properties", {}).get("title", "") or ""
            if titulo_global:
                self._ui_log(f"  🧾 Título global: {titulo_global}\n")
                for sug in self._extraer_sugerencias_de_texto(titulo_global):
                    if sug not in sugerencias:
                        sugerencias.append(sug)
            else:
                self._ui_log("  🧾 Título global: [sin título]\n")

            contadores_tipo = {"video": 0, "audio": 0, "subtitles": 0}
            hay_pistas = False

            for pista in estructura.get("tracks", []):
                p_tipo = pista.get("type")
                if p_tipo not in contadores_tipo:
                    continue

                hay_pistas = True
                contadores_tipo[p_tipo] += 1
                idx_propedit = self._selector_track_propedit(p_tipo, contadores_tipo[p_tipo])
                props = pista.get("properties", {})
                nombre_pista = props.get("track_name", "") or ""
                lang = props.get("language", "und") or "und"
                codec = pista.get("codec", "Desconocido") or "Desconocido"
                canales = props.get("audio_channels")
                extra = ""
                if p_tipo == "audio" and canales:
                    if canales == 2:
                        extra = " | 2.0"
                    elif canales > 2:
                        extra = f" | {canales - 1}.1"
                    else:
                        extra = f" | {canales} canal"

                mostrar_nombre = nombre_pista if nombre_pista else "[sin nombre de pista]"
                self._ui_log(
                    f"  • {self._track_label(p_tipo)} {idx_propedit} | lang={lang.upper()} | codec={codec}{extra}\n"
                    f"    Nombre: {mostrar_nombre}\n"
                )

                for sug in self._extraer_sugerencias_de_texto(nombre_pista):
                    if sug not in sugerencias:
                        sugerencias.append(sug)

            if not hay_pistas:
                self._ui_log("  ⚠️ No se encontraron pistas de video/audio/subtítulos en el JSON. Bonito misterio, gracias MKV.\n")

        self.sugerencias_limpieza = sugerencias
        self._ui_log("\n🏁 ==================================================\n")
        self._ui_log(" ➔ INSPECCIÓN COMPLETADA.\n")
        if sugerencias:
            self._ui_log(f" ➔ Sugerencias encontradas: {len(sugerencias)}\n")
            for sug in sugerencias[:30]:
                self._ui_log(f"    - {sug}\n")
            if len(sugerencias) > 30:
                self._ui_log(f"    ... y {len(sugerencias) - 30} más.\n")
        else:
            self._ui_log(" ➔ No se detectaron URLs o marcas obvias. Igual puedes copiar texto del log manualmente.\n")
        self._ui_log(" ==================================================\n")

        self.ui_queue.put({"tipo": "sugerencias", "valores": sugerencias[:50]})
        self.ui_queue.put({"tipo": "botones", "inspect": "normal", "preview": "normal", "apply": "disabled"})

    def cargar_archivos(self):
        rutas = filedialog.askopenfilenames(filetypes=[("Video MKV", "*.mkv")])
        if rutas:
            self._asignar_archivos(list(rutas), origen="archivos")

    def cargar_carpeta(self):
        carpeta = filedialog.askdirectory(title="Selecciona carpeta con archivos MKV")
        if not carpeta:
            return

        archivos = []
        if self.chk_recursivo.get():
            for root, _, files in os.walk(carpeta):
                for nombre in files:
                    if nombre.lower().endswith(".mkv"):
                        archivos.append(os.path.join(root, nombre))
        else:
            try:
                archivos = [os.path.join(carpeta, nombre) for nombre in os.listdir(carpeta) if nombre.lower().endswith(".mkv")]
            except OSError as e:
                messagebox.showerror("Error leyendo carpeta", str(e))
                return

        archivos = sorted(archivos, key=lambda x: x.lower())
        if not archivos:
            messagebox.showwarning("Sin MKV", "No se encontraron archivos .mkv en la carpeta seleccionada.")
            return

        self._asignar_archivos(archivos, origen="carpeta")

    def _asignar_archivos(self, archivos, origen):
        self.archivos = archivos
        self.preview_items = []
        self.lbl_conteo.configure(text=f"{len(archivos)} archivos seleccionados", text_color="#ffffff")
        self.btn_inspect.configure(state="normal")
        self.btn_preview.configure(state="normal")
        self.btn_apply.configure(state="disabled")
        self.sugerencias_limpieza = []
        self.combo_sugerencias.configure(values=["Primero usa 👁️ Mostrar nombres internos"], state="disabled")
        self.combo_sugerencias.set("Primero usa 👁️ Mostrar nombres internos")
        self.btn_usar_sugerencia.configure(state="disabled")
        self.txt_log.delete("1.0", "end")
        self.txt_log.insert("end", f"--- POOL DE SANITIZADO CARGADO DESDE {origen.upper()} ---\n")
        for archivo in archivos[:200]:
            self.txt_log.insert("end", f"• En cola: {os.path.basename(archivo)}\n")
        if len(archivos) > 200:
            self.txt_log.insert(
                "end", f"... y {len(archivos) - 200} archivos más. No los imprimo todos porque tampoco somos una impresora fiscal.\n"
            )
        self.txt_log.see("end")

    def _resolver_mkvpropedit_path(self):
        path = getattr(self.controller, "mkvpropedit_path", "")

        if path and os.path.exists(path):
            return path

        mkvmerge_path = getattr(self.controller, "mkvmerge_path", "")
        if mkvmerge_path:
            candidato = os.path.join(os.path.dirname(mkvmerge_path), "mkvpropedit.exe")
            if os.path.exists(candidato):
                return candidato

        return path or "mkvpropedit.exe"

    def _validar_herramientas(self):
        mkvmerge_path = getattr(self.controller, "mkvmerge_path", "")
        mkvpropedit_path = self._resolver_mkvpropedit_path()

        if not mkvmerge_path or not os.path.exists(mkvmerge_path):
            return False, "No se encontró mkvmerge.exe. Revisa la ruta configurada en tools."

        if not mkvpropedit_path or not os.path.exists(mkvpropedit_path):
            return False, (
                "No se encontró mkvpropedit.exe.\n\n"
                "Colócalo junto a mkvmerge.exe dentro de tools/MKVToolNix o define "
                "self.mkvpropedit_path en el controlador principal."
            )

        return True, ""

    def _contiene_objetivo(self, texto, objetivo, ignorar_mayusculas):
        if texto is None:
            return False
        if ignorar_mayusculas:
            return objetivo.lower() in str(texto).lower()
        return objetivo in str(texto)

    def _limpiar_residuos(self, texto):
        texto = str(texto)

        # 1. Purgar contenido basura o separadores atrapados dentro de brackets antes de borrarlos
        texto = re.sub(r"\[\s*[\-\|/\\_\s]*\s*\]", "", texto)
        texto = re.sub(r"\(\s*[\-\|/\\_\s]*\s*\)", "", texto)
        texto = re.sub(r"\{\s*[\-\|/\\_\s]*\s*\}", "", texto)

        # 2. Purgar separadores huérfanos en los extremos del texto remanente
        texto = re.sub(r"^[\s\-\|/\\_:;,.]+", "", texto)
        texto = re.sub(r"[\s\-\|/\\_:;,.]+$", "", texto)

        # 3. Colapsar separadores múltiples o repetidos internamente (ej: "Latino - - 4K" -> "Latino - 4K")
        texto = re.sub(r"\s*[\-\|/\\]+\s*[\-\|/\\]+\s*", " - ", texto)
        texto = re.sub(r"\s+([,.;:])", r"\1", texto)
        texto = re.sub(r"([(\[{])\s+", r"\1", texto)
        texto = re.sub(r"\s+([)\]}])", r"\1", texto)

        # 4. Normalizar espacios en blanco múltiples
        texto = re.sub(r"\s+", " ", texto).strip()

        # 5. Segunda pasada defensiva por si la normalización dejó separadores en los bordes
        texto = re.sub(r"^[\s\-\|/\\_:;,.]+", "", texto)
        texto = re.sub(r"[\s\-\|/\\_:;,.]+$", "", texto)

        return texto.strip()

    def _remover_texto(self, texto_original, objetivo, ignorar_mayusculas, limpiar_residuos):
        if texto_original is None:
            return ""

        flags = re.IGNORECASE if ignorar_mayusculas else 0
        texto = re.sub(re.escape(objetivo), "", str(texto_original), flags=flags)

        if limpiar_residuos:
            texto = self._limpiar_residuos(texto)
        else:
            texto = re.sub(r"\s+", " ", texto).strip()

        return texto

    def _leer_opciones(self):
        return {
            "objetivo": self.entry_spam.get().strip(),
            "global": bool(self.chk_global.get()),
            "tracks": bool(self.chk_tracks.get()),
            "ignore_case": bool(self.chk_case_insensitive.get()),
            "clean_residue": bool(self.chk_limpieza_residuos.get()),
        }

    def lanzar_previsualizacion(self):
        if not self.archivos:
            messagebox.showerror("Sin archivos", "Primero carga archivos MKV o una carpeta.")
            return

        opciones = self._leer_opciones()
        if not opciones["objetivo"]:
            messagebox.showerror("Error de entrada", "Debes especificar el texto o URL exacta que deseas eliminar.")
            return

        if not opciones["global"] and not opciones["tracks"]:
            messagebox.showerror("Error de configuration", "Selecciona al menos un objetivo: título global o nombres de pistas.")
            return

        ok, error = self._validar_herramientas()
        if not ok:
            messagebox.showerror("Herramienta faltante", error)
            return

        self.preview_items = []
        self.btn_inspect.configure(state="disabled")
        self.btn_preview.configure(state="disabled")
        self.btn_apply.configure(state="disabled")
        self.txt_log.delete("1.0", "end")
        self.txt_log.insert("end", "--- PREVISUALIZACIÓN DE LIMPIEZA MKV ---\n")
        self.txt_log.insert("end", f"Texto objetivo: {opciones['objetivo']}\n")
        self.txt_log.insert("end", "Modo: sin escritura, solo análisis.\n\n")

        threading.Thread(target=self._worker_previsualizar, args=(opciones,), daemon=True).start()

    def _worker_previsualizar(self, opciones):
        cambios = []
        mkvmerge_path = getattr(self.controller, "mkvmerge_path", "")

        for idx, pelicula in enumerate(self.archivos, 1):
            nombre = os.path.basename(pelicula)
            self._ui_log(f"\n[{idx}/{len(self.archivos)}] Escaneando: {nombre}\n")

            try:
                res_j = subprocess.run(
                    [mkvmerge_path, "-J", pelicula], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True
                )
                estructura = json.loads(res_j.stdout)
            except Exception as e:
                self._ui_log(f"  ❌ Error leyendo estructura EBML: {str(e)}. Saltando...\n")
                continue

            cambios_archivo = []

            if opciones["global"]:
                titulo_global = estructura.get("container", {}).get("properties", {}).get("title", "") or ""
                if self._contiene_objetivo(titulo_global, opciones["objetivo"], opciones["ignore_case"]):
                    nuevo_titulo = self._remover_texto(
                        titulo_global, opciones["objetivo"], opciones["ignore_case"], opciones["clean_residue"]
                    )
                    cambios_archivo.append(
                        {
                            "archivo": pelicula,
                            "tipo": "global",
                            "selector": "info",
                            "propiedad": "title",
                            "antes": titulo_global,
                            "despues": nuevo_titulo,
                        }
                    )

            if opciones["tracks"]:
                contadores_tipo = {"video": 0, "audio": 0, "subtitles": 0}
                map_tipos = {"video": "v", "audio": "a", "subtitles": "s"}

                for pista in estructura.get("tracks", []):
                    p_tipo = pista.get("type")
                    if p_tipo not in contadores_tipo:
                        continue

                    contadores_tipo[p_tipo] += 1
                    idx_propedit = f"{map_tipos[p_tipo]}{contadores_tipo[p_tipo]}"
                    selector = f"track:{idx_propedit}"

                    nombre_pista = pista.get("properties", {}).get("track_name", "") or ""
                    if self._contiene_objetivo(nombre_pista, opciones["objetivo"], opciones["ignore_case"]):
                        nuevo_nombre = self._remover_texto(
                            nombre_pista, opciones["objetivo"], opciones["ignore_case"], opciones["clean_residue"]
                        )
                        cambios_archivo.append(
                            {
                                "archivo": pelicula,
                                "tipo": p_tipo,
                                "selector": selector,
                                "propiedad": "name",
                                "antes": nombre_pista,
                                "despues": nuevo_nombre,
                            }
                        )

            if cambios_archivo:
                cambios.extend(cambios_archivo)
                self._ui_log(f"  ⚠️ Cambios encontrados: {len(cambios_archivo)}\n")
                for cambio in cambios_archivo:
                    destino = "Título global" if cambio["tipo"] == "global" else cambio["selector"]
                    despues = cambio["despues"] if cambio["despues"] else "[se eliminará propiedad]"
                    self._ui_log(f"    • {destino}\n")
                    self._ui_log(f"      Antes  : {cambio['antes']}\n")
                    self._ui_log(f"      Después: {despues}\n")
            else:
                self._ui_log("  ✔ Sin coincidencias. Archivo limpio para este texto objetivo.\n")

        self.preview_items = cambios

        archivos_afectados = len(set(c["archivo"] for c in cambios))
        self._ui_log("\n🏁 ==================================================\n")
        self._ui_log(" ➔ PREVISUALIZACIÓN COMPLETADA.\n")
        self._ui_log(f" ➔ Cambios detectados: {len(cambios)} en {archivos_afectados} archivo(s).\n")
        self._ui_log(" ==================================================\n")

        self.ui_queue.put({"tipo": "botones", "inspect": "normal", "preview": "normal", "apply": "normal" if cambios else "disabled"})

        if cambios:
            self.ui_queue.put(
                {
                    "tipo": "info",
                    "titulo": "Previsualización lista",
                    "texto": f"Se encontraron {len(cambios)} cambios en {archivos_afectados} archivo(s).\n\nRevisa el log antes de aplicar.",
                }
            )
        else:
            self.ui_queue.put({"tipo": "info", "titulo": "Sin cambios", "texto": "No se encontraron coincidencias con el texto indicado."})

    def confirmar_y_lanzar_aplicacion(self):
        if not self.preview_items:
            messagebox.showerror("Sin previsualización", "Primero ejecuta Escanear / Previsualizar Cambios.")
            return

        archivos_afectados = len(set(c["archivo"] for c in self.preview_items))
        if self.controller.modo_simulacion:
            messagebox.showinfo(
                "Simulación",
                f"Se escribirían {len(self.preview_items)} cambio(s) de encabezado en {archivos_afectados} archivo(s), "
                "exactamente los de la previsualización.\n\nNo se modificó ningún archivo.",
            )
            return
        confirmar = messagebox.askyesno(
            "Confirmar limpieza in-place",
            f"Se aplicarán {len(self.preview_items)} cambio(s) en {archivos_afectados} archivo(s).\n\n"
            "Esto modifica los encabezados del MKV original sin remux completo.\n\n"
            "¿Deseas continuar?",
        )
        if not confirmar:
            return

        ok, error = self._validar_herramientas()
        if not ok:
            messagebox.showerror("Herramienta faltante", error)
            return

        if not self.controller.iniciar_trabajo("Sanitizador"):
            return
        cambios = list(self.preview_items)
        self.btn_preview.configure(state="disabled")
        self.btn_apply.configure(state="disabled")
        self.txt_log.insert("end", "\n--- APLICANDO LIMPIEZA IN-PLACE CON MKVPROPEDIT ---\n")
        self.txt_log.see("end")

        threading.Thread(target=self._worker_aplicar_seguro, args=(cambios,), daemon=True).start()

    def _worker_aplicar_seguro(self, cambios):
        try:
            self._worker_aplicar(cambios)
        except Exception as e:
            self._ui_log(f"\n🔴 Error inesperado: {e}\n")
            self.ui_queue.put({"tipo": "botones", "inspect": "normal", "preview": "normal", "apply": "disabled"})
        finally:
            self.controller.en_ui(self.controller.terminar_trabajo)

    def _agrupar_cambios_por_archivo(self, cambios):
        agrupados = {}
        for cambio in cambios:
            agrupados.setdefault(cambio["archivo"], []).append(cambio)
        return agrupados

    def _worker_aplicar(self, cambios):
        mkvpropedit_path = self._resolver_mkvpropedit_path()
        agrupados = self._agrupar_cambios_por_archivo(cambios)

        total_modificados = 0
        total_fallidos = 0

        for idx, (archivo, cambios_archivo) in enumerate(agrupados.items(), 1):
            nombre = os.path.basename(archivo)
            self._ui_log(f"\n[{idx}/{len(agrupados)}] Escribiendo headers: {nombre}\n")

            cmd = [mkvpropedit_path, archivo]

            for cambio in cambios_archivo:
                cmd.extend(["--edit", cambio["selector"]])
                if cambio["despues"]:
                    cmd.extend(["--set", f"{cambio['propiedad']}={cambio['despues']}"])
                else:
                    cmd.extend(["--delete", cambio["propiedad"]])

            try:
                res = subprocess.run(cmd, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
                if res.stdout.strip():
                    self._ui_log(f"  {res.stdout.strip()}\n")
                if res.stderr.strip():
                    self._ui_log(f"  {res.stderr.strip()}\n")
                self._ui_log("  ✔ Encabezados modificados correctamente.\n")
                total_modificados += 1
            except subprocess.CalledProcessError as err:
                total_fallidos += 1
                salida = (err.stderr or err.stdout or str(err)).strip()
                self._ui_log(f"  ❌ Error escribiendo con mkvpropedit:\n  {salida}\n")
            except Exception as e:
                total_fallidos += 1
                self._ui_log(f"  ❌ Excepción inesperada: {str(e)}\n")

        self._ui_log("\n🏁 ==================================================\n")
        self._ui_log(" ➔ LIMPIEZA FINALIZADA.\n")
        self._ui_log(f" ➔ Archivos modificados: {total_modificados}\n")
        self._ui_log(f" ➔ Archivos con error: {total_fallidos}\n")
        self._ui_log(" ==================================================\n")

        self.preview_items = []
        self.ui_queue.put({"tipo": "botones", "inspect": "normal", "preview": "normal", "apply": "disabled"})
        self.ui_queue.put(
            {
                "tipo": "info",
                "titulo": "Limpieza completada",
                "texto": (
                    f"Proceso in-place concluido.\n\n"
                    f"Archivos modificados: {total_modificados}\n"
                    f"Archivos con error: {total_fallidos}"
                ),
            }
        )
