import customtkinter as ctk
from tkinter import filedialog, messagebox


class ConfigModuleFrame(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color="transparent")
        self.controller = controller
        cfg = controller.cfg

        ctk.CTkLabel(self, text="⚙️ Panel de Configuración Global", font=("Arial", 22, "bold"), text_color="#3a86ff").pack(
            pady=20, padx=30, anchor="w"
        )
        self.scroll = ctk.CTkScrollableFrame(self, fg_color="#1e293b", height=550)
        self.scroll.pack(fill="both", expand=True, padx=30, pady=10)

        def titulo(texto, color="#3a86ff"):
            ctk.CTkLabel(self.scroll, text=texto, font=("Arial", 12, "bold"), text_color=color).pack(pady=(12, 2), padx=20, anchor="w")

        def entrada(valor, ancho, secreto=False):
            e = ctk.CTkEntry(self.scroll, width=ancho, show="•" if secreto else "")
            e.insert(0, str(valor or ""))
            e.pack(padx=20, pady=4, anchor="w")
            return e

        titulo("THE MOVIE DATABASE (TMDB) API Bearer Token:")
        self.ent_tmdb = entrada(cfg.get("api_keys", "tmdb_token"), 620, secreto=True)

        titulo("PLEX MEDIA SERVER", "#f59e0b")
        self.var_plex = ctk.BooleanVar(value=bool(cfg.get("plex", "enabled")))
        ctk.CTkCheckBox(self.scroll, text="Notificar a Plex al terminar un lote", variable=self.var_plex).pack(padx=20, pady=4, anchor="w")
        titulo("IP local del servidor Plex:")
        self.ent_plex_ip = entrada(cfg.get("plex", "ip"), 250)
        titulo("Plex Auth Token:")
        self.ent_plex_tok = entrada(cfg.get("plex", "token"), 350, secreto=True)
        titulo("ID de sección de Películas:")
        self.ent_plex_sec = entrada(cfg.get("plex", "section_id"), 120)
        titulo("ID de sección de Series (opcional):")
        self.ent_plex_sec_tv = entrada(cfg.get("plex", "section_id_series"), 120)
        self.var_plex_carpeta = ctk.BooleanVar(value=bool(cfg.get("plex", "refrescar_solo_carpeta")))
        ctk.CTkCheckBox(
            self.scroll,
            variable=self.var_plex_carpeta,
            text="Reescanear solo la carpeta modificada (la ruta debe ser igual a como la ve el servidor Plex)",
        ).pack(padx=20, pady=4, anchor="w")

        titulo("RUTA DEL BUFFER NVMe (STAGING):", "#10b981")
        frame_row = ctk.CTkFrame(self.scroll, fg_color="transparent")
        frame_row.pack(fill="x", padx=20, pady=5)
        self.lbl_stg_path = ctk.CTkLabel(frame_row, text=cfg.get("paths", "staging_nvme_dir") or "(sin definir)", font=("Courier New", 12))
        self.lbl_stg_path.pack(side="left")
        ctk.CTkButton(frame_row, text="Examinar", width=100, fg_color="#475569", command=self.examinar_stg).pack(side="right", padx=10)

        titulo("SEGURIDAD DE ORIGINALES", "#ef4444")
        self.var_conservar = ctk.BooleanVar(value=bool(cfg.get("seguridad", "conservar_originales")))
        ctk.CTkCheckBox(
            self.scroll,
            variable=self.var_conservar,
            text="Conservar originales en la carpeta oculta '.bms_originales' en vez de mandarlos a la papelera",
        ).pack(padx=20, pady=4, anchor="w")
        ctk.CTkLabel(
            self.scroll,
            justify="left",
            text_color="#94a3b8",
            font=("Arial", 11),
            text="En unidades de red (NAS) Windows no tiene papelera: ahí los originales SIEMPRE se apartan a\n"
            "'.bms_originales' (junto a cada película) para que nunca se borren de forma permanente.",
        ).pack(padx=20, pady=(0, 4), anchor="w")

        ctk.CTkButton(
            self.scroll,
            text="💾 Guardar Configuración",
            fg_color="green",
            height=40,
            font=("Arial", 13, "bold"),
            command=self.guardar_config,
        ).pack(pady=30, padx=20, fill="x")

    def examinar_stg(self):
        if r := filedialog.askdirectory():
            self.lbl_stg_path.configure(text=r)

    def guardar_config(self):
        cfg = self.controller.cfg
        stg = self.lbl_stg_path.cget("text")
        cfg.update("api_keys", "tmdb_token", self.ent_tmdb.get().strip())
        cfg.update("plex", "enabled", bool(self.var_plex.get()))
        cfg.update("plex", "ip", self.ent_plex_ip.get().strip())
        cfg.update("plex", "token", self.ent_plex_tok.get().strip())
        cfg.update("plex", "section_id", self.ent_plex_sec.get().strip())
        cfg.update("plex", "section_id_series", self.ent_plex_sec_tv.get().strip())
        cfg.update("plex", "refrescar_solo_carpeta", bool(self.var_plex_carpeta.get()))
        cfg.update("paths", "staging_nvme_dir", "" if stg == "(sin definir)" else stg)
        cfg.update("seguridad", "conservar_originales", bool(self.var_conservar.get()))
        try:
            cfg.save()
        except OSError as e:
            messagebox.showerror("Error al guardar", str(e))
            return
        messagebox.showinfo("Búnker Sync", "Configuración guardada.")
