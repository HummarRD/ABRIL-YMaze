# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL · per-column filters for tables (ttk.Treeview), spreadsheet style.

Click a column heading → list of its values with tick boxes and a search box; only the rows whose values are
ticked are shown. Filters on several columns are combined (AND). Hidden rows are detached from the table
(Treeview.detach) without being deleted, and when the filters are removed they are put back in the exact original order.
In hierarchical tables (animal → trials) the filter applies to the child rows and a parent row is shown if any of its
children remains visible.
Author: Humberto Martínez-Orozco."""
import re
import tkinter as tk
from tkinter import ttk

VACIO = '(vacío)'
MARCA = ' ▼'


def _clave_natural(s):
    s = str(s)
    try:
        return (0, float(s.replace(',', '.')), '')
    except ValueError:
        return (1, 0.0, [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', s)])


class FiltroTabla:
    def __init__(self, tv, excluir=(), valor=None, al_cambiar=None):
        """tv: Treeview; excluir: columns without a filter (e.g. tick boxes); valor(iid, col) → cell text (by default,
        the one the table shows); al_cambiar(): called after a filter is applied or removed."""
        self.tv = tv; self.excluir = set(excluir); self.valor = valor or (lambda iid, c: self.tv.set(iid, c))
        self.al_cambiar = al_cambiar
        self.filtros = {}                 # column → set of allowed values
        self.orden = []                   # [(iid, parent)] in the original order
        self.titulos = {}
        self._pop = None
        self.conectar()

    # ------------------------------------------------------------------ encabezados
    def conectar(self):
        """Binds the filter menu to the headings (call again if the table's columns change)."""
        cols = list(self.tv['columns'])
        self.filtros = {c: v for c, v in self.filtros.items() if c in cols}
        for c in cols:
            if c in self.excluir:
                continue
            t = self.tv.heading(c, 'text')
            if t.endswith(MARCA):
                t = t[:-len(MARCA)]
            self.titulos[c] = t
            self.tv.heading(c, command=lambda c_=c: self.menu(c_))
        self._rotular()

    def _rotular(self):
        for c, t in self.titulos.items():
            try:
                self.tv.heading(c, text=t + (MARCA if c in self.filtros else ''))
            except tk.TclError:
                pass

    def poner_titulo(self, col, texto):
        self.titulos[col] = texto; self._rotular()

    # ------------------------------------------------------------------ original order and application
    def capturar(self):
        """Saves the current order of all the rows as the original order (call it every time the table is filled)."""
        self.orden = []
        for a in self.tv.get_children(''):
            self.orden.append((a, ''))
            for h in self.tv.get_children(a):
                self.orden.append((h, a))

    def _jerarquica(self):
        return any(m for _, m in self.orden)

    def _pasa(self, iid):
        for c, permitidos in self.filtros.items():
            v = str(self.valor(iid, c) if self.tv.exists(iid) else '').strip() or VACIO
            if v not in permitidos:
                return False
        return True

    def aplicar(self):
        if not self.orden:
            self.capturar()
        orden = [(i, m) for i, m in self.orden if self.tv.exists(i)]
        jer = self._jerarquica()
        hijas = {}
        for i, m in orden:
            if m:
                hijas.setdefault(m, []).append(i)
        vis = set()
        for i, m in orden:
            if jer:
                if m and self._pasa(i):
                    vis.add(i); vis.add(m)
                elif not m and not hijas.get(i) and self._pasa(i):
                    vis.add(i)
            elif self._pasa(i):
                vis.add(i)
        # all are detached and the visible ones are put back in the original order
        for i, m in orden:
            if not m:
                self.tv.detach(i)
        pos = {}
        for i, m in orden:
            if i not in vis:
                if m:
                    self.tv.detach(i)
                continue
            if m:
                self.tv.move(i, m, pos.get(m, 0)); pos[m] = pos.get(m, 0) + 1
            else:
                self.tv.move(i, '', pos.get('', 0)); pos[''] = pos.get('', 0) + 1
        self._rotular()
        if self.al_cambiar:
            self.al_cambiar()

    def borrar_todo(self):
        """Deletes all the rows of the table, also those hidden by the filter (Treeview.delete does not see detached ones)."""
        ids = list(self.tv.get_children('')) + [i for i, m in self.orden if not m]
        for i in ids:
            if self.tv.exists(i):
                self.tv.delete(i)
        self.orden = []

    def quitar(self, col=None):
        if col is None:
            self.filtros = {}
        else:
            self.filtros.pop(col, None)
        self.aplicar()

    def activo(self):
        return bool(self.filtros)

    def visibles(self):
        """Visible lowest-level rows (children in hierarchical tables), in table order."""
        out = []
        for a in self.tv.get_children(''):
            hs = self.tv.get_children(a)
            out += list(hs) if hs else [a]
        return out

    def resumen(self):
        if not self.filtros:
            return ''
        return 'Filtro: ' + ' · '.join('%s (%d)' % (self.titulos.get(c, c), len(v)) for c, v in self.filtros.items())

    # ------------------------------------------------------------------ filter window
    def _valores(self, col):
        """Distinct values of the column in the rows that pass the other filters (as in a spreadsheet)."""
        otros = {c: v for c, v in self.filtros.items() if c != col}
        madres = {m for _, m in self.orden if m}
        vals = set()
        for i, m in self.orden:
            if not self.tv.exists(i) or i in madres:
                continue
            ok = True
            for c, permitidos in otros.items():
                if (str(self.valor(i, c)).strip() or VACIO) not in permitidos:
                    ok = False; break
            if ok:
                vals.add(str(self.valor(i, col)).strip() or VACIO)
        return sorted(vals, key=_clave_natural)

    def menu(self, col):
        if self._pop is not None and self._pop.winfo_exists():
            self._pop.destroy()
        if not self.orden:
            self.capturar()
        vals = self._valores(col)
        actual = self.filtros.get(col)
        top = tk.Toplevel(self.tv); self._pop = top
        top.title('Filtrar · ' + self.titulos.get(col, col)); top.transient(self.tv.winfo_toplevel())
        top.resizable(False, True)
        x = self.tv.winfo_rootx() + max(0, self._x_columna(col)); y = self.tv.winfo_rooty() + 24
        top.geometry('+%d+%d' % (x, y))
        f = ttk.Frame(top, padding=8); f.pack(fill='both', expand=True)
        ttk.Label(f, text='Mostrar las filas con:', font=('Segoe UI', 9, 'bold')).pack(anchor='w')
        q = tk.StringVar(); e = ttk.Entry(f, textvariable=q, width=30); e.pack(fill='x', pady=(4, 4))
        vars_ = {v: tk.BooleanVar(value=(actual is None or v in actual)) for v in vals}
        todo = tk.BooleanVar(value=all(b.get() for b in vars_.values()))
        caja = ttk.Frame(f); caja.pack(fill='both', expand=True)
        cv = tk.Canvas(caja, width=260, height=min(300, 24 * (len(vals) + 1) + 6), highlightthickness=1, highlightbackground='#C9D3E3', bg='white')
        sb = ttk.Scrollbar(caja, orient='vertical', command=cv.yview); cv.configure(yscrollcommand=sb.set)
        cv.pack(side='left', fill='both', expand=True); sb.pack(side='right', fill='y')
        dentro = tk.Frame(cv, bg='white'); cv.create_window((0, 0), window=dentro, anchor='nw')
        dentro.bind('<Configure>', lambda ev: cv.configure(scrollregion=cv.bbox('all')))
        cv.bind('<MouseWheel>', lambda ev: cv.yview_scroll(int(-ev.delta / 120), 'units'))
        filas = {}

        def todos():
            for v, b in vars_.items():
                if filas[v].winfo_ismapped():
                    b.set(todo.get())
        tk.Checkbutton(dentro, text='(Seleccionar todo)', variable=todo, command=todos, bg='white', anchor='w',
                       font=('Segoe UI', 9, 'bold')).pack(fill='x')
        for v in vals:
            cb = tk.Checkbutton(dentro, text=v, variable=vars_[v], bg='white', anchor='w',
                                command=lambda: todo.set(all(b.get() for b in vars_.values())))
            cb.pack(fill='x'); cb.bind('<MouseWheel>', lambda ev: cv.yview_scroll(int(-ev.delta / 120), 'units')); filas[v] = cb

        def buscar(*_):
            t = q.get().strip().lower()
            for v in vals:
                filas[v].pack_forget()
            for v in vals:
                if not t or t in v.lower():
                    filas[v].pack(fill='x')
            if t:
                for v in vals:
                    vars_[v].set(t in v.lower())
        q.trace_add('write', buscar)

        def aceptar(ev=None):
            sel = {v for v, b in vars_.items() if b.get()}
            if len(sel) == len(vals):
                self.filtros.pop(col, None)
            else:
                self.filtros[col] = sel
            top.destroy(); self.aplicar()
        bf = ttk.Frame(f); bf.pack(fill='x', pady=(8, 0))
        ttk.Button(bf, text='Aceptar', command=aceptar).pack(side='right')
        ttk.Button(bf, text='Cancelar', command=top.destroy).pack(side='right', padx=4)
        ttk.Button(bf, text='Quitar filtro', command=lambda: (top.destroy(), self.quitar(col))).pack(side='left')
        e.bind('<Return>', aceptar); top.bind('<Escape>', lambda ev: top.destroy())
        e.focus_set()

    def _x_columna(self, col):
        x = 0
        try:
            vis = self.tv['displaycolumns']
            cols = list(self.tv['columns']) if vis in ('#all', ('#all',)) else list(vis)
            if str(self.tv['show']).find('tree') >= 0:
                x += int(self.tv.column('#0', 'width'))
            for c in cols:
                if c == col:
                    break
                x += int(self.tv.column(c, 'width'))
            x -= int(self.tv.xview()[0] * max(x, 1))
        except Exception:
            pass
        return x
