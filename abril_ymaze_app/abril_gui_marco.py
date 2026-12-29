# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL - Main window frame: navigation sidebar, page header and status bar.
Author: Humberto Martínez-Orozco."""
import tkinter as tk
from tkinter import ttk

import abril_tema as T


def _ocupado(app):
    """True while an analysis is running (its start button is disabled)."""
    try:
        return str(app.btn_run['state']) == 'disabled'
    except Exception:
        return False


def _f(size, peso='normal'):
    return (T._estado.get('fuente', 'Segoe UI'), size, peso)


class BarraLateral(tk.Frame):
    """Fixed navigation on the left: logo, session card, sections and theme selector."""

    def __init__(self, master, version, autor, logo=None):
        super().__init__(master, width=T.px(236))
        T.fijo(self)
        self.pack_propagate(False)
        self.items = {}; self.orden = []; self.activo = None; self._propios = []
        self.logo = logo
        self.hd = self._fr(self); self.hd.pack(fill='x', padx=16, pady=(18, 6))
        if logo is not None:
            self._lb(self.hd, image=logo).pack(side='left')
        t = self._fr(self.hd); t.pack(side='left', padx=10)
        self._lb(t, text=__import__('abril_edicion').EDICION, font=_f(13, 'bold'), fg='white').pack(anchor='w')
        self._lb(t, text='Lab-tracker  ·  %s' % version, font=_f(9), fg='side_tx').pack(anchor='w')
        self.ses = self._fr(self, rol='side_card'); self.ses.pack(fill='x', padx=12, pady=(12, 14))
        self.nav = self._fr(self); self.nav.pack(fill='x')
        self._fr(self).pack(fill='both', expand=True)
        self.pie = self._fr(self); self.pie.pack(fill='x', padx=16, pady=(0, 14))
        self._lb(self.pie, text='Tema', font=_f(8, 'bold'), fg='side_tx').pack(anchor='w')
        T.selector(self.pie, width=18).pack(anchor='w', pady=(2, 10))
        # interface language (Spanish / English); takes effect after a restart
        import abril_idioma as I
        self._lb(self.pie, text='Idioma · Language', font=_f(8, 'bold'), fg='side_tx').pack(anchor='w')
        I.selector(self.pie, raiz=master, ocupado=lambda: _ocupado(master), width=18).pack(anchor='w', pady=(2, 10))
        self._lb(self.pie, text=autor, font=_f(8), fg='side_tx').pack(anchor='w')
        T.al_cambiar(self.repintar); self.repintar()

    # -- widgets with the sidebar's own palette
    def _fr(self, master, rol='side'):
        w = T.fijo(tk.Frame(master, bg=T.c(rol))); w._rol = rol; self._propios.append(w); return w

    @staticmethod
    def _col(v):
        return T.c(v) if v in T.PAL['light'] else v

    def _lb(self, master, bg='side', fg='white', **kw):
        w = T.fijo(tk.Label(master, bg=T.c(bg), fg=self._col(fg), **kw))
        w._rol = bg; w._fg = fg
        self._propios.append(w); return w

    def sesion(self, nombre, prueba, acciones=()):
        for ch in self.ses.winfo_children():
            ch.destroy()
        bg = T.c('side_card')
        self.ses.configure(bg=bg)
        self._lb(self.ses, bg='side_card', fg='side_tx', text='SESIÓN', font=_f(8, 'bold')).pack(anchor='w', padx=12, pady=(8, 0))
        self._lb(self.ses, bg='side_card', text=nombre, font=_f(12, 'bold'), wraplength=T.px(196), justify='left').pack(anchor='w', padx=12)
        self._lb(self.ses, bg='side_card', fg='#C4B5FD', text=prueba, font=_f(9)).pack(anchor='w', padx=12)
        fa = self._fr(self.ses, rol='side_card'); fa.pack(anchor='w', padx=8, pady=(4, 8))
        for txt, cmd in acciones:
            b = self._lb(fa, bg='side_card', fg='side_mark', text=txt, font=_f(9, 'underline'), cursor='hand2')
            b.pack(side='left', padx=4)
            b.bind('<Button-1>', lambda e, f=cmd: f())

    def item(self, clave, icono, texto, comando, seleccionable=True):
        f = self._fr(self.nav); f.configure(height=T.px(38)); f.pack(fill='x', padx=10, pady=1); f.pack_propagate(False)
        marca = self._fr(f); marca.configure(width=4); marca.pack(side='left', fill='y')
        ic = self._lb(f, text=icono, font=_f(12), width=2, fg='side_tx'); ic.pack(side='left', padx=(8, 6))
        tx = self._lb(f, text=texto, font=_f(10), fg='side_tx', anchor='w'); tx.pack(side='left', fill='x', expand=True)
        bd = self._lb(f, text='', font=_f(8, 'bold'), fg='badge_tx', padx=6)
        it = dict(f=f, marca=marca, ic=ic, tx=tx, badge=bd, cmd=comando, sel=seleccionable)
        self.items[clave] = it; self.orden.append(clave)
        for w in (f, ic, tx, bd, marca):
            w.configure(cursor='hand2')
            w.bind('<Button-1>', lambda e, k=clave: self._clic(k))
            w.bind('<Enter>', lambda e, k=clave: self._hover(k, True))
            w.bind('<Leave>', lambda e, k=clave: self._hover(k, False))
        self._pinta_item(clave)
        return it

    def _clic(self, k):
        it = self.items[k]
        if it['sel']:
            self.seleccionar(k)
        try:
            it['cmd']()
        except Exception:
            pass

    def _hover(self, k, on):
        if k == self.activo:
            return
        it = self.items[k]
        bg = T.c('side_card') if on else T.c('side')
        for w in (it['f'], it['ic'], it['tx'], it['marca']):
            w.configure(bg=bg)
        if not it['badge'].cget('text'):
            it['badge'].configure(bg=bg)

    def seleccionar(self, k):
        old, self.activo = self.activo, k
        for kk in (old, k):
            if kk in self.items:
                self._pinta_item(kk)

    def insignia(self, k, texto, alerta=True):
        if k in self.items:
            it = self.items[k]
            it['badge'].configure(text=texto)
            it['alerta'] = alerta
            if texto:
                it['badge'].pack(side='right', padx=8)
            else:
                it['badge'].pack_forget()
            self._pinta_item(k)

    def _pinta_item(self, k):
        it = self.items[k]; act = k == self.activo
        bg = T.c('side_hi') if act else T.c('side')
        for w in (it['f'], it['ic'], it['tx']):
            w.configure(bg=bg)
        it['marca'].configure(bg=T.c('side_mark') if act else bg)
        it['ic'].configure(fg='white' if act else T.c('side_tx'))
        it['tx'].configure(fg='white' if act else T.c('side_tx'), font=_f(10, 'bold' if act else 'normal'))
        if it['badge'].cget('text'):
            it['badge'].configure(bg=T.c('badge') if it.get('alerta', True) else T.c('okbg'),
                                  fg=T.c('badge_tx') if it.get('alerta', True) else T.c('ok'))
        else:
            it['badge'].configure(bg=bg)

    def repintar(self):
        for w in self._propios:
            try:
                w.configure(bg=T.c(w._rol))
                if isinstance(w, tk.Label):
                    w.configure(fg=self._col(w._fg))
            except Exception:
                pass
        self.configure(bg=T.c('side'))
        for k in self.items:
            self._pinta_item(k)


class Encabezado(ttk.Frame):
    """Title of the current page, path (test › session) and room for actions on the right."""

    def __init__(self, master):
        super().__init__(master, padding=(T.px(24), T.px(16), T.px(24), T.px(6)))
        self.titulo = ttk.Label(self, text='', style='Page.TLabel'); self.titulo.pack(side='left')
        self.ruta = ttk.Label(self, text='', style='Crumb.TLabel'); self.ruta.pack(side='left', padx=(12, 0), pady=(10, 0))
        self.acciones = ttk.Frame(self); self.acciones.pack(side='right')

    def poner(self, titulo, ruta=''):
        self.titulo.configure(text=titulo); self.ruta.configure(text=ruta)


class BarraEstado(tk.Frame):
    """Bottom bar: status (ready / analysing), session summary and last message."""

    def __init__(self, master):
        super().__init__(master, height=T.px(28))
        T.fijo(self)
        self.pack_propagate(False)
        self.linea = T.fijo(tk.Frame(self, height=1)); self.linea.pack(fill='x', side='top')
        self.estado = T.fijo(tk.Label(self, text='●  Listo', font=_f(9))); self.estado.pack(side='left', padx=14)
        self.resumen = T.fijo(tk.Label(self, text='', font=_f(9))); self.resumen.pack(side='left', padx=14)
        self.msg = T.fijo(tk.Label(self, text='', font=_f(9), anchor='e')); self.msg.pack(side='right', padx=14, fill='x', expand=True)
        self._ocupado = False
        T.al_cambiar(self.repintar); self.repintar()

    def repintar(self):
        bg = T.c('card')
        self.configure(bg=bg); self.linea.configure(bg=T.c('line'))
        self.estado.configure(bg=bg, fg=T.c('warn') if self._ocupado else T.c('ok'))
        for w in (self.resumen, self.msg):
            w.configure(bg=bg, fg=T.c('mut'))

    def ocupado(self, si, texto=None):
        self._ocupado = si
        self.estado.configure(text='●  ' + (texto or ('Analizando…' if si else 'Listo')))
        self.repintar()

    def poner_resumen(self, t):
        self.resumen.configure(text=t)

    def mensaje(self, t):
        t = (t or '').strip().splitlines()[0] if t else ''
        self.msg.configure(text=t if len(t) < 120 else t[:117] + '…')


class PanelDesplazable(ttk.Frame):
    """Frame with a vertical scroll bar that appears only when the content does not fit (short screens or
    Windows scaling of 125–150 %). The content is placed in .inner and takes the panel width."""

    def __init__(self, master, **kw):
        super().__init__(master, **kw)
        self.columnconfigure(0, weight=1); self.rowconfigure(0, weight=1)
        self.cv = tk.Canvas(self, highlightthickness=0, bd=0)
        try:
            self.cv.configure(background=ttk.Style(self).lookup('TFrame', 'background') or None)
        except Exception:
            pass
        self.sb = ttk.Scrollbar(self, orient="vertical", command=self.cv.yview)
        self.cv.grid(row=0, column=0, sticky="nsew"); self.cv.configure(yscrollcommand=self.sb.set)
        self.inner = ttk.Frame(self.cv)
        self._win = self.cv.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._ajustar); self.cv.bind("<Configure>", self._ajustar)
        self.cv.bind("<Enter>", lambda e: self.cv.bind_all("<MouseWheel>", self._rueda))
        self.cv.bind("<Leave>", lambda e: self.cv.unbind_all("<MouseWheel>"))

    def _ajustar(self, ev=None):
        w = self.cv.winfo_width(); h = self.cv.winfo_height()
        rh = self.inner.winfo_reqheight(); rw = self.inner.winfo_reqwidth()
        if self.cv.winfo_reqwidth() != rw:
            self.cv.configure(width=rw)
        self.cv.itemconfigure(self._win, width=max(1, w), height=max(rh, h))
        self.cv.configure(scrollregion=(0, 0, w, max(rh, h)))
        if rh > h + 2:
            if not self.sb.winfo_ismapped():
                self.sb.grid(row=0, column=1, sticky="ns")
        elif self.sb.winfo_ismapped():
            self.sb.grid_remove(); self.cv.yview_moveto(0)

    def _rueda(self, ev):
        if self.sb.winfo_ismapped():
            self.cv.yview_scroll(int(-ev.delta / 120) or (-1 if ev.delta > 0 else 1), "units")
