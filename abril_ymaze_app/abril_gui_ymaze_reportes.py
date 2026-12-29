# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL-YMaze · «Reports» window.

It shows all the analysed tests of the session with their identification data from the validation. The user ticks the
animals or tests and generates, only when asked and from the saved data:
  · individual reports (per animal): figures, raw-data Excel (tests, entries and frame by frame), PDF report;
  · global report: raw-data Excel laid out as a pivot table (variables in «Rows» and in «Columns»), global
    figures (measures, triplets, heat maps and trajectories by group, arm use, course per minute, posture) and
    PDF report.
Author: Humberto Martínez-Orozco."""
import tkinter as tk
from tkinter import ttk, messagebox

import abril_gui_reportes as GM
import abril_ymaze_reportes as YR


class ReportesYTab(GM.ReportesTab):
    R = YR
    CON_FASE = False
    FASE_INICIAL = 'ymaze'
    PREF_KEY = 'reportes_ymaze'
    TEXTO_PIVOTE = ("Arrastre las variables a «Filas» (grupos: genotipo, tratamiento, sexo…) o a «Columnas» (p. ej., mes de "
                    "tratamiento). Doble clic devuelve una variable a «Variables». El animal es siempre la última división de las "
                    "filas: cada animal aporta un valor por celda.")
    CLAVES_ENSAYO = ('fecha', 'archivo', 'entradas_totales', 'pct_alternancia', 'IACG', 'distancia_total_m', 'estrategia',
                     'tiempo_meses', 'revisar')

    def poner_fase(self, fase):
        self.actualizar()

    # ------------------------------------------------------------------ figures panel
    def _build(self):
        super()._build()
        import abril_tema as T
        lg, li = self._marco_glo, self._marco_ind
        self.lbl_figs_ind = tk.Label(li, text="", fg=GM.GRIS, justify="left", anchor="w", wraplength=T.px(400))
        self.lbl_figs_ind.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.lbl_figs = tk.Label(lg, text="", fg=GM.GRIS, justify="left", anchor="w", wraplength=T.px(400))
        self.lbl_figs.grid(row=6, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self._catalogo()
        self._texto_figs()

    def _figs(self):
        disp = [k for k, _ in YR.graficos()]
        return [k for k in self._pref().get('figs', YR.graficos_def()) if k in disp]

    def _figs_ind(self):
        disp = [k for k, _, _ in YR.graficos_ind()]
        return [k for k in self._pref().get('figs_ind', YR.GRAF_IND_DEF) if k in disp]

    def _texto_figs(self):
        try:
            et = dict(YR.graficos())
            f = self._figs()
            self.lbl_figs.config(text=("Gráficos elegidos: %s" % '; '.join(et[k] for k in f)) if f else
                                 "Ningún gráfico elegido: el reporte global será el Excel de datos crudos (y el informe PDF sin figuras).")
            ei = {k: t for k, t, _ in YR.graficos_ind()}
            fi = self._figs_ind()
            tx = ("Gráficos elegidos: %s" % '; '.join(ei[k] for k in fi)) if fi else "Gráficos de cada prueba: ninguno"
            if f:
                tx += "\nY por animal, una barra o panel por prueba: %s" % '; '.join(et[k] for k in f)
            self.lbl_figs_ind.config(text=tx)
            self.btn_cat.config(text="%s  Gráficos disponibles y ejemplos  (global: %d · individuales: %d)" %
                                ('▾' if self._cat_abierto else '▸', len(f), len(self._figs_ind())))
        except Exception:
            pass

    def _catalogo(self):
        """Collapsible, scrollable section: every figure that can be generated, what it shows, an example image and a tick box
        to include it in the global report or in the individual reports."""
        import abril_tema as T
        self._cat_abierto = False
        self._thumbs = []
        cf = ttk.Frame(self); cf.grid(row=2, column=0, sticky="ew", padx=(0, 10), pady=(8, 0)); cf.columnconfigure(0, weight=1)
        try:                                     # the right-hand panel spans both rows: the catalogue does not take its height
            self.grid_slaves(row=1, column=1)[0].grid_configure(rowspan=2)
        except Exception:
            pass
        self.btn_cat = ttk.Button(cf, text="▸  Gráficos disponibles y ejemplos", command=self._toggle_cat)
        self.btn_cat.grid(row=0, column=0, sticky="ew")
        self.cat_body = ttk.Frame(cf)
        self.cat_body.columnconfigure(0, weight=1)
        self.cat_cv = tk.Canvas(self.cat_body, height=T.px(270), highlightthickness=1, highlightbackground="#D1D5DB")
        sb = ttk.Scrollbar(self.cat_body, orient="vertical", command=self.cat_cv.yview)
        self.cat_cv.configure(yscrollcommand=sb.set)
        self.cat_cv.grid(row=0, column=0, sticky="ew"); sb.grid(row=0, column=1, sticky="ns")
        self.cat_in = ttk.Frame(self.cat_cv, padding=6)
        self._cat_win = self.cat_cv.create_window((0, 0), window=self.cat_in, anchor="nw")
        self.cat_in.bind("<Configure>", lambda e: self.cat_cv.configure(scrollregion=self.cat_cv.bbox("all")))
        self.cat_cv.bind("<Configure>", lambda e: self.cat_cv.itemconfigure(self._cat_win, width=e.width))

        def rueda(e):
            d = -1 if (getattr(e, 'delta', 0) > 0 or getattr(e, 'num', 0) == 4) else 1
            self.cat_cv.yview_scroll(d * 2, "units")
            return "break"
        self._rueda = rueda
        for w in (self.cat_cv, self.cat_in):
            w.bind("<MouseWheel>", rueda); w.bind("<Button-4>", rueda); w.bind("<Button-5>", rueda)
        self._llenar_catalogo()

    def _toggle_cat(self):
        self._cat_abierto = not self._cat_abierto
        if self._cat_abierto:
            self.cat_body.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        else:
            self.cat_body.grid_remove()
        self._texto_figs()

    def _miniatura(self, ruta, ancho):
        from PIL import Image, ImageTk
        try:
            im = Image.open(ruta)
            sc = ancho / float(im.width)
            im = im.resize((int(im.width * sc), max(1, int(im.height * sc))), Image.LANCZOS)
            ph = ImageTk.PhotoImage(im)
            self._thumbs.append(ph)
            return ph
        except Exception:
            return None

    def _ver_grande(self, ruta, titulo):
        d = tk.Toplevel(self); d.title("ABRIL-YMaze · Ejemplo · " + titulo); d.transient(self.winfo_toplevel())
        sw, sh = d.winfo_screenwidth(), d.winfo_screenheight()
        from PIL import Image, ImageTk
        im = Image.open(ruta)
        sc = min(1.0, (sw - 120) / im.width, (sh - 200) / im.height)
        im = im.resize((int(im.width * sc), int(im.height * sc)), Image.LANCZOS)
        ph = ImageTk.PhotoImage(im); d._ph = ph
        tk.Label(d, image=ph).pack(padx=8, pady=8)
        tk.Label(d, text="Ejemplo con datos de demostración; el gráfico real usa los animales y grupos elegidos.", fg=GM.GRIS).pack(pady=(0, 8))
        d.bind("<Escape>", lambda e: d.destroy())

    def _llenar_catalogo(self):
        for w in self.cat_in.winfo_children():
            w.destroy()
        self._thumbs = []
        import abril_tema as T
        sel_g, sel_i = set(self._figs()), set(self._figs_ind())
        self.cat_vars = {}

        def titulo(txt, sub):
            f = ttk.Frame(self.cat_in); f.pack(fill="x", pady=(6, 2))
            tk.Label(f, text=txt, font=("Segoe UI", 10, "bold"), fg=GM.AZUL).pack(anchor="w")
            T.ajustar_texto(tk.Label(f, text=sub, fg=GM.GRIS, font=("Segoe UI", 8), justify="left", anchor="w")).pack(fill="x")
            ttk.Separator(self.cat_in).pack(fill="x", pady=(2, 4))

        def fila(tipo, k, tit, desc, ej):
            f = ttk.Frame(self.cat_in); f.pack(fill="x", pady=3)
            ph = self._miniatura(ej, T.px(150)) if ej else None
            if ph is not None:
                lb = tk.Label(f, image=ph, cursor="hand2", relief="solid", bd=1)
                lb.bind("<Button-1>", lambda e, r=ej, t=tit: self._ver_grande(r, t))
            else:
                lb = tk.Label(f, text="(sin ejemplo)", width=20, height=5, fg=GM.GRIS, relief="solid", bd=1)
            lb.grid(row=0, column=0, rowspan=2, sticky="nw", padx=(0, 8))
            v = tk.BooleanVar(value=k in (sel_g if tipo == 'glo' else sel_i))
            self.cat_vars[(tipo, k)] = v
            f.columnconfigure(2, weight=1)
            ttk.Checkbutton(f, variable=v, command=self._cat_cambio).grid(row=0, column=1, sticky="nw", pady=(1, 0))
            lt = T.ajustar_texto(tk.Label(f, text=tit, font=("Segoe UI", 9, "bold"), justify="left", anchor="w", cursor="hand2"))
            lt.grid(row=0, column=2, sticky="ew")
            lt.bind("<Button-1>", lambda e, v=v: (v.set(not v.get()), self._cat_cambio()))
            T.ajustar_texto(tk.Label(f, text=desc + ("  (clic en la imagen para ampliar)" if ph is not None else ""), fg=GM.GRIS,
                                     font=("Segoe UI", 8), justify="left", anchor="w")).grid(row=1, column=1, columnspan=2, sticky="new")
            for w in [f] + list(f.winfo_children()):
                w.bind("<MouseWheel>", self._rueda); w.bind("<Button-4>", self._rueda); w.bind("<Button-5>", self._rueda)

        titulo("Reporte global (por grupo) y por animal", "En el reporte global: un grupo por combinación de «Filas» y «Columnas» "
                                                          "(hoja «Gráficas» del Excel, carpeta «graficos» e informe PDF). En los "
                                                          "reportes individuales: los mismos gráficos para cada animal, con una barra "
                                                          "o panel por prueba (útil cuando tiene varias, p. ej. una por mes).")
        for k, t, desc in YR.GRAF_GLOBAL:
            fila('glo', k, t, desc, YR.ejemplo('g_' + k))
        titulo("Solo en los reportes individuales", "Se guardan en la carpeta de cada animal. El informe PDF individual, si lo pide, "
                                                    "incluye siempre estas figuras, más los gráficos de la lista anterior que marque.")
        for k, t, desc in YR.GRAF_IND:
            fila('ind', k, t, desc, YR.ejemplo('i_' + k))
        self.cat_cv.yview_moveto(0)

    def _cat_cambio(self):
        p = self._pref()
        p['figs'] = [k for (t, k), v in self.cat_vars.items() if t == 'glo' and v.get()]
        p['figs_ind'] = [k for (t, k), v in self.cat_vars.items() if t == 'ind' and v.get()]
        self.op_glo['graficos'].set(bool(p['figs']))
        self.op_ind['graficos'].set(bool(p['figs_ind'] or p['figs']))
        self._guardar_pref(); self._texto_figs()

    def _cargar_pivote(self):
        super()._cargar_pivote()
        try:
            self._texto_figs()
        except Exception:
            pass

    # ------------------------------------------------------------------ generation with the chosen figures
    def gen_individuales(self):
        if self.op_ind['graficos'].get() and not (self._figs_ind() or self._figs()):
            messagebox.showwarning("ABRIL-YMaze", "Marcó «Gráficos elegidos» pero no eligió ninguno en «Gráficos disponibles y ejemplos».",
                                   parent=self); return
        self._op_extra = {'figs_ind': self._figs_ind(), 'figs': self._figs(), 'valores': self._valores_sel(), 'cual': self.var_est.get()}
        super().gen_individuales()

    def gen_global(self):
        if self.op_glo['graficos'].get() and not self._figs():
            messagebox.showwarning("ABRIL-YMaze", "Marcó «Gráficos elegidos» pero no eligió ninguno en «Gráficos disponibles y ejemplos».",
                                   parent=self); return
        self._op_extra = {'figs': self._figs()}
        super().gen_global()

    def _columnas(self):
        ses = self.app.ses
        med = [('entradas_totales', 'Entradas'), ('pct_alternancia', '% alternancia'), ('IACG', 'IACG'),
               ('distancia_total_m', 'Distancia (m)'), ('estrategia', 'Estrategia'), ('revisar', 'Revisar')]
        ident = [(k, n) for k, n in self.R.variables(ses)]
        return ident + med + [('archivo', 'Video')]

    def _texto_ensayo(self, r):
        return " " + YR._et_prueba(r)

    def _valores_fila(self, r, cols):
        vals = super()._valores_fila(r, cols)
        for i, (k, _) in enumerate(cols):
            if k == 'revisar' and vals[i]:
                vals[i] = 'sí'
            if k == 'IACG' and isinstance(r.get(k), (int, float)):
                vals[i] = YR.fmt(r.get(k), 2)
        return vals

    def _llenar(self, rows):
        super()._llenar(rows)
        self.tv.column("#0", width=200)
        for k in [c for c, _ in self._cols]:
            if k in ('estrategia',):
                self.tv.column(k, width=140, anchor="w")
            if k == 'revisar':
                self.tv.column(k, width=60)

    def _parametros_pm(self):
        try:
            self.app._read_params(); self.app._read_page()
        except Exception:
            pass

    def _carpeta(self, tipo, fase):
        return '%s_Ymaze' % tipo

    def _version(self):
        try:
            import abril_ymaze as Y
            return Y.VERSION
        except Exception:
            return ''
