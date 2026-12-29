# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL-YMaze — start window: recent sessions, opening a session and creating a new one.
Author: Humberto Martínez-Orozco
"""
import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import abril_sesion as SS

AZUL = "#1F3F8C"; CELESTE = "#2B8CC4"; GRIS = "#6B7280"; ROJO = "#C00000"; VERDE = "#1E7B4F"


def _resource(name):
    import sys
    base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def _default_parent():
    docs = os.path.join(os.path.expanduser('~'), 'Documents')
    base = docs if os.path.isdir(docs) else os.path.expanduser('~')
    return os.path.join(base, 'ABRIL_sesiones')


# ============================================================================ inicio
class StartDialog(tk.Toplevel):
    """When ABRIL opens: create a new session, open an earlier one or resume a recent one."""

    def __init__(self, master, on_ok, cancel_text="Salir"):
        super().__init__(master)
        self.on_ok = on_ok
        self.title("ABRIL-YMaze · Sesiones de trabajo")
        try:
            self.iconbitmap(_resource("abril.ico"))
        except Exception:
            pass
        self.resizable(False, False)
        self.configure(padx=18, pady=14)
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.cancel_text = cancel_text
        self._home()
        self.transient(master if master.winfo_viewable() else None)
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = max(780, self.winfo_reqwidth()), max(520, self.winfo_reqheight())
        self.geometry("%dx%d+%d+%d" % (w, h, (sw - w) // 2, (sh - h) // 3))
        self.grab_set(); self.focus_force()

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()

    def _head(self, sub):
        top = ttk.Frame(self); top.pack(fill="x")
        try:
            from PIL import Image, ImageTk
            im = Image.open(_resource("abril_mouse_claro.png" if __import__("abril_tema").oscuro() else "abril_mouse.png")).convert("RGBA")
            bb = im.getbbox(); im = im.crop(bb) if bb else im
            im = im.resize((int(im.width * 54 / im.height), 54))
            self._logo = ImageTk.PhotoImage(im)
            tk.Label(top, image=self._logo).pack(side="left", padx=(0, 12))
        except Exception:
            pass
        box = ttk.Frame(top); box.pack(side="left")
        tk.Label(box, text="ABRIL-YMaze " + __import__("abril_edicion").VERSION_EDICION, font=("Segoe UI", 20, "bold"), fg=AZUL).pack(anchor="w")
        tk.Label(box, text=sub, font=("Segoe UI", 10), fg=CELESTE).pack(anchor="w")
        ttk.Separator(self).pack(fill="x", pady=10)

    # ---------------------------------------------------------------- pantalla inicial
    def _home(self):
        self._clear()
        self._head("Animal Behavior Real-time Intelligent Lab-tracker")
        txt = ("Una sesión es un espacio de trabajo: guarda los videos de una prueba en el orden en que se agregan, "
               "los datos de cada sujeto y todos los resultados. Se pueden seguir agregando videos a la misma sesión "
               "y abrir otras sesiones para trabajar en paralelo.")
        import abril_ayuda as AY
        bar = ttk.Frame(self); bar.pack(fill="x", pady=(2, 12))
        ttk.Button(bar, text="＋  Nueva sesión…", style="Big.TButton", command=self._new).pack(side="left")
        ttk.Button(bar, text="Abrir sesión…", style="Big.TButton", command=self._open_file).pack(side="left", padx=8)
        AY.boton(bar, txt, titulo="Sesiones de trabajo").pack(side="left", padx=(4, 0))
        lf = ttk.LabelFrame(self, text=" Sesiones recientes ", padding=6); lf.pack(fill="both", expand=True)
        cols = ("nombre", "prueba", "fecha", "ruta")
        self.tv = ttk.Treeview(lf, columns=cols, show="headings", height=8)
        for c, lab, w in (("nombre", "Sesión", 170), ("prueba", "Prueba", 120), ("fecha", "Última apertura", 120), ("ruta", "Archivo", 300)):
            self.tv.heading(c, text=lab); self.tv.column(c, width=w, anchor="w")
        self.tv["displaycolumns"] = ("nombre", "fecha", "ruta")        # every session is a Y-maze session
        self.tv.pack(fill="both", expand=True)
        for r in SS.recientes():
            if r.get('prueba') != 'ymaze':
                continue
            self.tv.insert("", "end", iid=r['ruta'], values=(r['nombre'], SS.PRUEBAS.get(r['prueba'], r['prueba']), r.get('fecha', ''), r['ruta']))
        self.tv.bind("<Double-1>", lambda e: self._open_sel())
        b2 = ttk.Frame(self); b2.pack(fill="x", pady=(10, 0))
        ttk.Button(b2, text="Abrir la seleccionada", command=self._open_sel).pack(side="left")
        ttk.Button(b2, text=self.cancel_text, command=self._cancel).pack(side="right")
        # interface language (Spanish / English): saved at once; the program offers to restart
        import abril_idioma as I
        I.selector(b2, raiz=self.master, width=10).pack(side="right", padx=(0, 16))
        ttk.Label(b2, text="Idioma · Language:").pack(side="right", padx=(0, 4))

    def _open_sel(self):
        sel = self.tv.selection()
        if sel:
            self._load(sel[0])

    def _open_file(self):
        p = filedialog.askopenfilename(parent=self, title="Abrir sesión de ABRIL", filetypes=[("Sesión de ABRIL", "*.abril")])
        if p:
            self._load(p)

    def _load(self, p):
        try:
            s = SS.Sesion.abrir(p)
        except Exception as e:
            messagebox.showerror("ABRIL-YMaze", "No se pudo abrir la sesión:\n%s" % e, parent=self); return
        self._done(s)

    # ---------------------------------------------------------------- new session
    def _new(self):
        self._clear()
        self._head("Nueva sesión")
        f = ttk.Frame(self); f.pack(fill="x")
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text="Nombre de la sesión:").grid(row=0, column=0, sticky="w", pady=4)
        self.var_nom = tk.StringVar(value="")
        e = ttk.Entry(f, textvariable=self.var_nom, width=48); e.grid(row=0, column=1, sticky="ew", padx=6); e.focus_set()
        ttk.Label(f, text="Ubicación:").grid(row=1, column=0, sticky="w", pady=4)
        self.var_dir = tk.StringVar(value=_default_parent())
        ttk.Entry(f, textvariable=self.var_dir, width=48).grid(row=1, column=1, sticky="ew", padx=6)
        ttk.Button(f, text="Elegir…", command=lambda: self.var_dir.set(filedialog.askdirectory(parent=self) or self.var_dir.get())).grid(row=1, column=2)
        import abril_ayuda as AY
        AY.boton(f, "Se crea la carpeta <ubicación>/<nombre> con el archivo de la sesión y sus resultados.").grid(
            row=1, column=4, sticky="w", padx=(4, 0))
        lf = ttk.LabelFrame(self, text=" Prueba conductual (haga clic en una) ", padding=8); lf.pack(fill="x", pady=12)
        self.var_pr = tk.StringVar(value="ymaze")
        self._cards = {}; self._card_imgs = []; self._card_tags = {}
        row = ttk.Frame(lf); row.pack()
        # (key, image, title, label colour, short description)
        _todas = (("ymaze", "abril_btn_ymaze.png", "LABERINTO EN Y", "#1F3F8C", "Alternancia espontánea\nun ratón por video"),)
        for key, img, titulo, color, sub in _todas:
            card = tk.Frame(row, bg="white", highlightthickness=4, highlightbackground="#E5E7EB", cursor="hand2")
            card.pack(side="left", padx=8, anchor="n")
            try:
                from PIL import Image, ImageTk
                im = Image.open(_resource(img)); im.thumbnail((180, 180))
                ph = ImageTk.PhotoImage(im); self._card_imgs.append(ph)
                pic = tk.Label(card, image=ph, bg="white", cursor="hand2")
            except Exception:
                pic = tk.Label(card, text=titulo, width=24, height=10, bg="white", cursor="hand2")
            pic.pack(padx=6, pady=(6, 0))
            # coloured «ribbon» label under the image: identifies the test at a glance
            t1 = tk.Label(card, text=titulo, font=("Segoe UI", 10, "bold"), fg="white", bg=color, cursor="hand2",
                          padx=8, pady=3, justify="center", width=20, height=2)
            t1.pack(fill="x", padx=6, pady=(4, 0))
            t2 = tk.Label(card, text=sub, font=("Segoe UI", 8), fg=color, bg="white", cursor="hand2", justify="center")
            t2.pack(pady=(3, 6))
            for w in (card, pic, t1, t2):
                w.bind("<Button-1>", lambda e, k=key: self._pick(k))
                w.bind("<Double-1>", lambda e, k=key: (self._pick(k), self._create()))
            self._cards[key] = card; self._card_tags[key] = (t1, color)
        self._pick("ymaze")
        b = ttk.Frame(self); b.pack(fill="x", pady=(6, 0))
        ttk.Button(b, text="Crear sesión", style="Big.TButton", command=self._create).pack(side="right")
        ttk.Button(b, text="◀ Volver", command=self._home).pack(side="left")
        self._fit()

    def _fit(self):
        """Fits the window height/width to its content (the test screen is taller than the first one)."""
        self.update_idletasks()
        w = max(self.winfo_width(), self.winfo_reqwidth()); h = max(self.winfo_height(), self.winfo_reqheight())
        self.geometry("%dx%d" % (w, h))

    def _pick(self, key):
        self.var_pr.set(key)
        for k, c in self._cards.items():
            col = self._card_tags.get(k, (None, CELESTE))[1]
            c.config(highlightbackground=(col if k == key else "#E5E7EB"), highlightcolor=(col if k == key else "#E5E7EB"))
            t1 = self._card_tags.get(k, (None,))[0]
            if t1 is not None:
                t1.config(text=t1.cget("text").replace("✔ ", "")); 
                if k == key:
                    t1.config(text="✔ " + t1.cget("text"))

    def _create(self):
        nom = self.var_nom.get().strip()
        if not nom:
            messagebox.showwarning("ABRIL-YMaze", "Escriba un nombre para la sesión.", parent=self); return
        try:
            os.makedirs(self.var_dir.get(), exist_ok=True)
            s = SS.Sesion.nueva(self.var_dir.get(), nom, self.var_pr.get())
        except Exception as e:
            messagebox.showerror("ABRIL-YMaze", str(e), parent=self); return
        self._done(s)

    def _done(self, s):
        self.grab_release(); self.destroy(); self.on_ok(s)

    def _cancel(self):
        self.grab_release(); self.destroy(); self.on_ok(None)
