# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL-YMaze · shared pieces of the reports: grouping of the tests as a pivot table, group summaries
(mean ± SEM, mean ± SD, median and IQR), number formats, Excel styles, plot style and text placement in figures.
Author: Humberto Martínez-Orozco."""
import os

import re

import math

import numpy as np


TINTA = '#1f2937'; TINTA2 = '#6b7280'; REJILLA = '#e5e7eb'


ESTADISTICOS = ['Media ± EE', 'Media ± DE', 'Mediana (RIC)']


def animal(r):
    return str(r.get('id_unico') or r.get('animal') or r.get('numero_animal') or os.path.splitext(r.get('archivo', '?'))[0])


def _txt(v):
    if v is None or (isinstance(v, float) and not np.isfinite(v)) or str(v).strip() == '':
        return 'Sin dato'
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def combo(r, claves):
    return tuple(_txt(animal(r) if k == 'animal' else r.get(k)) for k in claves)


def _clave_orden(t):
    out = []
    for x in t:
        try:
            out.append((0, float(x), ''))
        except Exception:
            out.append((1, 0.0, str(x).lower()))
    return out


def etiqueta(t, claves=None, nombres=None):
    if not t:
        return 'Todos'
    return ' · '.join(t)


def _num(v):
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)) and np.isfinite(v):
        return float(v)
    return None


def por_animal(rows, clave, filas, cols):
    """{(R, C, animal): mean of the animal's tests in the cell}."""
    acc = {}
    for r in rows:
        v = _num(r.get(clave))
        if v is None:
            continue
        acc.setdefault((combo(r, filas), combo(r, cols), animal(r)), []).append(v)
    return {k: float(np.mean(v)) for k, v in acc.items()}


def estad(vals, cual):
    v = np.array([x for x in vals if x is not None and np.isfinite(x)], float)
    n = len(v)
    if not n:
        return None, None, 0
    if cual == 'Mediana (RIC)':
        return float(np.median(v)), (float(np.percentile(v, 75) - np.percentile(v, 25)) if n > 1 else None), n
    sd = float(v.std(ddof=1)) if n > 1 else None
    if cual == 'Media ± DE':
        return float(v.mean()), sd, n
    return float(v.mean()), (sd / math.sqrt(n) if sd is not None else None), n


def tabla(rows, clave, filas, cols, cual):
    pa = por_animal(rows, clave, filas, cols)
    Rs = sorted({k[0] for k in pa}, key=_clave_orden)
    Cs = sorted({k[1] for k in pa}, key=_clave_orden)
    celdas = {}
    for R in Rs:
        for C in Cs:
            celdas[(R, C)] = estad([v for (r_, c_, a), v in pa.items() if r_ == R and c_ == C], cual)
    return Rs, Cs, celdas, pa


def fmt(v, d=1):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return '—'
    return ('%.' + str(d) + 'f') % v


def texto_celda(c, d):
    m, e, n = c
    if not n:
        return '—'
    return '%s ± %s (%d)' % (fmt(m, d), fmt(e, d), n) if e is not None else '%s (%d)' % (fmt(m, d), n)


# viridis palette (the one of the trajectory maps): colourblind-safe and readable in greyscale
PALETA = ['#3b528b', '#21918c', '#5ec962', '#440154', '#2c728e', '#addc30', '#472d7b', '#28ae80', '#fde725', '#31688e',
          '#90d743', '#482878']


def viridis(n):
    """n colours spread evenly along viridis (from dark blue-violet to yellow-green), in order: series that follow an order
    (tests of an animal, months) keep it in their colour, as the time in the trajectory maps."""
    import matplotlib
    cm = matplotlib.colormaps['viridis']
    if n <= 1:
        return [matplotlib.colors.to_hex(cm(0.35))]
    return [matplotlib.colors.to_hex(cm(0.08 + 0.80 * i / (n - 1))) for i in range(n)]


MARCADORES = ['o', 's', '^', 'D', 'v', 'P', 'X', '*', '<', '>', 'h', 'p']


LINEAS = ['-', '--', '-.', ':']


def estilo_serie(i, personal=None, n=None):
    """Style of series i of n: viridis colour (spread over the n series when n is known), marker and line."""
    col = viridis(n)[i] if n and n <= 12 and i < n else PALETA[i % len(PALETA)]
    if personal and i < len(personal) and personal[i]:
        p = personal[i]
        return p.get('color', col), p.get('marcador', MARCADORES[i % len(MARCADORES)]), p.get('linea', '-')
    return col, MARCADORES[i % len(MARCADORES)], LINEAS[(i // len(PALETA)) % len(LINEAS)]


# GraphPad Prism classic style for publication: black axes and ticks, no grid, Arial
PRISM = {'font.family': 'sans-serif', 'font.sans-serif': ['Arial', 'Helvetica', 'Liberation Sans', 'DejaVu Sans'],
                         'font.size': 8, 'text.color': 'black', 'axes.titlesize': 9, 'axes.titleweight': 'bold',
                         'axes.labelsize': 8, 'axes.labelweight': 'bold', 'axes.labelcolor': 'black',
                         'axes.edgecolor': 'black', 'axes.linewidth': 1.2, 'axes.grid': False,
                         'axes.spines.top': False, 'axes.spines.right': False,
                         'xtick.color': 'black', 'ytick.color': 'black', 'xtick.direction': 'out', 'ytick.direction': 'out',
                         'xtick.major.width': 1.2, 'ytick.major.width': 1.2, 'xtick.major.size': 4, 'ytick.major.size': 4,
                         'xtick.minor.visible': False, 'ytick.minor.visible': False,
                         'legend.fontsize': 7, 'legend.frameon': False, 'pdf.fonttype': 42, 'svg.fonttype': 'none'}


def _plt():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update(PRISM)
    return plt


def estilo_grupo(i, R, personal=None, n=None):
    """Style of series i of n (group R); the user can set colour, line and marker per group («Style…» of the progress view)."""
    c, m, l = estilo_serie(i, n=n)
    p = (personal or {}).get(etiqueta(R)) or {}
    return p.get('color', c), (p.get('marcador', m) or None), p.get('linea', l)


def _float(x):
    try:
        return float(x)
    except Exception:
        return None


def fig_categorica(rows, clave, nombre, cats, colores, filas, cols, path):
    """% of tests in each category (strategy, first arm) per combination of columns, one panel per group."""
    plt = _plt()
    rr = [r for r in rows if r.get(clave)]
    if not rr:
        return None
    Rs = sorted({combo(r, filas) for r in rr}, key=_clave_orden)
    Cs = sorted({combo(r, cols) for r in rr}, key=_clave_orden)
    fig, axs = plt.subplots(1, len(Rs), figsize=(max(5.5, 3.6 * len(Rs)), 3.9), squeeze=False)
    usados = []
    for ax, R in zip(axs[0], Rs):
        bottom = np.zeros(len(Cs))
        for c in cats[::-1]:
            v = []
            for C in Cs:
                sub = [r for r in rr if combo(r, filas) == R and combo(r, cols) == C]
                v.append(100.0 * np.mean([r.get(clave) == c for r in sub]) if sub else 0.0)
            v = np.array(v)
            if v.sum() == 0:
                continue
            if c not in usados:
                usados.append(c)
            ax.bar(range(len(Cs)), v, bottom=bottom, color=colores.get(c, '#999999'), width=0.72, edgecolor='black', lw=0.8)
            bottom += v
        ax.set_xticks(range(len(Cs)))
        ax.set_xticklabels(['%s\n(n = %d)' % (etiqueta(C), sum(1 for r in rr if combo(r, filas) == R and combo(r, cols) == C))
                            for C in Cs], fontsize=6.8)
        ax.set_ylim(0, 100); ax.set_title(etiqueta(R), fontsize=8.5, loc='left')
    axs[0][0].set_ylabel('% de pruebas')
    from matplotlib.patches import Patch
    hs = [Patch(facecolor=colores.get(c, '#999'), edgecolor='black', lw=0.8, label=c) for c in cats if c in usados]
    fig.suptitle(nombre + ' (n = pruebas)', fontsize=10, x=0.01, ha='left')
    fig.tight_layout(rect=(0, 0.12, 1, 0.93))
    fig.legend(handles=hs, loc='lower center', ncol=min(5, len(hs)), fontsize=7.5, frameon=False)
    fig.savefig(path, dpi=170); plt.close(fig)
    return path


def _wb_estilos():
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    return dict(h=Font(name='Arial', bold=True, color='FFFFFF', size=9), fill=PatternFill('solid', fgColor='1F3F8C'),
                t=Font(name='Arial', bold=True, size=12, color='1F3F8C'), s=Font(name='Arial', size=8, color='6B7280'),
                n=Font(name='Arial', size=9), b=Font(name='Arial', size=9, bold=True),
                band=PatternFill('solid', fgColor='EEF3FB'), res=PatternFill('solid', fgColor='FFF7E6'),
                c=Alignment(horizontal='center', vertical='center', wrap_text=True), thin=Border(bottom=Side(style='thin', color='D0D7E2')))


def _hoja_nombre(wb, n):
    n = re.sub(r'[\[\]\*\?\\:]', '', n.replace('/', ' por '))[:31]
    base, k = n, 2
    while n in wb.sheetnames:
        n = (base[:28] + ' %d' % k); k += 1
    return n


def hoja_imagenes(wb, figs):
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Font
    ws = wb.create_sheet('Gráficas'); fila = 1
    for k, p in figs.items():
        try:
            ws.cell(row=fila, column=1, value=k).font = Font(bold=True, color='1F3F8C')
            img = XLImage(p); sc = 900.0 / img.width; img.width, img.height = int(img.width * sc), int(img.height * sc)
            ws.add_image(img, 'A%d' % (fila + 1)); fila += int(img.height / 20) + 4
        except Exception:
            pass


def _slug(s):
    import unicodedata
    t = unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode()
    return re.sub(r'[^A-Za-z0-9_.-]+', '_', t).strip('_') or 'animal'


SOLAPES_RESTANTES = []          # (page, text 1, text 2) that could not be separated (for the tests)


def _etiquetas(fig):
    """Texts of the page that must not touch each other: titles and axis names, axis numbers, legends and
    loose page texts. Texts inside a plot (e.g. the numbers of a matrix) and tables are not
    checked: they are placed on purpose over their axis."""
    out = []
    for ax in fig.axes:
        if not ax.get_visible() or ax.tables:
            continue
        for kind, t in (('titulo', ax.title), ('titulo', ax._left_title), ('titulo', ax._right_title),
                        ('xlabel', ax.xaxis.label), ('ylabel', ax.yaxis.label)):
            if t.get_visible() and t.get_text().strip():
                out.append((kind, ax, t))
        for kind, axis in (('xtick', ax.xaxis), ('ytick', ax.yaxis)):
            lo, hi = sorted(axis.get_view_interval())
            tol = (hi - lo) * 1e-6
            for tk in axis.get_major_ticks():
                t = tk.label1
                try:
                    loc = float(tk.get_loc())
                except Exception:
                    continue
                # only the numbers that are drawn (ticks outside the axis range do not appear)
                if t.get_visible() and t.get_text().strip() and lo - tol <= loc <= hi + tol:
                    out.append((kind, ax, t))
        lg = ax.get_legend()
        if lg is not None and lg.get_visible():
            out.append(('leyenda', ax, lg))
    for t in fig.texts:
        if t.get_visible() and t.get_text().strip():
            out.append(('pagina', None, t))
    return out


def _caja(a, r):
    try:
        bb = a.get_window_extent(r)
        return bb if bb.width > 0 and bb.height > 0 else None
    except Exception:
        return None


def _choque(b1, b2, m=1.0):
    return b1.x0 < b2.x1 - m and b2.x0 < b1.x1 - m and b1.y0 < b2.y1 - m and b2.y0 < b1.y1 - m


def _achicar(t, minimo=4.8, paso=0.5):
    try:
        fs = t.get_fontsize()
    except Exception:
        return False
    if fs - paso < minimo:
        return False
    t.set_fontsize(fs - paso)
    return True


def _partir(t):
    """Splits a long title into two lines at the separator closest to the middle (·, —, space)."""
    s = t.get_text()
    if '\n' in s or len(s) < 14:
        return False
    mid = len(s) // 2
    cands = [i for i, ch in enumerate(s) if ch in '·—(' or ch == ' ']
    if not cands:
        return False
    i = min(cands, key=lambda j: abs(j - mid))
    if s[i] in '·—':
        t.set_text(s[:i].rstrip() + '\n' + s[i + 1:].lstrip())
    elif s[i] == '(':
        t.set_text(s[:i].rstrip() + '\n' + s[i:])
    else:
        t.set_text(s[:i] + '\n' + s[i + 1:])
    return True


def sin_solapes(fig, max_pasadas=8):
    """Checks the drawn page and separates the texts that touch: titles wider than their plot or that invade the
    neighbour (they are reduced and, if needed, split into two lines), axis names and colour bars that collide with
    the next plot (reduced), overlapping axis numbers (rotated or reduced) and texts outside the page."""
    try:
        fig.canvas.draw()
        r = fig.canvas.get_renderer()
    except Exception:
        return
    W, H = fig.bbox.width, fig.bbox.height
    for _ in range(max_pasadas):
        cambio = False
        items = _etiquetas(fig)
        cajas = [(k, ax, t, _caja(t, r)) for k, ax, t in items]
        cajas = [c for c in cajas if c[3] is not None]
        # 1) titles wider than their plot (+ 8 %)
        for k, ax, t, b in cajas:
            if k == 'titulo':
                axb = ax.get_window_extent(r)
                if b.width > axb.width * 1.08 + 6:
                    cambio |= (_achicar(t, 6.0) if t.get_fontsize() > 6.5 else _partir(t) or _achicar(t))
        # 2) overlapping numbers of the same axis
        for kind in ('xtick', 'ytick'):
            for ax in {id(c[1]): c[1] for c in cajas if c[0] == kind}.values():
                tb = sorted([(c[3], c[2]) for c in cajas if c[0] == kind and c[1] is ax],
                            key=lambda z: z[0].x0 if kind == 'xtick' else z[0].y0)
                if any(_choque(a_[0], b_[0], 0.5) for a_, b_ in zip(tb, tb[1:])):
                    for _, t in tb:
                        if kind == 'xtick' and t.get_rotation() == 0 and len(tb) > 3:
                            t.set_rotation(40); t.set_ha('right')
                        else:
                            _achicar(t, 4.5)
                    cambio = True
        # 3) texts of different plots that touch (or a title with anything)
        hechos = set()
        for i in range(len(cajas)):
            ki, axi, ti, bi = cajas[i]
            for j in range(i + 1, len(cajas)):
                kj, axj, tj, bj = cajas[j]
                if axi is axj and 'titulo' not in (ki, kj):
                    continue
                if axi is axj and {ki, kj} <= {'titulo', 'xtick'}:
                    continue
                if not _choque(bi, bj):
                    continue
                # the one of lower rank is reduced: numbers < axis names < titles < page texts
                rango = {'xtick': 0, 'ytick': 0, 'leyenda': 1, 'xlabel': 2, 'ylabel': 2, 'titulo': 3, 'pagina': 4}
                cual = ti if rango[ki] <= rango[kj] else tj
                kc = ki if cual is ti else kj
                if id(cual) in hechos:
                    continue
                hechos.add(id(cual))
                if kc == 'leyenda':
                    for tt in cual.get_texts():
                        cambio |= _achicar(tt, 4.5)
                elif kc == 'titulo':
                    cambio |= (_partir(cual) if '\n' not in cual.get_text() else False) or _achicar(cual)
                elif kc == 'ylabel':
                    cambio |= _achicar(cual, 4.8)
                else:
                    cambio |= _achicar(cual)
        # 4) texts outside the page
        for k, ax, t, b in cajas:
            if k != 'leyenda' and (b.x0 < 0 or b.x1 > W or b.y0 < 0 or b.y1 > H):
                cambio |= _achicar(t)
        if not cambio:
            break
        fig.canvas.draw()
    # log of whatever still overlaps (nothing should remain)
    try:
        items = [(k, ax, t, _caja(t, r)) for k, ax, t in _etiquetas(fig)]
        items = [c for c in items if c[3] is not None]
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a_, b_ = items[i], items[j]
                if a_[1] is b_[1] and 'titulo' not in (a_[0], b_[0]):
                    continue
                if a_[1] is b_[1] and {a_[0], b_[0]} <= {'titulo', 'xtick'}:
                    continue
                if _choque(a_[3], b_[3], 2.0):
                    tit = next((t.get_text() for t in fig.texts if t.get_fontsize() >= 12), '')
                    SOLAPES_RESTANTES.append((tit, _txt_artista(a_[2]), _txt_artista(b_[2])))
    except Exception:
        pass


def _txt_artista(a):
    try:
        return a.get_text()
    except Exception:
        return type(a).__name__


def _cb(fig, ax, im, label, w=0.012, pad=0.006):
    p = ax.get_position()
    cax = fig.add_axes([p.x1 + pad, p.y0, w, p.height])
    cb = fig.colorbar(im, cax=cax)
    cb.set_label(label, fontsize=6)
    cb.ax.tick_params(labelsize=5.5)
    try:
        from matplotlib.ticker import MaxNLocator, FormatStrFormatter
        cb.locator = MaxNLocator(4)               # few ticks: the numbers do not overlap the neighbouring plot
        cb.update_ticks()
        vmax = float(np.nanmax(np.abs(cb.get_ticks()))) if len(cb.get_ticks()) else 1
        cb.ax.yaxis.set_major_formatter(FormatStrFormatter('%.2f' if vmax < 1 else '%.1f' if vmax < 10 else '%.0f'))
    except Exception:
        pass
    return cb
