import os
import shutil
import subprocess
import sys
import threading
import customtkinter as ctk
from tkinter import filedialog, messagebox


class ClonacionFrame(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color="transparent")
        self.controller = controller
        self.ori = ""
        self.des = ""

        ctk.CTkLabel(
            self, text="📂 Clonación Estructural en Espejo (Robocopy en Windows)", font=("Arial", 22, "bold"), text_color="#1f538d"
        ).pack(pady=20, padx=30, anchor="w")

        box = ctk.CTkFrame(self, fg_color="#1e293b")
        box.pack(fill="x", padx=30, pady=15)

        ctk.CTkButton(
            box, text="Seleccionar Carpeta Origen", fg_color="#1f538d", hover_color="#14375e", command=lambda: self.sel("ori")
        ).pack(pady=10, padx=20, anchor="w")
        self.lbl_ori = ctk.CTkLabel(box, text="Origen: No asignado", text_color="gray")
        self.lbl_ori.pack(padx=20, anchor="w")

        ctk.CTkButton(
            box, text="Seleccionar Carpeta Destino", fg_color="#1f538d", hover_color="#14375e", command=lambda: self.sel("des")
        ).pack(pady=10, padx=20, anchor="w")
        self.lbl_des = ctk.CTkLabel(box, text="Destino: No asignado", text_color="gray")
        self.lbl_des.pack(padx=20, anchor="w")

        self.btn_run = ctk.CTkButton(
            self,
            text="🚀 Lanzar Clonación Completa en Espejo",
            fg_color="green",
            hover_color="#059669",
            state="disabled",
            height=45,
            font=("Arial", 14, "bold"),
            command=self.lanzar,
        )
        self.btn_run.pack(fill="x", padx=30, pady=20)

    def sel(self, tipo):
        r = filedialog.askdirectory()
        if r:
            if tipo == "ori":
                self.ori = r
                self.lbl_ori.configure(text=f"Origen: {r}", text_color="white")
            else:
                self.des = r
                self.lbl_des.configure(text=f"Destino: {r}", text_color="white")
            if self.ori and self.des:
                self.btn_run.configure(state="normal")

    def lanzar(self):
        dest_final = os.path.join(self.des, os.path.basename(self.ori))
        if os.path.normcase(os.path.abspath(dest_final)).startswith(os.path.normcase(os.path.abspath(self.ori)) + os.sep):
            messagebox.showerror("Destino inválido", "El destino no puede estar dentro del origen.")
            return
        if self.controller.modo_simulacion:
            self._simular(dest_final)
            return
        if not self.controller.iniciar_trabajo("Clonar Carpetas"):
            return
        self.btn_run.configure(state="disabled")
        threading.Thread(target=self._worker, args=(dest_final,), daemon=True).start()

    def _simular(self, dest_final):
        """Cuenta lo que se copiaría con las mismas reglas que Robocopy /E /XO."""
        nuevos = actualizados = omitidos = 0
        total = 0
        for raiz, _dirs, archivos in os.walk(self.ori):
            for f in archivos:
                src = os.path.join(raiz, f)
                dst = os.path.join(dest_final, os.path.relpath(src, self.ori))
                try:
                    tam = os.path.getsize(src)
                    if not os.path.exists(dst):
                        nuevos += 1
                        total += tam
                    elif os.path.getmtime(src) > os.path.getmtime(dst) and tam != os.path.getsize(dst):
                        actualizados += 1
                        total += tam
                    else:
                        omitidos += 1
                except OSError:
                    omitidos += 1
        messagebox.showinfo(
            "Simulación",
            f"Destino: {dest_final}\n\nArchivos nuevos: {nuevos}\nArchivos que se actualizarían: {actualizados}\n"
            f"Sin cambios: {omitidos}\nDatos a copiar: {total / 1024**3:.2f} GB\n\nNo se modificó ningún archivo.",
        )

    def _worker(self, dest_final):
        try:
            if sys.platform.startswith("win") and shutil.which("robocopy"):
                # /E subcarpetas · /J sin búfer (archivos grandes) · /R:2 /W:5 reintentos
                # /XO no reemplaza archivos más nuevos del destino · sin /MIR: nunca borra nada en el destino.
                cmd = ["robocopy", self.ori, dest_final, "/E", "/J", "/R:2", "/W:5", "/XO", "/NP", "/NJH"]
                res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=0x08000000)
                self.controller.escribir_log_archivo(res.stdout)
                # Robocopy: 0-7 = éxito (con o sin copias), 8+ = hubo fallos.
                if res.returncode >= 8:
                    resumen = "\n".join(res.stdout.strip().splitlines()[-12:])
                    raise RuntimeError(f"Robocopy reportó fallos (código {res.returncode}).\n\n{resumen}")
            else:
                shutil.copytree(self.ori, dest_final, dirs_exist_ok=True)
            self.controller.msg_queue.put({"tipo": "info_box", "titulo": "Éxito", "texto": f"Carpeta clonada en:\n{dest_final}"})
        except Exception as e:
            self.controller.msg_queue.put({"tipo": "error_box", "titulo": "Error I/O", "texto": str(e)})
        finally:
            self.controller.msg_queue.put({"tipo": "desbloquear_boton"})
