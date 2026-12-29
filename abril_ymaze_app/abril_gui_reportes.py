# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL-YMaze · «Reports» window (base).

It shows all the analysed tests of the session with their identification data from the validation. The user ticks the
animals or tests and generates, from the saved data:
  · individual reports (per animal): figures, raw-data Excel, PDF report;
  · global report: raw-data Excel laid out as a pivot table (the variables are dragged to «Rows» or to
    «Columns»), global figures with the same layout and PDF report.
Author: Humberto Martínez-Orozco."""
import os
import time
import queue
import threading
import traceback
import tkinter as tk
from tkinter import ttk, messagebox, filedialog


class Cancelado(BaseException):
    """The user cancelled the generation (BaseException, so that the «except Exception» of each figure lets it through)."""

GRIS = "#6B7280"; AZUL = "#1F3F8C"


def _casillas(tam=14):
    """Tick-box images (ticked, empty, partial) for the tests table (independent of the installed font)."""
    from PIL import Image, ImageDraw, ImageTk
    out = {}
    for k in ('si', 'no', 'parcial'):
        e = 4; im = Image.new('RGBA', (tam * e, tam * e), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        lleno = k != 'no'
        d.rounded_rectangle((e, e, tam * e - e - 1, tam * e - e - 1), radius=3 * e, fill=(AZUL if lleno else '#FFFFFF'),
                            outline=(AZUL if lleno else '#6B7280'), width=e + 1)
        if k == 'si':
            d.line([(3.2 * e, 7.2 * e), (5.8 * e, 9.8 * e), (10.8 * e, 4.2 * e)], fill='#FFFFFF', width=int(1.9 * e), joint='curve')
        elif k == 'parcial':
            d.line([(3.5 * e, 7 * e), (10.5 * e, 7 * e)], fill='#FFFFFF', width=int(1.9 * e))
        out[k] = ImageTk.PhotoImage(im.resize((tam, tam), Image.LANCZOS))
    return out


class ListaArrastrable(tk.Listbox):
    """List whose items are dragged to another list of the same group (or reordered within it)."""

    def __init__(self, master, grupo, nombre, **kw):
        super().__init__(master, activestyle="none", exportselection=False, **kw)
        self.grupo = grupo; self.nombre = nombre; self.claves = []
        grupo.append(self)
        self.bind("<ButtonPress-1>", self._ini)
        self.bind("<B1-Motion>", self._mov)
        self.bind("<ButtonRelease-1>", self._fin)
        self._arr = None

    def poner(self, items, etiquetas):
        self.delete(0, "end"); self.claves = []
        for k in items:
            self.claves.append(k); self.insert("end", etiquetas.get(k, k))

    def _ini(self, e):
        i = self.nearest(e.y)
        self._arr = i if 0 <= i < self.size() and self.bbox(i) and e.y <= self.bbox(i)[1] + self.bbox(i)[3] else None
        if self._arr is not None:
            self.selection_clear(0, "end"); self.selection_set(self._arr)

    def _mov(self, e):
        if self._arr is None:
            return
        w = self.winfo_containing(e.x_root, e.y_root)
        self.config(cursor="hand2")
        for l in self.grupo:
            l.config(background=(l._resalte if l is w and l is not self else l._fondo))

    def _fin(self, e):
        self.config(cursor="")
        for l in self.grupo:
            l.config(background=l._fondo)
        if self._arr is None:
            return
        w = self.winfo_containing(e.x_root, e.y_root)
        i = self._arr; self._arr = None
        if not isinstance(w, ListaArrastrable) or w.grupo is not self.grupo or i >= len(self.claves):
            return
        k = self.claves[i]
        y = e.y_root - w.winfo_rooty()
        j = w.nearest(y) if w.size() else 0
        if w.size() and w.bbox(j) and y > w.bbox(j)[1] + w.bbox(j)[3] / 2:
            j += 1
        if w is self and j in (i, i + 1):
            return
        self.mover(k, self, w, j)

    def mover(self, k, origen, destino, j=None):
        et = getattr(self.master, '_etiquetas', None) or {}
        i = origen.claves.index(k)
        origen.claves.pop(i); origen.delete(i)
        if destino is origen and j is not None and j > i:
            j -= 1
        if j is None or j > len(destino.claves):
            j = len(destino.claves)
        destino.claves.insert(j, k); destino.insert(j, et.get(k, k))
        if callable(getattr(self.master, '_al_cambiar', None)):
            self.master._al_cambiar()


class ReportesTab(ttk.Frame):
    R = None                  # report module of the test (set by the subclass)
    FASE_INICIAL = 'ymaze'
    PREF_KEY = 'reportes_ymaze'
    TEXTO_PIVOTE = ""
    CLAVES_ENSAYO = ()
    def __init__(self, master, app):
        super().__init__(master, padding=10)
        self.app = app
        self.q = queue.Queue(); self.rows = []; self.marcados = set(); self._ocupado = False
        self._leyendo = False; self._otra_vez = False; self._fase_tabla = None
        self.fase = tk.StringVar(value=self.FASE_INICIAL)
        self._build()
        self.after(300, self.actualizar)
        self.after(200, self._poll)

    def poner_fase(self, fase):
        self.actualizar()

    # ------------------------------------------------------------------ preferences in the session
    def _pref(self):
        ses = self.app.ses
        return ((ses.d.setdefault('parametros', {})).setdefault(self.PREF_KEY, {})).setdefault(self.fase.get(), {})

    def _guardar_pref(self):
        p = self._pref()
        p.update(filas=list(self.l_filas.claves), columnas=list(self.l_cols.claves), valores=self._valores_sel(),
                 estadistico=self.var_est.get(), ind=dict((k, v.get()) for k, v in self.op_ind.items()),
                 glo=dict((k, v.get()) for k, v in self.op_glo.items()))
        self.app.ses.d['parametros']['reportes_destino'] = self.var_dest.get()
        try:
            self.app.ses.guardar()
        except Exception:
            pass

    # ------------------------------------------------------------------ texts of the test
    SUSTITUCIONES = ()          # (Spanish text, replacement) applied to the texts before they are shown

    def _txt(self, s):
        """Text adapted to the test (applied to the Spanish text, before it is shown or translated)."""
        for a, b in self.SUSTITUCIONES:
            s = s.replace(a, b)
        return s

    def _poner_n(self, t):
        self._base_n = self._txt(t)
        self.lbl_n.config(text=self._base_n)

    # ------------------------------------------------------------------ interfaz
    def _build(self):
        import abril_tema as T
        self.columnconfigure(0, weight=3); self.columnconfigure(1, weight=2, minsize=T.px(430)); self.rowconfigure(1, weight=1)
        top = ttk.Frame(self); top.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Button(top, text="⟳ Actualizar", command=self.actualizar).pack(side="left")
        self.lbl_n = ttk.Label(top, text="", style="Sub.TLabel"); self.lbl_n.pack(side="left", padx=12)
        ttk.Button(top, text="Abrir carpeta de reportes", command=self._abrir_dest).pack(side="right")
        # generation progress bar (at the top, always visible even if the window is short)
        self.lbl_pb = ttk.Label(top, text="", style="Sub.TLabel", width=34, anchor="e"); self.lbl_pb.pack(side="right", padx=(8, 4))
        self.pb = ttk.Progressbar(top, mode="determinate", length=T.px(220), maximum=1.0); self.pb.pack(side="right")

        # ---- pruebas analizadas
        import abril_ayuda as AY
        lf = ttk.LabelFrame(self, text=self._txt(" Análisis realizados (marque los animales o pruebas) "), padding=6)
        lf.grid(row=1, column=0, sticky="nsew", padx=(0, 10)); lf.columnconfigure(0, weight=1); lf.rowconfigure(1, weight=1)
        bb = ttk.Frame(lf); bb.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        ttk.Button(bb, text="Marcar todos", command=lambda: self._marcar_todo(True)).pack(side="left")
        ttk.Button(bb, text="Ninguno", command=lambda: self._marcar_todo(False)).pack(side="left", padx=4)
        ttk.Button(bb, text="Quitar filtros", command=lambda: self.filtro.quitar()).pack(side="left")
        AY.boton(bb, self._txt("Clic en la casilla de un animal = todas sus pruebas · doble clic = expandir · clic en un encabezado = "
                               "filtrar")).pack(side="left", padx=8)
        self._img = _casillas(T.px(14))
        self.tv = ttk.Treeview(lf, columns=(), show="tree headings", selectmode="browse")
        self.tv.grid(row=1, column=0, sticky="nsew")
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.tv.yview); sb.grid(row=1, column=1, sticky="ns")
        sx = ttk.Scrollbar(lf, orient="horizontal", command=self.tv.xview); sx.grid(row=2, column=0, sticky="ew")
        self.tv.config(yscrollcommand=sb.set, xscrollcommand=sx.set)
        self.tv.bind("<Button-1>", self._clic)
        self.tv.bind("<space>", lambda e: self._alternar(self.tv.focus()))
        # per-column filters on the tests (an animal is shown if any of its tests passes the filter)
        import abril_gui_filtro as GF
        self.filtro = GF.FiltroTabla(self.tv, al_cambiar=self._tras_filtro)

        # ---- panel derecho
        rc = ttk.Frame(self); rc.grid(row=1, column=1, sticky="nsew"); rc.columnconfigure(0, weight=1); rc.rowconfigure(3, weight=1)
        fd = ttk.Frame(rc); fd.grid(row=0, column=0, sticky="ew"); fd.columnconfigure(1, weight=1)
        ttk.Label(fd, text="Carpeta de reportes:").grid(row=0, column=0, sticky="w")
        ses = self.app.ses
        self.var_dest = tk.StringVar(value=(ses.d.get('parametros') or {}).get('reportes_destino') or os.path.join(ses.carpeta, 'reportes'))
        ttk.Entry(fd, textvariable=self.var_dest).grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Button(fd, text="Cambiar…", command=self._elegir_dest).grid(row=0, column=2)

        li = ttk.LabelFrame(rc, text=" Reportes individuales (una carpeta por animal) ", padding=8)
        li.grid(row=1, column=0, sticky="ew", pady=(8, 0)); self._marco_ind = li
        self.op_ind = {k: tk.BooleanVar(value=True) for k in ('graficos', 'excel', 'pdf')}
        for i, (k, t) in enumerate((('graficos', 'Gráficos'), ('excel', 'Excel de datos crudos'), ('pdf', 'Informe PDF'))):
            ttk.Checkbutton(li, text=t, variable=self.op_ind[k]).grid(row=0, column=i, sticky="w", padx=(0, 12))
        ttk.Button(li, text="Generar reportes individuales", style=T.boton_principal(), command=self.gen_individuales).grid(
            row=1, column=0, columnspan=3, sticky="ew", pady=(6, 0))

        lg = AY.marco(rc, "Reporte global (tabla dinámica)", self.TEXTO_PIVOTE, padding=8)
        lg.grid(row=2, column=0, sticky="ew", pady=(8, 0)); self._marco_glo = lg
        for c_ in range(3):
            lg.columnconfigure(c_, weight=1, uniform="p")
        caja = ttk.Frame(lg); caja.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        caja._etiquetas = {}; caja._al_cambiar = self._guardar_pref
        for c_ in range(3):
            caja.columnconfigure(c_, weight=1, uniform="l")
        self._grupo = []
        for c_, (t, attr) in enumerate((("Variables", 'l_vars'), ("Filas", 'l_filas'), ("Columnas", 'l_cols'))):
            ttk.Label(caja, text=t, font=("Segoe UI", 9, "bold")).grid(row=0, column=c_, sticky="w")
            l = ListaArrastrable(caja, self._grupo, t, height=6, relief="solid", bd=1, highlightthickness=0)
            l.grid(row=1, column=c_, sticky="nsew", padx=(0 if c_ == 0 else 4, 0))
            setattr(self, attr, l)
        for l in self._grupo:
            try:
                l._fondo = l.cget("background")
            except Exception:
                l._fondo = "white"
            l._resalte = "#DCE8FB"
        self._caja = caja
        self.l_filas.bind("<Double-1>", lambda e: self._devolver(self.l_filas), add="+")
        self.l_cols.bind("<Double-1>", lambda e: self._devolver(self.l_cols), add="+")
        self.l_vars.bind("<Double-1>", lambda e: self._a_filas(), add="+")
        fv = ttk.Frame(lg); fv.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(8, 0)); fv.columnconfigure(0, weight=1)
        ttk.Label(fv, text="Valores (medidas; Ctrl+clic para elegir varias)", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w")
        self.l_val = tk.Listbox(fv, height=6, selectmode="extended", exportselection=False, activestyle="none")
        self.l_val.grid(row=1, column=0, sticky="ew")
        sbv = ttk.Scrollbar(fv, orient="vertical", command=self.l_val.yview); sbv.grid(row=1, column=1, sticky="ns")
        self.l_val.config(yscrollcommand=sbv.set)
        self.l_val.bind("<<ListboxSelect>>", lambda e: self._guardar_pref())
        fo = ttk.Frame(lg); fo.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        ttk.Label(fo, text="Resumen del grupo:").pack(side="left")
        self.var_est = tk.StringVar(value=self.R.ESTADISTICOS[0])
        ce = ttk.Combobox(fo, textvariable=self.var_est, values=self.R.ESTADISTICOS, state="readonly", width=14)
        ce.pack(side="left", padx=4); ce.bind("<<ComboboxSelected>>", lambda e: self._guardar_pref())
        self.op_glo = {k: tk.BooleanVar(value=True) for k in ('excel', 'graficos', 'pdf')}
        fo2 = ttk.Frame(lg); fo2.grid(row=4, column=0, columnspan=3, sticky="w", pady=(6, 0)); self._fo_glo = fo2
        for k, t in (('excel', 'Excel de datos crudos'), ('graficos', 'Gráficos globales'), ('pdf', 'Informe PDF')):
            ttk.Checkbutton(fo2, text=t, variable=self.op_glo[k]).pack(side="left", padx=(0, 12))
        ttk.Button(lg, text="Generar reporte global", style=T.boton_principal(), command=self.gen_global).grid(
            row=5, column=0, columnspan=3, sticky="ew", pady=(6, 0))

        lp = ttk.LabelFrame(rc, text=" Progreso ", padding=6); lp.grid(row=3, column=0, sticky="nsew", pady=(8, 0))
        lp.columnconfigure(0, weight=1); lp.rowconfigure(0, weight=1)
        self.txt = tk.Text(lp, height=5, wrap="word", font=("Consolas", 9), relief="flat")
        self._pb_indet = False
        self.txt.grid(row=0, column=0, sticky="nsew"); self.txt.config(state="disabled")

    # ------------------------------------------------------------------ pivote
    def _cargar_pivote(self):
        ses = self.app.ses; fase = self.fase.get()
        vs = self.R.variables(ses); et = dict(vs)
        self._caja._etiquetas = et
        p = self._pref()
        filas = [k for k in p.get('filas', ['genotipo', 'tratamiento']) if k in et]
        cols = [k for k in p.get('columnas', []) if k in et and k not in filas]
        resto = [k for k, _ in vs if k not in filas and k not in cols]
        self.l_vars.poner(resto, et); self.l_filas.poner(filas, et); self.l_cols.poner(cols, et)
        self._vals = self.R.valores(fase)
        self.l_val.delete(0, "end")
        for k, n, d in self._vals:
            self.l_val.insert("end", n)
        sel = p.get('valores') or self.R.VALORES_DEF[fase]
        for i, (k, n, d) in enumerate(self._vals):
            if k in sel:
                self.l_val.selection_set(i)
        self.var_est.set(p.get('estadistico', self.R.ESTADISTICOS[0]))
        for k, v in (p.get('ind') or {}).items():
            if k in self.op_ind:
                self.op_ind[k].set(bool(v))
        for k, v in (p.get('glo') or {}).items():
            if k in self.op_glo:
                self.op_glo[k].set(bool(v))

    def _valores_sel(self):
        return [self._vals[i][0] for i in self.l_val.curselection()] if getattr(self, '_vals', None) else []

    def _devolver(self, l):
        s = l.curselection()
        if s:
            l.mover(l.claves[s[0]], l, self.l_vars)

    def _a_filas(self):
        s = self.l_vars.curselection()
        if s:
            self.l_vars.mover(self.l_vars.claves[s[0]], self.l_vars, self.l_filas)

    # ------------------------------------------------------------------ tests table
    def _columnas(self):
        return [(k, n) for k, n in self.R.variables(self.app.ses)] + [('archivo', 'Video')]

    def actualizar(self):
        if self._leyendo:
            self._otra_vez = True; return
        self._leyendo = True; self._otra_vez = False
        fase = self.fase.get(); ses = self.app.ses
        if fase != self._fase_tabla:
            self.filtro.borrar_todo(); self.rows = []
        self._poner_n("Leyendo los análisis…")

        def work():
            try:
                rows = self.R.cargar_filas(ses, fase)
            except Exception:
                self.q.put(("log", "No se pudieron leer los análisis:\n" + traceback.format_exc())); self.q.put(("filas", (fase, [])))
                return
            self.q.put(("filas", (fase, rows)))
        threading.Thread(target=work, daemon=True).start()

    def _valores_fila(self, r, cols):
        vals = []
        for k, _ in cols:
            v = r.get(k)
            if k == 'animal':
                v = self.R.animal(r)
            elif k == 'escape':
                v = 'Sí' if v in (True, 'Sí') else 'No'
            elif isinstance(v, float):
                v = self.R.fmt(v, 1)
            vals.append('' if v is None else v)
        return vals

    def _llenar(self, rows):
        self.rows = rows
        cols = self._columnas(); self._cols = cols
        self.tv.config(columns=[k for k, _ in cols])
        self.tv.heading("#0", text=self._txt("Animal / prueba")); self.tv.column("#0", width=170, stretch=False)
        for k, n in cols:
            self.tv.heading(k, text=n)
            self.tv.column(k, width=(230 if k == 'archivo' else 140 if k in ('pf_estrategia', 'lleg_llegada_tipo') else 88), stretch=False,
                           anchor=("w" if k in ('archivo', 'pf_estrategia', 'lleg_llegada_tipo') else "center"))
        self.filtro.borrar_todo()
        claves = {self._clave(r) for r in rows}
        self.marcados &= claves
        if getattr(self, '_marcar_inicial', True) and rows:
            # only the first time a phase's table is filled are all ticked; when the list is read again, what the user
            # ticked or unticked is respected (even if nothing was left ticked)
            self.marcados = set(claves); self._marcar_inicial = False
        por = {}
        for r in rows:
            por.setdefault(self.R.animal(r), []).append(r)
        # same order as the «Validate samples» list: each animal at the position of its first video in the list
        def pos(a):
            o = [r.get('orden') for r in por[a] if isinstance(r.get('orden'), int)]
            return (min(o) if o else 10 ** 6, self.R._clave_orden((a,)))
        for a in sorted(por, key=pos):
            rr = sorted(por[a], key=lambda r: (r.get('orden') if isinstance(r.get('orden'), int) else 10 ** 6,) + tuple(self.R.orden_clave(r)[1:]))
            pid = self.tv.insert("", "end", iid="A|" + a, text="", values=["" for _ in cols], open=False)
            for r in rr:
                vals = self._valores_fila(r, cols)
                self.tv.insert(pid, "end", iid="E|" + self._clave(r), text=self._texto_ensayo(r), values=vals)
            self._pinta_animal(a)
        n_a = len(por)
        self._poner_n("%d animales · %d pruebas analizadas%s" % (n_a, len(rows), "" if rows else
                                                                 " (analice los videos en «Videos y análisis»)"))
        self._pinta_todos()
        # filters are kept on refresh (if the column still exists) and applied again
        self.filtro.conectar(); self.filtro.capturar(); self.filtro.aplicar()

    def _texto_ensayo(self, r):
        return " " + os.path.splitext(r.get('archivo') or '')[0]

    @staticmethod
    def _clave(r):
        return os.path.normcase(os.path.abspath(r.get('ruta') or r.get('archivo') or ''))

    def _pinta_todos(self):
        for a in self.tv.get_children():
            self._pinta_animal(a[2:])

    def _pinta_animal(self, a):
        pid = "A|" + a
        hijos = list(self.tv.get_children(pid))
        # with a filter, the animal's hidden tests also count (the «n of m» count is always of the total)
        vistos = set(hijos)
        hijos += [i for i, m in getattr(self.filtro, 'orden', []) if m == pid and i not in vistos and self.tv.exists(i)]
        n = sum(1 for h in hijos if h[2:] in self.marcados)
        m = 'si' if n == len(hijos) and hijos else ('parcial' if n else 'no')
        rr = [r for r in self.rows if self.R.animal(r) == a]
        r0 = rr[0] if rr else {}
        vals = []
        for k, _ in self._cols:
            v = (self.R.animal(r0) if r0 else '') if k == 'animal' else r0.get(k) if k not in self.CLAVES_ENSAYO else ''
            vals.append('' if v is None else v)
        self.tv.item(pid, text=" %s   (%d de %d)" % (a, n, len(hijos)), image=self._img[m], values=vals)
        for h in hijos:
            self.tv.item(h, image=self._img['si' if h[2:] in self.marcados else 'no'])

    def _clic(self, e):
        iid = self.tv.identify_row(e.y)
        if not iid or self.tv.identify_region(e.x, e.y) != "tree":
            return
        el = self.tv.identify_element(e.x, e.y)
        if "indicator" in str(el):
            return
        self._alternar(iid)
        return "break"

    def _alternar(self, iid):
        if not iid:
            return
        if iid.startswith("A|"):
            hijos = [h[2:] for h in self.tv.get_children(iid)]
            todos = all(h in self.marcados for h in hijos)
            for h in hijos:
                (self.marcados.discard if todos else self.marcados.add)(h)
            self._pinta_animal(iid[2:])
        else:
            k = iid[2:]
            (self.marcados.discard if k in self.marcados else self.marcados.add)(k)
            self._pinta_animal(self.tv.parent(iid)[2:])
        self._resumen_sel()

    def _marcar_todo(self, si):
        if self.filtro.activo():
            # with an active filter only the visible tests are ticked or unticked
            vis = {h[2:] for h in self.filtro.visibles() if h.startswith('E|')}
            self.marcados = (self.marcados | vis) if si else (self.marcados - vis)
        else:
            self.marcados = {self._clave(r) for r in self.rows} if si else set()
        self._pinta_todos(); self._resumen_sel()

    def _tras_filtro(self):
        if self.rows:
            self._resumen_sel()

    def _resumen_sel(self):
        sel = self._seleccion()
        t = "%d animales · %d pruebas analizadas · marcados: %d pruebas de %d animales" % (
            len({self.R.animal(r) for r in self.rows}), len(self.rows), len(sel), len({self.R.animal(r) for r in sel}))
        if getattr(self, 'filtro', None) is not None and self.filtro.activo():
            t += " · se muestran %d pruebas (solo los marcados que se ven entran en los reportes) · %s" % (
                len(self._visibles()), self.filtro.resumen())
        self._poner_n(t)

    def _visibles(self):
        return {h[2:] for h in self.filtro.visibles() if h.startswith('E|')}

    def _seleccion(self):
        """Tests that go into the reports: the ticked ones and, if a filter is active, only the visible ones (those hidden by
        the filter are not included even if still ticked, as when copying a filtered range in a spreadsheet)."""
        sel = [r for r in self.rows if self._clave(r) in self.marcados]
        if getattr(self, 'filtro', None) is not None and self.filtro.activo():
            vis = self._visibles()
            sel = [r for r in sel if self._clave(r) in vis]
        return sel

    # ------------------------------------------------------------------ generation
    def _elegir_dest(self):
        d = filedialog.askdirectory(title="Carpeta de reportes", initialdir=self.var_dest.get() or None)
        if d:
            self.var_dest.set(os.path.normpath(d)); self._guardar_pref()

    def _abrir_dest(self):
        from abril_gui import open_path
        d = self.var_dest.get()
        os.makedirs(d, exist_ok=True)
        open_path(d)

    def _log(self, m):
        self.txt.config(state="normal"); self.txt.insert("end", m + "\n"); self.txt.see("end"); self.txt.config(state="disabled")

    def _comprobar(self, opciones):
        if self._ocupado:
            messagebox.showinfo("ABRIL-YMaze", "Espere a que termine el proceso en curso.", parent=self); return None
        sel = self._seleccion()
        if not sel:
            messagebox.showwarning("ABRIL-YMaze", "Marque al menos un animal o prueba.", parent=self); return None
        if not any(v.get() for v in opciones.values()):
            messagebox.showwarning("ABRIL-YMaze", "Elija qué generar (gráficos, Excel o informe PDF).", parent=self); return None
        self._nota_sel = None
        if self.filtro.activo():
            ocultos = len([r for r in self.rows if self._clave(r) in self.marcados]) - len(sel)
            if ocultos:
                self._nota_sel = "Filtro activo: %d pruebas marcados pero ocultos por el filtro no se incluyen." % ocultos
        sin = [r for r in sel if not r.get('_serie_ok')]
        if sin:
            self._nota_sel = ((self._nota_sel + "\n") if self._nota_sel else "") + (
                "%d pruebas no tienen su serie guardada: se incluyen en tablas, pero sin figuras." % len(sin))
        return sel

    def _parametros_pm(self):
        pass

    def gen_individuales(self):
        sel = self._comprobar(self.op_ind)
        if not sel:
            return
        self._guardar_pref(); self._parametros_pm()
        fase = self.fase.get()
        dest = os.path.join(self.var_dest.get(), self._carpeta('Individuales', fase))
        op = {k: v.get() for k, v in self.op_ind.items()}
        op.update(getattr(self, '_op_extra', None) or {}); self._op_extra = None
        self._lanzar(lambda log: self.R.individuales(self.app.ses, [dict(r) for r in sel], dest, op, fase, self._version(), log),
                     dest, "Reportes individuales de %d animales…" % len({self.R.animal(r) for r in sel}))

    def gen_global(self):
        sel = self._comprobar(self.op_glo)
        if not sel:
            return
        vals = self._valores_sel()
        if not vals:
            messagebox.showwarning("ABRIL-YMaze", "Elija al menos una medida en «Valores».", parent=self); return
        self._guardar_pref(); self._parametros_pm()
        fase = self.fase.get()
        dest = os.path.join(self.var_dest.get(), self._carpeta('Global', fase) + '_' + time.strftime('%Y-%m-%d_%H%M'))
        filas, cols = list(self.l_filas.claves), list(self.l_cols.claves)
        op = {k: v.get() for k, v in self.op_glo.items()}
        op.update(getattr(self, '_op_extra', None) or {}); self._op_extra = None
        cual = self.var_est.get()
        self._lanzar(lambda log: self.R.global_(self.app.ses, [dict(r) for r in sel], dest, filas, cols, vals, cual, op, fase,
                                           self._version(), log), dest, "Reporte global de %d pruebas…" % len(sel))

    def _carpeta(self, tipo, fase):
        return tipo

    def _version(self):
        return __import__('abril_edicion').VERSION_EDICION

    def _dialogo_progreso(self, msg):
        """Modal window with the progress of the reports and a «Cancel» button."""
        import abril_tema as T
        d = tk.Toplevel(self); d.title("ABRIL-YMaze · Generando reportes"); d.resizable(False, False)
        d.transient(self.winfo_toplevel())
        f = ttk.Frame(d, padding=16); f.pack(fill="both", expand=True)
        ttk.Label(f, text=msg, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        d.pb = ttk.Progressbar(f, mode="indeterminate", length=T.px(420), maximum=100); d.pb.pack(fill="x", pady=(10, 4))
        d.pb.start(12); d.indet = True
        fila = ttk.Frame(f); fila.pack(fill="x")
        d.lbl = ttk.Label(fila, text="Preparando…", foreground=GRIS); d.lbl.pack(side="left")
        d.pct = ttk.Label(fila, text="", font=("Segoe UI", 10, "bold")); d.pct.pack(side="right")
        d.btn = ttk.Button(f, text="Cancelar", command=self._cancelar); d.btn.pack(anchor="e", pady=(12, 0))
        d.protocol("WM_DELETE_WINDOW", self._cancelar)
        d.bind("<Escape>", lambda e: self._cancelar())
        d.update_idletasks()
        try:
            r = self.winfo_toplevel()
            d.geometry("+%d+%d" % (r.winfo_rootx() + (r.winfo_width() - d.winfo_width()) // 2,
                                   r.winfo_rooty() + (r.winfo_height() - d.winfo_height()) // 3))
        except Exception:
            pass
        try:
            d.grab_set()
        except Exception:
            pass
        return d

    def _cancelar(self):
        """Stops the generation at its next step (figure, animal or stage); what is already saved is kept."""
        ev = getattr(self, '_cancelado', None)
        if ev is None or ev.is_set():
            return
        ev.set()
        d = getattr(self, '_dlg', None)
        if d is not None and d.winfo_exists():
            d.btn.config(text="Cancelando…", state="disabled"); d.lbl.config(text="Deteniendo en el siguiente paso…")

    def _cerrar_dialogo(self):
        d = getattr(self, '_dlg', None); self._dlg = None
        if d is not None:
            try:
                d.grab_release(); d.destroy()
            except Exception:
                pass

    def _lanzar(self, f, dest, msg):
        self._ocupado = True
        self._cancelado = ev = threading.Event()
        self._dlg = self._dialogo_progreso(msg)
        self.txt.config(state="normal"); self.txt.delete("1.0", "end"); self.txt.config(state="disabled")
        self._log(msg)
        if getattr(self, '_nota_sel', None):
            self._log(self._nota_sel); self._nota_sel = None

        self._pb_indet = True
        self.pb.config(mode="indeterminate", value=0); self.pb.start(12); self.lbl_pb.config(text="Generando…")
        q = self.q

        class _Log:
            def __call__(self_, m):
                if ev.is_set():
                    raise Cancelado()
                q.put(("log", m))

            def progreso(self_, k, n, texto=''):
                if ev.is_set():
                    raise Cancelado()
                q.put(("prog", (k, n, texto)))

        def work():
            try:
                f(_Log())
                self.q.put(("cancelado", dest) if ev.is_set() else ("fin", dest))
            except Cancelado:
                self.q.put(("cancelado", dest))
            except Exception:
                self.q.put(("log", "ERROR:\n" + traceback.format_exc())); self.q.put(("fin", None))
        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                k, v = self.q.get_nowait()
                if k == "log":
                    self._log(v)
                elif k == "filas":
                    fase, rows = v
                    self._leyendo = False
                    if fase == self.fase.get():
                        if fase != self._fase_tabla:
                            self.marcados = set(); self._marcar_inicial = True
                        self._fase_tabla = fase
                        self._cargar_pivote(); self._llenar(rows)
                    if self._otra_vez or fase != self.fase.get():
                        self.actualizar()
                elif k == "prog":
                    kk, nn, tt = v
                    if self._pb_indet:
                        self.pb.stop(); self.pb.config(mode="determinate"); self._pb_indet = False
                    self.pb.config(maximum=max(1, nn), value=min(kk, nn))
                    self.lbl_pb.config(text=(tt or "%d de %d" % (kk, nn)))
                    d = getattr(self, '_dlg', None)
                    if d is not None and d.winfo_exists() and not self._cancelado.is_set():
                        if d.indet:
                            d.pb.stop(); d.pb.config(mode="determinate"); d.indet = False
                        pc = 100.0 * min(kk, nn) / max(1, nn)
                        d.pb.config(value=pc); d.pct.config(text="%d %%" % int(pc)); d.lbl.config(text=(tt or "%d de %d" % (kk, nn)))
                elif k == "cancelado":
                    self._ocupado = False; self._cerrar_dialogo()
                    if self._pb_indet:
                        self.pb.stop(); self.pb.config(mode="determinate"); self._pb_indet = False
                    self.pb.config(maximum=1, value=0); self.lbl_pb.config(text="Cancelado")
                    self._log("Cancelado. Los archivos que ya se habían generado se conservan en: %s" % v)
                elif k == "fin":
                    self._ocupado = False; self._cerrar_dialogo()
                    if self._pb_indet:
                        self.pb.stop(); self.pb.config(mode="determinate"); self._pb_indet = False
                    self.pb.config(maximum=1, value=(1 if v else 0))
                    self.lbl_pb.config(text=("Reportes generados" if v else "Error: vea el registro"))
                    if v:
                        self._log("Listo: " + v)
                        from abril_gui import open_path
                        open_path(v)
                    else:
                        messagebox.showerror("ABRIL-YMaze", "No se pudieron generar los reportes; el detalle está en «Progreso».", parent=self)
        except queue.Empty:
            pass
        self.after(200, self._poll)
