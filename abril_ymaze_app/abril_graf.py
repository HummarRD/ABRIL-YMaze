# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL - common utilities for the group plots.

Group X axis without long names: each group is identified by its colour and a letter (A, B, C…) under its position,
and a common legend BELOW the whole figure gives the letter, the full group name and its n. This way the text does not
overlap even with many groups or long names («Genotipo 1 · Tratamiento 1»).
Author: Humberto Martínez-Orozco."""
import math
import abril_idioma as _IDIOMA; _IDIOMA.instalar(tk_tambien=False)  # translated Excel/PDF/figures when English is selected

LETRAS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'


def codigo(i):
    return LETRAS[i] if i < len(LETRAS) else 'G%d' % (i + 1)


def eje_grupos(ax, grupos, fontsize=8.5, colores=None):
    """X-axis ticks with the letter of each group (in the group's colour if given)."""
    ax.set_xticks(range(len(grupos)))
    ax.set_xticklabels([codigo(i) for i in range(len(grupos))], fontsize=fontsize, fontweight='bold')
    if colores:
        for t, c in zip(ax.get_xticklabels(), colores):
            t.set_color(c)
    ax.tick_params(axis='x', length=0, pad=4)


def leyenda_grupos(fig, grupos, colores, ns=None, titulo='Grupos', fontsize=8, y=0.0, extra=None):
    """Common legend under the figure: ■ A  group name (n = …). Save the figure with bbox_inches='tight'
    so that the legend stays inside the image."""
    from matplotlib.patches import Patch
    labs = []
    for i, g in enumerate(grupos):
        n = (' (n = %d)' % ns[i]) if ns is not None and i < len(ns) and ns[i] is not None else ''
        labs.append('%s   %s%s' % (codigo(i), g, n))
    hs = [Patch(facecolor=c, edgecolor='none', label=l) for c, l in zip(colores, labs)]
    if extra:
        hs += list(extra)
        labs += [h.get_label() for h in extra]
    w_in = fig.get_size_inches()[0]
    largo = max(len(l) for l in labs) * 0.0072 * fontsize + 0.45       # approximate width of one entry (inches)
    ncol = max(1, min(len(hs), int(w_in * 0.96 // max(largo, 0.5))))
    kw = dict(handles=hs, loc='upper center', bbox_to_anchor=(0.5, y), ncol=ncol, frameon=False, fontsize=fontsize,
              title=titulo, title_fontsize=fontsize, handlelength=1.2, columnspacing=1.6)
    try:
        return fig.legend(alignment='left', **kw)
    except TypeError:                     # matplotlib < 3.6
        return fig.legend(**kw)
