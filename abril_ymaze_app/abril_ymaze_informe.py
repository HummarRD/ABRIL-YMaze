# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL · Y-maze: technical PDF reports (individual per animal and global with the pivot table), in ABRIL's
technical-report format (header with logo and version, numbered pages, tables and figures numbered by section
with title and caption, notes in red). Author: Humberto Martínez-Orozco."""
import os
import time
import json

import abril_ymaze_reportes as R
import abril_informe_pdf as NI
import abril_idioma as _IDIOMA; _IDIOMA.instalar(tk_tambien=False)  # translated Excel/PDF/figures when English is selected


class _Marcador(NI.Spacer):
    """Zero-height flowable that adds a PDF bookmark (side panel of the PDF viewer) where it is drawn."""
    def __init__(self, texto, nivel=0):
        super().__init__(0, 0)
        self.texto, self.nivel = texto, nivel

    def draw(self):
        clave = 'm%d' % id(self)
        self.canv.bookmarkPage(clave)
        tr = getattr(_IDIOMA, 'tr', lambda x: x)
        txt = ' · '.join(tr(p) for p in self.texto.split(' · '))       # bookmarks are drawn outside the translated widgets
        self.canv.addOutlineEntry(txt, clave, level=self.nivel, closed=False)


class Informe(NI.Informe):
    MODULO = 'Laberinto en Y · alternancia espontánea'

    def seccion(self, titulo, nueva_pagina=True):
        super().seccion(titulo, nueva_pagina)
        self.story.insert(len(self.story) - 1, _Marcador('%d. %s' % (self.sec, titulo)))

    def contenido(self, entradas):
        """Short table of contents on the first page: section number and title."""
        self.apartado('Contenido')
        st = NI.ParagraphStyle('cont', parent=self.st['meta_v'], fontSize=8, leading=10.2)
        celdas = [[NI.Paragraph('%d.' % i, st), NI.Paragraph(NI._x(t), st)] for i, t in entradas]
        mitad = (len(celdas) + 1) // 2
        data = [celdas[j] + (celdas[j + mitad] if j + mitad < len(celdas) else ['', '']) for j in range(mitad)]
        w = NI.TW / 2
        t = NI.Table(data, colWidths=[0.3 * NI.inch, w - 0.3 * NI.inch, 0.3 * NI.inch, w - 0.3 * NI.inch])
        t.setStyle(NI.TableStyle([('TOPPADDING', (0, 0), (-1, -1), 0.6), ('BOTTOMPADDING', (0, 0), (-1, -1), 0.6),
                                  ('LEFTPADDING', (0, 0), (-1, -1), 0), ('VALIGN', (0, 0), (-1, -1), 'TOP')]))
        self.story += [t, NI.Spacer(1, 10)]

    def seccion_prueba(self, i, n, etq, ficha, alerta=None):
        """Start of the section of one test: new page, coloured banner with «Test i of n» and the test label, and a
        two-column sheet with the identification and the main results of the test."""
        self.sec += 1
        self.sub = self.nt = self.nf = 0
        b = NI._negrita()
        titulo = 'Prueba %d de %d' % (i, n)
        self.story += [NI.PageBreak(), _Marcador('%d. %s · %s' % (self.sec, titulo, etq))]
        st_t = NI.ParagraphStyle('ban_t', fontName=b, fontSize=13, leading=16, textColor=NI.colors.white)
        st_e = NI.ParagraphStyle('ban_e', fontName=b, fontSize=10.5, leading=14, textColor=NI.colors.white, alignment=2)
        ban = NI.Table([[NI.Paragraph('%d. %s' % (self.sec, NI._x(titulo)), st_t), NI.Paragraph(NI._x(etq), st_e)]],
                       colWidths=[NI.TW * 0.45, NI.TW * 0.55])
        ban.setStyle(NI.TableStyle([('BACKGROUND', (0, 0), (-1, -1), NI.AZUL), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                                    ('LEFTPADDING', (0, 0), (-1, -1), 9), ('RIGHTPADDING', (0, 0), (-1, -1), 9),
                                    ('TOPPADDING', (0, 0), (-1, -1), 7), ('BOTTOMPADDING', (0, 0), (-1, -1), 7)]))
        self.story += [ban, NI.Spacer(1, 6)]
        sk, sv = self.st['meta_k'], self.st['meta_v']
        sk = NI.ParagraphStyle('fk', parent=sk, fontSize=7.6, leading=9.6)
        sv = NI.ParagraphStyle('fv', parent=sv, fontSize=7.6, leading=9.6)
        pares = [(NI.Paragraph(NI._x(k), sk), NI.Paragraph(NI._x(v), sv)) for k, v in ficha]
        largos = [p for (k, v), p in zip(ficha, pares) if len(str(v)) > 46 or k in ('Secuencia de entradas', 'Carpeta de origen')]
        cortos = [p for p in pares if p not in largos]
        data = []
        for j in range(0, len(cortos), 2):
            a = cortos[j]; c = cortos[j + 1] if j + 1 < len(cortos) else ('', '')
            data.append([a[0], a[1], c[0], c[1]])
        for k, v in largos:
            data.append([k, v, '', ''])
        w = NI.TW
        t = NI.Table(data, colWidths=[w * 0.19, w * 0.31, w * 0.19, w * 0.31])
        sty = [('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LINEBELOW', (0, 0), (-1, -1), 0.3, NI.GRIS_C),
               ('TOPPADDING', (0, 0), (-1, -1), 1.6), ('BOTTOMPADDING', (0, 0), (-1, -1), 1.6),
               ('LEFTPADDING', (0, 0), (-1, -1), 3), ('BACKGROUND', (0, 0), (0, -1), NI.BANDA),
               ('BACKGROUND', (2, 0), (2, -1), NI.BANDA)]
        for r_ in range(len(cortos) // 2 + len(cortos) % 2, len(data)):
            sty.append(('SPAN', (1, r_), (3, r_)))
        t.setStyle(NI.TableStyle(sty))
        self.story += [t, NI.Spacer(1, 6)]
        if alerta:
            tr = getattr(_IDIOMA, 'tr', lambda x: x)
            self.story += [NI.Paragraph('<font name="%s">%s.</font> %s' % (b, NI._x(tr('Control de calidad')), NI._x(tr(alerta))),
                                        self.st['obs']), NI.Spacer(1, 2)]

    def rotulo(self, txt):
        """Grey strip that names the test on the pages that continue its section."""
        st = NI.ParagraphStyle('rot', fontName=NI._negrita(), fontSize=8, leading=10, textColor=NI.AZUL)
        t = NI.Table([[NI.Paragraph(NI._x(txt), st)]], colWidths=[NI.TW])
        t.setStyle(NI.TableStyle([('BACKGROUND', (0, 0), (-1, -1), NI.BANDA), ('LINEBEFORE', (0, 0), (0, -1), 2.2, NI.AZUL),
                                  ('LEFTPADDING', (0, 0), (-1, -1), 6), ('TOPPADDING', (0, 0), (-1, -1), 3),
                                  ('BOTTOMPADDING', (0, 0), (-1, -1), 3)]))
        return t


def _f(v, d=1):
    return R.fmt(R._num(v), d)


def _meta_animal(ses, rr):
    r = rr[0]
    out = [('Animal', R.animal(r))]
    for k, n in R.variables(ses):
        if k in ('animal', 'fecha'):
            continue
        vals = {str(x.get(k)) for x in rr if x.get(k) not in (None, '')}
        if len(vals) == 1:                       # data that change from test to test (e.g. month) go in each test's sheet
            out.append((n, vals.pop()))
    out += [('Sesión', ses.nombre), ('Pruebas incluidas', str(len(rr))), ('Fecha del informe', time.strftime('%d-%m-%Y %H:%M'))]
    return out


def _metodo(inf):
    import abril_ymaze as Y
    import abril_analisis as AN
    inf.parrafo('Aparato. En cada video se detecta la Y (centro, dirección, largo y ancho de los tres brazos) sobre el fondo '
                'estimado del video; el usuario la revisa en «Detección y validación» y la ajusta a mano si la detección es aberrante. '
                'Cada brazo empieza al ras del lado del triángulo central (a hw·tan 30° del centro, donde se cruzan las paredes de '
                'los brazos vecinos); el triángulo es la zona central neutra.')
    if Y.P.get('criterio_entrada', 'calibrado') != 'cuerpo':
        crit = ('Una entrada se cuenta cuando el cuerpo completo del ratón (sin la cola) está dentro del brazo: el centroide pasa la '
                'boca del brazo más %.2f·b (b = raíz del área del ratón en ese video). Este umbral se calibró contra el conteo manual '
                'de referencia; en ese momento la mediana del cuerpo dentro del brazo es 100 %% (180 entradas de 7 videos), es decir, '
                'el criterio clásico de las cuatro patas dentro del brazo (Kraeuter et al., 2019; Prieur y Jadavji, 2019). La '
                'salida se cuenta cuando el ratón regresa al centro.' % Y.P['entry_body'])
    else:
        crit = ('Una entrada se cuenta cuando al menos %g %% del cuerpo del ratón (sin la cola) está dentro del brazo; la salida, '
                'cuando queda menos de %g %%.' % (Y.P.get('pct_cuerpo_entrada', 100), Y.P.get('pct_cuerpo_salida', 10)))
    inf.parrafo('Entradas. ' + crit)
    inf.parrafo('Alternancia. % de alternancia = tripletas de entradas consecutivas a tres brazos distintos / (entradas − 2) × 100 '
                '(Dember y Fowler, 1958; Lalonde, 2002; Hughes, 2004); el azar es 2/9 = 22.2 % si el animal elige al azar entre '
                'los tres brazos y 50 % si evita reentrar al mismo brazo. El IACG corrige la alternancia por el sesgo de giro del '
                'animal (Bak et al., 2017; normalización tipo kappa, Cohen, 1960).')
    inf.parrafo('Puntos del cuerpo. En cada fotograma se reconocen la nariz, la cabeza, el centro del cuerpo, la base y la punta de '
                'la cola a partir de la silueta del ratón; con ellos se miden el %% del '
                'cuerpo dentro de cada brazo, los levantamientos, las asomadas sin entrar, los barridos de la cabeza y las posturas '
                'estiradas. Locomoción: trayectoria suavizada %.1f s; inmovilidad = velocidad < %g cm/s durante ≥ %g s; escala '
                'calibrada en cada video con el largo del brazo (%g cm).' % (AN.A['smooth_s'], AN.A['immob_speed_cm_s'],
                                                                             AN.A['immob_min_s'], AN.A['arm_len_cm']))


def _observaciones(rr):
    obs = []
    for r in rr:
        if r.get('revisar'):
            obs.append('%s · %s: %s' % (R.animal(r), r.get('archivo'), r['revisar']))
    return obs


def _ficha_prueba(r):
    import abril_ymaze as Y
    fl = []
    fl.append(('Video', r.get('archivo') or '—'))
    if r.get('carpeta'):
        fl.append(('Carpeta de origen', str(r.get('carpeta'))))
    fl.append(('Fecha de la prueba', str(r.get('fecha') or '—')[:10]))
    if r.get('tiempo_meses') not in (None, ''):
        fl.append(('Mes de tratamiento', R._txt(r.get('tiempo_meses'))))
    if r.get('duracion_analizada_s') not in (None, ''):
        fl.append(('Duración analizada', '%s s' % _f(r.get('duracion_analizada_s'), 0)))
    if r.get('pct_fotogramas_detectados') not in (None, ''):
        fl.append(('Ratón detectado', '%s %% de los fotogramas' % _f(r.get('pct_fotogramas_detectados'), 1)))
    fl += [('Entradas', str(r.get('entradas_totales', '—'))), ('% alternancia', _f(r.get('pct_alternancia'))),
           ('SAP / AAR / SAR (%)', '%s / %s / %s' % (_f(r.get('SAP_pct'), 0), _f(r.get('AAR_pct'), 0), _f(r.get('SAR_pct'), 0))),
           ('IACG', _f(r.get('IACG'), 2)), ('Distancia (m)', _f(r.get('distancia_total_m'), 2)),
           ('Inmóvil (s)', _f(r.get('tiempo_inmovil_s'))), ('Estrategia', r.get('estrategia') or '—'),
           ('Secuencia de entradas', r.get('secuencia') or '—')]
    return fl


def informe_individual(ses, rr, carpeta, figs, version=''):
    a = R.animal(rr[0])
    rr = sorted(rr, key=R.orden_cronologico)
    path = os.path.join(carpeta, '%s_informe.pdf' % R._slug(a))
    inf = Informe(path, 'Informe individual · animal %s · laberinto en Y' % a)
    inf.portada('Informe individual · animal %s' % a, 'Laberinto en Y: alternancia espontánea, locomoción y postura.', _meta_animal(ses, rr))
    por_prueba = {}
    for k, r_, p in figs:
        if r_ is not None:
            por_prueba.setdefault(id(r_), []).append((k, p))
    n = len(rr)
    cont = [(1, 'Resumen de las pruebas')]
    cont += [(2 + i, 'Prueba %d de %d · %s' % (i + 1, n, R._et_prueba(r))) for i, r in enumerate(rr)]
    cont += [(2 + n, 'Observaciones')]
    inf.contenido(cont)
    inf.seccion('Resumen de las pruebas')
    cols = ['Prueba', 'Entradas', '% alternancia', 'SAP / AAR / SAR (%)', 'IACG', 'Latencia 1.ª entrada (s)', 'Distancia (m)',
            'Inmóvil (s)', 'Estrategia']
    filas = [[R._et_prueba(r), r.get('entradas_totales'), _f(r.get('pct_alternancia')),
              '%s / %s / %s' % (_f(r.get('SAP_pct'), 0), _f(r.get('AAR_pct'), 0), _f(r.get('SAR_pct'), 0)), _f(r.get('IACG'), 2),
              _f(r.get('latencia_primera_entrada_s')), _f(r.get('distancia_total_m'), 2), _f(r.get('tiempo_inmovil_s')),
              r.get('estrategia') or '—'] for r in rr]
    inf.tabla(cols, filas, 'Medidas de alternancia y locomoción de cada prueba (orden cronológico).', izquierda=(0, 8),
              rojo=tuple(i for i, r in enumerate(rr) if r.get('revisar')),
              nota=('Las filas en rojo tienen observaciones del control de calidad (sección «Observaciones»).'
                    if any(r.get('revisar') for r in rr) else None))
    for k, r_, p in figs:
        if k == 'curso':
            inf.figura(p, 'Curso de las pruebas', 'Alternancia, entradas y distancia en cada prueba del animal, en orden cronológico '
                                                  '(línea discontinua: azar, 22.2 %).', alto_max=2.35 * NI.inch)
    cols = ['Prueba', 'Entradas A / B / C', 'Tiempo A / B / C / centro (s)', '% cuerpo al entrar (mediana)', 'Levantamientos',
            'Asomadas', 'Barridos de cabeza', 'Posturas estiradas']
    filas = [[R._et_prueba(r), '%s / %s / %s' % (r.get('entradas_A'), r.get('entradas_B'), r.get('entradas_C')),
              '%s / %s / %s / %s' % (_f(r.get('tiempo_A_s'), 0), _f(r.get('tiempo_B_s'), 0), _f(r.get('tiempo_C_s'), 0),
                                     _f(r.get('tiempo_centro_s'), 0)),
              _f(r.get('pct_cuerpo_al_entrar_mediana'), 0), r.get('levantamientos_n', '—'), r.get('asomadas_total', '—'),
              r.get('barridos_cabeza_quieto_n', '—'), r.get('estiramientos_n', '—')] for r in rr]
    comp = [(k, p) for k, r_, p in figs if k.startswith('p_')]
    inf.tabla(cols, filas, 'Uso de los brazos, postura y exploración (puntos del cuerpo).', izquierda=(0,),
              nota='Levantamientos, asomadas, barridos de cabeza y posturas estiradas son estimaciones no validadas: se infieren de la '
                   'silueta vista desde arriba con umbrales heurísticos y no se han comparado con un observador.')
    if comp:
        inf.apartado('Comparación entre pruebas')
        for k, p in comp:
            t, d = R.GRAF_POR_PRUEBA.get(k[2:], (k, ''))
            inf.figura(p, t, d)
    for i, r in enumerate(rr):
        etq = R._et_prueba(r)
        inf.seccion_prueba(i + 1, n, etq, _ficha_prueba(r), r.get('revisar') or None)
        fp = dict(por_prueba.get(id(r), []))
        if fp.get('mapas'):
            inf.figura(fp['mapas'], 'Instantánea, trayectoria y mapas de calor',
                       'A: fotograma del video con el aparato (zonas de los brazos desde el lado del triángulo central) y los puntos '
                       'del cuerpo. B: trayectoria del centro del cuerpo en el laberinto normalizado (color = tiempo; ● inicio, '
                       '■ fin). C y D: mapas de calor del centro del cuerpo y de la nariz (azul oscuro = nada → rojo = máximo).',
                       alto_max=5.75 * NI.inch)
        if fp.get('secuencia'):
            inf.story.append(NI.CondPageBreak(6.2 * NI.inch))
            inf.story += [inf.rotulo('Prueba %d de %d · %s · curso de la prueba' % (i + 1, n, etq)), NI.Spacer(1, 4)]
            inf.figura(fp['secuencia'], 'Curso de la prueba',
                       'A: zona ocupada y cada entrada con la tripleta que cierra. B: alternancia acumulada. C: % del cuerpo (sin la '
                       'cola) dentro de cada brazo. D: distancia por minuto.')
        if not fp:
            inf.parrafo('Sin figuras para esta prueba (no se encontraron sus datos cuadro a cuadro).')
    inf.seccion('Observaciones')
    inf.observaciones(_observaciones(rr))
    inf.construir()
    return path


def informe_global(ses, rows, destino, filas, cols, claves, cual, nombres, secciones, version=''):
    path = os.path.join(destino, 'ABRIL_Ymaze_informe_global.pdf')
    inf = Informe(path, 'Informe global · laberinto en Y · sesión %s' % ses.nombre)
    fl = ' · '.join(nombres.get(f, f) for f in filas) or '—'
    cl = ' · '.join(nombres.get(c, c) for c in cols) or '—'
    inf.portada('Informe global · laberinto en Y', 'Alternancia espontánea, uso de los brazos, locomoción y postura.',
                [('Sesión', ses.nombre), ('Animales', str(len({R.animal(r) for r in rows}))), ('Pruebas', str(len(rows))),
                 ('Filas (grupos)', fl), ('Columnas', cl), ('Resumen', cual), ('Fecha del informe', time.strftime('%d-%m-%Y %H:%M'))])
    inf.seccion('Muestra', nueva_pagina=False)
    grupos = {}
    for r in rows:
        grupos.setdefault(R.combo(r, filas), set()).add(R.animal(r))
    inf.tabla([fl if filas else 'Grupo', 'n (animales)', 'Animales'],
              [[R.etiqueta(g), len(a), ', '.join(sorted(a, key=lambda x: R._clave_orden((x,))))]
               for g, a in sorted(grupos.items(), key=lambda z: R._clave_orden(z[0]))],
              'Animales incluidos por grupo.', izquierda=(0, 2))
    inf.seccion('Resultados')
    VV = {k: (n, d) for k, n, d in R.VALORES}
    for k in claves:
        if k not in VV:
            continue
        Rs, Cs, cel, _ = R.tabla(rows, k, filas, cols, cual)
        if not Rs:
            continue
        cab = [fl if filas else 'Grupo'] + ([R.etiqueta(C, cols, nombres) for C in Cs] if cols else [cual])
        fil = [[R.etiqueta(Rw)] + [R.texto_celda(cel[(Rw, C)], VV[k][1]) for C in Cs] for Rw in Rs]
        inf.tabla(cab, fil, '%s: %s (n = animales).' % (VV[k][0], cual.lower()))
    orden = []
    for sec, t, p, pie in secciones:
        if sec not in orden:
            orden.append(sec)
    for sec in orden:
        inf.seccion(sec)
        for sec_, t, p, pie in secciones:
            if sec_ == sec and p and os.path.exists(p):
                inf.figura(p, t, pie or 'Organización según la tabla dinámica: grupos = %s; columnas = %s.' % (fl, cl))
    inf.seccion('Método')
    inf.parrafo('Cada animal aporta un solo valor por celda: el promedio de sus pruebas en esa combinación de variables. El resumen '
                'de cada grupo (%s) se calcula con esos valores, de modo que n es el número de animales (Lazic, 2010). El informe '
                'es descriptivo: no aplica pruebas de hipótesis. Las medidas se definen en el glosario del Excel.' % cual.lower())
    _metodo(inf)
    inf.seccion('Observaciones')
    inf.observaciones(_observaciones(rows))
    inf.apartado('Referencias')
    inf.referencias(R.REFS)
    inf.construir()
    return path
