# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL-YMaze · format of the technical PDF reports: header with the logo and the version, numbered pages,
numbered sections, tables and figures with title and caption, notes and references.
Author: Humberto Martínez-Orozco."""
import os

import datetime

from xml.sax.saxutils import escape

import numpy as np

from reportlab.lib.pagesizes import letter

from reportlab.lib.units import inch

from reportlab.lib import colors

from reportlab.lib.styles import ParagraphStyle

from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER, TA_LEFT

from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, Table, TableStyle, Image,
                                KeepTogether, PageBreak, CondPageBreak)

from reportlab.pdfgen import canvas as rl_canvas

from reportlab.pdfbase import pdfmetrics

from reportlab.pdfbase.ttfonts import TTFont

AQUI = os.path.dirname(os.path.abspath(__file__))

AZUL = colors.HexColor('#1F3A68')

GRIS = colors.HexColor('#6B7280')

GRIS_C = colors.HexColor('#D1D5DB')

BANDA = colors.HexColor('#F3F4F6')

ROJO = colors.HexColor('#B91C1C')

NOTA_BG = colors.HexColor('#F5F7FA')

NOTA_BORDE = colors.HexColor('#94A3B8')

PW, PH = letter

ML = MR = 0.75 * inch

MT, MB = 1.05 * inch, 0.75 * inch

TW = PW - ML - MR

AUTOR_CORTO = 'Martínez-Orozco H.'

FUENTE = 'Helvetica'

def _fuentes():
    """DejaVu Sans (included with matplotlib): it has ≤, ±, Δ, →, −, ², ° and accents."""
    global FUENTE
    if FUENTE == 'DejaVu':
        return
    try:
        import matplotlib
        d = os.path.join(os.path.dirname(matplotlib.__file__), 'mpl-data', 'fonts', 'ttf')
        pdfmetrics.registerFont(TTFont('DejaVu', os.path.join(d, 'DejaVuSans.ttf')))
        pdfmetrics.registerFont(TTFont('DejaVu-B', os.path.join(d, 'DejaVuSans-Bold.ttf')))
        pdfmetrics.registerFont(TTFont('DejaVu-I', os.path.join(d, 'DejaVuSans-Oblique.ttf')))
        pdfmetrics.registerFont(TTFont('DejaVu-BI', os.path.join(d, 'DejaVuSans-BoldOblique.ttf')))
        from reportlab.lib.fonts import addMapping
        addMapping('DejaVu', 0, 0, 'DejaVu'); addMapping('DejaVu', 1, 0, 'DejaVu-B')
        addMapping('DejaVu', 0, 1, 'DejaVu-I'); addMapping('DejaVu', 1, 1, 'DejaVu-BI')
        FUENTE = 'DejaVu'
    except Exception:
        FUENTE = 'Helvetica'

def _negrita():
    return 'DejaVu-B' if FUENTE == 'DejaVu' else 'Helvetica-Bold'

def _estilos():
    b = _negrita()
    st = {
        'cuerpo': ParagraphStyle('cuerpo', fontName=FUENTE, fontSize=8.6, leading=11.6, alignment=TA_JUSTIFY, spaceAfter=5),
        'titulo': ParagraphStyle('titulo', fontName=b, fontSize=15, leading=19, textColor=AZUL, alignment=TA_LEFT, spaceAfter=4),
        'subtitulo': ParagraphStyle('subtitulo', fontName=FUENTE, fontSize=9, leading=12, textColor=GRIS, alignment=TA_JUSTIFY,
                                    spaceAfter=8),
        'h1': ParagraphStyle('h1', fontName=b, fontSize=12.5, leading=16, textColor=AZUL, spaceBefore=4, spaceAfter=6),
        'h2': ParagraphStyle('h2', fontName=b, fontSize=10, leading=13, textColor=AZUL, spaceBefore=8, spaceAfter=4),
        'h3': ParagraphStyle('h3', fontName=b, fontSize=9, leading=12, textColor=colors.HexColor('#334155'), spaceBefore=6,
                             spaceAfter=3),
        'cap_t': ParagraphStyle('cap_t', fontName=FUENTE, fontSize=7.8, leading=10, alignment=TA_JUSTIFY, spaceBefore=4,
                                spaceAfter=3),
        'cap_f': ParagraphStyle('cap_f', fontName=FUENTE, fontSize=7.6, leading=9.8, alignment=TA_JUSTIFY, spaceBefore=3,
                                spaceAfter=8),
        'celda': ParagraphStyle('celda', fontName=FUENTE, fontSize=6.7, leading=8.2, alignment=TA_CENTER),
        'celda_i': ParagraphStyle('celda_i', fontName=FUENTE, fontSize=6.7, leading=8.2, alignment=TA_LEFT),
        'celda_h': ParagraphStyle('celda_h', fontName=b, fontSize=6.6, leading=8.0, alignment=TA_CENTER, textColor=colors.white),
        'nota': ParagraphStyle('nota', fontName=FUENTE, fontSize=7.3, leading=9.4, alignment=TA_JUSTIFY,
                               textColor=colors.HexColor('#334155')),
        'obs': ParagraphStyle('obs', fontName=FUENTE, fontSize=8, leading=10.6, alignment=TA_JUSTIFY, textColor=ROJO, spaceAfter=3),
        'ref': ParagraphStyle('ref', fontName=FUENTE, fontSize=7.8, leading=10.2, alignment=TA_JUSTIFY, leftIndent=12,
                              firstLineIndent=-12, spaceAfter=3),
        'meta_k': ParagraphStyle('meta_k', fontName=b, fontSize=8, leading=10.4, alignment=TA_LEFT),
        'meta_v': ParagraphStyle('meta_v', fontName=FUENTE, fontSize=8, leading=10.4, alignment=TA_LEFT),
    }
    return st

def _x(t):
    return escape(str(t)).replace('\n', '<br/>')

class _Lienzo(rl_canvas.Canvas):
    """Canvas that knows the total number of pages to write «Page n of N»."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._estados = []

    def showPage(self):
        self._estados.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        n = len(self._estados)
        for e in self._estados:
            self.__dict__.update(e)
            self.setFont(FUENTE, 7.5); self.setFillColor(GRIS)
            self.drawRightString(PW - MR, MB - 0.38 * inch, 'Página %d de %d' % (self._pageNumber, n))
            super().showPage()
        super().save()

def _encabezado(titulo_doc, modulo='Laberinto en Y · alternancia espontánea'):
    import abril_edicion as ED
    logo = os.path.join(AQUI, 'abril_mouse.png')
    if not os.path.exists(logo):
        logo = os.path.join(AQUI, 'abril_logo.png')

    def dibujar(cv, doc):
        cv.saveState()
        y = PH - 0.42 * inch
        h = 0.36 * inch
        x = ML
        if os.path.exists(logo):
            try:
                cv.drawImage(logo, x, y - h + 0.06 * inch, width=h, height=h, mask='auto', preserveAspectRatio=True)
                x += h + 0.08 * inch
            except Exception:
                pass
        cv.setFillColor(AZUL); cv.setFont(_negrita(), 11)
        nombre = ED.EDICION
        cv.drawString(x, y - 0.11 * inch, nombre)
        w = pdfmetrics.stringWidth(nombre, _negrita(), 11)
        cv.setFont(FUENTE, 7.2); cv.setFillColor(GRIS)
        cv.drawString(x + w + 6, y - 0.11 * inch, 'Animal Behavior Real-time Intelligent Lab-tracker · versión %s' % ED.VERSION_EDICION)
        cv.drawString(x, y - 0.26 * inch, modulo)
        cv.drawRightString(PW - MR, y - 0.11 * inch, 'Desarrollado por %s' % AUTOR_CORTO)
        cv.drawRightString(PW - MR, y - 0.26 * inch, datetime.datetime.now().strftime('%d-%m-%Y'))
        cv.setStrokeColor(GRIS_C); cv.setLineWidth(0.7)
        cv.line(ML, y - 0.36 * inch, PW - MR, y - 0.36 * inch)
        # pie
        cv.line(ML, MB - 0.22 * inch, PW - MR, MB - 0.22 * inch)
        cv.setFont(FUENTE, 7.2); cv.setFillColor(GRIS)
        t = titulo_doc if len(titulo_doc) < 110 else titulo_doc[:107] + '…'
        cv.drawString(ML, MB - 0.38 * inch, t)
        cv.restoreState()
    return dibujar

DPI_PDF = 200          # resolution of the figures inside the PDF (the PNG files in «graficos» keep their full resolution)


def _comprimida(ruta, ancho, alto, dpi=DPI_PDF):
    """Figure resampled to its printed size at DPI_PDF and stored as JPEG (quality 85): the PDF is several times smaller
    and faster to build, and still prints sharp. If anything fails, the original file is used."""
    try:
        import io
        from PIL import Image as PI
        im = PI.open(ruta)
        if im.mode in ('RGBA', 'LA', 'P'):
            im = im.convert('RGBA'); fondo = PI.new('RGB', im.size, (255, 255, 255)); fondo.paste(im, mask=im.split()[-1]); im = fondo
        else:
            im = im.convert('RGB')
        w = max(1, int(round(ancho / 72.0 * dpi))); h = max(1, int(round(alto / 72.0 * dpi)))
        if w < im.width:
            im = im.resize((w, h), PI.LANCZOS)
        b = io.BytesIO(); im.save(b, 'JPEG', quality=85, optimize=True); b.seek(0)
        return b
    except Exception:
        return ruta


class Informe:
    """Document with numbered sections; tables and figures numbered by section."""

    def __init__(self, path, titulo):
        _fuentes()
        self.path, self.titulo = path, titulo
        self.st = _estilos()
        self.story = []
        self.sec = 0
        self.sub = 0
        self.nt = 0
        self.nf = 0

    # ---- bloques
    def portada(self, titulo, subtitulo, meta):
        self.story.append(Paragraph(_x(titulo), self.st['titulo']))
        if subtitulo:
            self.story.append(Paragraph(_x(subtitulo), self.st['subtitulo']))
        if meta:
            data = [[Paragraph(_x(k), self.st['meta_k']), Paragraph(_x(v), self.st['meta_v'])] for k, v in meta]
            t = Table(data, colWidths=[1.75 * inch, TW - 1.75 * inch])
            t.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LINEBELOW', (0, 0), (-1, -1), 0.3, GRIS_C),
                                   ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2)]))
            self.story += [t, Spacer(1, 10)]

    def seccion(self, titulo, nueva_pagina=True):
        self.sec += 1
        self.sub = self.nt = self.nf = 0
        if nueva_pagina and self.sec > 1:
            self.story.append(PageBreak())
        self.story.append(Paragraph('%d. %s' % (self.sec, _x(titulo)), self.st['h1']))

    def subseccion(self, titulo):
        self.sub += 1
        self.story.append(CondPageBreak(1.6 * inch))
        self.story.append(Paragraph('%d.%d %s' % (self.sec, self.sub, _x(titulo)), self.st['h2']))

    def apartado(self, titulo):
        self.story.append(Paragraph(_x(titulo), self.st['h3']))

    def parrafo(self, txt, estilo='cuerpo'):
        self.story.append(Paragraph(txt if estilo == 'html' else _x(txt), self.st['cuerpo' if estilo == 'html' else estilo]))

    def nota(self, txt, titulo='Nota'):
        p = Paragraph('<font name="%s">%s.</font> %s' % (_negrita(), _x(titulo), _x(txt)), self.st['nota'])
        t = Table([[p]], colWidths=[TW])
        t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), NOTA_BG), ('LINEBEFORE', (0, 0), (0, -1), 1.6, NOTA_BORDE),
                               ('LEFTPADDING', (0, 0), (-1, -1), 7), ('RIGHTPADDING', (0, 0), (-1, -1), 7),
                               ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4)]))
        return t

    def _anchos(self, cols, filas, fs=1.0):
        """Column widths: no header word and no value is split; the remaining space is shared out
        according to what each column needs for its header in ≤ 3 lines. Returns (widths, font scale)."""
        import re as _re
        sw = pdfmetrics.stringWidth
        fb, fn = _negrita(), FUENTE
        pad = 6.5
        minw, want = [], []
        for j, c in enumerate(cols):
            pal = [w for w in _re.split(r'\s+', str(c)) if w] or ['']
            mw = max(sw(w, fb, 6.6 * fs) for w in pal)
            hw = sw(' '.join(pal), fb, 6.6 * fs)
            celdas = [str(f[j]) for f in filas if j < len(f)]
            cw = max([sw(x, fn, 6.7 * fs) for x in celdas] + [0])
            cpal = max([sw(w, fn, 6.7 * fs) for x in celdas for w in x.split()] + [0])
            minw.append(max(mw, cpal) + pad)
            want.append(max(mw, cpal, hw / 3.0, min(cw, 160 * fs)) + pad)
        minw, want = np.array(minw), np.array(want)
        if minw.sum() > TW:
            if fs > 0.78:
                return self._anchos(cols, filas, fs - 0.06)
            return list(minw / minw.sum() * TW), fs
        extra = TW - minw.sum()
        falta = np.maximum(0, want - minw)
        w = minw + (extra * falta / falta.sum() if falta.sum() > 0 else extra * minw / minw.sum())
        if falta.sum() > 0 and falta.sum() < extra:      # space left over: shared out in proportion to the width
            w = want + (TW - want.sum()) * want / want.sum()
        return list(w), fs

    def tabla(self, cols, filas, titulo, nota=None, anchos=None, negrita=(), rojo=(), izquierda=(0,), repetir=True):
        self.nt += 1
        cap = Paragraph('<font name="%s">Tabla %d.%d.</font> %s' % (_negrita(), self.sec, self.nt, _x(titulo)), self.st['cap_t'])
        filas = [[('—' if v is None else str(v)) for v in f] for f in filas] or [['—'] * len(cols)]
        fs = 1.0
        if not anchos:
            anchos, fs = self._anchos(cols, filas)
        sh, sc, si = self.st['celda_h'], self.st['celda'], self.st['celda_i']
        if fs < 1.0:
            sh = ParagraphStyle('h%g' % fs, parent=sh, fontSize=sh.fontSize * fs, leading=sh.leading * fs)
            sc = ParagraphStyle('c%g' % fs, parent=sc, fontSize=sc.fontSize * fs, leading=sc.leading * fs)
            si = ParagraphStyle('i%g' % fs, parent=si, fontSize=si.fontSize * fs, leading=si.leading * fs)
        hdr = [Paragraph(_x(c), sh) for c in cols]
        body = []
        for i, f in enumerate(filas):
            fila = []
            for j, v in enumerate(f):
                stl = si if j in izquierda else sc
                txt = _x(v)
                if i in negrita:
                    txt = '<font name="%s">%s</font>' % (_negrita(), txt)
                if i in rojo:
                    txt = '<font color="#B91C1C">%s</font>' % txt
                fila.append(Paragraph(txt, stl))
            body.append(fila)
        t = Table([hdr] + body, colWidths=anchos, repeatRows=1 if repetir else 0)
        sty = [('BACKGROUND', (0, 0), (-1, 0), AZUL), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
               ('GRID', (0, 0), (-1, -1), 0.35, GRIS_C), ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
               ('LEFTPADDING', (0, 0), (-1, -1), 2.5), ('RIGHTPADDING', (0, 0), (-1, -1), 2.5)]
        for i in range(len(body)):
            if i % 2 == 1:
                sty.append(('BACKGROUND', (0, i + 1), (-1, i + 1), BANDA))
        for i in negrita:
            if i < len(body):
                sty.append(('LINEABOVE', (0, i + 1), (-1, i + 1), 0.8, AZUL))
        t.setStyle(TableStyle(sty))
        bloque = [cap, t]
        if nota:
            bloque += [Spacer(1, 3), self.nota(nota)]
        bloque.append(Spacer(1, 8))
        if len(filas) <= 18:
            self.story.append(KeepTogether(bloque))
        else:
            self.story += bloque

    def figura(self, ruta, titulo, pie, ancho=None, alto_max=6.6 * inch):
        if not ruta or not os.path.exists(ruta):
            return
        self.nf += 1
        from PIL import Image as PI
        w, h = PI.open(ruta).size
        ancho = ancho or TW
        alto = ancho * h / w
        if alto > alto_max:
            alto = alto_max; ancho = alto * w / h
        img = Image(_comprimida(ruta, ancho, alto), width=ancho, height=alto)
        img.hAlign = 'CENTER'
        cap = Paragraph('<font name="%s">Figura %d.%d. %s.</font> %s' % (_negrita(), self.sec, self.nf, _x(titulo), _x(pie)),
                        self.st['cap_f'])
        self.story.append(KeepTogether([Spacer(1, 2), img, cap]))

    def caja(self, txt, titulo='Nota'):
        self.story += [self.nota(txt, titulo), Spacer(1, 6)]

    def observaciones(self, notas):
        if not notas:
            self.parrafo('Sin observaciones.')
            return
        for i, n in enumerate(notas, 1):
            self.story.append(Paragraph('%d. %s' % (i, _x(n)), self.st['obs']))

    def referencias(self, refs):
        for r in refs:
            self.story.append(Paragraph(_x(r), self.st['ref']))

    def construir(self):
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        doc = BaseDocTemplate(self.path, pagesize=letter, leftMargin=ML, rightMargin=MR, topMargin=MT, bottomMargin=MB,
                              title=self.titulo, author='ABRIL-YMaze · %s' % AUTOR_CORTO, subject=getattr(self, 'MODULO', 'Laberinto en Y'))
        fr = Frame(ML, MB, TW, PH - MT - MB, id='cuerpo', leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        doc.addPageTemplates([PageTemplate(id='p', frames=[fr], onPage=_encabezado(
            self.titulo, getattr(self, 'MODULO', 'Laberinto en Y · alternancia espontánea')))])
        doc.build(self.story, canvasmaker=_Lienzo)
        return self.path
