# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL - spreadsheet-like keyboard navigation in the validation and data tables.

Common behaviour (EditorTabla for ttk.Treeview and NavegadorRejilla for grids of text boxes):
  · ↑ ↓ ← → (and Tab / Shift+Tab) move the active cell without clicking.
  · In the active cell all the text is selected: what you type replaces it at once.
  · Enter saves the value and moves to the next row of the same column.
  · If Enter is not pressed, the change is NOT saved: moving with the arrows, pressing Esc or leaving the cell
    restores the previous value.
  · F2 enters edit mode: ← and → move the cursor inside the text (as in a spreadsheet); Enter saves.
  · In tick-box columns (✓) the space bar ticks or unticks.
Author: Humberto Martínez-Orozco."""
import tkinter as tk
from tkinter import ttk

AYUDA = "↑ ↓ ← →  moverse   ·   escriba para reemplazar   ·   Enter  guarda y baja   ·   Esc  descarta   ·   F2  editar dentro del texto"
FONDO_ACTIVO = "#FFF7D6"


class EditorTabla:
    """Active cell with in-place editing over a ttk.Treeview.

    columnas : navigable columns, in order from left to right (Treeview column ids)
    obtener(iid, col) -> str           saved value of the cell
    guardar(iid, col, valor) -> bool   saves (returns False if the value is not valid: the cell stays active)
    opciones(col) -> list | None       suggested values (a drop-down list is shown with Alt+↓)
    casillas : columns toggled with the space bar through alternar(iid, col)
    al_mover(iid) : called when the row changes (e.g. to update a preview)
    solo_lectura : navigable columns that are not edited (shown highlighted)
    bloqueada(iid, col) -> bool : cells that are not edited in a particular row (e.g. a read-only field)
    acciones : {col: fn(iid)} columns that open their own window with a click or Enter (e.g. a note)"""

    def __init__(self, tv, columnas, obtener, guardar, opciones=None, casillas=(), alternar=None, al_mover=None,
                 solo_lectura=(), bloqueada=None, acciones=None):
        self.tv = tv; self.columnas = list(columnas); self.obtener = obtener; self.guardar = guardar
        self.opciones = opciones or (lambda c: None); self.casillas = set(casillas); self.alternar = alternar
        self.al_mover = al_mover; self.solo_lectura = set(solo_lectura)
        self.bloqueada = bloqueada; self.acciones = dict(acciones or {})
        self.w = None; self.var = None; self.cur = None; self.modo_edicion = False; self._fila_previa = None
        tv.bind("<Button-1>", self._clic, add="+")
        tv.bind("<Double-1>", self._clic, add="+")
        for k in ("<Return>", "<KP_Enter>", "<F2>"):
            tv.bind(k, self._desde_tabla, add="+")
        for k in ("<Left>", "<Right>"):
            tv.bind(k, self._desde_tabla, add="+")
        for k in ("<MouseWheel>", "<Button-4>", "<Button-5>", "<Configure>"):
            tv.bind(k, lambda e: tv.after(30, self._recolocar), add="+")

    # ------------------------------------------------------------------ activation
    def _clic(self, ev):
        if self.tv.identify_region(ev.x, ev.y) != 'cell':
            return
        if ev.state & 0x0005:                 # Shift or Ctrl: selection of several rows, without opening the cell
            self._cerrar(); return
        iid = self.tv.identify_row(ev.y); c = self.tv.identify_column(ev.x)
        if not iid or not c:
            return
        # «#n» is the position among the visible columns (with hidden columns it does not match tv['columns'])
        vis = list(self.tv['displaycolumns'])
        if not vis or vis == ['#all']:
            vis = list(self.tv['columns'])
        col = vis[int(c[1:]) - 1] if 0 < int(c[1:]) <= len(vis) else None
        if col in self.columnas:
            self.tv.after(1, lambda: self.activar(iid, col))
            if col in self.acciones:
                self.tv.after(40, lambda: self.acciones[col](iid))

    def _desde_tabla(self, ev):
        iid = self.tv.focus() or (self.tv.selection() or [None])[0] or (self.tv.get_children() or [None])[0]
        if iid:
            col = self.cur[1] if (self.cur and self.cur[1] in self.columnas) else next(
                (c for c in self.columnas if c not in self.casillas and c not in self.solo_lectura and c not in self.acciones),
                self.columnas[0])
            self.activar(iid, col)
            return "break"

    def activar(self, iid, col):
        """Makes the cell (iid, col) active and opens its editor with all the text selected."""
        if not self.tv.exists(iid) or col not in self.columnas:
            return
        self._cerrar()
        self.cur = (iid, col); self.modo_edicion = False
        self.tv.see(iid); self._ver_columna(col); self.tv.update_idletasks()
        if self._fila_previa != iid:
            self._fila_previa = iid
            self.tv.selection_set(iid); self.tv.focus(iid)
            if self.al_mover:
                try:
                    self.al_mover(iid)
                except Exception:
                    pass
        bb = self.tv.bbox(iid, col)
        if not bb:
            return
        x, y, w, h = bb
        if self._fija(iid, col):
            self.w = tk.Label(self.tv, text=str(self.obtener(iid, col)), bg=FONDO_ACTIVO, relief="solid", bd=1,
                              anchor="center" if col in self.casillas else "w", takefocus=1)
            if col in self.acciones:
                self.w.configure(cursor="hand2")
                self.w.bind("<Button-1>", lambda e, i=iid, c=col: self.acciones[c](i))
        else:
            self.var = tk.StringVar(value=str(self.obtener(iid, col) or ''))
            ops = self.opciones(col)
            if ops:
                self.w = ttk.Combobox(self.tv, textvariable=self.var, values=list(ops))
            else:
                self.w = tk.Entry(self.tv, textvariable=self.var, relief="solid", bd=1, bg=FONDO_ACTIVO,
                                  highlightthickness=0)
        self.w.place(x=x, y=y, width=max(w, 60), height=h)
        self.w.focus_set()
        if isinstance(self.w, (tk.Entry, ttk.Entry, ttk.Combobox)):
            self.w.select_range(0, "end"); self.w.icursor("end")
        b = self.w.bind
        b("<Up>", lambda e: self._mover(-1, 0)); b("<Down>", lambda e: self._mover(1, 0))
        b("<Left>", lambda e: self._lado(-1, e)); b("<Right>", lambda e: self._lado(1, e))
        b("<Tab>", lambda e: self._mover(0, 1)); b("<Shift-Tab>", lambda e: self._mover(0, -1))
        try:
            b("<ISO_Left_Tab>", lambda e: self._mover(0, -1))
        except tk.TclError:
            pass
        b("<Return>", self._enter); b("<KP_Enter>", self._enter)
        b("<Escape>", self._esc); b("<F2>", self._f2)
        b("<FocusOut>", lambda e: self.tv.after(120, self._quizas_cerrar))
        if col in self.casillas:
            b("<space>", self._espacio)
        if isinstance(self.w, ttk.Combobox):
            b("<Alt-Down>", lambda e: self.w.event_generate("<Button-1>"))
            b("<<ComboboxSelected>>", lambda e: self.w.focus_set())

    def _fija(self, iid, col):
        """Cell that is not edited by typing (tick box, read-only, action or locked in that row)."""
        if col in self.casillas or col in self.solo_lectura or col in self.acciones:
            return True
        try:
            return bool(self.bloqueada and self.bloqueada(iid, col))
        except Exception:
            return False

    def _ver_columna(self, col):
        """Scrolls the table sideways so that the active column is in view (tables wider than the window)."""
        try:
            cols = list(self.tv['displaycolumns'])
            if cols == ['#all'] or not cols:
                cols = list(self.tv['columns'])
            ws = [int(self.tv.column(c, 'width')) for c in cols]
            if '#0' in str(self.tv['show']) or 'tree' in str(self.tv['show']):
                ws = [int(self.tv.column('#0', 'width'))] + ws; cols = ['#0'] + cols
            tot = float(sum(ws)) or 1.0
            j = cols.index(col)
            x0 = sum(ws[:j]); x1 = x0 + ws[j]
            a, b = self.tv.xview()
            vis0, vis1 = a * tot, b * tot
            if x0 < vis0:
                self.tv.xview_moveto(max(0.0, (x0 - 4) / tot))
            elif x1 > vis1:
                self.tv.xview_moveto(max(0.0, (x1 - (vis1 - vis0) + 4) / tot))
        except Exception:
            pass

    # ------------------------------------------------------------------ teclas
    def _lado(self, d, ev):
        if self.modo_edicion:
            return None                       # moves the cursor inside the text
        return self._mover(0, d)

    def _mover(self, dr, dc):
        if not self.cur:
            return "break"
        iid, col = self.cur
        if dr:
            nxt = self.tv.next(iid) if dr > 0 else self.tv.prev(iid)
            iid = nxt or iid
        if dc:
            j = self.columnas.index(col) + dc
            if 0 <= j < len(self.columnas):
                col = self.columnas[j]
        self.activar(iid, col)               # without Enter: the change is discarded
        return "break"

    def _enter(self, ev=None):
        if not self.cur:
            return "break"
        iid, col = self.cur
        if col in self.acciones:
            self.acciones[col](iid)
            return "break"
        if self._fija(iid, col) or self.var is None:
            return self._mover(1, 0)
        val = self.var.get().strip()
        ok = True
        if val != str(self.obtener(iid, col) or '').strip():
            ok = self.guardar(iid, col, val)
        if ok is False:
            self.w.focus_set(); self.w.select_range(0, "end")
            return "break"
        nxt = self.tv.next(iid) if self.tv.exists(iid) else None
        self.activar(nxt or iid, col)
        return "break"

    def _esc(self, ev=None):
        self._cerrar(); self.tv.focus_set()
        return "break"

    def _f2(self, ev=None):
        if isinstance(self.w, (tk.Entry, ttk.Combobox)):
            self.modo_edicion = True
            self.w.select_clear(); self.w.icursor("end")
        return "break"

    def _espacio(self, ev=None):
        if self.cur and self.alternar:
            iid, col = self.cur
            self.alternar(iid, col)
            if self.w is not None and self.tv.exists(iid):
                self.w.config(text=str(self.obtener(iid, col)))
        return "break"

    # ------------------------------------------------------------------ closing and position
    def _quizas_cerrar(self):
        if self.w is None:
            return
        try:
            f = self.tv.focus_get()
        except Exception:
            f = None
        s = str(f) if f is not None else ''
        if f is self.w or 'popdown' in s:
            return
        self._cerrar()

    def _cerrar(self):
        if self.w is not None:
            try:
                self.w.destroy()
            except Exception:
                pass
        self.w = None; self.var = None

    def _recolocar(self):
        if self.w is None or not self.cur or not self.tv.exists(self.cur[0]):
            return
        bb = self.tv.bbox(*self.cur)
        if not bb:
            self._cerrar(); return
        x, y, w, h = bb
        self.w.place(x=x, y=y, width=max(w, 60), height=h)

    def refrescar(self):
        """After the table rows are rebuilt: reopens the active cell if it still exists."""
        if self.cur and self.tv.exists(self.cur[0]) and self.w is not None:
            self.activar(*self.cur)
        else:
            self._cerrar()


def ver_en_lienzo(w, margen=6):
    """Scrolls the canvas (tk.Canvas with scroll bars) that holds the widget so that the active cell is in view
    (when moving with the arrows or Tab through a table larger than the window)."""
    try:
        cv = w.master
        while cv is not None and not isinstance(cv, tk.Canvas):
            cv = cv.master
        if cv is None:
            return
        cv.update_idletasks()
        sr = [float(v) for v in str(cv.cget("scrollregion")).split()] if cv.cget("scrollregion") else None
        if not sr:
            return
        x0, y0, x1, y1 = sr
        H, W = max(1.0, y1 - y0), max(1.0, x1 - x0)
        # position of the widget inside the canvas content
        wy = w.winfo_rooty() - cv.winfo_rooty() + cv.canvasy(0)
        wx = w.winfo_rootx() - cv.winfo_rootx() + cv.canvasx(0)
        vh, vw = cv.winfo_height(), cv.winfo_width()
        top, left = cv.canvasy(0), cv.canvasx(0)
        if wy - margen < top:
            cv.yview_moveto(max(0.0, (wy - margen - y0) / H))
        elif wy + w.winfo_height() + margen > top + vh:
            cv.yview_moveto(max(0.0, (wy + w.winfo_height() + margen - vh - y0) / H))
        if wx - margen < left:
            cv.xview_moveto(max(0.0, (wx - margen - x0) / W))
        elif wx + w.winfo_width() + margen > left + vw:
            cv.xview_moveto(max(0.0, (wx + w.winfo_width() + margen - vw - x0) / W))
    except Exception:
        pass


class NavegadorRejilla:
    """The same for a grid of text boxes (Entry/Combobox/Checkbutton) already built.

    celdas : list of rows; each row is a list of (widget, variable) — None leaves a gap
    al_guardar(fila, columna, valor) : optional; called when confirming with Enter
    validar(fila, columna, valor) -> str | None : error message (not saved) or None"""

    def __init__(self, celdas, al_guardar=None, validar=None, mensaje=None):
        self.celdas = celdas; self.al_guardar = al_guardar; self.validar = validar; self.mensaje = mensaje
        self.guardado = {}
        self.modo_edicion = False
        for i, fila in enumerate(celdas):
            for j, cel in enumerate(fila):
                if cel is None:
                    continue
                w, var = cel
                self.guardado[(i, j)] = var.get()
                b = w.bind
                b("<FocusIn>", lambda e, i=i, j=j: self._entrar(i, j), add="+")
                b("<FocusOut>", lambda e, i=i, j=j: self._salir(i, j), add="+")
                b("<Up>", lambda e, i=i, j=j: self._ir(i, j, -1, 0)); b("<Down>", lambda e, i=i, j=j: self._ir(i, j, 1, 0))
                b("<Left>", lambda e, i=i, j=j: self._lado(i, j, -1)); b("<Right>", lambda e, i=i, j=j: self._lado(i, j, 1))
                b("<Return>", lambda e, i=i, j=j: self._enter(i, j)); b("<KP_Enter>", lambda e, i=i, j=j: self._enter(i, j))
                b("<Escape>", lambda e, i=i, j=j: self._esc(i, j)); b("<F2>", lambda e, i=i, j=j: self._f2(i, j))

    def descartar_pendientes(self):
        """Returns every text box modified without Enter to its saved value."""
        for (i, j), v0 in self.guardado.items():
            w, var = self.celdas[i][j]
            if not isinstance(var, tk.BooleanVar) and var.get() != v0:
                var.set(v0)

    def confirmar_todo(self):
        """Takes the current values as saved (e.g. after «Copy from the previous sample»)."""
        for (i, j) in list(self.guardado):
            self.guardado[(i, j)] = self.celdas[i][j][1].get()

    def valor_guardado(self, i, j):
        return self.guardado.get((i, j))

    def _es_texto(self, w):
        return isinstance(w, (tk.Entry, ttk.Entry, ttk.Combobox))

    def _entrar(self, i, j):
        w, var = self.celdas[i][j]
        self.guardado.setdefault((i, j), var.get())
        w.after_idle(lambda: ver_en_lienzo(w))
        self.modo_edicion = False
        if self._es_texto(w):
            w.after_idle(lambda: (w.select_range(0, "end"), w.icursor("end")))

    def _salir(self, i, j):
        w, var = self.celdas[i][j]
        if isinstance(var, tk.BooleanVar):
            return
        if var.get() != self.guardado.get((i, j)):
            var.set(self.guardado.get((i, j)))          # without Enter it is not saved

    def _celda(self, i, j):
        if 0 <= i < len(self.celdas) and 0 <= j < len(self.celdas[i]):
            return self.celdas[i][j]
        return None

    def _ir(self, i, j, di, dj):
        ni, nj = i + di, j + dj
        while self._celda(ni, nj) is None and 0 <= ni < len(self.celdas) and 0 <= nj < max(len(f) for f in self.celdas):
            ni, nj = ni + di, nj + dj
            if di == 0 and dj == 0:
                break
        c = self._celda(ni, nj)
        if c is not None:
            c[0].focus_set()
        return "break"

    def _lado(self, i, j, d):
        if self.modo_edicion:
            return None
        return self._ir(i, j, 0, d)

    def _enter(self, i, j):
        w, var = self.celdas[i][j]
        val = var.get()
        if isinstance(val, str):
            val = val.strip(); var.set(val)
        err = self.validar(i, j, val) if self.validar else None
        if err:
            if self.mensaje:
                self.mensaje(err)
            return "break"
        self.guardado[(i, j)] = var.get()
        if self.al_guardar:
            self.al_guardar(i, j, val)
        if self.mensaje:
            self.mensaje("")
        if self._celda(i + 1, j) is not None:
            return self._ir(i, j, 1, 0)
        self.modo_edicion = False
        if self._es_texto(w):
            w.select_range(0, "end")
        return "break"

    def _esc(self, i, j):
        w, var = self.celdas[i][j]
        var.set(self.guardado.get((i, j)))
        if self._es_texto(w):
            w.select_range(0, "end")
        self.modo_edicion = False
        return "break"

    def _f2(self, i, j):
        w, _ = self.celdas[i][j]
        if self._es_texto(w):
            self.modo_edicion = True
            w.select_clear(); w.icursor("end")
        return "break"
