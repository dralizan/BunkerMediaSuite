import os
import shutil
import threading
import customtkinter as ctk
from tkinter import filedialog, messagebox


class MoverFrame(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color="transparent")
        self.controller = controller
        self.ori = ""
        self.des = ""

        ctk.CTkLabel(self, text="🚚 Traslado de Remuxes Sueltos (.mkv Extractor)", font=("Arial", 22, "bold"), text_color="#A66C00").pack(
            pady=20, padx=30, anchor="w"
        )

        box = ctk.CTkFrame(self, fg_color="#1e293b")
        box.pack(fill="x", padx=30, pady=15)

        ctk.CTkButton(
            box, text="Seleccionar Carpeta Origen", fg_color="#A66C00", hover_color="#784e00", command=lambda: self.sel("ori")
        ).pack(pady=10, padx=20, anchor="w")
        self.lbl_ori = ctk.CTkLabel(box, text="Origen: No asignado", text_color="gray")
        self.lbl_ori.pack(padx=20, anchor="w")

        ctk.CTkButton(
            box, text="Seleccionar Carpeta Destino", fg_color="#A66C00", hover_color="#784e00", command=lambda: self.sel("des")
        ).pack(pady=10, padx=20, anchor="w")
        self.lbl_des = ctk.CTkLabel(box, text="Destino: No asignado", text_color="gray")
        self.lbl_des.pack(padx=20, anchor="w")

        self.btn_run = ctk.CTkButton(
            self,
            text="🚚 Lanzar Migración Masiva de Contenedores",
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
        if os.path.normcase(os.path.abspath(self.ori)) == os.path.normcase(os.path.abspath(self.des)):
            messagebox.showerror("Rutas iguales", "El origen y el destino son la misma carpeta.")
            return
        mkvs = [f for f in os.listdir(self.ori) if f.lower().endswith(".mkv")]
        choques = [m for m in mkvs if os.path.exists(os.path.join(self.des, m))]
        if self.controller.modo_simulacion:
            moverian = [m for m in mkvs if m not in choques]
            texto = f"Se moverían {len(moverian)} archivo(s) y se saltarían {len(choques)} que ya existen en el destino."
            detalle = "\n".join(f"→ {m}" for m in moverian[:20]) + ("\n..." if len(moverian) > 20 else "")
            if choques:
                detalle += "\n\nSe saltarían:\n" + "\n".join(choques[:10])
            self.controller.escribir_log_archivo("[SIMULACIÓN Mover]\n" + "\n".join(moverian) + "\n")
            messagebox.showinfo("Simulación", f"{texto}\n\n{detalle}\n\nNo se modificó ningún archivo.")
            return
        if choques and not messagebox.askyesno(
            "Archivos repetidos",
            f"{len(choques)} archivo(s) ya existen en el destino y NO se sobrescribirán "
            "(se saltarán):\n\n" + "\n".join(choques[:10]) + ("\n..." if len(choques) > 10 else "") + "\n\n¿Mover el resto?",
        ):
            return
        if not self.controller.iniciar_trabajo("Mover Remuxes"):
            return
        self.btn_run.configure(state="disabled")
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        movidos, saltados, errores = 0, [], []
        try:
            mkvs = [f for f in os.listdir(self.ori) if f.lower().endswith(".mkv")]
            if not mkvs:
                self.controller.msg_queue.put(
                    {"tipo": "info_box", "titulo": "Pool Vacío", "texto": "No se encontraron archivos .mkv sueltos en el origen."}
                )
                return
            for m in mkvs:
                origen = os.path.join(self.ori, m)
                destino = os.path.join(self.des, m)
                if os.path.exists(destino):
                    saltados.append(m)  # nunca se sobrescribe un archivo existente
                    continue
                try:
                    shutil.move(origen, destino)
                    movidos += 1
                except Exception as e:
                    errores.append(f"{m}: {e}")
            texto = f"Movidos: {movidos}\nSaltados (ya existían): {len(saltados)}\nCon error: {len(errores)}"
            if errores:
                texto += "\n\n" + "\n".join(errores[:10])
            self.controller.msg_queue.put({"tipo": "error_box" if errores else "info_box", "titulo": "Traslado terminado", "texto": texto})
        except Exception as e:
            self.controller.msg_queue.put({"tipo": "error_box", "titulo": "Error de Sistema", "texto": str(e)})
        finally:
            self.controller.msg_queue.put({"tipo": "desbloquear_boton"})
