# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL-YMaze — contextual help.

A small «?» circle placed next to a control or a section title. A click (or Enter/space when it has the focus) opens a
card with the explanation; a click anywhere else, Esc or a second click closes it. This keeps the windows clean: the
long explanatory texts that used to be printed in grey are shown only when the user asks for them.
Author: Humberto Martínez-Orozco."""
import tkinter as tk

import abril_tema as T

_abierta = {'w': None, 'icono': None}


def _fondo(parent):
    """Background colour of the widget the icon sits on (classic Tk widgets keep their own; ttk ones take the theme's)."""
    try:
        if not parent.winfo_class().startswith('T'):
            return parent.cget('bg')
    except Exception:
        pass
    return T.c('bg')


def cerrar(_e=None):
    w = _abierta['w']
    _abierta['w'] = None
    ic = _abierta.pop('icono', None)
    _abierta['icono'] = None
    if ic is not None:
        try:
            ic._pintar(False)
        except Exception:
            pass
    if w is not None:
        try:
            w.destroy()
        except Exception:
            pass


class Ayuda(tk.Canvas):
    """«?» icon that shows ``texto`` (and an optional bold ``titulo``) in a floating card."""

    def __init__(self, parent, texto, titulo=None, ancho=380, tam=16, **kw):
        s = T.px(tam)
        super().__init__(parent, width=s + 2, height=s + 2, highlightthickness=0, bd=0, bg=_fondo(parent),
                         cursor='hand2', takefocus=1, **kw)
        T.fijo(self)                       # the theme does not repaint it: it draws its own colours
        self.texto, self.titulo, self.ancho, self.s = texto, titulo, ancho, s
        self._pintar(False)
        self.bind('<Button-1>', self._clic)
        self.bind('<Return>', self._clic)
        self.bind('<space>', self._clic)
        self.bind('<Enter>', lambda e: self._pintar(True))
        self.bind('<Leave>', lambda e: self._pintar(_abierta['icono'] is self))
        T.al_cambiar(self._tema)

    def _tema(self):
        try:
            self.configure(bg=_fondo(self.master)); self._pintar(_abierta['icono'] is self)
        except Exception:
            pass

    def _pintar(self, activo):
        self.delete('all')
        s, acc = self.s, T.c('acc')
        if activo:
            self.create_oval(1, 1, s, s, fill=acc, outline=acc)
            col = '#FFFFFF' if not T.oscuro() else '#0B0F17'
        else:
            self.create_oval(1, 1, s, s, outline=acc, width=1.3)
            col = acc
        self.create_text(s / 2 + 0.5, s / 2 + 0.5, text='?', fill=col, font=('Segoe UI', max(7, int(s * 0.52)), 'bold'))

    def _clic(self, _e=None):
        if _abierta['icono'] is self:
            cerrar(); return 'break'
        cerrar()
        self._abrir()
        return 'break'

    def _abrir(self):
        top = tk.Toplevel(self)
        top.wm_overrideredirect(True)
        try:
            top.attributes('-topmost', True)
        except Exception:
            pass
        borde = T.c('line') if T.oscuro() else '#C9D3E1'
        marco = tk.Frame(top, bg=borde, padx=1, pady=1); marco.pack(fill='both', expand=True)
        card = tk.Frame(marco, bg=T.c('card'), padx=T.px(12), pady=T.px(10)); card.pack(fill='both', expand=True)
        for w in (top, marco, card):
            T.fijo(w)
        tk.Frame(card, bg=T.c('acc'), height=T.px(3)).pack(fill='x', pady=(0, T.px(8)))
        if self.titulo:
            l = tk.Label(card, text=self.titulo, bg=T.c('card'), fg=T.c('titulo'), font=('Segoe UI', 10, 'bold'),
                         justify='left', anchor='w')
            l.pack(fill='x', pady=(0, 4)); T.fijo(l)
        l = tk.Label(card, text=self.texto, bg=T.c('card'), fg=T.c('tx'), font=('Segoe UI', 9), justify='left',
                     anchor='w', wraplength=T.px(self.ancho))
        l.pack(fill='x'); T.fijo(l)
        top.update_idletasks()
        w, h = top.winfo_reqwidth(), top.winfo_reqheight()
        x = self.winfo_rootx() - T.px(10)
        y = self.winfo_rooty() + self.winfo_height() + T.px(4)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        if x + w > sw - 8:
            x = max(8, sw - w - 8)
        if y + h > sh - 40:
            y = max(8, self.winfo_rooty() - h - T.px(4))
        top.wm_geometry('+%d+%d' % (x, y))
        _abierta['w'], _abierta['icono'] = top, self
        self._pintar(True)
        raiz = self.winfo_toplevel()
        top.bind('<Escape>', cerrar)
        top.bind('<Button-1>', lambda e: cerrar())
        # a click anywhere else in the window, moving it or hiding it closes the card (bound once per window)
        if not getattr(raiz, '_abril_ayuda', False):
            raiz._abril_ayuda = True
            raiz.bind('<Button-1>', _fuera, add='+')
            raiz.bind('<Configure>', lambda e, r=raiz: e.widget is r and cerrar(), add='+')
            raiz.bind('<Unmap>', lambda e, r=raiz: e.widget is r and cerrar(), add='+')
            raiz.bind('<Escape>', cerrar, add='+')
        top.focus_set()


def _fuera(e):
    ic = _abierta['icono']
    if ic is not None and e.widget is not ic:
        cerrar()


def boton(parent, texto, titulo=None, **kw):
    """Help icon for ``texto``; place it like any widget (pack/grid)."""
    return Ayuda(parent, texto, titulo=titulo, **kw)


def titulo_con_ayuda(parent, texto_titulo, ayuda, fuente=None, fg=None, bg=None):
    """Frame with a section title and its help icon next to it."""
    f = tk.Frame(parent, bg=bg or _fondo(parent)); T.fijo(f)
    l = tk.Label(f, text=texto_titulo, font=fuente or ('Segoe UI', 9, 'bold'), fg=fg or T.c('titulo'), bg=bg or _fondo(parent))
    l.pack(side='left'); T.fijo(l)
    Ayuda(f, ayuda).pack(side='left', padx=(6, 0))
    return f


def marco(parent, titulo, ayuda=None, **kw):
    """ttk.LabelFrame whose title carries a help icon (``ayuda``)."""
    from tkinter import ttk
    cab = ttk.Frame(parent)
    ttk.Label(cab, text=" %s " % titulo, style='TLabelframe.Label').pack(side='left')
    if ayuda:
        Ayuda(cab, ayuda).pack(side='left', padx=(0, 4))
    return ttk.LabelFrame(parent, labelwidget=cab, **kw)


def subtitulo(parent, texto, ayuda=None):
    """Section subtitle: accent-coloured label followed by a thin rule (and an optional help icon)."""
    from tkinter import ttk
    f = ttk.Frame(parent)
    l = tk.Label(f, text=texto, font=('Segoe UI', 9, 'bold'), fg=T.c('titulo'), bg=T.c('bg'))
    l.pack(side='left'); T.fijo(l)
    T.al_cambiar(lambda: _repintar(l))
    if ayuda:
        Ayuda(f, ayuda).pack(side='left', padx=(6, 0))
    ttk.Separator(f, orient='horizontal').pack(side='left', fill='x', expand=True, padx=(8, 0), pady=(2, 0))
    return f


def _repintar(l):
    try:
        l.configure(fg=T.c('titulo'), bg=T.c('bg'))
    except Exception:
        pass
