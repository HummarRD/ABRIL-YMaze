# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL — results Excel workbook with a professional finish.
Author: Humberto Martínez-Orozco

Structure:
  Cover · Summary · Summary by group · Locomotion · Exploration patterns · Sequences ·
  Quality control · Glossary · Parameters
Each results sheet: title, subtitle, row No., source folder, headers with units,
banded rows, filters, frozen panes, final "Notes" column (in red when there is a problem)
and a block of notes in red at the end of the table.
"""
import os, re, json, time
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
import abril_idioma as _IDIOMA; _IDIOMA.instalar(tk_tambien=False)  # translated Excel/PDF/figures when English is selected

FONT = 'Arial'
NAVY = '1F3F8C'; SKY = '2B8CC4'; BAND = 'F3F6FB'; GRID = 'D5DCE8'; INK = '1F2937'; MUTED = '6B7280'; RED = 'C00000'
THIN = Side(style='thin', color=GRID)
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

# ------------------------------------------------------------------ visible names and formats
# key: (visible header, number format or None, width)
COL = {
 'n': ('N°', '0', 5), 'id_unico': ('ID animal', None, 21), 'carpeta': ('Carpeta de origen', None, 32),
 'grupo': ('Grupo', None, 24), 'caja': ('Caja', None, 7), 'animal': ('Animal', '0', 8),
 'genotipo': ('Genotipo', None, 13), 'tratamiento': ('Tratamiento', None, 13), 'sexo': ('Sexo', None, 8),
 'set': ('Set', None, 5), 'tiempo_meses': ('Mes de tratamiento', '0', 9), 'fecha': ('Fecha', None, 11),
 'entradas_totales': ('Entradas totales', '0', 10), 'alternancias': ('Alternancias', '0', 11),
 'pct_alternancia': ('% alternancia', '0.0', 11), 'reentradas_mismo_brazo': ('Reentradas mismo brazo', '0', 11),
 'entradas_A': ('Entradas A', '0', 8), 'entradas_B': ('Entradas B', '0', 8), 'entradas_C': ('Entradas C', '0', 8),
 'tiempo_A_s': ('Tiempo en A (s)', '0.0', 9), 'tiempo_B_s': ('Tiempo en B (s)', '0.0', 9), 'tiempo_C_s': ('Tiempo en C (s)', '0.0', 9),
 'tiempo_centro_s': ('Tiempo en centro (s)', '0.0', 9), 'latencia_primera_entrada_s': ('Latencia 1.ª entrada (s)', '0.00', 10),
 'primer_brazo': ('Primer brazo', None, 7), 'distancia_total_m': ('Distancia total (m)', '0.00', 10),
 'velocidad_media_cm_s': ('Velocidad media (cm/s)', '0.00', 10), 'velocidad_en_movimiento_cm_s': ('Velocidad en movimiento (cm/s)', '0.00', 11),
 'tiempo_inmovil_s': ('Tiempo inmóvil (s)', '0.0', 9), 'pct_tiempo_inmovil': ('% tiempo inmóvil', '0.0', 9),
 'episodios_inmovilidad': ('Episodios de inmovilidad', '0', 10), 'episodio_inmovil_mas_largo_s': ('Episodio inmóvil más largo (s)', '0.0', 11),
 'escala_px_cm': ('Escala (px/cm)', '0.00', 8), 'metodo_escala': ('Método de calibración', None, 18),
 'SAP_pct': ('SAP (%)', '0.0', 8), 'AAR_pct': ('AAR (%)', '0.0', 8), 'SAR_pct': ('SAR (%)', '0.0', 8),
 'SAP_n': ('SAP (n)', '0', 7), 'AAR_n': ('AAR (n)', '0', 7), 'SAR_n': ('SAR (n)', '0', 7), 'n_tripletas': ('Tripletas (n)', '0', 8),
 'racha_alternancias_max': ('Racha máx. de alternancias', '0', 10), 'racha_alternancias_media': ('Racha media de alternancias', '0.00', 10),
 'n_rachas_alternancia': ('Rachas de alternancia (n)', '0', 10), 'interrupciones_n': ('Interrupciones (n)', '0', 10),
 'interrupciones_por_AAR': ('Interrupciones por AAR', '0', 10), 'interrupciones_por_SAR': ('Interrupciones por SAR', '0', 10),
 'pct_recuperacion_inmediata': ('% recuperación inmediata', '0.0', 10), 'racha_errores_max': ('Racha máx. de errores', '0', 9),
 'estrategia': ('Estrategia de exploración', None, 34), 'sesgo_giro_derecha': ('Proporción de giros a la derecha', '0.00', 10),
 'fuerza_sesgo_giro': ('Fuerza del sesgo de giro (0–1)', '0.00', 10), 'SAP_esperado_por_sesgo_pct': ('SAP esperado por sesgo (%)', '0.0', 10),
 'alternancia_sobre_sesgo_pp': ('Alternancia sobre el sesgo (pp)', '0.0', 11), 'P_repetir_giro': ('P(repetir giro)', '0.00', 9),
 'p_permutacion': ('p (permutación)', '0.000', 9), 'pct_giros_derecha': ('% giros a la derecha', '0.0', 9),
 'giro_constante_max': ('Giro constante máx.', '0', 9), 'circuitos_repetitivos_n': ('Circuitos repetitivos (n)', '0', 10),
 'vaiven_max': ('Vaivén máx.', '0', 8), 'vaiven_repetitivo_n': ('Vaivén repetitivo (n)', '0', 9),
 'par_vaiven_dominante': ('Par de vaivén dominante', None, 9), 'motivos_frecuentes': ('Motivos de giro frecuentes', None, 24),
 'entropia_brazos': ('Uniformidad de uso de brazos (0–1)', '0.000', 11),
 'alt_min1_pct': ('% alternancia min 1', '0.0', 9), 'alt_min2_pct': ('% alternancia min 2', '0.0', 9), 'alt_min3_pct': ('% alternancia min 3', '0.0', 9),
 'entradas_min1': ('Entradas min 1', '0', 8), 'entradas_min2': ('Entradas min 2', '0', 8), 'entradas_min3': ('Entradas min 3', '0', 8),
 'secuencia': ('Secuencia de entradas', None, 40), 'tripletas': ('Tripletas (S=SAP, a=AAR, r=SAR)', None, 34),
 'giros': ('Giros (D=derecha, I=izquierda, M=mismo)', None, 34), 'entradas_tiempos': ('Tiempo de cada entrada (s: brazo)', None, 60),
 'inicio_prueba_s': ('Inicio de la prueba (s de video)', '0.00', 11), 'duracion_analizada_s': ('Duración analizada (s)', '0.0', 10),
 'pct_fotogramas_detectados': ('% fotogramas con ratón detectado', '0.0', 11), 'archivo': ('Archivo de video', None, 58),
 'pct_raton_fuera_aparato': ('Ratón fuera del aparato (%)', '0.0', 10),
 'verificacion_aparato': ('Verificación con el rastreo', None, 26), 'brazos_cortados': ('Brazos cortados por el borde', None, 10),
 'resolucion': ('Resolución', None, 10), 'fps': ('FPS', '0', 6), 'origen_geometria': ('Origen de la geometría', None, 20),
 'geom_score': ('Ajuste del aparato (0–1)', '0.000', 10), 'mapa_deteccion': ('Mapa de detección', None, 14),
 'centro_x': ('Centro X (px)', '0.0', 8), 'centro_y': ('Centro Y (px)', '0.0', 8), 'angulos_ABC': ('Ángulos A, B, C (°)', None, 16),
 'media_anchura_brazo_px': ('Media anchura del brazo (px)', '0.0', 10), 'largo_brazo_px': ('Largo del aserrín (px)', '0.0', 10),
 'gris_aserrin': ('Gris del aserrín', '0', 8), 'umbral_raton': ('Umbral del ratón', '0.0', 8), 'area_raton_px': ('Área del ratón (px)', '0', 9),
 'cambios_iluminacion_s': ('Cambios de iluminación (s)', None, 12), 'fin_anticipado_s': ('Fin anticipado (s de prueba)', '0.0', 11),
 'segundos_proceso': ('Tiempo de proceso (s)', '0', 9),
 'IACG': ('IACG (índice de alternancia corregido por giro)', '0.00', 12), 'observaciones': ('Observaciones', None, 60),
}
COL.update({
 'rectitud': ('Rectitud de la trayectoria (0–1)', '0.00', 10), 'sinuosidad_deg_cm': ('Sinuosidad (°/cm)', '0.00', 9),
 'giros_90_por_m': ('Giros ≥ 90° por metro', '0.00', 9), 'regresos_n': ('Regresos (vaivén, n)', '0', 9),
 'pct_regresos': ('% episodios que regresan', '0.0', 10), 'pct_giros_horario': ('% giros en sentido horario', '0.0', 10),
 'rotaciones_horario': ('Rotaciones completas horario', '0', 10), 'rotaciones_antihorario': ('Rotaciones completas antihorario', '0', 11),
 'episodios_locomocion': ('Episodios de locomoción', '0', 10), 'recorrido_medio_episodio_cm': ('Recorrido medio por episodio (cm)', '0.0', 11),
 'indice_habituacion': ('Índice de habituación (dist. último/primer minuto)', '0.00', 12),
 'dist_min1_m': ('Distancia min 1 (m)', '0.00', 9), 'dist_min2_m': ('Distancia min 2 (m)', '0.00', 9), 'dist_min3_m': ('Distancia min 3 (m)', '0.00', 9),
 'largo_cuerpo_cm': ('Largo del cuerpo, cabeza–base de la cola (cm)', '0.0', 12), 'pct_cola_visible': ('Cola visible (% del tiempo)', '0.0', 10),
 'concordancia_cola_cabeza': ('Concordancia cola–cabeza (%)', '0.0', 11),
 'barridos_cabeza_quieto_n': ('Barridos de cabeza estando quieto (n)', '0', 11),
 'barridos_cabeza_por_min_quieto': ('Barridos de cabeza por minuto quieto', '0.0', 11),
 'levantamientos_n': ('Levantamientos (n)', '0', 10), 'levantamientos_s': ('Levantamientos (s)', '0.0', 10),
 'estiramientos_n': ('Posturas estiradas (n)', '0', 10), 'estiramientos_s': ('Posturas estiradas (s)', '0.0', 10),
 'asomadas_total': ('Asomadas a los brazos (n)', '0', 10), 'asomadas_A': ('Asomadas a A (n)', '0', 8),
 'asomadas_B': ('Asomadas a B (n)', '0', 8), 'asomadas_C': ('Asomadas a C (n)', '0', 8),
})
for z in ['A', 'B', 'C', 'centro']:
    COL[f'distancia_{z}_m'] = (f'Distancia en {z} (m)', '0.00', 9)
    COL[f'tiempo_inmovil_{z}_s'] = (f'Tiempo inmóvil en {z} (s)', '0.0', 9)
    COL[f'pct_inmovil_en_{z}'] = (f'% inmóvil en {z}', '0.0', 9)
for p in 'ABC':
    for q in 'ABC':
        COL[f'trans_{p}{q}'] = (f'{p}→{q}', '0', 5)

BASE = ['n', 'id_unico', 'carpeta', 'grupo']
SHEETS = [
 ('Resumen', 'Resultados principales por video',
  BASE + ['genotipo', 'tratamiento', 'sexo', 'set', 'tiempo_meses', 'fecha',
          'entradas_totales', 'alternancias', 'pct_alternancia', 'reentradas_mismo_brazo', 'entradas_A', 'entradas_B', 'entradas_C',
          'tiempo_A_s', 'tiempo_B_s', 'tiempo_C_s', 'tiempo_centro_s', 'latencia_primera_entrada_s', 'primer_brazo',
          'distancia_total_m', 'velocidad_media_cm_s', 'tiempo_inmovil_s', 'SAP_pct', 'AAR_pct', 'SAR_pct',
          'racha_alternancias_max', 'IACG', 'alternancia_sobre_sesgo_pp', 'estrategia',
          'inicio_prueba_s', 'duracion_analizada_s', 'pct_fotogramas_detectados', 'archivo', 'observaciones']),
 ('Locomoción', 'Distancia recorrida, velocidad e inmovilidad (total y por zona del laberinto)',
  BASE + ['distancia_total_m', 'velocidad_media_cm_s', 'velocidad_en_movimiento_cm_s', 'tiempo_inmovil_s', 'pct_tiempo_inmovil',
          'episodios_inmovilidad', 'episodio_inmovil_mas_largo_s']
       + [c for z in ['A', 'B', 'C', 'centro'] for c in ([f'tiempo_{z}_s'] if z != 'centro' else ['tiempo_centro_s'])
          + [f'distancia_{z}_m', f'tiempo_inmovil_{z}_s', f'pct_inmovil_en_{z}']]
       + ['escala_px_cm', 'metodo_escala', 'archivo', 'observaciones']),
 ('Trayectoria y postura', 'Forma de la trayectoria, distancia por minuto y puntos del cuerpo (cabeza, centro, base y punta de la cola)',
  BASE + ['distancia_total_m', 'dist_min1_m', 'dist_min2_m', 'dist_min3_m', 'indice_habituacion', 'rectitud', 'sinuosidad_deg_cm',
          'giros_90_por_m', 'regresos_n', 'pct_regresos', 'pct_giros_horario', 'rotaciones_horario', 'rotaciones_antihorario',
          'episodios_locomocion', 'recorrido_medio_episodio_cm', 'largo_cuerpo_cm', 'pct_cola_visible', 'concordancia_cola_cabeza',
          'levantamientos_n', 'levantamientos_s', 'asomadas_total', 'asomadas_A', 'asomadas_B', 'asomadas_C',
          'barridos_cabeza_quieto_n', 'barridos_cabeza_por_min_quieto', 'estiramientos_n', 'estiramientos_s', 'archivo', 'observaciones']),
 ('Patrones de exploración', 'Tipos de tripleta, rachas de alternancia, interrupciones, giros y estrategia (memoria vs estrategia de giro)',
  BASE + ['entradas_totales', 'n_tripletas', 'SAP_n', 'SAP_pct', 'AAR_n', 'AAR_pct', 'SAR_n', 'SAR_pct',
          'estrategia', 'IACG', 'alternancia_sobre_sesgo_pp', 'SAP_esperado_por_sesgo_pct', 'sesgo_giro_derecha', 'fuerza_sesgo_giro',
          'P_repetir_giro', 'p_permutacion',
          'racha_alternancias_max', 'racha_alternancias_media', 'n_rachas_alternancia', 'interrupciones_n',
          'interrupciones_por_AAR', 'interrupciones_por_SAR', 'pct_recuperacion_inmediata', 'racha_errores_max',
          'pct_giros_derecha', 'giro_constante_max', 'circuitos_repetitivos_n', 'vaiven_max', 'vaiven_repetitivo_n',
          'par_vaiven_dominante', 'motivos_frecuentes', 'entropia_brazos',
          'alt_min1_pct', 'alt_min2_pct', 'alt_min3_pct', 'entradas_min1', 'entradas_min2', 'entradas_min3']
       + [f'trans_{p}{q}' for p in 'ABC' for q in 'ABC'] + ['archivo', 'observaciones']),
 ('Secuencias', 'Secuencia de entradas, tipos de tripleta y giros de cada animal',
  BASE + ['secuencia', 'tripletas', 'giros', 'entradas_tiempos', 'archivo', 'observaciones']),
 ('Control de calidad', 'Predetección del aparato, detección del ratón y calibración por video',
  BASE + ['resolucion', 'fps', 'origen_geometria', 'geom_score', 'mapa_deteccion', 'centro_x', 'centro_y', 'angulos_ABC',
          'media_anchura_brazo_px', 'largo_brazo_px', 'escala_px_cm', 'metodo_escala', 'gris_aserrin', 'umbral_raton', 'area_raton_px',
          'pct_raton_fuera_aparato', 'verificacion_aparato', 'brazos_cortados',
          'cambios_iluminacion_s', 'fin_anticipado_s', 'inicio_prueba_s', 'duracion_analizada_s', 'pct_fotogramas_detectados',
          'segundos_proceso', 'archivo', 'observaciones']),
]
GROUP_VARS = [('entradas_totales', 'Entradas totales', '0.0'), ('pct_alternancia', '% alternancia', '0.0'),
              ('distancia_total_m', 'Distancia total (m)', '0.00'), ('tiempo_inmovil_s', 'Tiempo inmóvil (s)', '0.0'),
              ('SAP_pct', 'SAP (%)', '0.0'), ('IACG', 'IACG', '0.00'), ('alternancia_sobre_sesgo_pp', 'Alternancia sobre el sesgo (pp)', '0.0')]


# ------------------------------------------------------------------ style utilities
def _f(size=10, bold=False, color=INK, italic=False):
    return Font(name=FONT, size=size, bold=bold, color=color, italic=italic)

def _title(ws, title, subtitle, ncols):
    ws.sheet_view.showGridLines = False
    ws['A1'] = title; ws['A1'].font = _f(16, True, NAVY)
    ws['A2'] = subtitle; ws['A2'].font = _f(9, False, MUTED, italic=True)
    ws.row_dimensions[1].height = 26; ws.row_dimensions[2].height = 16; ws.row_dimensions[3].height = 6
    for c in range(1, max(ncols, 1) + 1):
        ws.cell(row=3, column=c).border = Border(bottom=Side(style='medium', color=SKY))

def _header(ws, row, labels):
    for j, lab in enumerate(labels, 1):
        c = ws.cell(row=row, column=j, value=lab)
        c.font = _f(9, True, 'FFFFFF'); c.fill = PatternFill('solid', fgColor=NAVY)
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True); c.border = BORDER
    ws.row_dimensions[row].height = 42

def autofit(ws, header_row=5, min_h=15.0, line_h=12.0):
    """Sets the height of each row so that the (wrapped) text is not cut off."""
    import math as _m
    widths = {}
    for col, dim in ws.column_dimensions.items():
        widths[col] = dim.width or 8.43
    # no header word may be split: minimum width = longest word
    for c in ws[header_row]:
        if c.value is None:
            continue
        fs = (c.font.sz or 10) if c.font else 10
        lw = max(len(wd) for wd in str(c.value).replace('\n', ' ').split())
        need_w = lw * fs / 10.0 / 0.80 + 1.8
        if widths.get(c.column_letter, 8.43) < need_w:
            ws.column_dimensions[c.column_letter].width = need_w
            widths[c.column_letter] = need_w
    for row in ws.iter_rows(min_row=header_row):
        filled = [c for c in row if c.value not in (None, '')]
        if len(filled) < 2 and row[0].row != header_row:
            continue        # footnotes: the text runs freely to the right
        need = 1
        for c in row:
            if c.value is None or c.coordinate in ws.merged_cells:
                continue
            txt = str(c.value)
            w = widths.get(c.column_letter, 8.43)
            fs = (c.font.sz or 10) if c.font else 10
            bold = bool(c.font and c.font.b)
            cap = max(1.0, (w - 1.5) * 10.0 / fs * (0.82 if bold else 0.95))
            lines = sum(max(1, _m.ceil(len(p) / cap)) for p in txt.split('\n'))
            if lines > 1 or len(txt) > cap:
                al = c.alignment
                c.alignment = Alignment(horizontal=al.horizontal, vertical=al.vertical or 'center', wrap_text=True, indent=al.indent)
            need = max(need, lines)
        h = max(min_h, line_h * need + 6)
        cur = ws.row_dimensions[row[0].row].height
        if cur is None or cur < h or row[0].row == header_row:
            ws.row_dimensions[row[0].row].height = h


def _clean(v):
    if v is None: return None
    if isinstance(v, float) and v != v: return None
    if isinstance(v, str) and v.strip() in ('', 'nan', 'None'): return None
    return v

def _entradas_txt(v):
    try:
        return '; '.join(f'{t:.1f}: {a}' for t, a in json.loads(v))
    except Exception:
        return v

def _group(r):
    g, t = (r.get('genotipo') or ''), (r.get('tratamiento') or '')
    lab = f'{g} / {t}' if (g or t) else 'Sin metadatos'
    m = r.get('tiempo_meses')
    return f'{lab} · mes {int(m)}' if m not in (None, '') and m == m else lab

def _problems(r):
    out = [x.strip() for x in str(r.get('revisar') or '').split(';') if x.strip()]
    if r.get('revisar_mapa'): out.append(f"no se generó el mapa de calor ({r['revisar_mapa']})")
    if r.get('revisar_puntos'): out.append(str(r['revisar_puntos']))
    return out

def _table(ws, rows, keys, start_row):
    """Writes the table (header + banded rows) and returns the last row used."""
    _header(ws, start_row, [COL.get(k, (k, None, 12))[0] for k in keys])
    for i, r in enumerate(rows):
        rr = start_row + 1 + i
        probs = _problems(r)
        for j, k in enumerate(keys, 1):
            if k == 'observaciones': v = '; '.join(probs) if probs else 'Sin observaciones'
            elif k == 'entradas_tiempos': v = _entradas_txt(r.get(k))
            else: v = _clean(r.get(k))
            c = ws.cell(row=rr, column=j, value=v)
            fmt = COL.get(k, (k, None, 12))[1]
            if fmt and isinstance(v, (int, float)): c.number_format = fmt
            c.border = BORDER
            num = isinstance(v, (int, float))
            left = not (num or k in ('n', 'set', 'primer_brazo', 'sexo', 'caja'))
            c.alignment = Alignment(horizontal='left' if left else 'center', vertical='center', indent=1 if left else 0,
                                    wrap_text=k in ('observaciones', 'estrategia', 'carpeta', 'grupo'))
            if k == 'observaciones':
                c.font = _f(9, bool(probs), RED if probs else MUTED)
            elif k == 'n':
                c.font = _f(9, True, NAVY)
            else:
                c.font = _f(9)
            if i % 2 == 1: c.fill = PatternFill('solid', fgColor=BAND)
        ws.row_dimensions[rr].height = 30
    for j, k in enumerate(keys, 1):
        ws.column_dimensions[get_column_letter(j)].width = COL.get(k, (k, None, 12))[2]
    last = start_row + len(rows)
    ws.freeze_panes = ws.cell(row=start_row + 1, column=3)
    ws.auto_filter.ref = f"A{start_row}:{get_column_letter(len(keys))}{max(last, start_row)}"
    return last

def _notes(ws, rows, row, extra=None, ncols=8):
    """Block of notes at the end of the table (red text)."""
    items = [(r['n'], r.get('id_unico'), r.get('carpeta'), p) for r in rows for p in _problems(r)]
    items_extra = list(extra or [])
    row += 2
    c = ws.cell(row=row, column=1, value='Observaciones y problemas detectados'); c.font = _f(11, True, RED)
    ws.cell(row=row, column=1).border = Border(bottom=Side(style='thin', color=RED))
    row += 1
    if not items and not items_extra:
        c = ws.cell(row=row, column=1, value='Sin observaciones: todos los videos se analizaron sin inconvenientes.')
        c.font = _f(9, False, '2E7D32', italic=True); return row
    for n, i, carp, p in items:
        c = ws.cell(row=row, column=1, value=f'N° {n} · {i} · {carp}: {p}'); c.font = _f(9, False, RED)
        row += 1
    for t in items_extra:
        c = ws.cell(row=row, column=1, value=t); c.font = _f(9, False, RED); row += 1
    return row


# ------------------------------------------------------------------ libro completo
def _meta_cols(rows):
    """Subject data validated in the session (animal number, strain, treatment start date and those added
    by the user): columns and headers."""
    cols, labels = [], {}
    for r in rows:
        for k in r.get('meta_cols') or []:
            if k not in cols: cols.append(k)
        labels.update(r.get('meta_labels') or {})
    if cols:
        cols = [k for k in cols if k != 'numero_animal'] + ['validado']
        labels['validado'] = 'Datos validados'
    for k in cols:
        if k not in COL:
            COL[k] = (labels.get(k, k), '0' if k == 'dias_de_tratamiento' else None, 12 if k == 'validado' else 15)
    return cols, labels

def write_workbook(rows_in, path, P, A, version, glosario, avisos=None, author='Humberto Martínez-Orozco', por_grupo=False):
    """por_grupo=False: raw-data workbook (at the end of the video analysis), sorted by folder/animal.
    por_grupo=True: workbook of the Analysis tab; keeps the order and the groups assigned by the user
    (field 'grupo') and adds the Summary by group sheet."""
    if por_grupo:
        rows = [dict(r) for r in rows_in]
    elif any(r.get('orden') for r in rows_in):
        # session: the order in which the videos were added
        rows = sorted([dict(r) for r in rows_in], key=lambda r: (r.get('orden') or 10 ** 6, str(r.get('archivo'))))
    else:
        rows = sorted([dict(r) for r in rows_in],
                      key=lambda r: (str(r.get('carpeta') or ''), r.get('tiempo_meses') if r.get('tiempo_meses') is not None else 99,
                                     str(r.get('caja') or ''), r.get('animal') if r.get('animal') is not None else 999, str(r.get('archivo'))))
    for i, r in enumerate(rows, 1):
        r['n'] = i
        if not por_grupo or not r.get('grupo'): r['grupo'] = r.get('grupo') or _group(r)
    n_prob = sum(1 for r in rows if _problems(r))
    wb = Workbook(); wb.remove(wb.active)

    # ---------------- Portada
    ws = wb.create_sheet('Portada'); ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = 'portrait'; ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 1
    ws.column_dimensions['A'].width = 3; ws.column_dimensions['B'].width = 34; ws.column_dimensions['C'].width = 70
    try:
        from openpyxl.drawing.image import Image as XLImage
        lp = os.path.join(getattr(__import__('sys'), '_MEIPASS', os.path.dirname(os.path.abspath(__file__))), 'abril_logo.png')
        if os.path.exists(lp):
            img = XLImage(lp); img.width, img.height = 150, 138; ws.add_image(img, 'D2')
    except Exception:
        pass
    ws['B2'] = 'ABRIL'; ws['B2'].font = _f(26, True, NAVY)
    ws['B3'] = 'Animal Behavior Real-time Intelligent Lab-tracker'; ws['B3'].font = _f(11, False, SKY)
    ws['B5'] = 'Laberinto en Y — alternancia espontánea'; ws['B5'].font = _f(14, True, INK)
    ws['B6'] = 'Resultados con grupos asignados' if por_grupo else 'Datos crudos del análisis de videos'; ws['B6'].font = _f(10, False, MUTED, italic=True)
    carpetas = sorted(set(str(r.get('carpeta') or '') for r in rows))
    info = [('Autor del software', author), ('Versión', __import__('abril_edicion').etiqueta_larga(version)),
            ('Fecha del análisis', time.strftime('%Y-%m-%d %H:%M')),
            ('Videos analizados', len(rows)),
            ('Videos con observaciones', n_prob),
            ('Carpetas de origen', '\n'.join(carpetas) if carpetas else '—'),
            ('Duración analizada por prueba', '180 s desde la detección del ratón (ver hoja Parámetros)'),
            ('Aparato', f"Brazos de {A.get('arm_len_cm')} × {A.get('arm_width_cm')} cm (largo × ancho interno)")]
    r0 = 8
    for i, (k, v) in enumerate(info):
        a = ws.cell(row=r0 + i, column=2, value=k); a.font = _f(10, True, INK)
        b = ws.cell(row=r0 + i, column=3, value=v); b.font = _f(10, False, RED if (k == 'Videos con observaciones' and n_prob) else INK)
        b.alignment = Alignment(wrap_text=True, vertical='top', horizontal='left'); a.alignment = Alignment(vertical='top')
        a.border = Border(bottom=Side(style='hair', color=GRID)); b.border = Border(bottom=Side(style='hair', color=GRID))
        if k == 'Carpetas de origen': ws.row_dimensions[r0 + i].height = max(15, 13 * len(carpetas))
    r1 = r0 + len(info) + 2
    ws.cell(row=r1, column=2, value='Contenido del libro').font = _f(12, True, NAVY)
    idx = [('Resumen', 'Resultados principales por video (numerados), con la carpeta de origen.')]
    if por_grupo: idx.append(('Resumen por grupo', 'n, media y error estándar por grupo (fórmulas vinculadas a Resumen).'))
    idx += [
           ('Locomoción', 'Distancia (m), velocidad e inmovilidad, total y por zona (A, B, C, centro).'),
           ('Patrones de exploración', 'SAP / AAR / SAR, rachas, interrupciones, giros y memoria vs estrategia de giro.'),
           ('Secuencias', 'Secuencia de entradas, tripletas, giros y tiempo de cada entrada.'),
           ('Control de calidad', 'Detección del aparato y del ratón, calibración y avisos técnicos.'),
           ('Glosario', 'Definición de cada medida.'), ('Parámetros', 'Criterios y umbrales usados en este análisis.')]
    for i, (sh, d) in enumerate(idx, 1):
        a = ws.cell(row=r1 + i, column=2, value=f'→ {sh}'); a.hyperlink = f"#'{sh}'!A1"; a.font = Font(name=FONT, size=10, color=SKY, underline='single')
        ws.cell(row=r1 + i, column=3, value=d).font = _f(9, False, MUTED)
    r2 = r1 + len(idx) + 2
    ws.cell(row=r2, column=2, value='Cómo leer este libro').font = _f(12, True, NAVY)
    tips = ['Cada video tiene un número (N°) que es el mismo en todas las hojas.',
            'La columna "Observaciones" (al final de cada tabla) aparece en rojo cuando hay algo que revisar;',
            'al final de cada hoja se listan todas las observaciones en rojo.',
            'Los encabezados permiten filtrar y ordenar; la fila de títulos y las columnas N° e ID quedan fijas.',
            'Las definiciones de cada medida están en la hoja Glosario.']
    for i, t in enumerate(tips, 1):
        ws.cell(row=r2 + i, column=2, value='•').font = _f(10, True, SKY)
        ws.cell(row=r2 + i, column=3, value=t).font = _f(9)
    if avisos:
        r3 = r2 + len(tips) + 2
        ws.cell(row=r3, column=2, value='Avisos del procesamiento').font = _f(12, True, RED)
        for i, t in enumerate(avisos, 1):
            c = ws.cell(row=r3 + i, column=2, value=t); c.font = _f(9, False, RED)

    # ---------------- results sheets
    meta, mlab = _meta_cols(rows)
    # identical identification block in all the sheets (to filter and cross sheets)
    idk = list(BASE)
    if meta or any(r.get('cepa') for r in rows):
        COL.setdefault('cepa', ('Cepa', None, 12)); idk.append('cepa')
    idk += ['genotipo', 'tratamiento', 'sexo', 'set', 'tiempo_meses'] + (['caja'] if any(r.get('caja') for r in rows) else []) + ['fecha']
    idk += [k for k in meta if k not in idk and not (k.startswith('x_') and re.search(r'(?i)\bmes(es)?\b|\bcaja\b', str(COL.get(k, (k,))[0])))]
    for name, sub, keys in SHEETS:
        keys = idk + [k for k in keys if k not in idk]
        ws = wb.create_sheet(name)
        _title(ws, f'{name}', f'{sub} · {__import__("abril_edicion").etiqueta(version)} · {len(rows)} videos', len(keys))
        last = _table(ws, rows, keys, 5)
        _notes(ws, rows, last, avisos if name == 'Resumen' else None, len(keys))
        ws.sheet_properties.tabColor = NAVY if name == 'Resumen' else SKY
        ws.page_setup.orientation = 'landscape'; ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_title_rows = '5:5'
        if name == 'Resumen':
            res_keys, res_last = keys, last

    # ---------------- Summary by group (formulas over the Summary sheet)
    if por_grupo: _group_sheet(wb, rows, res_keys, res_last)
    _finish(wb, rows, P, A, version, glosario)
    wb.save(path)
    return path


def _group_sheet(wb, rows, res_keys, res_last):
    ws = wb.create_sheet('Resumen por grupo', 2)
    _title(ws, 'Resumen por grupo', 'n, media y error estándar (EE) calculados con fórmulas a partir de la hoja Resumen', 2 + 3*len(GROUP_VARS))
    gcol = get_column_letter(res_keys.index('grupo') + 1); R0, R1 = 6, res_last
    labels = ['Grupo', 'n']
    for _, lab, _f_ in GROUP_VARS: labels += [f'{lab} · media', f'{lab} · EE']
    _header(ws, 5, labels)
    groups = sorted(set(r['grupo'] for r in rows))
    for i, gname in enumerate(groups):
        rr = 6 + i
        ws.cell(row=rr, column=1, value=gname)
        grng = f"Resumen!${gcol}${R0}:${gcol}${R1}"
        ws.cell(row=rr, column=2, value=f'=COUNTIFS({grng},$A{rr})')
        for j, (k, lab, fmt) in enumerate(GROUP_VARS):
            vc = get_column_letter(res_keys.index(k) + 1); vr = f"Resumen!${vc}${R0}:${vc}${R1}"
            mc = 3 + 2*j; mcl = get_column_letter(mc)
            nv = f'SUMPRODUCT(({grng}=$A{rr})*ISNUMBER({vr}))'
            ws.cell(row=rr, column=mc, value=f'=IFERROR(SUMPRODUCT(({grng}=$A{rr})*ISNUMBER({vr}),{vr})/{nv},"—")')
            ws.cell(row=rr, column=mc + 1,
                    value=f'=IFERROR(SQRT(SUMPRODUCT(({grng}=$A{rr})*ISNUMBER({vr}),({vr}-{mcl}{rr})^2)/({nv}-1))/SQRT({nv}),"—")')
        for c in range(1, len(labels) + 1):
            cell = ws.cell(row=rr, column=c); cell.border = BORDER; cell.font = _f(9, c == 1)
            cell.alignment = Alignment(horizontal='left' if c == 1 else 'center', vertical='center', wrap_text=c == 1)
            if c >= 3: cell.number_format = GROUP_VARS[(c - 3)//2][2]
            if c == 2: cell.number_format = '0'
            if i % 2 == 1: cell.fill = PatternFill('solid', fgColor=BAND)
    ws.column_dimensions['A'].width = 30; ws.column_dimensions['B'].width = 6
    for c in range(3, len(labels) + 1): ws.column_dimensions[get_column_letter(c)].width = 12
    ws.freeze_panes = 'B6'
    rn = 6 + len(groups) + 1
    ws.cell(row=rn, column=1, value='EE = desviación estándar / √n. Los valores se recalculan si se editan o filtran datos en la hoja Resumen '
                                     '(las celdas vacías no se cuentan). "—" = datos insuficientes.').font = _f(8, False, MUTED, italic=True)
    ws.sheet_properties.tabColor = NAVY


def _finish(wb, rows, P, A, version, glosario):
    # ---------------- Glosario
    ws = wb.create_sheet('Glosario'); _title(ws, 'Glosario', 'Definición de las medidas del análisis', 2)
    _header(ws, 5, ['Término', 'Significado'])
    for i, (k, v) in enumerate(glosario):
        a = ws.cell(row=6 + i, column=1, value=k); b = ws.cell(row=6 + i, column=2, value=v)
        for c in (a, b):
            c.border = BORDER; c.alignment = Alignment(wrap_text=True, vertical='top'); c.font = _f(9, c is a)
            if i % 2 == 1: c.fill = PatternFill('solid', fgColor=BAND)
    ws.column_dimensions['A'].width = 34; ws.column_dimensions['B'].width = 120

    # ---------------- Parameters
    ws = wb.create_sheet('Parametros'); ws.title = 'Parámetros'
    _title(ws, 'Parámetros', 'Criterios y umbrales usados en este análisis (para reproducibilidad)', 3)
    _header(ws, 5, ['Módulo', 'Parámetro', 'Valor'])
    items = [('Detección', k, v) for k, v in P.items()] + [('Análisis', k, v) for k, v in A.items()] + [('Software', 'versión', __import__('abril_edicion').etiqueta_larga(version))]
    for i, (m, k, v) in enumerate(items):
        for j, val in enumerate([m, k, v], 1):
            c = ws.cell(row=6 + i, column=j, value=val); c.border = BORDER; c.font = _f(9)
            c.alignment = Alignment(horizontal='left' if j < 3 else 'center')
            if i % 2 == 1: c.fill = PatternFill('solid', fgColor=BAND)
    ws.column_dimensions['A'].width = 12; ws.column_dimensions['B'].width = 30; ws.column_dimensions['C'].width = 16

    for w in wb.worksheets:
        if w.title != 'Portada': w.sheet_properties.tabColor = w.sheet_properties.tabColor or SKY
    for w_ in wb.worksheets:
        if w_.title != 'Portada':
            try: autofit(w_, 5)
            except Exception: pass
    wb.calculation.fullCalcOnLoad = True
    wb.active = 0
