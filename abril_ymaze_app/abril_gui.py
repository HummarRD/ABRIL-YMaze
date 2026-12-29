# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL — Animal Behavior Real-time Intelligent Lab-tracker. Graphical interface.
Module: Y-maze (spontaneous alternation). Author: Humberto Martínez-Orozco."""
import os, sys, io, queue, threading, subprocess, multiprocessing, traceback
import tkinter as tk
import numpy as np
from tkinter import ttk, filedialog, messagebox

import abril_ymaze as Y
import abril_analisis as AN
import abril_tema as T

APP = "ABRIL-YMaze"
APP_LONG = "Animal Behavior Real-time Intelligent Lab-tracker"
AUTHOR = "Humberto Martínez-Orozco"
AZUL = "#1F3F8C"; CELESTE = "#2B8CC4"; GRIS = "#6B7280"; FONDO = "#F4F7FB"


def resource(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def open_path(p):
    try:
        if sys.platform.startswith("win"): os.startfile(p)
        elif sys.platform == "darwin": subprocess.Popen(["open", p])
        else: subprocess.Popen(["xdg-open", p])
    except Exception as e:
        messagebox.showerror(APP, f"No se pudo abrir:\n{p}\n\n{e}")


class LivePanel(ttk.Frame):
    """Grid of up to 4 videos being analysed, with the real-time annotation."""
    def __init__(self, master):
        super().__init__(master)
        self.slots = []; self.assign = {}; self.ended = {}; self.hidden = set(); self.n = 0; self.partes = {}; self.fin_partes = {}
        self.msg = ttk.Label(self, text="Aquí verá los videos mientras se analizan.", style="Sub.TLabel", anchor="center")
        self.msg.grid(row=0, column=0, sticky="nsew", pady=40)
        self.columnconfigure(0, weight=1); self.columnconfigure(1, weight=1)

    def setup(self, n):
        for s in self.slots: s['frame'].destroy()
        self.msg.grid_remove(); self.slots = []; self.assign = {}; self.ended = {}; self.hidden = set(); self.partes = {}; self.fin_partes = {}
        self.n = max(1, min(4, n)); self.update_idletasks()
        W = max(300, self.winfo_width()); H = max(300, self.winfo_height())
        cols = 1 if self.n == 1 else 2; rows = 1 if self.n <= 2 else 2
        size = int(max(200, min(600, (W - 16) / cols - 12, ((H - 10) / rows - 75))))
        for k in range(self.n):
            fr = ttk.Frame(self, padding=4); r, c = (k // 2, k % 2) if self.n > 1 else (0, 0)
            fr.grid(row=r, column=c, sticky="n")
            ph = tk.PhotoImage(width=size, height=size); ph.put("#111827", to=(0, 0, size, size))
            img = tk.Label(fr, image=ph, bg="#111827", bd=0); img.image = ph; img.pack()
            cap = ttk.Label(fr, text="(libre)", style="Cap.TLabel", width=int(size/6.5)); cap.pack(anchor="w", pady=(2, 0))
            pb = ttk.Progressbar(fr, mode="determinate", maximum=1.0, length=size); pb.pack(fill="x")
            self.slots.append(dict(frame=fr, img=img, cap=cap, pb=pb, size=size, vid=None, photo=None))

    def _slot_for(self, vid):
        if vid in self.assign: return self.assign[vid]
        free = [i for i, s in enumerate(self.slots) if s['vid'] is None]
        if not free:
            done = sorted((self.ended[s['vid']], i) for i, s in enumerate(self.slots) if s['vid'] in self.ended)
            if not done: self.hidden.add(vid); return None
            free = [done[0][1]]
        i = free[0]; old = self.slots[i]['vid']
        if old is not None: self.assign.pop(old, None)
        self.slots[i]['vid'] = vid; self.assign[vid] = i; self.hidden.discard(vid); return i

    def handle(self, kind, vid, name, data, prog, parte=None):
        from PIL import Image, ImageTk
        if not self.slots: return
        if kind == 'parte_fin':
            self.fin_partes.setdefault(vid, set()).add(tuple(data)); return
        if kind == 'frame' and parte is not None:
            # a video measured in parallel segments: the earliest segment still in progress is shown
            parte = tuple(parte)
            d = self.partes.setdefault(vid, {}); d[parte] = (data, prog)
            vivos = sorted(k for k in d if k not in self.fin_partes.get(vid, set()))
            if not vivos or parte != vivos[0]:
                return
            fase = parte[0]; ps = [v[1] for k, v in d.items() if k[0] == fase]
            prog = (0.5 if fase == 2 else 0.0) + 0.5 * float(np.mean(ps)) if len(d) > 1 or fase == 2 else prog
        i = self._slot_for(vid)
        if i is None: return
        s = self.slots[i]; short = name if len(name) <= 46 else name[:43] + "…"
        if kind == 'start':
            s['cap'].config(text=f"▶ {short}  · preparando…"); s['pb'].config(value=0)
        elif kind == 'frame':
            im = Image.open(io.BytesIO(data)); im.thumbnail((s['size'], s['size']))
            s['photo'] = ImageTk.PhotoImage(im); s['img'].config(image=s['photo'])
            s['cap'].config(text=f"▶ {short}  · en vivo (preliminar)"); s['pb'].config(value=prog)
        elif kind == 'end':
            text, jb = data if isinstance(data, tuple) else (data, None)
            if jb:
                im = Image.open(io.BytesIO(jb)); im.thumbnail((s['size'], s['size']))
                s['photo'] = ImageTk.PhotoImage(im); s['img'].config(image=s['photo'])
            s['cap'].config(text=f"✔ {short}  · {text}"); s['pb'].config(value=1.0)
            import time; self.ended[vid] = time.time()


class FolderPicker(tk.Toplevel):
    """Selector of several folders at once: folder tree from a base folder, with tick boxes
    (click to tick/untick) and number of videos each folder contains (subfolders included)."""
    OFF, ON = "☐", "☑"

    def __init__(self, master, base, on_ok):
        super().__init__(master)
        self.title("ABRIL-YMaze · Seleccionar carpetas"); self.geometry("760x560"); self.minsize(560, 400)
        try: self.iconbitmap(resource("abril.ico"))
        except Exception: pass
        self.on_ok = on_ok; self.checked = set(); self.counts = {}; self.cq = queue.Queue(); self.alive = True
        top = ttk.Frame(self, padding=(10, 10, 10, 4)); top.pack(fill="x")
        ttk.Label(top, text="Carpeta base:").pack(side="left")
        self.var_base = tk.StringVar(value=base)
        ttk.Entry(top, textvariable=self.var_base, state="readonly").pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(top, text="↑ Subir", width=8, command=self.go_up).pack(side="left")
        ttk.Button(top, text="Cambiar…", command=self.change_base).pack(side="left", padx=(6, 0))
        ttk.Label(self, text="Haga clic en cada carpeta que quiera analizar (puede marcar varias, en cualquier nivel). "
                             "Use el signo + a la izquierda para ver sus subcarpetas.", style="Sub.TLabel", wraplength=720,
                  justify="left").pack(fill="x", padx=10)
        mid = ttk.Frame(self, padding=(10, 4)); mid.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(mid, columns=("n",), selectmode="browse")
        self.tree._abril_traducir = False        # rows are folder names (read back as paths)
        self.tree.heading("#0", text="Carpeta", anchor="w"); self.tree.heading("n", text="Videos", anchor="e")
        self.tree.column("#0", width=560, stretch=True); self.tree.column("n", width=110, anchor="e", stretch=False)
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview); self.tree.config(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True); sb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewOpen>>", self._on_open); self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<space>", lambda e: self._toggle(self.tree.focus()))
        bot = ttk.Frame(self, padding=10); bot.pack(fill="x")
        ttk.Button(bot, text="Marcar todas las subcarpetas visibles", command=self.check_visible).pack(side="left")
        ttk.Button(bot, text="Desmarcar todo", command=self.uncheck_all).pack(side="left", padx=6)
        self.btn_ok = ttk.Button(bot, text="Agregar 0 carpetas", style="Big.TButton", command=self.ok); self.btn_ok.pack(side="right")
        ttk.Button(bot, text="Cancelar", command=self.close).pack(side="right", padx=6)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.transient(master); self.grab_set()
        self.load(base); self.after(150, self._poll_counts)

    # ---- tree
    def load(self, base):
        base = os.path.normpath(base); self.var_base.set(base)
        self.tree.delete(*self.tree.get_children()); self.checked.clear(); self._update_ok()
        root = self._insert("", base, os.path.basename(base) or base); self.tree.item(root, open=True); self._fill(root)

    def _insert(self, parent, path, label):
        iid = self.tree.insert(parent, "end", iid=path, text=f"{self.OFF}  {label}", values=("…",))
        if self._subdirs(path): self.tree.insert(iid, "end", iid=path + "::dummy", text="")
        self._count_async(path); return iid

    @staticmethod
    def _subdirs(path):
        try:
            return sorted((e.path for e in os.scandir(path) if e.is_dir(follow_symlinks=False)
                           and not e.name.startswith(('.', '$')) and e.name not in ('resultados_ABRIL', 'videos_qc')),
                          key=lambda p: os.path.basename(p).lower())
        except Exception: return []

    def _fill(self, iid):
        kids = self.tree.get_children(iid)
        if len(kids) == 1 and kids[0].endswith("::dummy"):
            self.tree.delete(kids[0])
            for d in self._subdirs(iid): self._insert(iid, d, os.path.basename(d))

    def _on_open(self, e):
        self._fill(self.tree.focus())

    def _on_click(self, e):
        iid = self.tree.identify_row(e.y)
        if not iid or iid.endswith("::dummy"): return
        if "indicator" in str(self.tree.identify_element(e.x, e.y)): return   # the +/- sign opens or closes the folder
        self.tree.focus(iid); self._toggle(iid); return "break"

    def _toggle(self, iid, state=None):
        if not iid or iid.endswith("::dummy"): return
        on = (iid not in self.checked) if state is None else state
        (self.checked.add if on else self.checked.discard)(iid)
        label = self.tree.item(iid, "text")[3:]
        self.tree.item(iid, text=f"{self.ON if on else self.OFF}  {label}"); self._update_ok()

    def check_visible(self):
        root = self.tree.get_children("")
        if not root: return
        kids = [k for k in self.tree.get_children(root[0]) if not k.endswith("::dummy")]
        for k in (kids or root): self._toggle(k, True)

    def uncheck_all(self):
        for iid in list(self.checked):
            if self.tree.exists(iid): self._toggle(iid, False)
        self.checked.clear(); self._update_ok()

    def _update_ok(self):
        eff = self._effective(); n = len(eff); nv = sum(self.counts.get(p, 0) for p in eff)
        self.btn_ok.config(text=f"Agregar {n} carpeta{'s' if n != 1 else ''}" + (f"  ({nv} videos)" if n else ""))

    def _effective(self):
        """Removes ticked folders that are already inside another ticked folder (their videos are already included)."""
        sel = sorted(self.checked, key=len); out = []
        for p in sel:
            if not any(os.path.normcase(p).startswith(os.path.normcase(q).rstrip("\\/") + os.sep) for q in out): out.append(p)
        return out

    # ---- background video count
    def _count_async(self, path):
        def work():
            n = 0
            try:
                for r, ds, fs in os.walk(path):
                    if not self.alive: return
                    ds[:] = [d for d in ds if d not in ('resultados_ABRIL', 'videos_qc', 'resultados_ymaze')]
                    n += sum(1 for f in fs if f.endswith(Y.VIDEO_EXTS))
            except Exception: pass
            self.cq.put((path, n))
        threading.Thread(target=work, daemon=True).start()

    def _poll_counts(self):
        if not self.alive: return
        upd = False
        try:
            while True:
                p, n = self.cq.get_nowait(); self.counts[p] = n; upd = True
                if self.tree.exists(p): self.tree.item(p, values=(n if n else "—",))
        except queue.Empty: pass
        if upd: self._update_ok()
        self.after(200, self._poll_counts)

    # ---- navigation and closing
    def go_up(self):
        b = self.var_base.get(); p = os.path.dirname(b)
        if p and p != b: self.load(p)

    def change_base(self):
        d = filedialog.askdirectory(parent=self, title="Carpeta base", initialdir=self.var_base.get())
        if d: self.load(d)

    def ok(self):
        sel = self._effective()
        if not sel: messagebox.showwarning(APP, "Marque al menos una carpeta.", parent=self); return
        self.on_ok(sel); self.close()

    def close(self):
        self.alive = False
        try: self.grab_release()
        except Exception: pass
        self.destroy()


def GS_PRUEBA(ses):
    import abril_sesion as SS
    return SS.PRUEBAS.get(ses.prueba, ses.prueba)


class App(tk.Tk):
    def __init__(self):
        T.activar_dpi()
        super().__init__()
        T.iniciar(self)
        self.title(f"ABRIL-YMaze {__import__('abril_edicion').VERSION_EDICION} — {APP_LONG}")
        # size fitted to the screen (1366 × 768 laptops or Windows scaling of 125–150 %): the window is never
        # taller or wider than the visible area, and on small screens it opens maximised
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        W, H = min(1380, sw - 20), min(860, sh - 90)
        self.geometry("%dx%d+%d+%d" % (W, H, max(0, (sw - W) // 2), max(0, (sh - H) // 4)))
        self.minsize(min(1000, W), min(600, H))
        self._maximizar = sh < 900 or sw < 1400
        try: self.iconbitmap(resource("abril.ico"))
        except Exception: pass
        self.q = queue.Queue(); self.worker = None; self.stop = threading.Event(); self.result = None
        self.mgr = None; self.live_q = None; self.ses = None
        self._style()
        self.withdraw()
        import abril_gui_sesion as GS
        GS.StartDialog(self, self._start_session)

    # ------------------------------------------------------------------ sesiones
    def _start_session(self, ses):
        if ses is None:
            if self.ses is None: self.destroy()
            return
        self.ses = ses
        for w in self.winfo_children():
            if not isinstance(w, tk.Toplevel): w.destroy()
        self.result = None; self.live_q = None
        self.title(f"ABRIL-YMaze {__import__('abril_edicion').VERSION_EDICION} — {ses.nombre} · {GS_PRUEBA(ses)}")
        self._build()
        if not getattr(self, '_polling', False):
            self._polling = True; self.after(100, self._poll)
        self.deiconify(); self.lift()
        if getattr(self, '_maximizar', False):
            try:
                self.state('zoomed')
            except Exception:
                pass
        self._refresh_session_list()
        self._load_session_results()

    def change_session(self):
        if str(self.btn_run['state']) == 'disabled' if hasattr(self, 'btn_run') else False:
            messagebox.showwarning(APP, "Espere a que termine o detenga el análisis antes de cambiar de sesión."); return
        import abril_gui_sesion as GS
        GS.StartDialog(self, self._start_session, cancel_text="Cancelar")

    def _load_session_results(self):
        return          # the reports are generated on demand in «Reports»

    def validate_samples(self, start=None):
        if not self.ses or not self.ses.videos:
            messagebox.showwarning(APP, "Agregue primero videos a la sesión."); return
        import abril_gui_ymaze_val as GYV

        def rp_y():
            self._read_params(); self._read_page()
        try:
            rp_y()
        except Exception:
            pass
        GYV.YmazeValidacion(self, self.ses, start=start, on_close=self._after_validation, read_params=rp_y)




    def _insignia_validacion(self):
        """«Validate samples» badge and bottom summary with the list of the phase being worked on."""
        try:
            vs = self.ses.videos; hechos_ = self.ses.analizados(); f = ''
            n_, nv_ = len(vs), sum(1 for v in vs if v.get('validado'))
            na_ = sum(1 for v in vs if os.path.normcase(os.path.abspath(v['ruta'])) in hechos_)
            self.estado.poner_resumen(f"{n_} videos  ·  {nv_} validados  ·  {na_} analizados{f}")
            self.lateral.insignia("val", f"{nv_}/{n_}" if n_ else "", alerta=nv_ < n_)
        except Exception:
            pass

    def _after_validation(self):
        if getattr(self, 'tab_reportes', None) is not None:
            try:
                self.tab_reportes.actualizar()
            except Exception:
                pass
        self._refresh_session_list()
        # if there are results already, they are updated with the validated data (order, animal number, strain…)
        if self.ses and os.path.exists(self.ses.jsonl):
            ses = self.ses
            def work():
                try:
                    ses.ordenar_jsonl()          # the Excel file and the reports are generated in «Reports»
                    self.q.put(("log", "Resultados actualizados con los datos validados de los sujetos."))
                    self.q.put(("reload", None))
                except Exception as e:
                    self.q.put(("log", f"No se pudo actualizar el Excel: {e}"))
            threading.Thread(target=work, daemon=True).start()

    def refresh_raw_excel(self):
        """Rewrites the session's results and raw-data Excel with the current subject data (without reloading the table)."""
        ses = self.ses
        if not ses or not os.path.exists(ses.jsonl):
            return
        def work():
            try:
                ses.ordenar_jsonl()          # the Excel file and the reports are generated in «Reports»
                self.q.put(("log", "Excel de datos crudos actualizado con los datos de los sujetos."))
            except Exception as e:
                self.q.put(("log", f"No se pudo actualizar el Excel: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def destroy(self):
        try:
            import abril_ymaze_previas as YP
            YP.Predetector.cerrar_todos()        # background apparatus-detection processes
        except Exception:
            pass
        super().destroy()

    def _predetectar(self):
        """Y-maze: the apparatus of each video is detected in the background as soon as it is added to the session, so
        that «Detection and validation» shows it without waiting."""
        if not self.ses or self.ses.prueba != 'ymaze' or not self.ses.videos:
            return
        try:
            import abril_ymaze_previas as YP
            try:
                self._read_params()
            except Exception:
                pass
            YP.Predetector.de(self.ses).pedir([v['ruta'] for v in self.ses.videos if not v.get('geometria_manual')])
        except Exception:
            pass

    def _refresh_session_list(self):
        if not self.ses: return
        self._insignia_validacion()
        self.after(300, self._predetectar)
        hechos = self.ses.analizados()
        lines = []
        for i, v in enumerate(self.ses.videos, 1):
            st = 'analizado' if os.path.normcase(os.path.abspath(v['ruta'])) in hechos else 'pendiente'
            val = 'validado' if v.get('validado') else 'sin validar'
            extra = ("  · aparato ajustado a mano" if v.get('geometria_manual') else "") + ("  · reanalizar" if v.get('reanalizar') else "")
            lines.append(f"{i:03d} {'✔' if v.get('validado') else '✗'} {'A' if st == 'analizado' else '·'}  {os.path.basename(v['ruta'])}   [{os.path.basename(os.path.dirname(v['ruta']))}]{extra}")
        lst = self.lst
        sel = lst.curselection()
        lst.delete(0, "end")
        for i, t in enumerate(lines):
            lst.insert("end", t)
            if not self.ses.videos[i].get('validado'): lst.itemconfig(i, foreground="#B45309")
        for i in sel:
            if i < lst.size(): lst.selection_set(i)
        n = len(lines); nv = sum(1 for v in self.ses.videos if v.get('validado')); na = sum(1 for v in self.ses.videos if os.path.normcase(os.path.abspath(v['ruta'])) in hechos)
        txt = f"{n} videos en la sesión · {nv} validados (✔) · {na} analizados (A) · doble clic = validar esa muestra"
        self.lbl_n.config(text=txt)

    def session_add(self, entradas):
        n = self.ses.agregar(entradas)
        self._refresh_session_list()
        if not n: messagebox.showinfo(APP, "No se agregaron videos nuevos (ya estaban en la sesión o no se encontraron videos).")

    def session_remove(self, lst):
        sel = list(lst.curselection())
        if not sel: return
        if messagebox.askyesno(APP, f"¿Quitar {len(sel)} video(s) de la sesión?\nTambién se borran sus resultados guardados "
                                   "(datos del análisis y detección del aparato); el video original no se toca."):
            self.ses.quitar(sel); self._refresh_session_list()

    def session_move(self, lst, d):
        sel = list(lst.curselection())
        if len(sel) != 1: return
        j = self.ses.mover(sel[0], d); self._refresh_session_list(); lst.selection_clear(0, "end"); lst.selection_set(j); lst.see(j)

    # ------------------------------------------------------------------ UI
    def _style(self):
        pass        # styles: abril_tema (light/dark theme chosen in the sidebar)

    def _logo(self, h):
        try:
            from PIL import Image, ImageTk
            im = Image.open(resource("abril_mouse_claro.png")).convert("RGBA")      # light mouse on the dark sidebar
            bb = im.getbbox(); im = im.crop(bb) if bb else im
            im = im.resize((int(im.width * h / im.height), h), Image.LANCZOS)
            return ImageTk.PhotoImage(im)
        except Exception:
            return None

    def _build(self):
        import abril_gui_marco as M
        self._logo_img = self._logo(38)
        self.lateral = M.BarraLateral(self, __import__("abril_edicion").VERSION_EDICION, AUTHOR, self._logo_img); self.lateral.pack(side="left", fill="y")
        self.estado = M.BarraEstado(self); self.estado.pack(side="bottom", fill="x")
        self.cuerpo = ttk.Frame(self); self.cuerpo.pack(side="left", fill="both", expand=True)
        self.encabezado = M.Encabezado(self.cuerpo); self.encabezado.pack(fill="x")
        if self.ses:
            self.lateral.sesion(self.ses.nombre, GS_PRUEBA(self.ses),
                                (("Cambiar sesión", self.change_session), ("Abrir carpeta", lambda: open_path(self.ses.carpeta))))

        # auxiliary windows (created once and shown or hidden): advanced parameters and about
        prueba = self.ses.prueba if self.ses else None
        self._build_params_window(prueba)
        self.about_win = None

        nb = ttk.Notebook(self.cuerpo, style="Lateral.TNotebook"); nb.pack(fill="both", expand=True, padx=(T.px(18), T.px(14)), pady=(0, 8))
        tab1 = ttk.Frame(nb, padding=10); self.nb = nb
        nb.add(tab1, text="  Laberinto en Y  ")
        # individual and global reports on demand, from each video's saved data
        import abril_gui_ymaze_reportes as GYR
        self.tab_reportes = GYR.ReportesYTab(nb, self)
        nb.add(self.tab_reportes, text="  Reportes  ")
        nb.bind("<<NotebookTabChanged>>", lambda e: (self.tab_reportes.actualizar() if nb.select() == str(self.tab_reportes)
                                                     else None, self._insignia_validacion()), add="+")
        self._tab_analisis(tab1)
        self._navegacion(nb, prueba)

    # ------------------------------------------------------------------ barra lateral
    SECCIONES = {"Laberinto en Y": "▣"}

    def _navegacion(self, nb, prueba):
        L = self.lateral; self._pag = {}
        rep = str(self.tab_reportes) if getattr(self, 'tab_reportes', None) is not None else None
        for tid in nb.tabs():
            txt = nb.tab(tid, "text").strip()
            if tid == rep:
                continue
            titulo = "Videos y análisis"
            L.item(tid, self.SECCIONES.get(txt, "▣"), titulo, lambda t=tid: nb.select(t))
            self._pag[tid] = (titulo, txt)
        L.item("val", "✓", "Detección y validación", lambda: self.validate_samples(),
               seleccionable=False)
        if rep:
            L.item(rep, "▤", "Reportes", lambda: nb.select(rep))
            self._pag[rep] = ("Reportes", next(iter(self._pag.values()), ("", "Reportes"))[1])     # crumb: test › session
        L.item("par", "⚙", "Parámetros avanzados", self.show_params, seleccionable=False)
        L.item("acerca", "ⓘ", "Acerca de ABRIL-YMaze", self.show_about, seleccionable=False)

        def cambio(_e=None):
            try:
                tid = nb.select()
            except Exception:
                return
            L.seleccionar(tid)
            titulo, txt = self._pag.get(tid, ("", ""))
            ruta = f"{txt}  ›  {self.ses.nombre}" if self.ses else txt
            self.encabezado.poner(titulo, ruta)
        nb.bind("<<NotebookTabChanged>>", cambio, add="+"); cambio()

    # ------------------------------------------------------------------ advanced parameters and about
    def _build_params_window(self, prueba):
        w = tk.Toplevel(self); w.withdraw(); w.title("ABRIL-YMaze · Parámetros avanzados")
        try: w.iconbitmap(resource("abril.ico"))
        except Exception: pass
        w.protocol("WM_DELETE_WINDOW", self._close_params)
        self.params_win = w
        # the «OK» bar is packed first (at the bottom) so that it is always in view; each tab scrolls
        bar = ttk.Frame(w, padding=(10, 0, 10, 10)); bar.pack(side="bottom", fill="x")
        import abril_ayuda as AY
        ttk.Button(bar, text="Aceptar", style=T.boton_principal(), command=self._accept_params).pack(side="right")
        AY.boton(bar, "Los valores se aplican al pulsar «Aceptar» y quedan registrados en la hoja «Parámetros» de "
                      "cada Excel.").pack(side="right", padx=8)
        nb = ttk.Notebook(w); nb.pack(fill="both", expand=True, padx=10, pady=10)
        from abril_gui_marco import PanelDesplazable
        self._paneles_par = []

        def pestana():
            pd = PanelDesplazable(nb); pd.inner.configure(padding=12); self._paneles_par.append(pd); return pd
        py_ = pestana()
        nb.add(py_, text="  Laberinto en Y  ")
        self._tab_avanzado(py_.inner)

    def show_params(self):
        w = self.params_win
        if not getattr(self, '_params_medida', False):
            # height of each tab: its content, without exceeding the usable screen area (the rest scrolls)
            w.update_idletasks()
            ax, ay, aw, ah = T.area_util(w)
            for pd in self._paneles_par:
                pd.cv.configure(height=min(pd.inner.winfo_reqheight(), ah - T.px(170)))
            self._params_medida = True
        w.deiconify(); w.lift(); w.focus_force()

    def _accept_params(self):
        try:
            self._read_params()
        except ValueError:
            messagebox.showerror(APP, "Revise que todos los parámetros sean números válidos.", parent=self.params_win); return
        self.params_win.withdraw()

    def _close_params(self):
        self._accept_params()





    def show_about(self):
        if self.about_win is not None and self.about_win.winfo_exists():
            self.about_win.deiconify(); self.about_win.lift(); return
        w = tk.Toplevel(self); w.title("Acerca de ABRIL-YMaze"); w.resizable(False, False)
        try: w.iconbitmap(resource("abril.ico"))
        except Exception: pass
        f = ttk.Frame(w, padding=16); f.pack(fill="both", expand=True)
        self._tab_about(f)
        ttk.Button(w, text="Cerrar", command=w.destroy).pack(anchor="e", padx=16, pady=(0, 12))
        w.transient(self); self.about_win = w

    CRITERIOS = ("Cuerpo completo dentro del brazo (≈ 4 patas; calibrado)", "Porcentaje del cuerpo sin la cola")

    def _tab_analisis(self, f):
        """Y-maze videos and analysis: videos and options on the left;
        the analysis view and progress on the right."""
        from abril_gui_marco import PanelDesplazable
        f.columnconfigure(0, weight=3, uniform="col"); f.columnconfigure(1, weight=2, uniform="col"); f.rowconfigure(0, weight=1)
        self.panel_y = PanelDesplazable(f); self.panel_y.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left = self.panel_y.inner; left.columnconfigure(0, weight=1)
        rcol = ttk.Frame(f); rcol.grid(row=0, column=1, sticky="nsew")
        rcol.columnconfigure(0, weight=1); rcol.rowconfigure(0, weight=3); rcol.rowconfigure(1, weight=2)
        import abril_ayuda as AY
        right = AY.marco(rcol, "Vista del análisis",
                         "Aquí se muestran el aparato detectado (brazos A, B y C desde el lado del triángulo central) y el "
                         "rastreo en curso: nariz (rojo), cabeza (naranja), centro (verde), base de la cola (azul) y punta de "
                         "la cola (morado), con el % del cuerpo dentro de cada brazo. El conteo que se ve aquí es preliminar; "
                         "los valores definitivos son los del Excel y los informes.", padding=6)
        right.grid(row=0, column=0, sticky="nsew")
        self.live = LivePanel(right); self.live.pack(fill="both", expand=True)
        self.live.msg.config(text="La vista del análisis aparecerá aquí al iniciar.", wraplength=T.px(300), justify="center")
        ses = self.ses

        lf = AY.marco(left, "1. Videos",
                      "Un animal por video. Al agregar carpetas se buscan los videos también en sus subcarpetas (.mp4, .avi, .mov, "
                      ".mkv). El orden de la lista es el orden de análisis y de los resultados; use ▲ ▼ para cambiarlo. Doble clic "
                      "en un video = validar esa muestra.", padding=8)
        lf.grid(row=0, column=0, sticky="nsew"); lf.columnconfigure(0, weight=1)
        self.lst = tk.Listbox(lf, height=9, selectmode="extended", activestyle="none", font=("Consolas", 9))
        self.lst.grid(row=0, column=0, rowspan=4, sticky="nsew")
        if ses: self.lst.bind("<Double-1>", lambda e: self.validate_samples(start=(self.lst.curselection() or [None])[0]))
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.lst.yview); sb.grid(row=0, column=1, rowspan=4, sticky="ns")
        self.lst.config(yscrollcommand=sb.set)
        ttk.Button(lf, text="Agregar carpetas…", command=self.add_folder).grid(row=0, column=2, sticky="ew", padx=(8, 0))
        ttk.Button(lf, text="Agregar videos…", command=self.add_files).grid(row=1, column=2, sticky="ew", padx=(8, 0), pady=2)
        rb = ttk.Frame(lf); rb.grid(row=2, column=2, sticky="new", padx=(8, 0))
        ttk.Button(rb, text="Quitar", command=self.remove_sel).pack(side="left", fill="x", expand=True)
        if ses:
            ttk.Button(rb, text="▲", width=3, command=lambda: self.session_move(self.lst, -1)).pack(side="left", padx=(4, 0))
            ttk.Button(rb, text="▼", width=3, command=lambda: self.session_move(self.lst, 1)).pack(side="left", padx=(2, 0))
        self.lbl_n = ttk.Label(lf, text="0 videos", style="Sub.TLabel"); self.lbl_n.grid(row=4, column=0, columnspan=3, sticky="w", pady=(4, 0))

        lf2 = AY.marco(left, "2. Aparato, procesamiento y duración",
                       "Opciones del análisis de esta sesión; se guardan con la sesión y quedan registradas en los resultados.",
                       padding=8); lf2.grid(row=1, column=0, sticky="ew", pady=8)
        lf2.columnconfigure(1, weight=1)
        self.var_out = tk.StringVar()
        ttk.Label(lf2, text=("Carpeta de datos:" if ses else "Carpeta de resultados:")).grid(row=0, column=0, sticky="w")
        ttk.Entry(lf2, textvariable=self.var_out, state=("readonly" if ses else "normal")).grid(row=0, column=1, columnspan=2, sticky="ew", padx=6)
        if ses:
            self.var_out.set(ses.resultados)
            AY.boton(lf2, "Se guardan solo los datos de cada video; el Excel, los gráficos y los informes se generan en «Reportes».").grid(
                row=0, column=3, sticky="w")
        else:
            ttk.Button(lf2, text="Elegir…", command=self.choose_out).grid(row=0, column=3)
            AY.boton(lf2, "(vacío = resultados_ABRIL en la carpeta analizada)").grid(row=0, column=4, sticky="w", padx=(4, 0))
        op = ((ses.d.get('parametros') or {}).get('ymaze_opciones') or {}) if ses else {}
        self.var_dur = tk.StringVar(value=str(op.get('dur', 180)))
        self.var_proc = tk.StringVar(value=str(op.get('proc', max(1, min(4, (os.cpu_count() or 2) - 1)))))
        self.var_cm = tk.StringVar(value=str(op.get('cm', '') or ''))
        self.var_larg = tk.StringVar(value="%g" % op.get('arm_len_cm', AN.A['arm_len_cm']))
        self.var_anch = tk.StringVar(value="%g" % op.get('ancho_aserrin_cm', AN.A['ancho_aserrin_cm']))
        self.var_paso = tk.StringVar(value=str(op.get('step', Y.P['step'])))
        crit = op.get('criterio_entrada', Y.P.get('criterio_entrada', 'calibrado'))
        self.var_crit = tk.StringVar(value=self.CRITERIOS[1 if crit == 'cuerpo' else 0])
        self.var_pct = tk.StringVar(value="%g" % op.get('pct_cuerpo_entrada', Y.P.get('pct_cuerpo_entrada', 100.0)))
        AY.subtitulo(lf2, "Aparato").grid(row=2, column=0, columnspan=4, sticky="ew", pady=(12, 0))
        g = ttk.Frame(lf2); g.grid(row=3, column=0, columnspan=4, sticky="w", pady=(2, 0))
        ttk.Label(g, text="Largo del brazo, centro → pared (cm):").pack(side="left")
        ttk.Entry(g, width=6, textvariable=self.var_larg).pack(side="left", padx=(4, 12))
        ttk.Label(g, text="Ancho del corredor (cm):").pack(side="left")
        ttk.Entry(g, width=6, textvariable=self.var_anch).pack(side="left", padx=(4, 12))
        gs = ttk.Frame(lf2); gs.grid(row=4, column=0, columnspan=4, sticky="w", pady=(4, 0))
        ttk.Label(gs, text="Escala px/cm:").pack(side="left")
        ttk.Entry(gs, width=6, textvariable=self.var_cm).pack(side="left", padx=4)
        AY.boton(gs, "Escala vacía = se calibra en cada video con el largo del brazo (o con el ancho del corredor).").pack(side="left", padx=(2, 0))
        g2 = ttk.Frame(lf2); g2.grid(row=5, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Label(g2, text="Entrada a un brazo:").pack(side="left")
        cb = ttk.Combobox(g2, textvariable=self.var_crit, values=list(self.CRITERIOS), state="readonly", width=44); cb.pack(side="left", padx=4)
        self.ent_pct = ttk.Spinbox(g2, from_=50, to=100, increment=5, width=5, textvariable=self.var_pct); self.ent_pct.pack(side="left", padx=(4, 2))
        ttk.Label(g2, text="%").pack(side="left")
        AY.boton(g2, "Calibrado: se cuenta una entrada cuando el cuerpo completo (sin la cola) está dentro del brazo, equivalente al "
                     "criterio de las cuatro patas; validado contra el conteo manual. «Porcentaje del cuerpo sin la cola»: entrada "
                     "cuando al menos ese % de la silueta está dentro del brazo.").pack(side="left", padx=(6, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: self._estado_criterio())
        self._estado_criterio()
        AY.subtitulo(lf2, "Procesamiento de los videos").grid(row=6, column=0, columnspan=4, sticky="ew", pady=(14, 0))
        g3w = ttk.Frame(lf2); g3w.grid(row=7, column=0, columnspan=4, sticky="w", pady=(2, 0))
        g3 = ttk.Frame(g3w); g3.pack(anchor="w")
        ttk.Label(g3, text="Videos en paralelo:").pack(side="left")
        ttk.Spinbox(g3, from_=1, to=max(1, os.cpu_count() or 2), width=4, textvariable=self.var_proc).pack(side="left", padx=(4, 12))
        ttk.Label(g3, text="Analizar 1 de cada").pack(side="left")
        ttk.Spinbox(g3, from_=1, to=6, width=3, textvariable=self.var_paso).pack(side="left", padx=4)
        ttk.Label(g3, text="fotogramas").pack(side="left")
        nuc = max(1, (os.cpu_count() or 2) - 1)
        AY.boton(g3, f"Esta computadora tiene {nuc} núcleos para analizar: los que no ocupen los videos en paralelo se usan para "
                     "medir cada video en tramos simultáneos (con 1 video a la vez, ese video usa todos).").pack(side="left", padx=(6, 0))
        self.var_dup = tk.BooleanVar(value=False)        # every video in the list is analysed (no skipping of copies)
        AY.subtitulo(lf2, "Duración de la grabación").grid(row=9, column=0, columnspan=4, sticky="ew", pady=(14, 0))
        g4 = ttk.Frame(lf2); g4.grid(row=10, column=0, columnspan=4, sticky="w", pady=(2, 0))
        ttk.Label(g4, text="Analizar (s) desde la colocación del ratón:").pack(side="left")
        ttk.Spinbox(g4, from_=30, to=1800, increment=30, width=6, textvariable=self.var_dur).pack(side="left", padx=4)
        AY.boton(g4, "Tiempo analizado desde que el ratón queda en el laberinto (0.5 s después de que sale la mano del "
                     "experimentador). 180 s = 3 min; 480 s = 8 min.").pack(side="left", padx=(6, 0))
        self.var_live = tk.BooleanVar(value=op.get('live', True)); self.var_qc = tk.BooleanVar(value=op.get('qc', False))
        self.var_new = tk.BooleanVar(value=op.get('new', True) if ses else False)
        AY.subtitulo(lf2, "Durante el análisis").grid(row=11, column=0, columnspan=4, sticky="ew", pady=(14, 0))
        ttk.Checkbutton(lf2, text="Ver el análisis en tiempo real", variable=self.var_live).grid(row=12, column=0, columnspan=4, sticky="w")
        ttk.Checkbutton(lf2, text="Guardar video de control (x4) con el aparato y los puntos del cuerpo", variable=self.var_qc).grid(
            row=13, column=0, columnspan=4, sticky="w")
        ttk.Checkbutton(lf2, text=("Analizar solo los videos pendientes de la sesión" if ses else "Omitir videos ya analizados en la carpeta de resultados"),
                        variable=self.var_new).grid(row=14, column=0, columnspan=4, sticky="w")

        lf3 = ttk.LabelFrame(rcol, text=" 3. Análisis y progreso ", padding=8); lf3.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        lf3.columnconfigure(0, weight=1); lf3.rowconfigure(3, weight=1)
        bar = ttk.Frame(lf3); bar.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 6))
        for c_ in range(2):
            bar.columnconfigure(c_, weight=1, uniform="m")
        self.btn_run = ttk.Button(bar, text="▶  Iniciar análisis", style=T.boton_principal(), command=self.run); self.btn_run.grid(row=0, column=0, sticky="ew")
        self.btn_stop = ttk.Button(bar, text="■  Detener", command=self.do_stop, state="disabled"); self.btn_stop.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        self.btn_dir = ttk.Button(bar, text="Carpeta", command=lambda: self._open_res('salida'), state="disabled")
        if ses:
            # with a session, the Excel file, figures and reports are in «Reports» (sidebar): here only start and stop
            self.btn_xls = ttk.Button(bar, text="Reportes", command=self._ir_reportes)
        else:
            self.btn_xls = ttk.Button(bar, text="Excel", command=lambda: self._open_res('excel'), state="disabled")
            self.btn_dir.grid(row=1, column=0, sticky="ew", pady=(6, 0))
            self.btn_xls.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=(6, 0))
        self.pb = ttk.Progressbar(lf3, mode="determinate"); self.pb.grid(row=1, column=0, columnspan=3, sticky="ew")
        self.lbl_p = ttk.Label(lf3, text="Listo para comenzar.", style="Sub.TLabel"); self.lbl_p.grid(row=2, column=0, columnspan=3, sticky="w", pady=(3, 0))
        self.txt = tk.Text(lf3, height=10, wrap="word", font=("Consolas", 9), relief="flat", background="#F7F8FA")
        self.txt.grid(row=3, column=0, columnspan=2, sticky="nsew", pady=(6, 0))
        sb2 = ttk.Scrollbar(lf3, orient="vertical", command=self.txt.yview); sb2.grid(row=3, column=2, sticky="ns", pady=(6, 0))
        self.txt.config(yscrollcommand=sb2.set, state="disabled")

    def _estado_criterio(self):
        try:
            self.ent_pct.config(state=("normal" if self.var_crit.get() == self.CRITERIOS[1] else "disabled"))
        except Exception:
            pass

    def _read_page(self):
        """Options of the «Videos and analysis» page (apparatus, processing and duration); saved in the session."""
        f = lambda v: float(v.get().replace(",", "."))
        AN.A['arm_len_cm'] = f(self.var_larg); AN.A['ancho_aserrin_cm'] = f(self.var_anch)
        Y.P['step'] = max(1, int(round(f(self.var_paso))))
        Y.P['criterio_entrada'] = 'cuerpo' if self.var_crit.get() == self.CRITERIOS[1] else 'calibrado'
        Y.P['pct_cuerpo_entrada'] = min(100.0, max(30.0, f(self.var_pct)))
        if self.ses:
            self.ses.d.setdefault('parametros', {})['ymaze_opciones'] = dict(
                dur=self.var_dur.get(), proc=self.var_proc.get(), cm=self.var_cm.get().strip(), arm_len_cm=AN.A['arm_len_cm'],
                ancho_aserrin_cm=AN.A['ancho_aserrin_cm'], step=Y.P['step'], criterio_entrada=Y.P['criterio_entrada'],
                pct_cuerpo_entrada=Y.P['pct_cuerpo_entrada'], live=bool(self.var_live.get()), qc=bool(self.var_qc.get()),
                new=bool(self.var_new.get()), dup=bool(self.var_dup.get()))
            try:
                self.ses.guardar()
            except Exception:
                pass

    def _ir_reportes(self):
        if getattr(self, 'tab_reportes', None) is not None:
            self.nb.select(self.tab_reportes)

    def _tab_avanzado(self, f):
        txt = ("Estos valores están calibrados contra el conteo manual de referencia: al cumplirse el criterio de entrada, el 100 % del\n"
               "cuerpo (sin la cola) ya está dentro del brazo, es decir, el criterio de las cuatro patas dentro del brazo. Cada brazo\n"
               "empieza en el lado del triángulo central (0.577·hw del centro). Cámbielos solo si valida el nuevo criterio contra\n"
               "conteos manuales. hw = media-anchura del brazo; b = raíz del área del ratón (ambos se miden en cada video).")
        import abril_ayuda as AY
        AY.subtitulo(f, "Criterio de entrada y detección", txt.replace("\n", " ")).grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 8))
        self.adv = {}
        items = [("entry_mouth", "Entrada: boca del brazo (× hw)"), ("entry_body", "Entrada: avance del cuerpo (× b)  cuerpo completo dentro, ≈ 4 patas"),
                 ("exit_body", "Salida: distancia al centro (× b)"), ("thr_frac", "Umbral ratón (fracción del gris del aserrín)"),
                 ("step", "Analizar 1 de cada N fotogramas"), ("start_search_s", "Buscar la mano del experimentador en los primeros (s)"),
                 ("raton_max_s", "Detener el video si el ratón no aparece en los primeros (s)"),
                 ("geom_score_min", "Ajuste mínimo aceptable del aparato"),
                 ("fuera_max", "Máx. fracción del ratón fuera del aparato antes de corregir/avisar"),
                 ("pct_cuerpo_salida", "Criterio «% del cuerpo»: salida del brazo con menos de (% del cuerpo)")]
        for i, (k, lab) in enumerate(items, 1):
            ttk.Label(f, text=lab).grid(row=i, column=0, sticky="w", pady=3)
            v = tk.StringVar(value=str(Y.P[k])); self.adv[k] = v
            ttk.Entry(f, width=10, textvariable=v).grid(row=i, column=1, sticky="w", padx=8)
        self._defaults = {k: Y.P[k] for k, _ in items}
        self.var_verif = tk.BooleanVar(value=Y.P.get('verificar_aparato', True))
        ttk.Checkbutton(f, text="Verificar el aparato: no analizar si no se detecta una Y completa y homogénea, y corregirla\n"
                                "si el rastreo encuentra al ratón fuera de ella (recomendado)",
                        variable=self.var_verif).grid(row=len(items) + 1, column=0, columnspan=3, sticky="w", pady=(6, 0))
        items = items + [(None, None)]
        r0 = len(items) + 1
        AY.subtitulo(f, "Aparato y locomoción").grid(row=r0, column=0, columnspan=3, sticky="ew", pady=(14, 4))
        self.adv_an = {}
        items2 = [("immob_speed_cm_s", "Inmovilidad: velocidad menor a (cm/s)"),
                  ("immob_min_s", "Inmovilidad: duración mínima (s)"),
                  ("exceso_memoria_pp", "Estrategia: exceso de alternancia sobre el sesgo para 'memoria' (pp)"),
                  ("sesgo_fuerte", "Estrategia: proporción de giros a un lado para 'estrategia de giro'")]
        for i, (k, lab) in enumerate(items2, r0 + 1):
            ttk.Label(f, text=lab).grid(row=i, column=0, sticky="w", pady=3)
            v = tk.StringVar(value=str(AN.A[k])); self.adv_an[k] = v
            ttk.Entry(f, width=10, textvariable=v).grid(row=i, column=1, sticky="w", padx=8)
        self._defaults_an = {k: AN.A[k] for k, _ in items2}
        ttk.Button(f, text="Restaurar valores calibrados", command=self._reset_adv).grid(row=r0 + len(items2) + 1, column=0, sticky="w", pady=12)

    def _tab_about(self, f):
        try:
            from PIL import Image, ImageTk
            im = Image.open(resource("abril_logo_claro.png" if T.oscuro() else "abril_logo.png")); im.thumbnail((300, 300))
            self._about_img = ImageTk.PhotoImage(im); tk.Label(f, image=self._about_img).pack(side="left", anchor="n", padx=(0, 24))
        except Exception:
            pass
        import abril_edicion as ED
        t = ("{0} — {1}\nAutor: {2}\n\n".format(ED.etiqueta(), APP_LONG, AUTHOR)
             + "Programa independiente con el módulo de laberinto en Y de ABRIL.\n"
             "Criterio de entrada calibrado y validado contra conteos manuales.\n\n"
             + "Laberinto en Y (alternancia espontánea)\n"
             "• Detección automática del aparato en cada video (base blanca o negra, Y normal o invertida,\n"
             "  cualquier resolución, cambios de luz y sombras), revisada en «Detección y validación».\n"
             "• Inicio de la prueba: 0.5 s después de que la mano del experimentador sale del laberinto.\n"
             "• Entrada a brazo: cuerpo completo (sin la cola) dentro, ≈ 4 patas; salida al regresar al centro.\n"
             "• % alternancia = tripletas de tres brazos distintos / (entradas − 2) × 100.\n"
             "• Brazos: A = arriba (en Y invertida, arriba-izquierda); B y C en sentido antihorario.\n"
             "• Locomoción: distancia (m), velocidad e inmovilidad, total y por zona (A, B, C, centro);\n"
             "  escala calibrada en cada video con el largo del brazo.\n"
             "• Mapas de calor y trayectorias por video y por grupo en un laberinto normalizado.\n"
             "• Patrones: SAP/AAR/SAR, rachas de alternancia y sus interrupciones, giros, circuitos y vaivén.\n"
             "• Memoria vs estrategia de giro: alternancia observada frente a la esperada por el sesgo de giro\n"
             "  de cada animal (pD² + pI²), prueba de permutación e índice IACG.\n"
             "• Vista en tiempo real: muestra cada video mientras se analiza, con conteo preliminar.\n\n"
             "El análisis guarda los datos de cada video; el Excel, los gráficos y los informes PDF se generan\n"
             "en «Reportes» (individuales por animal y globales como tabla dinámica).\n\n"
             "Sesiones de trabajo: videos en orden de análisis, datos validados de cada sujeto y resultados acumulados.\n"
             "Interfaz en español o en inglés (barra lateral: Idioma · Language).\n\n"
             "Código fuente: https://github.com/HummarRD/ABRIL-YMaze\n"
             "Licencia del software: GNU GPL v3 o posterior (archivo LICENSE).\n"
             "Software libre: puede usarse, estudiarse, modificarse y compartirse; las versiones modificadas\n"
             "deben conservar la autoría y distribuirse con su código bajo la misma licencia.\n"
             "El nombre ABRIL y sus logotipos no forman parte de la licencia.")
        ttk.Label(f, text=t, justify="left").pack(side="left", anchor="n")

    # ------------------------------------------------------------------ acciones
    def _refresh_count(self):
        if self.ses:
            self._refresh_session_list(); return self.ses.rutas()
        ent = list(self.lst.get(0, "end"))
        vids, dups = Y.find_videos(ent, dedupe=True)
        allv = len(vids) + len(dups)
        extra = f" ({len(dups)} copias duplicadas se omitirán)" if dups and getattr(self, 'var_dup', None) is not None and self.var_dup.get() else ""
        self.lbl_n.config(text=f"{allv} videos encontrados{extra}")
        return vids if (dups and self.var_dup.get()) else Y.find_videos(ent)

    def add_folder(self):
        """Opens the selector of several folders (several can be ticked at once)."""
        cur = self.ses.rutas() if self.ses else list(self.lst.get(0, "end"))
        base = getattr(self, "_last_base", None)
        if not base or not os.path.isdir(base):
            base = os.path.dirname(os.path.dirname(cur[-1])) if (cur and self.ses) else (os.path.dirname(cur[-1]) if cur else None)
        if not base or not os.path.isdir(base):
            base = filedialog.askdirectory(title="Carpeta base donde están las carpetas con videos")
            if not base: return
        def add(paths):
            if self.ses:
                self._last_base = os.path.dirname(paths[0]) if paths else base
                self.session_add(paths); return
            have = {os.path.normcase(x) for x in self.lst.get(0, "end")}
            for p in paths:
                p = os.path.normpath(p)
                if os.path.normcase(p) not in have: self.lst.insert("end", p)
            self._last_base = os.path.dirname(paths[0]) if paths else base
            self._refresh_count()
        FolderPicker(self, base, add)

    def add_files(self):
        fs = filedialog.askopenfilenames(title="Videos", filetypes=[("Videos", "*.mp4 *.avi *.mov *.mkv"), ("Todos", "*.*")])
        if self.ses:
            if fs: self.session_add(list(fs))
            return
        for x in fs: self.lst.insert("end", os.path.normpath(x))
        if fs: self._refresh_count()

    def remove_sel(self):
        if self.ses: self.session_remove(self.lst); return
        for i in reversed(self.lst.curselection()): self.lst.delete(i)
        self._refresh_count()

    def choose_out(self):
        d = filedialog.askdirectory(title="Carpeta de resultados")
        if d: self.var_out.set(os.path.normpath(d))

    def _reset_adv(self):
        for k, v in self._defaults.items(): self.adv[k].set(str(v))
        self.var_verif.set(True)
        for k, v in self._defaults_an.items(): self.adv_an[k].set(str(v))

    def _read_params(self):
        for k, v in self.adv.items():
            val = float(v.get().replace(",", "."))
            Y.P[k] = int(val) if k in ("step", "start_search_s", "raton_max_s") else val
        for k, v in self.adv_an.items():
            AN.A[k] = float(v.get().replace(",", "."))
        Y.P['verificar_aparato'] = bool(self.var_verif.get())

    def preview(self):
        sel = self.lst.curselection(); init = self.lst.get(sel[0]) if sel else (self.lst.get(0) if self.lst.size() else "")
        vids = Y.find_videos([init]) if init else []
        path = vids[0] if len(vids) == 1 else filedialog.askopenfilename(
            title="Elegir video para vista previa", initialdir=init if os.path.isdir(init) else None,
            filetypes=[("Videos", "*.mp4 *.avi *.mov *.mkv")])
        if not path: return
        self._log(f"Vista previa: {os.path.basename(path)} …")
        def work():
            try:
                self._read_params(); im, g = Y.preview(path); self.q.put(("preview", (path, im, g)))
            except Exception as e:
                self.q.put(("log", f"ERROR en vista previa: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def _show_preview(self, path, im, g):
        from PIL import Image, ImageTk
        w = tk.Toplevel(self); w.title(f"ABRIL-YMaze · Predetección — {os.path.basename(path)}")
        try: w.iconbitmap(resource("abril.ico"))
        except Exception: pass
        img = ImageTk.PhotoImage(Image.fromarray(im[..., ::-1]))
        lab = ttk.Label(w, image=img); lab.image = img; lab.pack(padx=8, pady=8)
        ok = g['score'] >= Y.P['geom_score_min']
        info = (f"Ajuste del aparato: {g['score']:.2f} ({'correcto' if ok else 'DUDOSO — revisar'})   ·   mapa: {g.get('mapa','')}\n"
                f"Centro: ({g['c'][0]:.0f}, {g['c'][1]:.0f}) px   ·   media-anchura de brazo: {g['hw']:.1f} px   ·   largo: {g['L']:.0f} px\n"
                "Contorno amarillo = aparato detectado; líneas de color = umbral de entrada aproximado de cada brazo (A, B, C).")
        ttk.Label(w, text=info, justify="left", foreground=(AZUL if ok else "#C00000")).pack(padx=8, pady=(0, 8), anchor="w")

    def run(self):
        if self.ses:
            if not self.ses.videos: messagebox.showwarning(APP, "Agregue videos a la sesión."); return
            pend = self.ses.pendientes_validar()
            if pend:
                r = messagebox.askyesnocancel(APP, f"{len(pend)} de {len(self.ses.videos)} muestras no se han validado (número de animal, cepa, "
                                                   "genotipo, tratamiento, fecha de inicio del tratamiento).\n\n"
                                                   "Sí = validarlas ahora · No = analizar de todos modos · Cancelar = volver")
                if r is None: return
                if r: self.validate_samples(start=pend[0]); return
            entradas = self.ses.rutas()
            try:
                huer = self.ses.resultados_huerfanos()
            except Exception:
                huer = []
            if huer:
                ej = "\n".join("  · " + os.path.basename(r) for r in huer[:8]) + ("\n  …" if len(huer) > 8 else "")
                r = messagebox.askyesnocancel(APP, f"Hay resultados guardados de {len(huer)} video(s) que ya no están en la sesión "
                                                   f"(se quitaron antes de que ABRIL borrara sus resultados):\n{ej}\n\n"
                                                   "¿Borrar esos resultados?\nSí = borrarlos · No = conservarlos · Cancelar = volver")
                if r is None: return
                if r: self.ses.borrar_resultados(huer); self._refresh_session_list()
        else:
            entradas = list(self.lst.get(0, "end"))
        if not entradas: messagebox.showwarning(APP, "Agregue al menos una carpeta o video."); return
        vids = self._refresh_count()
        if not vids: messagebox.showwarning(APP, "No se encontraron videos (.mp4, .avi, .mov, .mkv)."); return
        try:
            dur = float(self.var_dur.get()); proc = int(self.var_proc.get())
            cm = float(self.var_cm.get().replace(",", ".")) if self.var_cm.get().strip() else None
            self._read_params(); self._read_page()
        except ValueError:
            messagebox.showerror(APP, "Revise que los valores numéricos sean válidos."); return
        out = self.var_out.get().strip() or None
        live_q = None
        if self.var_live.get():
            try:
                if self.mgr is None: self.mgr = multiprocessing.Manager()
                self.live_q = live_q = self.mgr.Queue(maxsize=400)
                self.live.setup(min(proc, len(vids)))
            except Exception as e:
                self._log(f"(vista en tiempo real no disponible: {e})"); live_q = None
        self.stop.clear(); self.result = None
        for b in (self.btn_xls, self.btn_dir): b.config(state="disabled")
        self.btn_run.config(state="disabled"); self.btn_stop.config(state="normal")
        self.txt.config(state="normal"); self.txt.delete("1.0", "end"); self.txt.config(state="disabled")
        self.pb.config(value=0, maximum=max(1, len(vids)))

        def work():
            try:
                ses = self.ses
                if ses:
                    # in a session results always accumulate: "pending only" skips what is already analysed; otherwise everything is re-analysed
                    forzar = () if self.var_new.get() else [os.path.basename(v) for v in entradas]
                    forzar = list(forzar) + [os.path.basename(r) for r in ses.por_reanalizar()]
                    try:
                        import abril_gui_ymaze_val as GYV
                        prev_y = GYV.geometrias_previas(ses)
                    except Exception:
                        prev_y = None
                    res = Y.run_batch(entradas, out, dur, self.var_qc.get(), proc, cm, True,
                                      log=lambda m: self.q.put(("log", m)),
                                      progress=lambda k, n: self.q.put(("prog", (k, n))), stop=self.stop, live_q=live_q,
                                      omitir_duplicados=self.var_dup.get(), meta=ses.aplicar, ordenar=ses.ordenar_jsonl, forzar=forzar,
                                      excel=False, manuales=ses.geometrias(), previas=prev_y)
                    hechos = ses.analizados() | {os.path.normcase(os.path.abspath(v)) for v in entradas}
                    if not self.stop.is_set():
                        ses.reanalizados([v['ruta'] for v in ses.videos if v.get('reanalizar') and
                                          os.path.normcase(os.path.abspath(v['ruta'])) in hechos])
                else:
                    res = Y.run_batch(entradas, out, dur, self.var_qc.get(), proc, cm, self.var_new.get(),
                                      log=lambda m: self.q.put(("log", m)),
                                      progress=lambda k, n: self.q.put(("prog", (k, n))), stop=self.stop, live_q=live_q,
                                      omitir_duplicados=self.var_dup.get())
                self.q.put(("done", res))
            except Exception:
                self.q.put(("log", "ERROR:\n" + traceback.format_exc())); self.q.put(("done", None))
        self.worker = threading.Thread(target=work, daemon=True); self.worker.start()

    def do_stop(self):
        self.stop.set(); self.btn_stop.config(state="disabled")
        self._log("Deteniendo… se interrumpen los videos en curso y se genera el Excel con los videos ya terminados.")

    def check_app(self):
        """Preliminary check: detects the apparatus in all the videos and generates contact sheets, without analysing."""
        entradas = self.ses.rutas() if self.ses else list(self.lst.get(0, "end"))
        if not entradas: messagebox.showwarning(APP, "Agregue al menos una carpeta o video."); return
        try:
            proc = int(self.var_proc.get()); self._read_params()
        except ValueError:
            messagebox.showerror(APP, "Revise que los valores numéricos sean válidos."); return
        out = self.var_out.get().strip() or None
        self.stop.clear(); self.btn_run.config(state="disabled"); self.btn_stop.config(state="normal")
        def work():
            try:
                res = Y.check_apparatus(entradas, out, log=lambda m: self.q.put(("log", m)),
                                        progress=lambda k, n: self.q.put(("prog", (k, n))), procesos=proc, stop=self.stop)
                self.q.put(("checked", res))
            except Exception:
                self.q.put(("log", "ERROR:\n" + traceback.format_exc())); self.q.put(("checked", None))
        threading.Thread(target=work, daemon=True).start()

    def rescue(self):
        """Generates Excel and PDF with the videos already finished in an interrupted analysis (resultados.jsonl)."""
        if self.ses:
            d = self.ses.resultados
        else:
            d = filedialog.askdirectory(title="Carpeta de resultados del análisis interrumpido (contiene resultados.jsonl)",
                                        initialdir=self.var_out.get().strip() or None)
        if not d: return
        if not os.path.exists(os.path.join(d, "resultados.jsonl")):
            messagebox.showwarning(APP, "Esa carpeta no contiene resultados.jsonl.\nNormalmente es la subcarpeta resultados_ABRIL dentro de la carpeta de videos."); return
        self.btn_run.config(state="disabled")
        def work():
            try:
                if self.ses: self.ses.ordenar_jsonl()
                res = Y.report_from_saved(d, log=lambda m: self.q.put(("log", m)), meta=(self.ses.aplicar if self.ses else None)); self.q.put(("done", res))
            except Exception:
                self.q.put(("log", "ERROR:\n" + traceback.format_exc())); self.q.put(("done", None))
        threading.Thread(target=work, daemon=True).start()


    def _open_res(self, key):
        if self.result and self.result.get(key): open_path(self.result[key])

    # ------------------------------------------------------------------ eventos
    def _log(self, m):
        try: self.estado.mensaje(m)
        except Exception: pass
        self.txt.config(state="normal"); self.txt.insert("end", m + "\n"); self.txt.see("end"); self.txt.config(state="disabled")

    def _poll_live(self):
        if self.live_q is None: return
        latest = {}; events = []
        for _ in range(400):
            try: msg = self.live_q.get_nowait()
            except Exception: break
            if msg[0] == 'frame': latest[(msg[1], tuple(msg[5]) if len(msg) > 5 and msg[5] is not None else None)] = msg
            else: events.append(msg)
        for m in events:
            if m[0] in ('start', 'parte_fin'): self.live.handle(*m)
        for m in latest.values(): self.live.handle(*m)
        for m in events:
            if m[0] == 'end': self.live.handle(*m)

    def _poll(self):
        try: self._poll_live()
        except Exception: pass
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log": self._log(val)
                elif kind == "prog":
                    k, n = val; self.pb.config(maximum=max(1, n), value=k); self.lbl_p.config(text=f"{k} de {n} videos")
                elif kind == "preview": self._show_preview(*val)
                elif kind == "reload":
                    self._load_session_results()
                elif kind == "checked":
                    self.btn_run.config(state="normal"); self.btn_stop.config(state="disabled")
                    if val:
                        self.lbl_p.config(text=f"Revisión: {val['n'] - val['malos']} de {val['n']} videos listos")
                        msg = (f"{val['n'] - val['malos']} de {val['n']} videos tienen una Y completa y homogénea.\n"
                               f"{val['malos']} no se analizarán (marcados en rojo).\n\n¿Abrir la carpeta con las hojas de revisión?")
                        if messagebox.askyesno(APP, msg): open_path(val["salida"])
                elif kind == "done":
                    self._poll_live()
                    self.result = val; self.btn_run.config(state="normal"); self.btn_stop.config(state="disabled")
                    if self.ses: self._refresh_session_list()
                    if self.ses:
                        self.btn_xls.config(state="normal")          # «Reports» always available in a session
                    if val and val.get("n") and self.ses:
                        self.btn_dir.config(state="normal")
                        self.lbl_p.config(text=f"Terminado: {val['n']} videos con datos")
                        if getattr(self, 'tab_reportes', None) is not None:
                            try: self.tab_reportes.actualizar()
                            except Exception: pass
                        msg = ("Análisis detenido; se guardaron los datos de los videos terminados." if self.stop.is_set() else
                               "Análisis terminado. Se guardaron los datos de cada video.")
                        if messagebox.askyesno(APP, msg + "\n\nLos reportes (Excel, gráficos, mapas e informes) se generan solo cuando "
                                                          "los pida en «Reportes». ¿Ir a «Reportes»?"):
                            self._ir_reportes()
                    elif val and val.get("n"):
                        for b in (self.btn_xls, self.btn_dir): b.config(state="normal")
                        self.lbl_p.config(text=f"Terminado: {val['n']} videos en el Excel")
                    else:
                        self.lbl_p.config(text="Detenido: ningún video había terminado" if self.stop.is_set() else "Terminado sin resultados")
        except queue.Empty:
            pass
        self._estado_ocupado()
        self.after(100, self._poll)

    def _estado_ocupado(self):
        est = getattr(self, 'estado', None)
        if est is None: return
        tabs = [self]
        occ = False
        for t in tabs:
            b = getattr(t, 'btn_run', None)
            try:
                if b is not None and b.winfo_exists() and str(b['state']) == 'disabled': occ = True
            except Exception: pass
        if occ != est._ocupado: est.ocupado(occ)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if len(sys.argv) > 1 and not sys.argv[1].startswith("--multiprocessing"):
        Y.main()
    else:
        App().mainloop()
