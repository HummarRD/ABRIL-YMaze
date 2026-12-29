# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL-YMaze · animal list (Excel): template with one row per animal, reading of the filled list (headers in Spanish
or English) and application of each animal's data to the videos where its number is written.
Author: Humberto Martínez-Orozco."""
import re

import datetime

def plantilla_lista(ses, ruta, excluir=()):
    """Excel workbook to enter the animal list (one row per animal). excluir: fields that belong not to the animal but
    to each video."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    wb = Workbook(); ws = wb.active; ws.title = 'Animales'
    cols = [c for c in ses.campos() if c[0] not in excluir]
    th = Side(style='thin', color='D1D5DB')
    for j, (k, lab) in enumerate(cols, 1):
        c = ws.cell(1, j, lab)
        c.font = Font(name='Arial', bold=True, color='FFFFFF', size=10)
        c.fill = PatternFill('solid', fgColor='1F3A68')
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        c.border = Border(left=th, right=th, top=th, bottom=th)
        ws.column_dimensions[c.column_letter].width = max(14, min(34, len(lab) + 4))
    ws.row_dimensions[1].height = 32
    ej = {'numero_animal': 'M1', 'sexo': 'Hembra', 'cepa': 'Cepa 1', 'genotipo': 'Genotipo 1', 'tratamiento': 'Tratamiento 1',
          'fecha_inicio_tratamiento': '01-06-2026'}
    for j, (k, lab) in enumerate(cols, 1):
        c = ws.cell(2, j, ej.get(k, ''))
        c.font = Font(name='Arial', italic=True, color='6B7280', size=10)
    ws.freeze_panes = 'A2'
    ws2 = wb.create_sheet('Instrucciones')
    for i, t in enumerate([
            'Una fila por animal. La primera columna (Número de animal) es la que se escribe en la validación;',
            'al escribirla, ABRIL llena sola las demás columnas de esa fila (sexo, cepa, genotipo, tratamiento…).',
            'Fechas en formato DD-MM-AAAA. La fila 2 es un ejemplo: reemplácela o bórrela.',
            'No cambie los encabezados. Para agregar datos (p. ej., peso), agréguelos primero en la validación',
            '(«＋ Añadir dato…») y vuelva a generar la plantilla.'], 1):
        ws2.cell(i, 1, t).font = Font(name='Arial', size=10)
    ws2.column_dimensions['A'].width = 110
    wb.save(ruta)
    return ruta

def leer_lista(ses, ruta, excluir=()):
    """Reads an animal list (.xlsx or .csv) → {numero_animal: {key: value}}. Recognises the headers by name."""
    cols = [c for c in ses.campos() if c[0] not in excluir]
    porlab = {}
    import abril_idioma as I
    for k, lab in cols:
        # the template may have been written in Spanish or in English: both headers are recognised
        for x in (lab, k, lab.split('(')[0], I.en(lab), I.en(lab).split('(')[0]):
            porlab[_norm(x)] = k
    porlab.update({_norm('animal'): 'numero_animal', _norm('id'): 'numero_animal', _norm('numero'): 'numero_animal',
                   _norm('sexo'): 'sexo', _norm('animal number'): 'numero_animal', _norm('sex'): 'sexo'})
    filas_ = []
    if ruta.lower().endswith('.csv'):
        import csv
        prim = open(ruta, encoding='utf-8-sig').readline()
        filas_ = list(csv.reader(open(ruta, encoding='utf-8-sig'), delimiter=';' if prim.count(';') > prim.count(',') else ','))
    else:
        from openpyxl import load_workbook
        wb = load_workbook(ruta, data_only=True)
        ws = wb['Animales'] if 'Animales' in wb.sheetnames else wb.worksheets[0]
        filas_ = [[c for c in r] for r in ws.iter_rows(values_only=True)]
    if not filas_:
        return {}
    head = [porlab.get(_norm(str(h or '')), None) for h in filas_[0]]
    if 'numero_animal' not in head:
        raise ValueError('La lista no tiene la columna «Número de animal».')
    out = {}
    for r in filas_[1:]:
        d = {}
        for k, v in zip(head, r):
            if k is None or v is None:
                continue
            if isinstance(v, (datetime.date, datetime.datetime)):
                v = v.strftime('%d-%m-%Y')
            elif isinstance(v, float) and v.is_integer():
                v = int(v)
            d[k] = str(v).strip()
        n = d.get('numero_animal', '')
        if n:
            out[n] = d
    return out

def _norm(s):
    import unicodedata
    s = unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '', s)

def aplicar_lista(f, lista, previo=None):
    """Fills row f with its animal's data from the list (the list rules: if the number changed or the list was
    updated, the data are replaced). If the new number is not in the list, the data that came from the
    previous animal (previo) are cleared. Returns the number of cells that changed."""
    n = 0
    num = str(f.get('numero_animal') or '').strip()
    d = lista.get(num)
    if d:
        for k, v in d.items():
            if k == 'numero_animal':
                continue
            v = str(v if v is not None else '').strip()
            if str(f.get(k) or '').strip() != v:
                f[k] = v; n += 1
        return n
    dp = lista.get(str(previo or '').strip()) if previo else None
    if dp:
        for k, v in dp.items():
            if k != 'numero_animal' and str(f.get(k) or '').strip() == str(v or '').strip() and str(v or '').strip():
                f[k] = ''; n += 1
    return n
