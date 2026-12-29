# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL · Y-maze: on-demand reports from the data saved by the analysis.

The analysis of a session only saves data: the results log (resultados.jsonl, one row per video with the
identification data from the validation) and, per video, the frame-by-frame trajectory with the body points (nose, head,
centre, tail base and tail tip), the % of the body inside each arm and the background («datos» folder). This module
generates, only for the tests the user chooses in «Reports»:
  · individual (per animal): figures, raw-data Excel (tests, entries and frame by frame) and PDF report;
  · global: Excel with the raw data laid out as a pivot table (variables in rows and in columns, one value per
    animal in each cell and the group summary with formulas), global figures with the same layout and PDF report.
Each animal contributes a single value per cell (the mean of its tests in that cell), so that n = animals (Lazic, 2010).
Author: Humberto Martínez-Orozco."""
import os
import re
import csv
import json
import math
import time
import numpy as np

import abril_reportes_comun as MR
import abril_idioma as _IDIOMA; _IDIOMA.instalar(tk_tambien=False)  # translated Excel/PDF/figures when English is selected

FASES = {'ymaze': 'Laberinto en Y'}
ESTADISTICOS = MR.ESTADISTICOS
GRIS = '#6B7280'; AZUL = '#1F3F8C'; TINTA = '#1f2937'
COL_ARM = {'A': '#E63C3C', 'B': '#3CAA3C', 'C': '#1E78DC', 'centro': '#9CA3AF'}
COL_TRI = {'S': '#3b528b', 'a': '#21918c', 'r': '#bddf26'}          # SAP, AAR, SAR (viridis, as the trajectory maps)
TXT_TRI = {'S': 'white', 'a': 'white', 'r': 'black'}                  # text on each colour
DPI = 220
W = 7.0                                                              # width of the figures = width of the report text

# measures for the pivot table: (key, name, decimals)
VALORES_ALT = [
    ('pct_alternancia', '% de alternancia espontánea', 1), ('entradas_totales', 'Entradas totales', 0),
    ('alternancias', 'Alternancias (tripletas ABC)', 0), ('IACG', 'IACG (alternancia corregida por giro)', 2),
    ('alternancia_sobre_sesgo_pp', 'Alternancia sobre la esperada por el sesgo de giro (pp)', 1),
    ('SAP_pct', 'SAP (%)', 1), ('AAR_pct', 'AAR: regreso al brazo alterno (%)', 1), ('SAR_pct', 'SAR: regreso al mismo brazo (%)', 1),
    ('reentradas_mismo_brazo', 'Reentradas al mismo brazo', 0), ('latencia_primera_entrada_s', 'Latencia a la primera entrada (s)', 1),
    ('racha_alternancias_max', 'Racha máxima de alternancias', 0), ('entropia_brazos', 'Entropía del uso de los brazos', 2),
    ('sesgo_giro_derecha', 'Proporción de giros a la derecha', 2), ('permanencia_media_brazo_s', 'Permanencia media en un brazo (s)', 2),
]
VALORES_BRAZOS = [
    ('entradas_A', 'Entradas al brazo A', 0), ('entradas_B', 'Entradas al brazo B', 0), ('entradas_C', 'Entradas al brazo C', 0),
    ('tiempo_A_s', 'Tiempo en el brazo A (s)', 1), ('tiempo_B_s', 'Tiempo en el brazo B (s)', 1), ('tiempo_C_s', 'Tiempo en el brazo C (s)', 1),
    ('tiempo_centro_s', 'Tiempo en el centro (s)', 1), ('pct_cuerpo_al_entrar_mediana', '% del cuerpo dentro del brazo al entrar (mediana)', 0),
    ('tiempo_cuerpo_entre_brazo_y_centro_s', 'Tiempo con el cuerpo entre el brazo y el centro (s)', 1),
]
VALORES_LOCO = [
    ('distancia_total_m', 'Distancia recorrida (m)', 2), ('velocidad_media_cm_s', 'Velocidad media (cm/s)', 2),
    ('velocidad_en_movimiento_cm_s', 'Velocidad en movimiento (cm/s)', 2), ('tiempo_inmovil_s', 'Tiempo inmóvil (s)', 1),
    ('pct_tiempo_inmovil', '% del tiempo inmóvil', 1), ('episodios_inmovilidad', 'Episodios de inmovilidad', 0),
    ('indice_habituacion', 'Índice de habituación (último / primer minuto)', 2), ('rectitud', 'Rectitud de la trayectoria', 3),
    ('sinuosidad_deg_cm', 'Sinuosidad (°/cm)', 2), ('giros_90_por_m', 'Giros ≥ 90° por metro', 2), ('regresos_n', 'Regresos (vaivén)', 0),
]
VALORES_POSTURA = [
    ('levantamientos_n', 'Levantamientos (número) (estimación)', 0), ('levantamientos_s', 'Levantamientos (s) (estimación)', 1),
    ('asomadas_total', 'Asomadas a un brazo sin entrar (estimación)', 0), ('barridos_cabeza_quieto_n', 'Barridos de la cabeza estando quieto (estimación)', 0),
    ('estiramientos_n', 'Posturas estiradas (evaluación de riesgo) (estimación)', 0), ('distancia_nariz_m', 'Recorrido de la nariz (m) (estimación)', 2),
    ('exploracion_nariz_quieto_cm', 'Exploración con la nariz estando quieto (cm) (estimación)', 1), ('largo_cuerpo_cm', 'Largo del cuerpo, cabeza–base de la cola (cm) (estimación)', 2),
]
VALORES = VALORES_ALT + VALORES_BRAZOS + VALORES_LOCO + VALORES_POSTURA
VALORES_DEF = {'ymaze': ['pct_alternancia', 'entradas_totales', 'IACG', 'SAP_pct', 'distancia_total_m', 'tiempo_inmovil_s']}
CATEGORICAS = [('estrategia', 'Estrategia de exploración',
                ['memoria', 'estrategia de giro', 'perseverativo / vaivén', 'sin patrón claro', 'insuficiente'],
                {'memoria': '#3b528b', 'estrategia de giro': '#21918c', 'perseverativo / vaivén': '#bddf26',
                 'sin patrón claro': '#9CA3AF', 'insuficiente': '#E5E7EB'}),
               ('primer_brazo', 'Primer brazo visitado', ['A', 'B', 'C'], {k: COL_ARM[k] for k in 'ABC'})]

REFS = [
    'Bak J, Pyeon HI, Seok JI, Choi YS (2017). Effect of rotation preference on spontaneous alternation behavior on Y maze and '
    'introduction of a new analytical method, entropy of spontaneous alternation. Behavioural Brain Research 320:219–224.',
    'Cohen J (1960). A coefficient of agreement for nominal scales. Educational and Psychological Measurement 20:37–46.',
    'Dember WN, Fowler H (1958). Spontaneous alternation behavior. Psychological Bulletin 55:412–428.',
    'Hughes RN (2004). The value of spontaneous alternation behavior (SAB) as a test of retention in pharmacological '
    'investigations of memory. Neuroscience & Biobehavioral Reviews 28:497–505.',
    'Kraeuter AK, Guest PC, Sarnyai Z (2019). The Y-maze for assessment of spatial working and reference memory in mice. '
    'Methods in Molecular Biology 1916:105–111.',
    'Lalonde R (2002). The neurobiological basis of spontaneous alternation. Neuroscience & Biobehavioral Reviews 26:91–104.',
    'Lazic SE (2010). The problem of pseudoreplication in neuroscientific studies: is it affecting your analysis? BMC Neuroscience 11:5.',
    'Prieur EAK, Jadavji NM (2019). Assessing spatial working memory using the spontaneous alternation Y-maze test in aged male '
    'mice. Bio-protocol 9:e3162.',
    'Wall PM, Messier C (2000). Concurrent modulation of anxiety and memory. Behavioural Brain Research 109:229–241.',
    'Wall PM, Messier C (2002). Infralimbic kappa opioid and muscarinic M1 receptor interactions in the concurrent modulation of '
    'anxiety and memory. Psychopharmacology 160:233–244.',
]


# catalogue of figures for the «Reports» window: key, title, what it shows, example image (folder ejemplos_graficos)
GRAF_GLOBAL = [
    ('medidas', 'Medidas elegidas en «Valores», por grupo',
     'Barras por grupo (media ± EE o el resumen elegido) con un punto por animal; una gráfica por medida elegida en «Valores», '
     'organizadas como la tabla dinámica. Línea discontinua: azar (22.2 %) en la alternancia y 0 en el IACG.'),
    ('tripletas', 'Composición de las tripletas',
     'Porcentaje de tripletas SAP (tres brazos distintos), AAR (regreso al brazo alterno) y SAR (regreso al mismo brazo) de cada grupo.'),
    ('iacg', 'Alternancia y sesgo de giro',
     'Alternancia observada frente a la esperada por el sesgo de giro de cada prueba: por encima de la diagonal, el animal alterna '
     'más de lo que explica su sesgo (memoria de trabajo).'),
    ('secuencias', 'Secuencias de entradas',
     'Una fila por prueba con el brazo de cada entrada (color) y la tripleta que cierra cada entrada, agrupadas por grupo.'),
    ('minutos', 'Curso por minuto',
     'Alternancia, entradas y distancia en cada minuto de la prueba: media y dispersión de cada grupo.'),
    ('brazos', 'Uso de los brazos',
     'Entradas y tiempo en cada brazo (A, B, C) y en el centro, por grupo, con un valor por animal.'),
    ('calor', 'Mapas de calor por grupo',
     'Ocupación promedio del centro del cuerpo de cada grupo en el laberinto normalizado, con la misma escala de color en todos los paneles.'),
    ('trayectorias', 'Trayectorias por grupo',
     'Trayectoria del centro del cuerpo de cada animal del grupo, con el formato del reporte individual: color = tiempo de la prueba, '
     '● inicio y ■ fin.'),
    ('locomocion', 'Locomoción y forma de la trayectoria',
     'Distancia, velocidad, inmovilidad, habituación y forma de la trayectoria por grupo, con un punto por animal.'),
    ('postura', 'Postura y exploración',
     'Levantamientos, asomadas sin entrar, barridos de la cabeza, posturas estiradas y exploración con la nariz por grupo.'
     ' Estimación no validada: se infiere de la silueta vista desde arriba con umbrales heurísticos y no se ha comparado con un observador.'),
    ('categoricas', 'Estrategia y primer brazo',
     'Porcentaje de pruebas de cada grupo con cada estrategia de exploración y con cada primer brazo visitado.'),
]
GRAF_GLOBAL_DEF = ['medidas', 'tripletas']
GRAF_IND = [
    ('curso', 'Curso de las pruebas del animal',
     'Alternancia, entradas y distancia en cada prueba del animal, en orden cronológico (requiere dos o más pruebas).'),
    ('mapas', 'Instantánea, trayectoria y mapas de calor',
     'Por prueba: fotograma del video con las zonas de los brazos y los puntos del cuerpo, trayectoria coloreada por el tiempo y '
     'mapas de calor del centro del cuerpo y de la nariz.'),
    ('secuencia', 'Curso de la prueba',
     'Por prueba: zona ocupada con cada entrada y su tripleta, alternancia acumulada, % del cuerpo dentro de cada brazo y distancia por minuto.'),
]
# global figures applied to one animal (each test of the animal is a «group»): title and caption in the individual report
GRAF_POR_PRUEBA = {
    'medidas': ('Medidas elegidas, por prueba', 'Las medidas elegidas en «Valores», una barra por prueba del animal.'),
    'tripletas': ('Composición de las tripletas por prueba', '% de tripletas SAP, AAR y SAR en cada prueba del animal.'),
    'iacg': ('Alternancia y sesgo de giro por prueba',
             'Cada prueba del animal como un punto: alternancia observada frente a la esperada por su sesgo de giro.'),
    'secuencias': ('Secuencias de entradas por prueba', 'Una fila por prueba del animal con el brazo de cada entrada y la tripleta que cierra.'),
    'minutos': ('Curso por minuto de cada prueba', 'Alternancia, entradas y distancia en cada minuto, una línea por prueba del animal.'),
    'brazos': ('Uso de los brazos por prueba', 'Entradas y tiempo en cada brazo y en el centro en cada prueba del animal.'),
    'calor': ('Mapas de calor por prueba',
              'Mapa de calor del centro del cuerpo de cada prueba del animal en un solo panel, con la misma escala de color.'),
    'trayectorias': ('Trayectorias por prueba',
                     'Trayectoria del centro del cuerpo de cada prueba del animal en un solo panel (color = tiempo; ● inicio, ■ fin).'),
    'locomocion': ('Locomoción y forma de la trayectoria por prueba',
                   'Distancia, velocidad, inmovilidad, habituación y forma de la trayectoria en cada prueba del animal.'),
    'postura': ('Postura y exploración por prueba',
                'Levantamientos, asomadas sin entrar, barridos de la cabeza, posturas estiradas y exploración con la nariz en cada prueba '
                'del animal. Estimación no validada: se infiere de la silueta vista desde arriba con umbrales heurísticos y no se ha '
                'comparado con un observador.'),
    'categoricas': ('Estrategia y primer brazo por prueba', 'Estrategia de exploración y primer brazo visitado en cada prueba del animal.'),
}
GRAF_IND_DEF = ['curso', 'mapas', 'secuencia']


def graficos(fase=None):
    return [(k, t) for k, t, _ in GRAF_GLOBAL]


def graficos_def(fase=None):
    return list(GRAF_GLOBAL_DEF)


def graficos_ind(fase=None):
    return list(GRAF_IND)


def ejemplo(base):
    """Path of the example image of a figure in the interface language (or None)."""
    import sys as _sys
    raiz = getattr(_sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    try:
        idi = _IDIOMA.idioma()
    except Exception:
        idi = 'es'
    for sub in (idi, 'es', 'en'):
        for x in ('jpg', 'png'):
            p = os.path.join(raiz, 'ejemplos_graficos', sub, '%s.%s' % (base, x))
            if os.path.exists(p):
                return p
    return None


def valores(fase=None):
    return VALORES


def categoricas(fase=None):
    return CATEGORICAS


# ============================================================================ datos
def _leer(jl):
    out = {}
    if not os.path.exists(jl):
        return []
    for line in open(jl, encoding='utf-8'):
        try:
            r = json.loads(line)
        except Exception:
            continue
        if 'error' in r:
            continue
        out[os.path.normcase(os.path.abspath(r.get('ruta') or r.get('archivo') or ''))] = r
    return list(out.values())


def _num(v):
    try:
        if v is None or v == '' or isinstance(v, bool):
            return None
        x = float(v)
        return x if np.isfinite(x) else None
    except Exception:
        return None


def iacg_de(r):
    v = _num(r.get('IACG'))
    if v is not None:
        return v
    try:
        import abril_analisis as AN
        if (_num(r.get('n_tripletas')) or 0) < AN.A['min_tripletas_estrategia']:
            return None
        e = _num(r.get('SAP_esperado_por_sesgo_pct')); x = _num(r.get('alternancia_sobre_sesgo_pp'))
        return AN.iacg(e + x, e) if e is not None and x is not None else None
    except Exception:
        return None


def archivo_datos(r, tipo):
    """Path of a video's trajectory (CSV) or background (JPG)."""
    b = os.path.splitext(r.get('archivo') or '')[0]
    d = r.get('_dir') or ''
    p = os.path.join(d, 'datos', b + ('_trayectoria.csv' if tipo == 'tray' else '_fondo.jpg'))
    return p if os.path.exists(p) else None


def cargar_filas(ses, fase='ymaze', log=print):
    """Analysed tests of the session (latest analysis of each video) with the current identification data."""
    rows = _leer(ses.jsonl)
    lista = {os.path.normcase(os.path.abspath(v['ruta'])) for v in ses.videos}
    if lista:
        rows = [r for r in rows if os.path.normcase(os.path.abspath(r.get('ruta') or r.get('archivo') or '')) in lista]
    for r in rows:
        try:
            ses.aplicar(r)
        except Exception:
            pass
        r['_dir'] = ses.resultados
        r['_serie_ok'] = archivo_datos(r, 'tray') is not None
        r['IACG'] = iacg_de(r)
        if r.get('estrategia'):                      # short category (the full text stays in «estrategia_detalle»)
            r.setdefault('estrategia_detalle', r['estrategia'])
            r['estrategia'] = str(r['estrategia']).split(' (')[0].strip()
        if r.get('fecha'):
            r['fecha'] = str(r['fecha'])[:10]
    rows.sort(key=orden_clave)
    return rows


def orden_cronologico(r):
    """Tests of one animal in time order: date of the test, then month of treatment, then file name."""
    m = _num(r.get('tiempo_meses'))
    return (str(r.get('fecha') or '9999'), m if m is not None else 10 ** 6, str(r.get('archivo') or ''))


def orden_clave(r):
    return (r.get('orden') if isinstance(r.get('orden'), int) else 10 ** 6, str(r.get('fecha') or ''), str(r.get('archivo') or ''))


def animal(r):
    return MR.animal(r)


def variables(ses):
    """Variables for the rows and columns of the pivot table: (key, name)."""
    out = [('genotipo', 'Genotipo'), ('tratamiento', 'Tratamiento'), ('sexo', 'Sexo'), ('cepa', 'Cepa')]
    hay_mes = False
    for c in ses.d.get('campos_extra', []):
        out.append((c['clave'], c['nombre']))
        hay_mes |= bool(re.search(r'\bmes(es)?\b', (c.get('nombre') or '').lower()))
    if not hay_mes:
        out.append(('tiempo_meses', 'Mes de tratamiento'))
    out += [('fecha', 'Fecha de la prueba'), ('animal', 'Animal')]
    return out


# pivot-table utilities
_txt, combo, _clave_orden, estad, fmt, texto_celda, por_animal, tabla = (MR._txt, MR.combo, MR._clave_orden, MR.estad, MR.fmt,
                                                                       MR.texto_celda, MR.por_animal, MR.tabla)
_slug = MR._slug


def etiqueta(t, claves=None, nombres=None):
    if not t:
        return 'Todos'
    if claves and nombres and len(claves) == 1 and claves[0] not in ('genotipo', 'tratamiento', 'sexo', 'cepa', 'animal'):
        return '%s %s' % (nombres.get(claves[0], claves[0]), t[0])
    return ' · '.join(t)


# ============================================================================ figure style
def _plt():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update(MR.PRISM)
    return plt


def _guardar(fig, path):
    plt = _plt()
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    try:
        import abril_reportes_comun as NR
        NR.sin_solapes(fig)                 # no text overlaps another before saving
    except Exception:
        pass
    fig.savefig(path, dpi=DPI, bbox_inches='tight', facecolor='white', pad_inches=0.04)
    plt.close(fig)
    return path


def _cb(fig, ax, im, label):
    try:
        import abril_reportes_comun as NR
        return NR._cb(fig, ax, im, label)
    except Exception:
        cb = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.03); cb.set_label(label, fontsize=6); cb.ax.tick_params(labelsize=5.5)
        return cb


def _cb_grupo(fig, im, label):
    """Colour bar shared by the panels of a group figure, with the same style as the individual figures."""
    cax = fig.add_axes([0.9, 0.25, 0.015, 0.5])
    cb = fig.colorbar(im, cax=cax); cb.set_label(label, fontsize=6); cb.ax.tick_params(labelsize=5.5)
    try:
        from matplotlib.ticker import MaxNLocator, FormatStrFormatter
        cb.locator = MaxNLocator(4); cb.update_ticks()
        vmax = float(np.nanmax(np.abs(cb.get_ticks()))) if len(cb.get_ticks()) else 1
        cb.ax.yaxis.set_major_formatter(FormatStrFormatter('%.2f' if vmax < 1 else '%.1f' if vmax < 10 else '%.0f'))
    except Exception:
        pass
    return cb


def _tono(col, f=0.72):
    """Lighter fill of a colour (bars: the point of each animal stays visible on top)."""
    import matplotlib.colors as mc
    r, g, b = mc.to_rgb(col)
    return (r + (1 - r) * (1 - f), g + (1 - g) * (1 - f), b + (1 - b) * (1 - f))


def estilo_grupo(i, R, personal=None, n=None):
    return MR.estilo_grupo(i, R, personal, n)


# ============================================================================ trajectories and normalised maze
def trayectoria(r):
    """Series of a video: test time (s), centre (px), nose/head/base/tip (px), zone and % of the body per arm."""
    p = archivo_datos(r, 'tray')
    if not p:
        return None
    cols = {}
    with open(p, encoding='utf-8') as fh:
        rd = csv.reader(fh)
        hdr = next(rd)
        for k in hdr:
            cols[k] = []
        for row in rd:
            for k, v in zip(hdr, row):
                cols[k].append(v)
    f = lambda k: np.array([_num(x) if _num(x) is not None else np.nan for x in cols.get(k, [])], float) if k in cols else None
    s = dict(t=f('tiempo_prueba_s'), x=f('x_px'), y=f('y_px'), zona=np.array(cols.get('zona', []), object))
    for nm, kx in (('nariz', 'nariz'), ('cabeza', 'cabeza'), ('base', 'base_cola'), ('punta', 'punta_cola')):
        X, Y_ = f(kx + '_x_px'), f(kx + '_y_px')
        s[nm] = np.column_stack([X, Y_]) if X is not None else None
    s['largo'] = f('largo_cabeza_base_cola_cm')
    s['pct'] = np.column_stack([f('pct_cuerpo_%s' % a) for a in 'ABC']) if 'pct_cuerpo_A' in cols else None
    s['xy'] = np.column_stack([s['x'], s['y']])
    if s['t'] is None or not len(s['t']):
        return None
    s['dt'] = float(np.nanmedian(np.diff(s['t']))) if len(s['t']) > 1 else 1 / 30
    return s


def geometria(r):
    try:
        g = json.loads(r['geom']) if isinstance(r.get('geom'), str) else dict(r['geom'])
        g['Ls'] = g.get('Ls') or [g['L']] * 3
        return g
    except Exception:
        return None


def canon(r, s, P=None):
    """Points on the normalised maze (cm; A top, B bottom-left, C bottom-right)."""
    import abril_analisis as AN
    g = geometria(r); sc = _num(r.get('escala_px_cm'))
    if g is None or sc is None or s is None:
        return None
    P = s['xy'] if P is None else P
    out = np.full_like(P, np.nan, dtype=float)
    ok = np.isfinite(P).all(1)
    if ok.sum() < 2:
        return out
    out[ok] = AN.canonical_xy(P[ok], g, sc)
    return out


def _canon_edges():
    import abril_analisis as AN
    R = AN.A['arm_len_cm'] + 3; b = AN.A['heat_bin_cm']
    return np.arange(-R, R + b, b), R


def densidad(Pc, dt):
    """Time (s) per 0.5 × 0.5 cm cell on the normalised maze, smoothed."""
    import cv2
    import abril_analisis as AN
    edges, R = _canon_edges()
    ok = np.isfinite(Pc).all(1)
    H, _, _ = np.histogram2d(Pc[ok, 1], Pc[ok, 0], bins=[edges, edges])
    H = cv2.GaussianBlur((H * dt).astype(np.float32), (0, 0), AN.A['heat_sigma_cm'] / AN.A['heat_bin_cm'])
    return H


def contorno_canon(margen=0.0):
    """Exact polygon of the normalised maze (cm): union of the three arms of width arm_width_cm; the inner vertices
    are the crossings of the walls of neighbouring arms."""
    import abril_analisis as AN
    hw = AN.A['arm_width_cm'] / 2 + 0.6 + margen; L = AN.A['arm_len_cm'] + 0.5 + margen
    U = [AN._unit(AN.CANON[k]) for k in range(3)]
    pts = []
    orden = sorted(range(3), key=lambda k: math.atan2(U[k][1], U[k][0]))
    for i, k in enumerate(orden):
        j = orden[(i + 1) % 3]
        u, w = np.array(U[k]), np.array(U[j])
        v = np.array([u[1], -u[0]])
        e1, e2 = u * L + v * hw, u * L - v * hw
        bis = (u + w) / np.linalg.norm(u + w); cosm = float(np.dot(bis, u))
        corner = bis * hw / max(1e-6, math.sqrt(1 - cosm ** 2))
        # the end closest to the crossing with the next arm goes last
        a_, b_ = (e1, e2) if np.linalg.norm(e1 - corner) > np.linalg.norm(e2 - corner) else (e2, e1)
        pts += [a_, b_, corner]
    return np.array(pts)


def _mascara():
    import abril_analisis as AN
    edges, R = _canon_edges()
    return AN.canonical_outline_mask(edges), edges, R


def y_canon(ax, fondo=True, letras=True, color='#374151', triangulo=True, lw=0.9):
    """Draws the normalised maze: outline, central triangle (start of the arms) and letters."""
    import abril_analisis as AN
    mask, edges, R = _mascara()
    ctr = (edges[:-1] + edges[1:]) / 2
    from matplotlib.patches import Polygon as MPoly
    P = contorno_canon()
    if fondo:
        ax.add_patch(MPoly(P, closed=True, fc='#F3F4F6', ec='none', zorder=0))
    ax.add_patch(MPoly(P, closed=True, fill=False, ec=color, lw=lw, joinstyle='round', zorder=4))
    if triangulo:
        hw = AN.A['arm_width_cm'] / 2
        m = 0.577 * hw
        U = [AN._unit(AN.CANON[k]) for k in range(3)]
        V = []
        for k in range(3):
            j = (k + 1) % 3
            V.append(np.linalg.solve(np.array([U[k], U[j]]), np.array([m, m])))
        V.append(V[0]); V = np.array(V)
        ax.plot(V[:, 0], V[:, 1], color=color, lw=0.6, ls=(0, (2, 2)))
    if letras:
        for k, lab in enumerate('ABC'):
            u = AN._unit(AN.CANON[k]); p = u * (AN.A['arm_len_cm'] + 4.5)
            ax.text(p[0], p[1], lab, ha='center', va='center', fontsize=10, fontweight='bold', color=COL_ARM[lab])
    ax.set_xlim(-R * 1.05, R * 1.05); ax.set_ylim(R * 0.78, -R * 1.12); ax.set_aspect('equal')
    ax.set_xticks([]); ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)
    return mask, edges, R


def mapa_calor_ax(fig, ax, M, titulo, vmax=None, etiqueta_cb='% del tiempo por celda de 0.25 cm²', cbar=True):
    """Heat map on the normalised maze with the object-recognition colour scale (jet: dark blue =
    none → cyan → yellow → red = maximum); outside the apparatus, white."""
    plt = _plt()
    from matplotlib.patches import Polygon as MPoly
    mask, edges, R = _mascara()
    vmax = vmax or max(1e-9, float(np.percentile(M[mask], 99.5)) if mask.any() else float(M.max()))
    # the whole frame is drawn and clipped with the exact outline of the Y (smooth edges, no steps)
    im = ax.imshow(M, cmap='jet', vmin=0, vmax=vmax, extent=(-R, R, R, -R), interpolation='bilinear')
    clip = MPoly(contorno_canon(), closed=True, transform=ax.transData, fc='none', ec='none')
    ax.add_patch(clip); im.set_clip_path(clip)
    y_canon(ax, fondo=False, color='white', lw=0.8)
    ax.set_title(titulo, fontsize=8)
    if cbar:
        _cb(fig, ax, im, etiqueta_cb)
    return im


def _tray_linea(ax, Pc, t, tmax, ms=5):
    """One trajectory drawn with the style of the individual report: colour = test time (viridis), start ●, end ■."""
    from matplotlib.collections import LineCollection
    ok = np.isfinite(Pc).all(1)
    seg_ok = ok[:-1] & ok[1:] & (np.hypot(*np.diff(Pc, axis=0).T) < 8.0)
    segs = np.stack([Pc[:-1], Pc[1:]], 1)[seg_ok]
    lc = LineCollection(segs, cmap='viridis', linewidths=0.6)
    lc.set_array(np.asarray(t)[:-1][seg_ok]); lc.set_clim(0, tmax)
    ax.add_collection(lc)
    idx = np.flatnonzero(ok)
    if len(idx):
        ax.plot(*Pc[idx[0]], 'o', ms=ms, mfc='#16A34A', mec='white', mew=0.7, zorder=5)
        ax.plot(*Pc[idx[-1]], 's', ms=ms, mfc='#DC2626', mec='white', mew=0.7, zorder=5)
    return lc


def tray_canon_ax(fig, ax, Pc, t, titulo, cbar=True):
    """Trajectory of the body centre on the normalised maze (colour = time; start ●, end ■)."""
    y_canon(ax)
    lc = _tray_linea(ax, Pc, t, max(float(np.nanmax(t)) if len(t) else 1, 1))
    ax.set_title(titulo, fontsize=8)
    if cbar:
        _cb(fig, ax, lc, 'Tiempo de prueba (s)')
    return lc


# ============================================================================ figuras individuales
def _instantanea(r, s):
    """Video frame at the moment of the most typical entry, with the apparatus and the five body points."""
    import cv2
    import abril_ymaze as Y
    vp = r.get('ruta')
    if not vp or not os.path.exists(vp) or s is None or s.get('nariz') is None:
        return None
    try:
        det = json.loads(r.get('entradas_detalle') or '[]')
    except Exception:
        det = []
    t0s = _num(r.get('inicio_prueba_s')) or 0.0
    ok = np.isfinite(s['nariz']).all(1) & np.isfinite(s['base']).all(1) & np.isfinite(s['punta']).all(1)
    if not ok.any():
        ok = np.isfinite(s['nariz']).all(1) & np.isfinite(s['base']).all(1)
    if not ok.any():
        return None
    k = int(np.flatnonzero(ok)[len(np.flatnonzero(ok)) // 2])
    if det:                                         # near the middle of an entry (body inside the arm)
        for e in det[len(det) // 2:] + det[:len(det) // 2]:
            j = int(np.searchsorted(s['t'], e[0] + min(1.0, (e[3] or 1) / 2)))
            if j < len(ok) and ok[j]:
                k = j; break
    cap = cv2.VideoCapture(vp); fps = cap.get(cv2.CAP_PROP_FPS) or 30
    cap.set(cv2.CAP_PROP_POS_MSEC, (t0s + float(s['t'][k])) * 1000.0)
    ok2, fr = cap.read(); cap.release()
    if not ok2:
        return None
    g = geometria(r)
    if g is not None and g.get('res') and fr.shape[1] != int(g['res'][0]):
        fr = cv2.resize(fr, (int(g['res'][0]), int(g['res'][1])), interpolation=cv2.INTER_AREA)   # working resolution
    sc = max(1.0, 640 / max(fr.shape[:2]))
    im = cv2.resize(fr, None, fx=sc, fy=sc, interpolation=cv2.INTER_CUBIC)
    if g is not None:
        try:
            Y.draw_maze(im, Y.geometria_desde_manual(g, fr.shape), sc)
        except Exception:
            pass
    pts = [s['nariz'][k], s['cabeza'][k], s['xy'][k], s['base'][k], s['punta'][k]]
    q = [None if not np.isfinite(p).all() else tuple(np.int32(np.array(p) * sc)) for p in pts]
    for a_, b_ in ((0, 1), (1, 2), (2, 3), (3, 4)):
        if q[a_] is not None and q[b_] is not None:
            cv2.line(im, q[a_], q[b_], (255, 255, 255), 1, cv2.LINE_AA)
    for p, cc in zip(q, Y.BP_COL):
        if p is not None:
            cv2.circle(im, p, 4, cc, -1, cv2.LINE_AA); cv2.circle(im, p, 4, (255, 255, 255), 1, cv2.LINE_AA)
    # crop around the apparatus
    if g is not None:
        c = np.array(g['c']) * sc; Rr = (max(g['Ls']) + 48) * sc
        x0, y0 = int(max(0, c[0] - Rr)), int(max(0, c[1] - Rr)); x1, y1 = int(min(im.shape[1], c[0] + Rr)), int(min(im.shape[0], c[1] + Rr))
        im = im[y0:y1, x0:x1]
    pc = s['pct'][k] if s.get('pct') is not None else None
    txt = ''
    if pc is not None and np.isfinite(pc).all():
        a = int(np.argmax(pc)); txt = 'cuerpo en %s: %.0f %%' % ('ABC'[a], pc[a]) if pc[a] > 2 else 'cuerpo en el centro'
    return im[..., ::-1], float(s['t'][k]), txt


def fig_mapas(r, s, path):
    """A. Snapshot with the body points, B. trajectory, C. heat map of the centre and D. of the nose."""
    plt = _plt()
    Pc = canon(r, s)
    if Pc is None:
        return None
    fig = plt.figure(figsize=(W, 6.4))
    gs = fig.add_gridspec(2, 2, left=0.04, right=0.88, top=0.93, bottom=0.05, wspace=0.42, hspace=0.25)
    a = fig.add_subplot(gs[0, 0])
    ins = None
    try:
        ins = _instantanea(r, s)
    except Exception:
        ins = None
    if ins is not None:
        a.imshow(ins[0]); a.set_title('A. Instantánea (t = %.1f s; %s)' % (ins[1], ins[2]) if ins[2] else 'A. Instantánea (t = %.1f s)' % ins[1], fontsize=8)
        import abril_ymaze as Y
        from matplotlib.lines import Line2D
        hs = [Line2D([], [], marker='o', ls='', mfc='#%02x%02x%02x' % c[::-1], mec='white', ms=5, label=n)
              for c, n in zip(Y.BP_COL, Y.BP_NOMBRES)]
        a.legend(handles=hs, loc='upper center', bbox_to_anchor=(0.5, -0.01), ncol=3, fontsize=5.8, handletextpad=0.2, columnspacing=0.8)
    else:
        a.text(0.5, 0.5, 'Instantánea no disponible\n(video no encontrado)', ha='center', va='center', fontsize=7, color=GRIS,
               transform=a.transAxes)
        a.set_title('A. Instantánea', fontsize=8)
    a.set_xticks([]); a.set_yticks([])
    for sp in a.spines.values():
        sp.set_visible(False)
    b = fig.add_subplot(gs[0, 1])
    tray_canon_ax(fig, b, Pc, s['t'], 'B. Trayectoria del centro del cuerpo')
    for q, (P, ttl) in enumerate(((Pc, 'C. Mapa de calor del centro del cuerpo'),
                                  (canon(r, s, s['nariz']) if s.get('nariz') is not None else None, 'D. Mapa de calor de la nariz'))):
        ax = fig.add_subplot(gs[1, q])
        if P is None:
            ax.axis('off'); continue
        D = densidad(P, s['dt']); T = max(1e-9, len(s['t']) * s['dt'])
        mapa_calor_ax(fig, ax, 100 * D / T, ttl)
    return _guardar(fig, path)


def fig_secuencia(r, s, path):
    """Time course of the test: occupied zone, entries with their triplet, cumulative % alternation, % of the body in
    each arm and distance per minute."""
    plt = _plt()
    from matplotlib.patches import Patch
    from matplotlib.lines import Line2D
    try:
        det = json.loads(r.get('entradas_detalle') or '[]')
    except Exception:
        det = []
    if not det and not r.get('entradas_tiempos'):
        return None
    if not det:
        det = [[t, a, None, None, ''] for t, a in json.loads(r['entradas_tiempos'])]
    T = float(np.nanmax(s['t'])) if s is not None else max(e[0] for e in det) + 5
    fig = plt.figure(figsize=(W, 6.0))
    gs = fig.add_gridspec(4, 1, height_ratios=[1.15, 0.9, 1.25, 1.0], left=0.09, right=0.97, top=0.94, bottom=0.08, hspace=0.72)
    a = fig.add_subplot(gs[0])
    # occupied zone (bands) and entries
    if s is not None:
        z = s['zona']; t = s['t']
        cur = None; t0 = 0.0
        for i in range(len(t) + 1):
            zz = z[i] if i < len(t) else None
            if zz != cur:
                if cur is not None:
                    a.axvspan(t0, t[i - 1] if i - 1 < len(t) else T, ymin=0.05, ymax=0.55, color=COL_ARM.get(cur, '#E5E7EB'),
                              alpha=0.85 if cur in 'ABC' else 0.35, lw=0)
                cur = zz; t0 = t[i] if i < len(t) else T
    for i, e in enumerate(det):
        a.text(e[0], 0.78, e[1], ha='center', va='center', fontsize=6.3, fontweight='bold', color=COL_ARM[e[1]])
        if e[4]:
            a.plot([e[0]], [0.97], marker='v', ms=4, color=COL_TRI[e[4]], mec='none')
    a.set_xlim(0, T); a.set_ylim(0, 1.05); a.set_yticks([])
    a.set_title('A. Zona ocupada y entradas (letra = brazo; ▼ = tripleta que cierra: SAP, AAR o SAR)', fontsize=8, loc='left')
    a.spines['left'].set_visible(False)
    hs = [Patch(color=COL_ARM[k], label='Brazo ' + k) for k in 'ABC'] + [Patch(color=COL_ARM['centro'], alpha=0.35, label='Centro')] + \
         [Line2D([], [], marker='v', ls='', color=COL_TRI[k], label=n) for k, n in (('S', 'SAP'), ('a', 'AAR'), ('r', 'SAR'))]
    a.legend(handles=hs, loc='upper center', bbox_to_anchor=(0.5, -0.18), ncol=7, fontsize=6.2, handlelength=1.2)
    # cumulative % alternation
    b = fig.add_subplot(gs[1])
    seq = ''.join(e[1] for e in det)
    xs, ys = [], []
    for i in range(2, len(seq)):
        alt = sum(1 for j in range(i - 1) if len(set(seq[j:j + 3])) == 3)
        xs.append(det[i][0]); ys.append(100.0 * alt / (i - 1))
    if xs:
        b.step(xs, ys, where='post', color=AZUL, lw=1.4)
    b.axhline(22.2, color=GRIS, lw=0.7, ls='--')
    b.text(T, 22.2, ' azar (2/9)', fontsize=6, color=GRIS, va='center', ha='left')
    b.set_xlim(0, T); b.set_ylim(0, 100); b.set_ylabel('% alternancia', fontsize=7)
    b.set_title('B. Alternancia acumulada', fontsize=8, loc='left')
    # % of the body inside each arm
    c = fig.add_subplot(gs[2])
    if s is not None and s.get('pct') is not None:
        Pp = np.nan_to_num(s['pct'])
        c.stackplot(s['t'], Pp[:, 0], Pp[:, 1], Pp[:, 2], colors=[COL_ARM[k] for k in 'ABC'], alpha=0.8, lw=0)
        c.set_ylim(0, 100)
    c.set_xlim(0, T); c.set_ylabel('% del cuerpo', fontsize=7)
    c.set_title('C. Porcentaje del cuerpo (sin la cola) dentro de cada brazo; el resto está en el centro', fontsize=8, loc='left')
    d = fig.add_subplot(gs[3])
    mins = sorted(int(m.group(1)) for k in r for m in [re.match(r'dist_min(\d+)_m$', k)] if m)
    if mins:
        v = [_num(r.get('dist_min%d_m' % m_)) or 0 for m_ in mins]
        d.bar(mins, v, color='#93C5FD', edgecolor=AZUL, width=0.7)
        d.set_xticks(mins)
    d.set_xlabel('Minuto de la prueba', fontsize=7); d.set_ylabel('m', fontsize=7)
    d.set_title('D. Distancia recorrida por minuto', fontsize=8, loc='left')
    for ax in (b, c):
        ax.tick_params(labelsize=6.5)
    return _guardar(fig, path)


def fig_curso_animal(rr, path, nombres):
    """Animal with several tests (e.g. each month): % alternation, entries and distance in each test."""
    plt = _plt()
    if len(rr) < 2:
        return None
    rr = sorted(rr, key=orden_cronologico)
    fig, axs = plt.subplots(1, 3, figsize=(W, 2.3))
    lab = [_et_prueba(r) for r in rr]
    x = np.arange(len(rr))
    for ax, (k, n) in zip(axs, (('pct_alternancia', '% de alternancia'), ('entradas_totales', 'Entradas'),
                                 ('distancia_total_m', 'Distancia (m)'))):
        v = [_num(r.get(k)) for r in rr]
        ax.plot(x, [np.nan if q is None else q for q in v], '-o', color=AZUL, ms=4, mfc='white', lw=1.2)
        ax.set_xticks(x); ax.set_xticklabels(lab, rotation=30, ha='right', fontsize=6)
        ax.set_title(n, fontsize=8, loc='left'); ax.grid(False)
    axs[0].axhline(22.2, color='#555555', lw=0.8, ls='--', zorder=0)
    fig.tight_layout()
    return _guardar(fig, path)


def _et_prueba(r):
    m = r.get('tiempo_meses')
    f = str(r.get('fecha') or '')[:10]
    return ('mes %s · %s' % (_txt(m), f) if m not in (None, '') else f) or os.path.splitext(r.get('archivo', ''))[0][-16:]


# ============================================================================ global figures
def fig_valores(rows, claves, filas, cols, cual, nombres, path, titulo='', personal=None, por_prueba=False):
    """One plot per measure, laid out as the pivot table. Without columns: bars (mean) with the spread and one point
    per animal; with columns (e.g. month): lines per group. Common legend below."""
    plt = _plt()
    VV = {k: (n, d) for k, n, d in VALORES}
    claves = [k for k in claves if k in VV]
    if not claves:
        return None
    nc = min(3, len(claves)); nr = int(math.ceil(len(claves) / nc))
    fig, axs = plt.subplots(nr, nc, figsize=(W, 2.35 * nr + 0.55), squeeze=False)
    Rs_all = sorted({combo(r, filas) for r in rows}, key=_clave_orden)
    Cs_all = sorted({combo(r, cols) for r in rows}, key=_clave_orden)
    rng = np.random.default_rng(3)
    for ax, k in zip(axs.ravel(), claves):
        Rs, Cs, cel, pa = tabla(rows, k, filas, cols, cual)
        if not cols:
            for i, R in enumerate(Rs_all):
                col, mk, _ = estilo_grupo(i, R, personal, len(Rs_all))
                c = cel.get((R, ())) if (R, ()) in cel else cel.get((R, Cs_all[0])) if Cs_all else None
                vals = [v for (r_, c_, a_), v in pa.items() if r_ == R]
                if c and c[2]:
                    ax.bar(i, c[0], facecolor=_tono(col), width=0.62, edgecolor='black', lw=1.1, zorder=1)
                    if c[1] is not None:
                        ax.errorbar(i, c[0], yerr=c[1], color='black', capsize=4, capthick=1.1, lw=1.1, zorder=2)
                if vals:
                    ax.scatter(np.full(len(vals), i) + rng.uniform(-.14, .14, len(vals)), vals, s=18, color=col, marker=mk,
                               zorder=3, edgecolor='black', linewidth=0.6)
            ax.set_xticks(range(len(Rs_all)))
            ax.set_xticklabels(['G%d' % (i + 1) if len(Rs_all) > 1 else etiqueta(Rs_all[0]) for i in range(len(Rs_all))],
                               fontsize=7, fontweight='bold')
        else:
            numerico = len(cols) == 1 and all(MR._float(c[0]) is not None for c in Cs_all)
            xs_all = [(MR._float(c[0]) if numerico else i) for i, c in enumerate(Cs_all)]
            for i, R in enumerate(Rs_all):
                col, mk, ls = estilo_grupo(i, R, personal, len(Rs_all))
                xs, ms, es = [], [], []
                for j, C in enumerate(Cs_all):
                    c = cel.get((R, C))
                    if c and c[2]:
                        xs.append(xs_all[j]); ms.append(c[0]); es.append(c[1] if c[1] is not None else 0)
                        v = [vv for (r_, c_, a_), vv in pa.items() if r_ == R and c_ == C]
                        off = (i - (len(Rs_all) - 1) / 2) * (0.06 if numerico else 0.08)
                        ax.scatter(np.full(len(v), xs_all[j] + off), v, s=7, color=col, alpha=0.45, lw=0, zorder=2)
                if not xs:
                    continue
                off = (i - (len(Rs_all) - 1) / 2) * (0.06 if numerico else 0.08)
                ax.errorbar(np.array(xs, float) + off, ms, yerr=es, color=col, marker=mk, ls=ls if len(xs) > 1 else 'none', lw=1.6,
                            ms=5, capsize=3.5, capthick=1.1, mec='black', mew=0.7, zorder=3)
            if numerico:
                ax.set_xticks(xs_all); ax.set_xlabel(nombres.get(cols[0], cols[0]), fontsize=7)
            else:
                ax.set_xticks(range(len(Cs_all)))
                ax.set_xticklabels([etiqueta(c) for c in Cs_all], fontsize=6.5, rotation=30 if len(Cs_all) > 3 else 0,
                                   ha='right' if len(Cs_all) > 3 else 'center')
        if k == 'pct_alternancia':
            ax.axhline(22.2, color='#555555', lw=0.8, ls='--', zorder=0)
        if k == 'IACG':
            ax.axhline(0, color='#555555', lw=0.8, ls='--', zorder=0)
        ax.set_title(VV[k][0], fontsize=7.6, loc='left')
        ax.grid(False); ax.set_axisbelow(True); ax.tick_params(axis='y', labelsize=6.5)
    for ax in axs.ravel()[len(claves):]:
        ax.axis('off')
    from matplotlib.lines import Line2D
    hs = []
    for i, R in enumerate(Rs_all):
        c_, m_, l_ = estilo_grupo(i, R, personal, len(Rs_all))
        pref = ('G%d = ' % (i + 1)) if not cols and len(Rs_all) > 1 else ''
        hs.append(Line2D([], [], color=c_, marker=m_, mec='black', mew=0.6, ls=(l_ if cols else 'none'), lw=1.6, label=pref + etiqueta(R)))
    disp = {'Media ± EE': 'media ± EE', 'Media ± DE': 'media ± DE', 'Mediana (RIC)': 'mediana (barras = RIC)'}[cual]
    fig.suptitle((titulo or 'Medidas por grupo') + (' · una barra por prueba del animal' if por_prueba else ' · %s · un valor por animal' % disp),
                 fontsize=9, x=0.01, ha='left')
    nleg = (len(hs) + 2) // 3
    fig.tight_layout(rect=(0, 0.04 + 0.035 * nleg, 1, 0.95))
    fig.legend(handles=hs, loc='lower center', ncol=min(3, len(hs)), fontsize=7, frameon=False,
               title=' · '.join(nombres.get(f, f) for f in filas) or 'Todos', title_fontsize=7)
    return _guardar(fig, path)


def _grupos(rows, filas, cols):
    Rs = sorted({combo(r, filas) for r in rows}, key=_clave_orden)
    Cs = sorted({combo(r, cols) for r in rows}, key=_clave_orden)
    return Rs, Cs


def fig_mapas_grupo(rows, filas, cols, nombres, path, series, por_prueba=False):
    """Mean heat map by group (and by pivot-table column) on the normalised maze: each animal is
    normalised to the analysed duration (% of time) and contributes one map; same colour scale (jet) in all panels."""
    plt = _plt()
    Rs, Cs = _grupos(rows, filas, cols)
    mats = {}
    for r in rows:
        Pc = series.get(id(r), {}).get('canon')
        if Pc is None:
            continue
        s = series[id(r)]['s']; D = densidad(Pc, s['dt']); T = max(1e-9, len(s['t']) * s['dt'])
        mats.setdefault((combo(r, filas), combo(r, cols)), {}).setdefault(animal(r), []).append(100 * D / T)
    if not mats:
        return None
    M = {k: np.mean([np.mean(v, 0) for v in d.values()], 0) for k, d in mats.items()}
    N = {k: len(d) for k, d in mats.items()}
    mask, edges, R = _mascara()
    vmax = max(float(np.percentile(m[mask], 99.5)) for m in M.values())
    nR, nC = len(Rs), max(1, len(Cs))
    if nC == 1:
        ncol = min(3, nR); nrow = int(math.ceil(nR / ncol)); celdas = [(R_, Cs[0] if Cs else ()) for R_ in Rs]
    else:
        ncol, nrow = nC, nR; celdas = [(R_, C_) for R_ in Rs for C_ in Cs]
    fig = plt.figure(figsize=(W, (W / ncol) * 1.02 * nrow + 0.5))
    fig.subplots_adjust(left=0.02, right=0.88, top=0.93, bottom=0.02, wspace=0.08, hspace=0.18)
    im = None
    for i, (R_, C_) in enumerate(celdas):
        ax = fig.add_subplot(nrow, ncol, i + 1)
        if (R_, C_) not in M:
            ax.axis('off'); continue
        t = etiqueta(R_) + ('\n' + etiqueta(C_, cols, nombres) if cols else '') + ('' if por_prueba else ' (n = %d)' % N[(R_, C_)])
        im = mapa_calor_ax(fig, ax, M[(R_, C_)], t, vmax=vmax, cbar=False)
    if im is not None:
        _cb_grupo(fig, im, '% del tiempo por celda de 0.25 cm²' if por_prueba else '% del tiempo por celda de 0.25 cm² (media de los animales)')
    fig.suptitle('Mapas de calor por %s · laberinto normalizado (A arriba)' % ('prueba' if por_prueba else 'grupo'), fontsize=9, x=0.01, ha='left')
    return _guardar(fig, path)


def fig_trayectorias_grupo(rows, filas, cols, nombres, path, series, por_prueba=False):
    """Trajectories of the body centre by group on the normalised maze, drawn exactly as in the individual report
    (colour = test time, start ●, end ■; one colour bar for all the panels)."""
    plt = _plt()
    Rs, Cs = _grupos(rows, filas, cols)
    nR, nC = len(Rs), max(1, len(Cs))
    if nC == 1:
        ncol = min(3, nR); nrow = int(math.ceil(nR / ncol)); celdas = [(R_, Cs[0] if Cs else ()) for R_ in Rs]
    else:
        ncol, nrow = nC, nR; celdas = [(R_, C_) for R_ in Rs for C_ in Cs]
    fig = plt.figure(figsize=(W, (W / ncol) * 1.02 * nrow + 0.5))
    fig.subplots_adjust(left=0.02, right=0.88, top=0.93, bottom=0.02, wspace=0.08, hspace=0.18)
    tmax = 1.0
    for r in rows:
        sr = series.get(id(r), {})
        if sr.get('canon') is not None and len(sr['s']['t']):
            tmax = max(tmax, float(np.nanmax(sr['s']['t'])))
    lc = None
    for i, (R_, C_) in enumerate(celdas):
        ax = fig.add_subplot(nrow, ncol, i + 1)
        rr = [r for r in rows if combo(r, filas) == R_ and combo(r, cols) == C_ and series.get(id(r), {}).get('canon') is not None]
        if not rr:
            ax.axis('off'); continue
        y_canon(ax)
        for r in rr:
            lc = _tray_linea(ax, series[id(r)]['canon'], series[id(r)]['s']['t'], tmax, ms=3.5)
        ax.set_title(etiqueta(R_) + ('\n' + etiqueta(C_, cols, nombres) if cols else '') +
                     ('' if por_prueba else ' (n = %d)' % len({animal(r) for r in rr})), fontsize=8)
    if lc is None:
        plt.close(fig); return None
    _cb_grupo(fig, lc, 'Tiempo de prueba (s)')
    fig.suptitle('Trayectorias por %s · laberinto normalizado (A arriba)' % ('prueba' if por_prueba else 'grupo'), fontsize=9, x=0.01, ha='left')
    return _guardar(fig, path)


def fig_tripletas(rows, filas, cols, nombres, path, por_prueba=False):
    """Composition of the triplets (SAP, AAR, SAR) by group: mean of the animals (each animal adds up to 100 %)."""
    plt = _plt()
    Rs, Cs = _grupos(rows, filas, cols)
    celdas = [(R_, C_) for R_ in Rs for C_ in Cs]
    vals = []
    for R_, C_ in celdas:
        pa = {}
        for r in rows:
            if combo(r, filas) == R_ and combo(r, cols) == C_:
                v = [_num(r.get(k)) for k in ('SAP_pct', 'AAR_pct', 'SAR_pct')]
                if all(x is not None for x in v):
                    pa.setdefault(animal(r), []).append(v)
        vals.append(np.mean([np.mean(v, 0) for v in pa.values()], 0) if pa else None)
        vals[-1] = (vals[-1], len(pa))
    if not any(v[0] is not None for v in vals):
        return None
    fig, ax = plt.subplots(figsize=(W, 2.2 + 0.18 * len(celdas)))
    y = np.arange(len(celdas))[::-1]
    for yi, (m, n) in zip(y, vals):
        if m is None:
            continue
        left = 0
        for v, k, nm in zip(m, 'Sar', ('SAP', 'AAR', 'SAR')):
            ax.barh(yi, v, left=left, color=COL_TRI[k], height=0.66, edgecolor='black', lw=0.8)
            if v >= 7:
                ax.text(left + v / 2, yi, '%.0f' % v, ha='center', va='center', fontsize=6.3, color=TXT_TRI[k], fontweight='bold')
            left += v
        if not por_prueba:
            ax.text(101, yi, 'n = %d' % n, va='center', fontsize=6.3, color=GRIS)
    ax.set_yticks(y); ax.set_yticklabels([etiqueta(R_) + (' · ' + etiqueta(C_, cols, nombres) if cols else '') for R_, C_ in celdas], fontsize=6.8)
    ax.set_xlim(0, 108); ax.set_xlabel('% de las tripletas' if por_prueba else '% de las tripletas (media de los animales)')
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(facecolor=COL_TRI[k], edgecolor='black', lw=0.8, label=n) for k, n in (('S', 'SAP · alternancia'), ('a', 'AAR · regreso al brazo alterno'),
                                                                       ('r', 'SAR · regreso al mismo brazo'))],
              loc='upper center', bbox_to_anchor=(0.5, -0.22 if len(celdas) < 5 else -0.12), ncol=3, fontsize=6.8)
    ax.set_title('Composición de las tripletas de entradas por %s' % ('prueba' if por_prueba else 'grupo'), fontsize=8.5, loc='left')
    fig.tight_layout()
    return _guardar(fig, path)


def fig_brazos(rows, filas, cols, nombres, path, cual):
    """Arm use by group: entries and time in A, B, C (and centre); one value per animal."""
    plt = _plt()
    Rs, Cs = _grupos(rows, filas, cols)
    celdas = [(R_, C_) for R_ in Rs for C_ in Cs]
    fig, axs = plt.subplots(1, 2, figsize=(W, 2.9))
    for ax, (pref, zonas, yl) in zip(axs, (('entradas_', 'ABC', 'Entradas'), ('tiempo_', ['A', 'B', 'C', 'centro'], 'Tiempo (s)'))):
        wb = 0.8 / len(zonas)
        for zi, z in enumerate(zonas):
            k = pref + z + ('_s' if pref == 'tiempo_' else '')
            Rr, Cc, cel, _ = tabla(rows, k, filas, cols, cual)
            ms = [cel.get((R_, C_), (None, None, 0)) for R_, C_ in celdas]
            x = np.arange(len(celdas)) + (zi - (len(zonas) - 1) / 2) * wb
            ax.bar(x, [m[0] if m[0] is not None else 0 for m in ms], width=wb * 0.92, facecolor=COL_ARM[z], edgecolor='black', lw=0.9,
                   yerr=(lambda e: e if any(e) else None)([m[1] if m[1] is not None else 0 for m in ms]),
                   error_kw=dict(lw=1.0, capsize=3, capthick=1.0, ecolor='black'), label=('Brazo ' + z) if z != 'centro' else 'Centro')
        ax.set_xticks(range(len(celdas)))
        ax.set_xticklabels(['G%d' % (i + 1) for i in range(len(celdas))] if len(celdas) > 1 else
                           [etiqueta(celdas[0][0]) + (' · ' + etiqueta(celdas[0][1], cols, nombres) if cols else '')], fontsize=7, fontweight='bold')
        ax.set_title(yl + ' por brazo', fontsize=8, loc='left'); ax.grid(False); ax.set_axisbelow(True)
    axs[1].legend(loc='upper center', bbox_to_anchor=(-0.1, -0.12), ncol=4, fontsize=6.8)
    txt = '   '.join('G%d = %s' % (i + 1, etiqueta(R_) + (' · ' + etiqueta(C_, cols, nombres) if cols else '')) for i, (R_, C_) in enumerate(celdas))
    import textwrap
    fig.text(0.01, -0.02, textwrap.fill(txt, 150), fontsize=6.3, color=GRIS, va='top')
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    return _guardar(fig, path)


def fig_minutos(rows, filas, cols, nombres, path, cual, personal=None):
    """Time course by group: % alternation, entries and distance in each minute of the test."""
    plt = _plt()
    mins = sorted({int(m.group(1)) for r in rows for k in r for m in [re.match(r'alt_min(\d+)_pct$', k)] if m})
    if not mins:
        return None
    Rs, Cs = _grupos(rows, filas, cols)
    celdas = [(R_, C_) for R_ in Rs for C_ in Cs]
    fig, axs = plt.subplots(1, 3, figsize=(W, 2.6))
    for ax, (fmtk, n) in zip(axs, (('alt_min%d_pct', '% de alternancia'), ('entradas_min%d', 'Entradas'), ('dist_min%d_m', 'Distancia (m)'))):
        for i, cel_ in enumerate(celdas):
            col, mk, ls = estilo_grupo(i, cel_[0], personal, len(celdas))
            m_, e_ = [], []
            for mi in mins:
                Rr, Cc, cel, _ = tabla([r for r in rows if combo(r, filas) == cel_[0] and combo(r, cols) == cel_[1]], fmtk % mi, [], [], cual)
                c = cel.get(((), ())) if cel else None
                m_.append(c[0] if c and c[2] else np.nan); e_.append(c[1] if c and c[1] is not None else 0)
            ax.errorbar(mins, m_, yerr=e_, color=col, marker=mk, ms=4.5, lw=1.4, capsize=3, capthick=1.0, ls=ls, mec='black', mew=0.6,
                        label=etiqueta(cel_[0]) + (' · ' + etiqueta(cel_[1], cols, nombres) if cols else ''))
        ax.set_xticks(mins); ax.set_xlabel('Minuto', fontsize=7); ax.set_title(n, fontsize=8, loc='left')
        ax.grid(False)
    axs[0].axhline(22.2, color='#555555', lw=0.8, ls='--', zorder=0)
    h, l = axs[0].get_legend_handles_labels()
    fig.legend(h, l, loc='lower center', ncol=min(3, len(l)), fontsize=6.8)
    fig.tight_layout(rect=(0, 0.06 + 0.04 * ((len(l) + 2) // 3), 1, 1))
    return _guardar(fig, path)


def fig_iacg(rows, filas, cols, nombres, path, personal=None):
    """Memory or turn strategy? Observed SAP against that expected from each animal's turn bias."""
    plt = _plt()
    Rs, Cs = _grupos(rows, filas, cols)
    celdas = [(R_, C_) for R_ in Rs for C_ in Cs]
    fig, ax = plt.subplots(figsize=(W, 3.6))
    hay = False
    for i, (R_, C_) in enumerate(celdas):
        col, mk, _ = estilo_grupo(i, R_, personal, len(celdas))
        xs, ys = [], []
        for r in rows:
            if combo(r, filas) == R_ and combo(r, cols) == C_:
                e = _num(r.get('SAP_esperado_por_sesgo_pct')); o = _num(r.get('SAP_pct'))
                if e is not None and o is not None:
                    xs.append(e); ys.append(o)
        if xs:
            hay = True
            ax.scatter(xs, ys, s=26, color=col, marker=mk, edgecolor='black', lw=0.6,
                       label=etiqueta(R_) + (' · ' + etiqueta(C_, cols, nombres) if cols else ''))
    if not hay:
        import matplotlib.pyplot as plt_
        plt_.close(fig); return None
    ax.plot([0, 100], [0, 100], color=GRIS, lw=0.8, ls='--')
    ax.text(70, 66, 'solo sesgo de giro', fontsize=6.3, color=GRIS, rotation=40)
    ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.set_aspect('equal')
    ax.set_xlabel('SAP esperado por el sesgo de giro (%)'); ax.set_ylabel('SAP observado (%)')
    ax.set_title('Alternancia observada frente a la esperada por el sesgo de giro', fontsize=8, loc='left')
    ax.legend(loc='upper left', bbox_to_anchor=(1.04, 1.0), fontsize=6.5)
    fig.tight_layout()
    return _guardar(fig, path)


MAX_FILAS_CODIGOS = 60          # above this, the entry sequences are drawn as a compact image of fixed height


def _tipo_tripleta(x, y_, z):
    return 'S' if len({x, y_, z}) == 3 else ('r' if (y_ == z or x == y_) else 'a')


def _fig_codigos_compacta(rr, filas, nmax, path):
    """Many tests: two images of fixed height (arm of each entry; triplet it closes), one row per test, ordered and separated
    by group, with the group and its number of tests on the left. Fast and legible for hundreds or thousands of tests."""
    plt = _plt()
    import matplotlib.colors as mc
    n = len(rr)
    blanco = (1.0, 1.0, 1.0)
    brazos = np.ones((n, nmax, 3)); trip = np.ones((n, nmax, 3))
    ca = {k: mc.to_rgb(COL_ARM[k]) for k in 'ABC'}; ct = {k: mc.to_rgb(v) for k, v in COL_TRI.items()}
    for i, r in enumerate(rr):
        s = r['secuencia']
        for j, a in enumerate(s):
            brazos[i, j] = ca.get(a, blanco)
            if j >= 2:
                trip[i, j] = ct[_tipo_tripleta(*s[j - 2:j + 1])]
    grupos = []
    for i, r in enumerate(rr):
        g = combo(r, filas)
        if not grupos or grupos[-1][0] != g:
            grupos.append([g, i, i])
        grupos[-1][2] = i
    alto = min(9.6, 2.2 + 0.012 * n + 0.18 * len(grupos))
    fig, axs = plt.subplots(1, 2, figsize=(W, alto), gridspec_kw=dict(width_ratios=[1, 1], wspace=0.08))
    for ax, img, tit in ((axs[0], brazos, 'Brazo de cada entrada'), (axs[1], trip, 'Tripleta que cierra cada entrada')):
        ax.imshow(img, aspect='auto', interpolation='nearest', extent=(0, nmax, n, 0))
        for g, i0, i1 in grupos[1:]:
            ax.axhline(i0, color='black', lw=1.0)
        ax.set_xlim(0, nmax); ax.set_ylim(n, 0); ax.set_title(tit, fontsize=8, loc='left')
        ax.set_xlabel('Número de entrada'); ax.set_yticks([])
    axs[0].set_yticks([(i0 + i1 + 1) / 2 for _, i0, i1 in grupos])
    axs[0].set_yticklabels(['%s\n(n = %d)' % (etiqueta(g), i1 - i0 + 1) for g, i0, i1 in grupos], fontsize=6.5)
    from matplotlib.patches import Patch
    hs = [Patch(facecolor=COL_ARM[k], edgecolor='black', lw=0.6, label='Brazo ' + k) for k in 'ABC'] + \
         [Patch(facecolor=COL_TRI[k], edgecolor='black', lw=0.6, label=nm) for k, nm in (('S', 'SAP'), ('a', 'AAR'), ('r', 'SAR'))]
    fig.legend(handles=hs, loc='lower center', ncol=6, fontsize=6.8)
    fig.suptitle('Secuencias de entradas · una fila por prueba (%d pruebas), ordenadas por grupo' % n, fontsize=9, x=0.01, ha='left')
    fig.tight_layout(rect=(0, 0.05, 1, 0.96))
    return _guardar(fig, path)


def fig_codigos(rows, filas, nombres, path, por_prueba=False):
    """Entry sequence of each animal (barcode): colour = arm; below, the triplet each entry closes."""
    plt = _plt()
    rr = [r for r in rows if r.get('secuencia')]
    if not rr:
        return None
    rr = sorted(rr, key=lambda r: (_clave_orden(combo(r, filas)), orden_clave(r)))
    nmax = max(len(r['secuencia']) for r in rr)
    if len(rr) > MAX_FILAS_CODIGOS:
        return _fig_codigos_compacta(rr, filas, nmax, path)
    fig, ax = plt.subplots(figsize=(W, 0.6 + 0.2 * len(rr)))
    for i, r in enumerate(rr):
        y = len(rr) - 1 - i; s = r['secuencia']
        for j, a in enumerate(s):
            ax.add_patch(plt.Rectangle((j, y + 0.32), 0.92, 0.55, color=COL_ARM[a], lw=0))
            if j >= 2:
                x, y_, z = s[j - 2:j + 1]
                k = 'S' if len({x, y_, z}) == 3 else ('r' if (y_ == z or x == y_) else 'a')
                ax.add_patch(plt.Rectangle((j, y + 0.08), 0.92, 0.18, color=COL_TRI[k], lw=0))
        ax.text(-0.6, y + 0.5, etiqueta(combo(r, filas)) if por_prueba else '%s · %s' % (etiqueta(combo(r, filas)), animal(r)),
                ha='right', va='center', fontsize=5.8)
        ax.text(len(s) + 0.4, y + 0.5, '%s %%' % _txt(r.get('pct_alternancia')), va='center', fontsize=5.8, color=GRIS)
    ax.set_xlim(-0.2, nmax + 4); ax.set_ylim(-0.2, len(rr)); ax.set_yticks([])
    ax.set_xlabel('Número de entrada'); ax.spines['left'].set_visible(False)
    from matplotlib.patches import Patch
    hs = [Patch(color=COL_ARM[k], label='Brazo ' + k) for k in 'ABC'] + [Patch(color=COL_TRI[k], label=n) for k, n in
                                                                           (('S', 'SAP'), ('a', 'AAR'), ('r', 'SAR'))]
    ax.legend(handles=hs, loc='lower center', bbox_to_anchor=(0.5, 1.0), ncol=6, fontsize=6.5)
    fig.tight_layout()
    return _guardar(fig, path)


# ============================================================================ Excel
_wb_estilos, _hoja_nombre, hoja_imagenes = MR._wb_estilos, MR._hoja_nombre, MR.hoja_imagenes


def hoja_pivote(wb, rows, clave, nombre, d, filas, cols, nombres, cual, version):
    """Raw data as a pivot table (one row per animal, one column per combination of the columns) and, below
    each group, its summary with Excel formulas (ready for GraphPad Prism: columns = groups/conditions)."""
    from openpyxl.utils import get_column_letter as L
    E = _wb_estilos()
    ws = wb.create_sheet(_hoja_nombre(wb, nombre))
    pa = por_animal(rows, clave, filas, cols)
    if not pa:
        ws.append([nombre + ': sin datos']); return ws
    Rs = sorted({k[0] for k in pa}, key=_clave_orden)
    Cs = sorted({k[1] for k in pa}, key=_clave_orden)
    ws.append([nombre]); ws['A1'].font = E['t']
    ws.append(['%s · laberinto en Y · cada celda = promedio de las pruebas del animal en esa combinación · resumen: %s' % (__import__('abril_edicion').etiqueta(version), cual)])
    ws['A2'].font = E['s']
    cab = [nombres.get(f, f) for f in filas] + ['Animal'] + [etiqueta(C, cols, nombres) if cols else nombre for C in Cs]
    ws.append(cab)
    for j in range(1, len(cab) + 1):
        c = ws.cell(row=3, column=j); c.font = E['h']; c.fill = E['fill']; c.alignment = E['c']
        ws.column_dimensions[L(j)].width = 15 if j > len(filas) + 1 else 16
    ws.row_dimensions[3].height = 30
    fila = 4; c0 = len(filas) + 2
    fmt_num = '0.' + '0' * d if d else '0'
    for R in Rs:
        anim = sorted({a for (r_, c_, a) in pa if r_ == R}, key=lambda a: _clave_orden((a,)))
        f0 = fila
        for i, a in enumerate(anim):
            vals = list(R) + [a] + [pa.get((R, C, a)) for C in Cs]
            ws.append(vals)
            for j in range(1, len(vals) + 1):
                cc = ws.cell(row=fila, column=j); cc.font = E['n']
                if j >= c0:
                    cc.number_format = fmt_num
                if i % 2:
                    cc.fill = E['band']
            fila += 1
        f1 = fila - 1
        et = {'Media ± EE': [('Media', 'AVERAGE({r})'), ('EE', 'IFERROR(STDEV({r})/SQRT(COUNT({r})),"")'), ('n', 'COUNT({r})')],
              'Media ± DE': [('Media', 'AVERAGE({r})'), ('DE', 'IFERROR(STDEV({r}),"")'), ('n', 'COUNT({r})')],
              'Mediana (RIC)': [('Mediana', 'MEDIAN({r})'), ('RIC', 'IFERROR(QUARTILE({r},3)-QUARTILE({r},1),"")'), ('n', 'COUNT({r})')]}[cual]
        for lab, fml in et:
            ws.cell(row=fila, column=c0 - 1, value='%s · %s' % (etiqueta(R), lab)).font = E['b']
            for j in range(len(Cs)):
                col = L(c0 + j); rng = '%s%d:%s%d' % (col, f0, col, f1); f_ = fml.format(r=rng)
                cc = ws.cell(row=fila, column=c0 + j, value=('=' + f_) if (lab == 'n' or f_.startswith('IFERROR')) else '=IFERROR(%s,"")' % f_)
                cc.font = E['b']; cc.fill = E['res']; cc.number_format = '0' if lab == 'n' else fmt_num
            for j in range(1, c0):
                ws.cell(row=fila, column=j).fill = E['res']
            fila += 1
        fila += 1
        ws.append([])
    ws.freeze_panes = ws.cell(row=4, column=c0)
    return ws


def hoja_categorica(wb, rows, clave, nombre, cats, filas, cols, nombres):
    E = _wb_estilos()
    rr = [r for r in rows if r.get(clave)]
    ws = wb.create_sheet(_hoja_nombre(wb, nombre))
    ws.append([nombre + ' · % de animales (n = pruebas)']); ws['A1'].font = E['t']
    Cs = sorted({combo(r, cols) for r in rr}, key=_clave_orden)
    Rs = sorted({combo(r, filas) for r in rr}, key=_clave_orden)
    cab = [nombres.get(f, f) for f in filas] + ['Categoría'] + [etiqueta(C, cols, nombres) if cols else '% de pruebas' for C in Cs]
    ws.append(cab)
    for j in range(1, len(cab) + 1):
        c = ws.cell(row=2, column=j); c.font = E['h']; c.fill = E['fill']; c.alignment = E['c']
    for R in Rs:
        for cat in cats + ['n (pruebas)']:
            v = []
            for C in Cs:
                sub = [r for r in rr if combo(r, filas) == R and combo(r, cols) == C]
                v.append(len(sub) if cat == 'n (pruebas)' else (round(100.0 * np.mean([r.get(clave) == cat for r in sub]), 1) if sub else None))
            ws.append(list(R) + [cat] + v)
    return ws


def _medidas_largo():
    import abril_ymaze as Y
    ya = set()
    out = []
    for k, n, d in VALORES:
        out.append((k, n)); ya.add(k)
    for k, n, *_ in CATEGORICAS:
        out.append((k, n)); ya.add(k)
    extra = [k for k in Y.COLS_MAIN + Y.COLS_LOCO + Y.COLS_PAT if k not in ya and k not in ('id_unico', 'caja', 'animal', 'genotipo',
                                                                                              'tratamiento', 'sexo', 'set', 'tiempo_meses',
                                                                                              'fecha', 'archivo')]
    for k in extra:
        if k not in ya:
            out.append((k, k)); ya.add(k)
    out += [(k, k) for k in ('criterio_entrada', 'pct_cuerpo_al_entrar_min', 'tiempo_cuerpo50_A_s', 'tiempo_cuerpo50_B_s',
                             'tiempo_cuerpo50_C_s', 'pct_fotogramas_con_puntos', 'pct_cola_visible', 'concordancia_cola_cabeza',
                             'asomadas_A', 'asomadas_B', 'asomadas_C', 'estiramientos_s', 'origen_geometria', 'escala_px_cm', 'metodo_escala')
            if k not in ya]
    return out


def hoja_largo(wb, rows, ses, titulo='Pruebas (formato largo)'):
    """One row per test with its identification and all the measures."""
    E = _wb_estilos()
    ws = wb.create_sheet(_hoja_nombre(wb, titulo))
    ident = [('animal', 'Animal')] + [(k, n) for k, n in variables(ses) if k != 'animal'] + [('archivo', 'Archivo')]
    medidas = _medidas_largo()
    cab = ['N°', 'Carpeta'] + [n for _, n in ident + medidas]
    ws.append(cab)
    for j in range(1, len(cab) + 1):
        c = ws.cell(row=1, column=j); c.font = E['h']; c.fill = E['fill']; c.alignment = E['c']
    ws.row_dimensions[1].height = 42
    for n_, r in enumerate(rows, 1):
        vals = [n_, os.path.basename(os.path.dirname(r.get('ruta') or '')) or r.get('carpeta')]
        for k, _ in ident + medidas:
            v = animal(r) if k == 'animal' else r.get(k)
            if isinstance(v, (list, dict)):
                v = json.dumps(v, ensure_ascii=False)
            if isinstance(v, bool):
                v = 'Sí' if v else 'No'
            if isinstance(v, float) and not np.isfinite(v):
                v = None
            vals.append(v)
        ws.append(vals)
    ws.freeze_panes = 'C2'
    # quality-control notes, in red at the end
    from openpyxl.styles import Font
    obs = [(i, r) for i, r in enumerate(rows, 1) if r.get('revisar')]
    ws.append([])
    ws.append(['Observaciones' if obs else 'Observaciones: ninguna'])
    ws.cell(row=ws.max_row, column=1).font = Font(name='Arial', bold=True, color='C00000', size=9)
    for i, r in obs:
        ws.append(['%d. %s (%s): %s' % (i, animal(r), r.get('archivo'), r['revisar'])])
        ws.cell(row=ws.max_row, column=1).font = Font(name='Arial', color='C00000', size=9)
    return ws


def hoja_entradas(wb, rows, filas, nombres):
    """Each entry of each test: time, arm, % of the body inside at entry, time spent and triplet it closes."""
    E = _wb_estilos()
    ws = wb.create_sheet('Entradas')
    cab = [nombres.get(f, f) for f in filas] + ['Animal', 'Archivo', 'N° de entrada', 'Tiempo de prueba (s)', 'Brazo',
                                                '% del cuerpo dentro al entrar', 'Permanencia en el brazo (s)', 'Tripleta que cierra']
    ws.append(cab)
    for j in range(1, len(cab) + 1):
        c = ws.cell(row=1, column=j); c.font = E['h']; c.fill = E['fill']; c.alignment = E['c']
    ws.row_dimensions[1].height = 32
    nom = {'S': 'SAP', 'a': 'AAR', 'r': 'SAR', '': ''}
    for r in rows:
        try:
            det = json.loads(r.get('entradas_detalle') or '[]')
        except Exception:
            det = []
        if not det and r.get('entradas_tiempos'):
            det = [[t, a, None, None, ''] for t, a in json.loads(r['entradas_tiempos'])]
        for i, e in enumerate(det, 1):
            ws.append(list(combo(r, filas)) + [animal(r), r.get('archivo'), i, e[0], e[1], e[2], e[3], nom.get(e[4], e[4])])
    ws.freeze_panes = 'A2'
    return ws


def hoja_config(wb, ses, filas, cols, claves, cual, rows, nombres, version, titulo='reporte global'):
    E = _wb_estilos()
    ws = wb.active; ws.title = 'Configuración'
    ws.append([__import__('abril_edicion').etiqueta(version) + ' · laberinto en Y · ' + titulo]); ws['A1'].font = E['t']
    import abril_ymaze as Y
    crit = ('Cuerpo completo (sin la cola) dentro del brazo: criterio calibrado contra el conteo manual, equivalente a las cuatro patas'
            if Y.P.get('criterio_entrada', 'calibrado') != 'cuerpo' else '≥ %g %% del cuerpo sin la cola' % Y.P.get('pct_cuerpo_entrada', 100))
    datos = [('Sesión', ses.nombre), ('Fecha', time.strftime('%d-%m-%Y %H:%M')), ('Versión', __import__('abril_edicion').etiqueta_larga(version)),
             ('Filas', ' · '.join(nombres.get(f, f) for f in filas) or '—'),
             ('Columnas', ' · '.join(nombres.get(c, c) for c in cols) or '—'),
             ('Resumen', cual), ('Animales', len({animal(r) for r in rows})), ('Pruebas', len(rows)),
             ('Medidas', ', '.join(dict((k, n) for k, n, d in VALORES).get(k, k) for k in claves)),
             ('Zonas', 'Cada brazo empieza al ras del lado del triángulo central de la Y; el triángulo es el centro.'),
             ('Entrada a un brazo', crit),
             ('Criterio', 'Cada celda contiene el promedio de las pruebas del animal en esa combinación; el resumen del grupo usa un '
                          'valor por animal (n = animales).')]
    for k, v in datos:
        ws.append([k, v])
        ws.cell(row=ws.max_row, column=1).font = E['b']
    ws.column_dimensions['A'].width = 20; ws.column_dimensions['B'].width = 110
    return ws


def hoja_glosario(wb):
    import abril_ymaze as Y
    g = wb.create_sheet('Glosario'); g.append(['Medida', 'Definición'])
    E = _wb_estilos()
    for j in (1, 2):
        c = g.cell(row=1, column=j); c.font = E['h']; c.fill = E['fill']
    extra = [('zonas de los brazos', 'Cada brazo empieza al ras del lado del triángulo central (a hw·tan30° = 0.577·hw del centro sobre el eje '
                                     'del brazo); el triángulo central es la zona neutra.'),
             ('% del cuerpo en el brazo', 'Fracción de la silueta del ratón SIN la cola (la cola delgada se elimina con una apertura '
                                          'morfológica) que está dentro de cada brazo, en cada fotograma.'),
             ('entrada', 'Criterio calibrado contra el conteo manual: el centroide pasa la boca del brazo más 1.52·b (b = √área del ratón); '
                         'en ese momento el 100 % del cuerpo sin la cola está dentro del brazo (mediana en 180 entradas de 7 videos), '
                         'equivalente al criterio de las cuatro patas dentro del brazo (Wall y Messier, 2002; Kraeuter et al., 2019) y al de las patas '
                         'traseras completamente dentro del brazo (Prieur y Jadavji, 2019).'),
             ('puntos del cuerpo', 'Nariz (punta del eje mayor del lado de la cabeza), cabeza, centro del cuerpo, base y punta de la cola, '
                                   'a partir de la silueta del ratón.'),
             ('recorrido y exploración con la nariz', 'Recorrido de la nariz: distancia recorrida por el punto de la nariz. Exploración con la nariz estando quieto: recorrido de la nariz mientras el cuerpo está inmóvil (cm). '
                                                     'Estimación no validada: depende de la detección de la nariz, la cabeza y la cola en la vista cenital y no se ha comparado con un observador.'),
             ('largo del cuerpo', 'Distancia típica entre la cabeza y la base de la cola durante la locomoción (cm). Estimación no validada: depende de la detección de la nariz, la cabeza y la cola en la vista cenital y no se ha comparado con un observador.')]
    for a, b in list(Y.GLOSARIO) + extra:
        g.append([a, b])
    g.column_dimensions['A'].width = 34; g.column_dimensions['B'].width = 130
    return g


def hoja_cuadros(wb, rows):
    """Frame-by-frame data of each test (trajectory and body points) as saved by the analysis."""
    E = _wb_estilos()
    h = wb.create_sheet('Cuadro a cuadro')
    hdr = None
    for r in rows:
        p = archivo_datos(r, 'tray')
        if not p:
            continue
        with open(p, encoding='utf-8') as fh:
            rd = csv.reader(fh)
            cab = next(rd)
            if hdr is None:
                hdr = ['Archivo'] + cab
                h.append(hdr)
                for j in range(1, len(hdr) + 1):
                    c = h.cell(row=1, column=j); c.font = E['h']; c.fill = E['fill']; c.alignment = E['c']
                h.row_dimensions[1].height = 32
            for row in rd:
                h.append([r.get('archivo')] + [(_num(x) if _num(x) is not None else (x or None)) for x in row])
    h.freeze_panes = 'C2'
    return h


# ============================================================================ progreso
def _progreso(log, k, n, texto=''):
    """Generation progress (k of n) for the «Reports» progress bar, if the log supports it."""
    f = getattr(log, 'progreso', None)
    if f:
        try:
            f(k, n, texto)
        except Exception:
            pass


# ============================================================================ reporte global
def _series(rows, log=print, avance=None):
    out = {}
    for i, r in enumerate(rows):
        if avance is not None and i % 10 == 0:
            avance(i, len(rows))
        if not r.get('_serie_ok'):
            continue
        try:
            s = trayectoria(r)
            out[id(r)] = dict(s=s, canon=canon(r, s))
        except Exception as e:
            log('  (trayectoria de %s: %s)' % (r.get('archivo'), e))
    return out


def global_(ses, rows, destino, filas, cols, claves, cual, opciones, fase='ymaze', version='', log=print):
    """Global Excel, figures and PDF report of the chosen tests. opciones: {'excel','graficos','pdf'}."""
    os.makedirs(destino, exist_ok=True)
    nombres = dict(variables(ses))
    filas = [f for f in filas if f != 'animal']; cols = [c for c in cols if c != 'animal']
    personal = ((ses.d.get('parametros') or {}).get('estilos_series_ymaze') or {})
    secciones = []
    dg = os.path.join(destino, 'graficos')
    hacer_graf = (opciones.get('graficos') or opciones.get('pdf')) and opciones.get('figs', True) != []
    etapas = (['series', 'graficos'] if hacer_graf else []) + (['excel'] if opciones.get('excel') else []) + \
             (['pdf'] if opciones.get('pdf') else [])
    N = max(1, len(etapas)); _progreso(log, 0, N, 'Preparando…')
    if hacer_graf:
        os.makedirs(dg, exist_ok=True)
        log('Gráficos globales…'); _progreso(log, 0, N, 'Leyendo trayectorias…')
        el_ = opciones.get('figs')
        e0 = etapas.index('series')
        series = _series(rows, log, lambda i, n: _progreso(log, e0 + i / max(1, n), N, 'Leyendo trayectorias (%d de %d)…' % (i, n))) \
            if el_ is None or {'calor', 'trayectorias'} & set(el_) else {}
        _progreso(log, etapas.index('graficos'), N, 'Gráficos globales…')
        pasos = [
            ('Medidas elegidas', 'Medidas por grupo', lambda p: fig_valores(rows, claves, filas, cols, cual, nombres, p, 'Medidas elegidas', personal),
             'medidas_por_grupo.png', 'Medidas elegidas en «Valores», organizadas como la tabla dinámica (%s; un punto por animal). '
                                      'Línea discontinua en el %% de alternancia: azar (2/9 = 22.2 %%); en el IACG: 0.' % cual.lower()),
            ('Alternancia espontánea', 'Composición de las tripletas', lambda p: fig_tripletas(rows, filas, cols, nombres, p),
             'tripletas_por_grupo.png', 'SAP = tres brazos distintos (alternancia); AAR = regreso al brazo alterno (A-B-A); SAR = regreso '
                                        'al mismo brazo (A-A). Media de los animales de cada grupo.'),
            ('Alternancia espontánea', 'Alternancia y sesgo de giro', lambda p: fig_iacg(rows, filas, cols, nombres, p, personal),
             'alternancia_vs_sesgo.png', 'Cada punto es una prueba. Sobre la diagonal, la alternancia se explica por el sesgo de giro; por '
                                         'encima, el animal alterna más de lo que explica su sesgo (memoria de trabajo; Bak et al., 2017).'),
            ('Alternancia espontánea', 'Secuencias de entradas', lambda p: fig_codigos(rows, filas, nombres, p),
             'secuencias_de_entradas.png', 'Una fila por prueba: color = brazo de cada entrada; debajo, la tripleta que cierra cada entrada.'),
            ('Curso temporal', 'Alternancia, entradas y distancia por minuto', lambda p: fig_minutos(rows, filas, cols, nombres, p, cual, personal),
             'curso_por_minuto.png', 'Media y dispersión (%s) de un valor por animal en cada minuto de la prueba.' % cual.lower()),
            ('Uso de los brazos', 'Entradas y tiempo por brazo', lambda p: fig_brazos(rows, filas, cols, nombres, p, cual),
             'uso_de_los_brazos.png', 'Entradas y tiempo en cada brazo y en el centro (%s; un valor por animal).' % cual.lower()),
            ('Distribución espacial', 'Mapas de calor por grupo', lambda p: fig_mapas_grupo(rows, filas, cols, nombres, p, series),
             'mapas_calor_por_grupo.png', 'Ocupación del centro del cuerpo en el laberinto normalizado (A arriba, B abajo a la izquierda, C '
                                          'abajo a la derecha); cada animal aporta su mapa normalizado a la duración analizada; misma escala '
                                          'de color en todos los paneles (azul oscuro = nada → rojo = máximo). La línea discontinua marca '
                                          'el triángulo central.'),
            ('Distribución espacial', 'Trayectorias por grupo', lambda p: fig_trayectorias_grupo(rows, filas, cols, nombres, p, series),
             'trayectorias_por_grupo.png', 'Trayectoria del centro del cuerpo de cada animal del grupo en el laberinto normalizado, con el mismo formato que en el reporte '
                                         'individual (color = tiempo de la prueba; ● inicio, ■ fin).'),
            ('Locomoción', 'Locomoción y forma de la trayectoria', lambda p: fig_valores(rows, [k for k, _, _ in VALORES_LOCO[:9]], filas, cols, cual,
                                                                                     nombres, p, 'Locomoción', personal),
             'locomocion_por_grupo.png', 'Distancia, velocidad, inmovilidad, habituación y forma de la trayectoria (%s).' % cual.lower()),
            ('Postura y exploración', 'Postura y exploración (puntos del cuerpo)', lambda p: fig_valores(rows, [k for k, _, _ in VALORES_POSTURA[:6]],
                                                                                                     filas, cols, cual, nombres, p,
                                                                                                     'Postura y exploración', personal),
             'postura_y_exploracion.png', 'Levantamientos, asomadas a un brazo sin entrar, barridos de la cabeza, posturas estiradas y exploración con la nariz, estimados con los puntos del cuerpo (%s). '
                                          'Estimación no validada: se infiere de la silueta vista desde arriba con umbrales heurísticos y no se ha comparado con un observador.' % cual.lower()),
        ]
        claves_fig = ['medidas', 'tripletas', 'iacg', 'secuencias', 'minutos', 'brazos', 'calor', 'trayectorias', 'locomocion', 'postura']
        elegidas = opciones.get('figs')
        elegidas = set(k for k, _ in graficos()) if elegidas is None else set(elegidas)
        pasos = [p_ for k_, p_ in zip(claves_fig, pasos) if k_ in elegidas]
        e1 = etapas.index('graficos')
        for j, (sec, tit, f, nombre, pie) in enumerate(pasos):
            _progreso(log, e1 + j / max(1, len(pasos) + 1), N, 'Gráfico %d de %d: %s' % (j + 1, len(pasos), tit))
            try:
                p = f(os.path.join(dg, nombre))
                if p:
                    secciones.append((sec, tit, p, pie))
            except Exception as e:
                log('  (%s: %s)' % (tit, e))
        for k, n, cats, colores in (CATEGORICAS if 'categoricas' in elegidas else []):
            _progreso(log, e1 + len(pasos) / (len(pasos) + 1), N, n)
            try:
                p = MR.fig_categorica(rows, k, n, cats, colores, filas, cols, os.path.join(dg, '%s.png' % k))
                if p:
                    secciones.append(('Alternancia espontánea', n, p, '% de pruebas de cada categoría según la organización de la tabla dinámica.'))
            except Exception as e:
                log('  (%s: %s)' % (n, e))
    figs = {t: p for _, t, p, _ in secciones}
    out = dict(figuras=figs, secciones=secciones, destino=destino)
    if opciones.get('excel'):
        from openpyxl import Workbook
        log('Excel global…'); _progreso(log, etapas.index('excel'), N, 'Excel global…')
        wb = Workbook()
        hoja_config(wb, ses, filas, cols, claves, cual, rows, nombres, version)
        VV = {k: (n, d) for k, n, d in VALORES}
        for k in claves:
            if k in VV:
                hoja_pivote(wb, rows, k, VV[k][0], VV[k][1], filas, cols, nombres, cual, version)
        for k, n, cats, _ in CATEGORICAS:
            hoja_categorica(wb, rows, k, n, cats, filas, cols, nombres)
        hoja_largo(wb, rows, ses)
        hoja_entradas(wb, rows, filas, nombres)
        hoja_glosario(wb)
        if opciones.get('graficos') and figs:
            hoja_imagenes(wb, figs)
        xl = os.path.join(destino, 'ABRIL_Ymaze_global.xlsx')
        wb.save(xl); out['excel'] = xl
        log('Excel global: ' + xl)
    if opciones.get('pdf'):
        import abril_ymaze_informe as INF
        log('Informe PDF…'); _progreso(log, etapas.index('pdf'), N, 'Informe PDF…')
        out['pdf'] = INF.informe_global(ses, rows, destino, filas, cols, claves, cual, nombres, secciones, version)
        log('Informe global: ' + out['pdf'])
    if not opciones.get('graficos') and os.path.isdir(dg):
        import shutil
        shutil.rmtree(dg, ignore_errors=True)
        out['figuras'] = {}
    _progreso(log, N, N, 'Terminado')
    return out


# ============================================================================ reportes individuales
def figs_por_prueba(rr, dg, base, claves, cual='Media ± EE', log=print, valores=None, avance=None):
    """Global figures (keys of GRAF_GLOBAL) applied to one animal: each test is a «group» (labelled «n · month · date»), so the
    tests of the animal can be compared in one figure. Returns [('p_' + key, path)]."""
    claves = [k[2:] if k.startswith('p_') else k for k in (claves or [])]
    if not claves:
        return []
    ancho = len(str(len(rr)))
    rc = []
    for i, r in enumerate(rr):
        x = dict(r)
        x['_prueba'] = '%0*d · %s' % (ancho, i + 1, _et_prueba(r))
        rc.append(x)
    F = ['_prueba']
    nombres = {'_prueba': 'Prueba'}
    series = _series(rc, log) if {'calor', 'trayectorias'} & set(claves) else {}
    vals = [k for k in (valores or ['pct_alternancia', 'entradas_totales', 'IACG', 'distancia_total_m'])]
    pasos = {'medidas': lambda p: fig_valores(rc, vals, F, [], cual, nombres, p, 'Medidas elegidas', por_prueba=True),
             'tripletas': lambda p: fig_tripletas(rc, F, [], nombres, p, por_prueba=True),
             'iacg': lambda p: fig_iacg(rc, F, [], nombres, p),
             'secuencias': lambda p: fig_codigos(rc, F, nombres, p, por_prueba=True),
             'minutos': lambda p: fig_minutos(rc, F, [], nombres, p, cual),
             'brazos': lambda p: fig_brazos(rc, F, [], nombres, p, cual),
             'calor': lambda p: fig_mapas_grupo(rc, F, [], nombres, p, series, por_prueba=True),
             'trayectorias': lambda p: fig_trayectorias_grupo(rc, F, [], nombres, p, series, por_prueba=True),
             'locomocion': lambda p: fig_valores(rc, [k for k, _, _ in VALORES_LOCO[:9]], F, [], cual, nombres, p, 'Locomoción',
                                                 por_prueba=True),
             'postura': lambda p: fig_valores(rc, [k for k, _, _ in VALORES_POSTURA[:6]], F, [], cual, nombres, p,
                                              'Postura y exploración', por_prueba=True)}
    out = []
    hacer = [k for k, _, _ in GRAF_GLOBAL if k in claves]
    for k, _, _ in GRAF_GLOBAL:
        if k not in claves:
            continue
        if avance is not None:
            avance(hacer.index(k), len(hacer), GRAF_POR_PRUEBA.get(k, (k,))[0])
        if k == 'categoricas':
            for kc, n, cats, colores in CATEGORICAS:
                try:
                    p = MR.fig_categorica(rc, kc, n, cats, colores, [], F, os.path.join(dg, '%s_%s.png' % (base, kc)))
                    if p:
                        out.append(('p_categoricas', p))
                except Exception as e:
                    log('  (%s: %s)' % (n, e))
            continue
        try:
            p = pasos[k](os.path.join(dg, '%s_%s.png' % (base, k)))
            if p:
                out.append(('p_' + k, p))
        except Exception as e:
            log('  (%s: %s)' % (k, e))
    return out


def excel_individual(rows, path, ses):
    from openpyxl import Workbook
    wb = Workbook(); wb.remove(wb.active)
    hoja_largo(wb, rows, ses, 'Pruebas')
    hoja_entradas(wb, rows, [], {})
    hoja_cuadros(wb, rows)
    hoja_glosario(wb)
    wb.save(path)
    return path


def _animal_individual(ses, rr, a, destino, opciones, version, nombres, log, paso):
    """Figures, raw-data Excel and PDF report of one animal (its tests rr, in chronological order)."""
    d = os.path.join(destino, _slug(a)); os.makedirs(d, exist_ok=True)
    figs = []

    elegidas = opciones.get('figs_ind')
    elegidas = set(GRAF_IND_DEF) if elegidas is None else set(elegidas)
    hacer = set(GRAF_IND_DEF) if opciones.get('pdf') else (elegidas if opciones.get('graficos') else set())
    if hacer:
        dg = os.path.join(d, 'graficos'); os.makedirs(dg, exist_ok=True)
        p = fig_curso_animal(rr, os.path.join(dg, '%s_curso.png' % _slug(a)), nombres) if 'curso' in hacer else None
        if p:
            figs.append(('curso', None, p))
        for ir, r in enumerate(rr):
            paso(0.3 * ir / max(1, len(rr)), 'prueba %d de %d' % (ir + 1, len(rr)))
            s = trayectoria(r) if r.get('_serie_ok') and hacer & {'mapas', 'secuencia'} else None
            base = '%s_%s' % (_slug(a), _slug(os.path.splitext(r.get('archivo', ''))[0])[-28:])
            if s is not None and 'mapas' in hacer:
                try:
                    p = fig_mapas(r, s, os.path.join(dg, base + '_mapas.png'))
                    if p:
                        figs.append(('mapas', r, p))
                except Exception as e:
                    log('  (mapas %s: %s)' % (base, e))
            if 'secuencia' not in hacer:
                continue
            try:
                p = fig_secuencia(r, s, os.path.join(dg, base + '_secuencia.png'))
                if p:
                    figs.append(('secuencia', r, p))
            except Exception as e:
                log('  (secuencia %s: %s)' % (base, e))
    # the figures chosen for the global report, applied to the animal (one bar or panel per test)
    comp = [k for k in (opciones.get('figs') or [])] + [k[2:] for k in elegidas if k.startswith('p_')]
    comp = list(dict.fromkeys(comp)) if (opciones.get('graficos') or opciones.get('pdf')) else []
    if comp:
        dg = os.path.join(d, 'graficos'); os.makedirs(dg, exist_ok=True)
        for k, p in figs_por_prueba(rr, dg, _slug(a), comp, opciones.get('cual') or 'Media ± EE', log, opciones.get('valores'),
                                    lambda j, m, t: paso(0.3 + 0.5 * j / max(1, m), t)):
            figs.append((k, None, p)); elegidas.add(k)
    res = dict(animal=a, carpeta=d, figuras=figs)
    if opciones.get('excel'):
        paso(0.82, 'Excel')
        res['excel'] = excel_individual(rr, os.path.join(d, '%s_datos_crudos.xlsx' % _slug(a)), ses)
    if opciones.get('pdf'):
        import abril_ymaze_informe as INF
        paso(0.9, 'informe PDF')
        res['pdf'] = INF.informe_individual(ses, rr, d, figs, version)
    if not opciones.get('graficos') and os.path.isdir(os.path.join(d, 'graficos')):
        import shutil
        shutil.rmtree(os.path.join(d, 'graficos'), ignore_errors=True)
    elif opciones.get('graficos'):
        for k, _, p in figs:                 # the PDF uses every figure; only the chosen ones stay as files
            if k not in elegidas and p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass
        res['figuras'] = [f for f in figs if f[0] in elegidas]
    return res


def _animal_proceso(ses, rr, a, destino, opciones, version, nombres):
    """Separate process: one animal; returns its result and its log messages (the rows go back without the series)."""
    msgs = []
    try:
        res = _animal_individual(ses, rr, a, destino, opciones, version, nombres, msgs.append, lambda f, t: None)
        res['figuras'] = [(k, (r.get('archivo') if isinstance(r, dict) else r), p) for k, r, p in res.get('figuras', [])]
    except Exception as e:
        import traceback
        res = dict(animal=a, carpeta=os.path.join(destino, _slug(a)), figuras=[], error='%s: %s' % (type(e).__name__, e))
        msgs.append('  (animal %s: %s)' % (a, res['error'])); msgs.append(traceback.format_exc())
    return res, msgs


def procesos_individuales(n_animales):
    """Processes for the individual reports: several animals at a time when there are 3 or more (all the cores up to 4,
    one core free above that; at most 6)."""
    if n_animales < 3:
        return 1
    c = os.cpu_count() or 2
    return max(1, min(6, c if c <= 4 else c - 1, n_animales))


def individuales(ses, rows, destino, opciones, fase='ymaze', version='', log=print):
    """For each chosen animal: folder <destino>/<animal> with its figures, raw-data Excel and PDF report. With 3 or more
    animals, several are generated at a time in separate processes."""
    os.makedirs(destino, exist_ok=True)
    nombres = dict(variables(ses))
    animales = sorted({animal(r) for r in rows}, key=lambda a: _clave_orden((a,)))
    pruebas = {a: sorted([r for r in rows if animal(r) == a], key=orden_cronologico) for a in animales}
    hechos = []
    N = len(animales)
    _progreso(log, 0, N, 'Preparando…')
    nproc = opciones.get('procesos') or procesos_individuales(N)
    if nproc > 1:
        try:
            return _individuales_paralelo(ses, pruebas, animales, destino, opciones, version, nombres, log, nproc)
        except (OSError, ImportError, RuntimeError) as e:          # no processes available: one animal at a time
            log('  (en paralelo no fue posible: %s; se generan uno por uno)' % e)
    for ia, a in enumerate(animales):
        rr = pruebas[a]
        log('Animal %s: %d prueba(s)…' % (a, len(rr)))
        _progreso(log, ia, N, 'Animal %s (%d de %d)' % (a, ia + 1, N))

        def paso(f, texto, ia=ia, a=a):
            _progreso(log, ia + min(0.99, f), N, 'Animal %s (%d de %d) · %s' % (a, ia + 1, N, texto))
        hechos.append(_animal_individual(ses, rr, a, destino, opciones, version, nombres, log, paso))
    _progreso(log, N, N, 'Terminado')
    return hechos


def _individuales_paralelo(ses, pruebas, animales, destino, opciones, version, nombres, log, nproc):
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
    N = len(animales)
    log('Reportes de %d animales en %d procesos simultáneos…' % (N, nproc))
    ex = ProcessPoolExecutor(nproc, mp_context=mp.get_context('spawn'))
    futs = {}
    hechos = {}
    try:
        for a in animales:
            futs[ex.submit(_animal_proceso, ses, pruebas[a], a, destino, opciones, version, nombres)] = a
        pend = set(futs)
        while pend:
            _progreso(log, len(hechos), N, 'Animales terminados: %d de %d (%d a la vez)' % (len(hechos), N, nproc))
            listos, pend = wait(pend, timeout=0.5, return_when=FIRST_COMPLETED)
            for f in listos:
                a = futs[f]
                res, msgs = f.result()
                log('Animal %s: %d prueba(s)%s' % (a, len(pruebas[a]), ' — error' if res.get('error') else ''))
                for m in msgs:
                    log(m)
                hechos[a] = res
        _progreso(log, N, N, 'Terminado')
        return [hechos[a] for a in animales]
    except BaseException:
        # cancelled or failed: stop the processes still running (what is already saved is kept)
        for f in futs:
            f.cancel()
        for pr in list(getattr(ex, '_processes', {}).values()):
            try:
                pr.terminate()
            except Exception:
                pass
        raise
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
