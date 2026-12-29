# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL — work sessions.

A session is a folder with a <nombre>.abril file (JSON) in which, for one type of test, the following accumulate:
  - the videos, in the order they were added (it is the order of analysis and of the results);
  - the data of each experimental subject, validated by the user sample by sample;
  - the results (resultados/ subfolder).
Author: Humberto Martínez-Orozco
"""
import os
import re
import json
import time
import datetime

EXT = '.abril'
PRUEBAS = {'ymaze': 'Laberinto en Y'}
JSONL = {'ymaze': 'resultados.jsonl'}
VIDEO_EXTS = ('.mp4', '.avi', '.mov', '.mkv', '.MP4', '.AVI', '.MOV', '.MKV')
# data of each subject (key, header)
CAMPOS_BASE = [('numero_animal', 'Número de animal'), ('cepa', 'Cepa'), ('genotipo', 'Genotipo'),
               ('tratamiento', 'Tratamiento'), ('fecha_inicio_tratamiento', 'Fecha de inicio del tratamiento (DD-MM-AAAA)')]
COPIABLES = ['cepa', 'genotipo', 'tratamiento', 'fecha_inicio_tratamiento']


def _slug(s):
    import unicodedata
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return 'x_' + (re.sub(r'[^a-z0-9]+', '_', s).strip('_') or 'dato')


def fecha_valida(s):
    """'' or a valid DD-MM-YYYY date."""
    s = (s or '').strip()
    if not s:
        return True
    try:
        datetime.datetime.strptime(s, '%d-%m-%Y')
        return bool(re.fullmatch(r'\d{2}-\d{2}-\d{4}', s))
    except ValueError:
        return False


def dias_entre(inicio_ddmmaaaa, fecha_prueba):
    """Days of treatment on the test day (test date YYYY-MM-DD, from the video name)."""
    try:
        a = datetime.datetime.strptime(inicio_ddmmaaaa.strip(), '%d-%m-%Y').date()
        b = datetime.datetime.strptime(str(fecha_prueba)[:10], '%Y-%m-%d').date()
        return (b - a).days
    except Exception:
        return None


def _app_dir():
    base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), '.local', 'share')
    d = os.path.join(base, 'ABRIL')
    os.makedirs(d, exist_ok=True)
    return d


def recientes():
    p = os.path.join(_app_dir(), 'sesiones_recientes.json')
    try:
        lst = json.load(open(p, encoding='utf-8'))
    except Exception:
        lst = []
    return [x for x in lst if os.path.exists(x.get('ruta', ''))]


def _recordar(ses):
    p = os.path.join(_app_dir(), 'sesiones_recientes.json')
    lst = [x for x in recientes() if os.path.normcase(x['ruta']) != os.path.normcase(ses.ruta)]
    lst.insert(0, dict(ruta=ses.ruta, nombre=ses.nombre, prueba=ses.prueba, fecha=time.strftime('%Y-%m-%d %H:%M')))
    try:
        json.dump(lst[:12], open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    except Exception:
        pass


def expandir(entradas):
    """Videos of each entry, in the given order; within a folder (and subfolders), in alphabetical order."""
    out, vistos = [], set()
    for e in entradas:
        if os.path.isfile(e):
            fs = [e]
        elif os.path.isdir(e):
            fs = []
            for root, dirs, files in os.walk(e):
                dirs.sort()
                if any(x in root for x in ('resultados_ABRIL', 'resultados_ymaze', 'videos_qc', 'videos_control', os.sep + 'resultados')):
                    continue
                fs += [os.path.join(root, f) for f in sorted(files) if f.endswith(VIDEO_EXTS)]
        else:
            fs = []
        for f in fs:
            k = os.path.normcase(os.path.abspath(f))
            if k not in vistos:
                vistos.add(k)
                out.append(os.path.normpath(os.path.abspath(f)))
    return out


class Sesion:
    """Workspace: ordered videos, validated subjects and accumulated results."""

    def __init__(self, ruta, data):
        self.ruta = ruta
        self.d = data

    # ------------------------------------------------------------------ creation and loading
    @classmethod
    def nueva(cls, carpeta_padre, nombre, prueba):
        nombre = nombre.strip()
        limpio = re.sub(r'[<>:"/\\|?*]+', '_', nombre) or 'sesion'
        carpeta = os.path.join(carpeta_padre, limpio)
        os.makedirs(carpeta, exist_ok=True)
        ruta = os.path.join(carpeta, limpio + EXT)
        if os.path.exists(ruta):
            raise FileExistsError('Ya existe una sesión con ese nombre en esa carpeta:\n' + ruta)
        d = dict(formato=1, nombre=nombre, prueba=prueba, creada=time.strftime('%Y-%m-%d %H:%M'),
                 modificada=time.strftime('%Y-%m-%d %H:%M'), campos_extra=[], videos=[], parametros={})
        s = cls(ruta, d)
        s.guardar()
        _recordar(s)
        return s

    @classmethod
    def abrir(cls, ruta):
        d = json.load(open(ruta, encoding='utf-8'))
        if d.get('prueba') not in PRUEBAS:
            raise ValueError('El archivo no es una sesión de ABRIL válida.')
        s = cls(os.path.abspath(ruta), d)
        _recordar(s)
        return s

    def guardar(self):
        self._ids = None
        self.d['modificada'] = time.strftime('%Y-%m-%d %H:%M')
        tmp = self.ruta + '.tmp'
        json.dump(self.d, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        os.replace(tmp, self.ruta)

    # ------------------------------------------------------------------ propiedades
    @property
    def nombre(self):
        return self.d['nombre']

    @property
    def prueba(self):
        return self.d['prueba']

    @property
    def carpeta(self):
        return os.path.dirname(self.ruta)

    @property
    def resultados(self):
        p = os.path.join(self.carpeta, 'resultados')
        os.makedirs(p, exist_ok=True)
        return p

    @property
    def jsonl(self):
        return os.path.join(self.resultados, JSONL.get(self.prueba, 'resultados.jsonl'))

    @property
    def videos(self):
        return self.d['videos']

    def rutas(self):
        return [v['ruta'] for v in self.videos]

    def orden(self):
        """normalised path -> position (1, 2, …)."""
        return {os.path.normcase(os.path.abspath(v['ruta'])): i for i, v in enumerate(self.videos, 1)}

    def campos(self):
        """(key, header) of all the subject data of the session."""
        extra = [('sexo', 'Sexo')]
        return CAMPOS_BASE[:1] + extra + CAMPOS_BASE[1:] + [(c['clave'], c['nombre']) for c in self.d.get('campos_extra', [])]

    # ------------------------------------------------------------------ editing
    def agregar(self, entradas):
        have = {os.path.normcase(v['ruta']) for v in self.videos}
        n = 0
        for f in expandir(entradas):
            if os.path.normcase(f) in have:
                continue
            self.videos.append(dict(ruta=f, agregado=time.strftime('%Y-%m-%d %H:%M'), validado=False, sujetos=[]))
            have.add(os.path.normcase(f))
            n += 1
        if n:
            self.guardar()
        return n

    def quitar(self, idxs, borrar_resultados=True):
        """Removes samples from the session; with borrar_resultados their saved results are also deleted (lines of
        resultados.jsonl, raw data and apparatus preview). The original videos are not touched."""
        rutas = []
        for i in sorted(set(idxs), reverse=True):
            if 0 <= i < len(self.videos):
                rutas.append(self.videos[i]['ruta'])
                del self.videos[i]
        self.guardar()
        if borrar_resultados and rutas:
            try:
                self.borrar_resultados(rutas)
            except Exception:
                pass

    @staticmethod
    def _nk(r):
        return os.path.normcase(os.path.abspath(r or ''))

    def borrar_resultados(self, rutas):
        """Deletes the saved results of these videos. Returns how many lines were removed."""
        quitar = {self._nk(r) for r in rutas}
        quitados = []
        p = self.jsonl
        if os.path.exists(p):
            keep = []
            for line in open(p, encoding='utf-8'):
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                (quitados if self._nk(r.get('ruta')) in quitar else keep).append(r)
            if quitados:
                tmp = p + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as fh:
                    for r in keep:
                        fh.write(json.dumps(r, ensure_ascii=False) + '\n')
                os.replace(tmp, p)
            vivos = {str(r.get('archivo') or '').lower() for r in keep}
        else:
            vivos = set()
        if self.prueba == 'ymaze':
            # raw data (named after the video): only if no other result uses that name
            for r in rutas:
                nombre = os.path.basename(r)
                if nombre.lower() in vivos:
                    continue
                st = os.path.splitext(nombre)[0]
                for f in (os.path.join(self.resultados, 'datos', st + '_fondo.jpg'),
                          os.path.join(self.resultados, 'datos', st + '_trayectoria.csv'),
                          os.path.join(self.resultados, 'videos_qc', st + '_qc.mp4')):
                    try:
                        if os.path.exists(f): os.remove(f)
                    except OSError:
                        pass
            try:                                   # apparatus preview («Detection and validation»)
                import abril_ymaze_previas as YP
                for r in rutas:
                    b = YP.base(self, r)
                    for suf in ('.json', '.png', '_frame.jpg'):
                        try:
                            if os.path.exists(b + suf): os.remove(b + suf)
                        except OSError:
                            pass
            except Exception:
                pass
        return len(quitados)

    def resultados_huerfanos(self):
        """Paths with a saved result that are no longer in the session."""
        if not os.path.exists(self.jsonl):
            return []
        ses = {self._nk(v['ruta']) for v in self.videos}
        out = []
        for line in open(self.jsonl, encoding='utf-8'):
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get('ruta') and self._nk(r['ruta']) not in ses and r['ruta'] not in out:
                out.append(r['ruta'])
        return out

    def mover(self, i, d):
        j = i + d
        if 0 <= i < len(self.videos) and 0 <= j < len(self.videos):
            self.videos[i], self.videos[j] = self.videos[j], self.videos[i]
            self.guardar()
            return j
        return i

    def agregar_campo(self, nombre):
        nombre = nombre.strip()
        if not nombre:
            return None
        clave = _slug(nombre)
        if any(c['clave'] == clave for c in self.d['campos_extra']) or clave in dict(CAMPOS_BASE):
            return clave
        self.d['campos_extra'].append(dict(clave=clave, nombre=nombre))
        self.guardar()
        return clave

    def quitar_campo(self, clave):
        self.d['campos_extra'] = [c for c in self.d['campos_extra'] if c['clave'] != clave]
        # the field is deleted from all the videos of the session and from the animal list
        for v in list(self.d.get('videos', [])):
            for s in v.get('sujetos', []):
                s.pop(clave, None)
        for reg in ((self.d.get('parametros') or {}).get('lista_animales') or {}).values():
            if isinstance(reg, dict):
                reg.pop(clave, None)
        self.guardar()

    # ------------------------------------------------------------------ resultados
    def analizados(self):
        """Normalised paths with a saved result."""
        out = set()
        if os.path.exists(self.jsonl):
            for line in open(self.jsonl, encoding='utf-8'):
                try:
                    r = json.loads(line)
                    if 'error' not in r:
                        out.add(os.path.normcase(os.path.abspath(r.get('ruta', ''))))
                except Exception:
                    pass
        # videos whose apparatus was adjusted by hand after the analysis: they are left pending re-analysis
        for v in self.videos:
            if v.get('reanalizar'):
                out.discard(os.path.normcase(os.path.abspath(v['ruta'])))
        return out

    def geometrias(self):
        """{path: apparatus adjusted by hand}."""
        return {v['ruta']: v['geometria_manual'] for v in self.videos if v.get('geometria_manual')}

    def por_reanalizar(self):
        return [v['ruta'] for v in self.videos if v.get('reanalizar')]

    def reanalizados(self, rutas):
        rs = {os.path.normcase(os.path.abspath(r)) for r in rutas}
        for v in self.videos:
            if os.path.normcase(os.path.abspath(v['ruta'])) in rs:
                v.pop('reanalizar', None)
        self.guardar()

    def sujeto(self, ruta, compartimento=''):
        k = os.path.normcase(os.path.abspath(ruta or ''))
        for v in self.videos:
            if os.path.normcase(os.path.abspath(v['ruta'])) == k:
                for s in v.get('sujetos', []):
                    if (s.get('compartimento') or '') == (compartimento or ''):
                        return v, s
                return v, None
        return None, None

    # ------------------------------------------------------------------ identity of each animal
    _ids = None
    PATRON_GRUPO = r'\b(caja|jaula|set|cohorte|camada|lote|grupo|colonia|jaul)\b'

    def _campos_animal(self):
        """Data that identify an animal (they do not change between its trials): first the added box/set/cohort ones,
        then genotype, treatment, sex and strain."""
        ex = [c['clave'] for c in self.d.get('campos_extra', []) if re.search(self.PATRON_GRUPO, (c.get('nombre') or '').lower())]
        return ex + ['genotipo', 'tratamiento', 'sexo', 'cepa']

    def ids_animales(self):
        """{normalised path: unique identifier of the animal}. The animal number is used as it is when it identifies a
        single animal of the list; if the same number appears with different animal data (e.g. R1 of box 00A and R1 of
        box 00B), the minimum data that tell them apart are added: «R1 · 00A», «R1 · 00B»."""
        n = len(self.videos)
        if self._ids is not None and self._ids[0] == n:
            return self._ids[1]
        import unicodedata

        def norm(x):
            t = unicodedata.normalize('NFKD', str(x if x is not None else '').strip().lower())
            return ''.join(c for c in t if not unicodedata.combining(c))
        campos = self._campos_animal()
        por = {}
        for v in self.videos:
            for s_ in (v.get('sujetos') or [])[:1]:
                num = str(s_.get('numero_animal') or '').strip()
                if num:
                    por.setdefault(num, []).append((v['ruta'], s_))
        out = {}
        for num, lst in por.items():
            firmas = {tuple(norm(s_.get(k)) for k in campos) for _, s_ in lst}
            usar = {}
            for f in firmas:
                # for each animal, the smallest number of fields (in priority order) that separates it from the others with its number
                otros = [g for g in firmas if g != f]; u = []
                for i in range(len(campos)):
                    if not otros:
                        break
                    if any(g[i] != f[i] for g in otros):
                        u.append(i); otros = [g for g in otros if g[i] == f[i]]
                usar[f] = u
            for ruta, s_ in lst:
                f = tuple(norm(s_.get(k)) for k in campos)
                eti = num + ''.join(' · ' + (str(s_.get(campos[i]) or '').strip() or 'sin dato') for i in usar[f])
                out[os.path.normcase(os.path.abspath(ruta))] = eti
        self._ids = (n, out)
        return out

    def aplicar(self, row):
        """Copies to a results row the validated data of its subject (and the session order)."""
        v, s = self.sujeto(row.get('ruta'), row.get('compartimento') or '')
        o = self.orden().get(os.path.normcase(os.path.abspath(row.get('ruta') or '')))
        if o:
            row['orden'] = o
        if not s:
            return row
        meta = []
        for k, lab in self.campos():
            val = str(s.get(k) if s.get(k) is not None else '').strip()
            if k == 'numero_animal':
                if val:
                    row['numero_animal'] = val
                    row['animal'] = val
                    # unique identifier: the animal number, plus what distinguishes it if it is repeated in another group or box
                    uid = self.ids_animales().get(os.path.normcase(os.path.abspath(row.get('ruta') or '')), val)
                    row['id_unico'] = uid; row['animal'] = uid
                meta.append(k)
                continue
            if k == 'sexo' and not val:
                meta.append(k)
                continue
            if val or k not in ('genotipo', 'tratamiento'):
                row[k] = _numero(val) if k.startswith('x_') else val
            meta.append(k)
            # user-added data equivalent to standard fields (categorical field): «Mes de tratamiento» → Month; «Caja» → Box
            if k.startswith('x_') and val:
                lab_ = dict(self.campos()).get(k, '').lower()
                if re.search(r'\bmes(es)?\b', lab_):
                    n_ = _numero(val); row['tiempo_meses'] = n_ if isinstance(n_, (int, float)) else val
                elif re.search(r'\bcaja\b', lab_):
                    row['caja'] = val
        d = dias_entre(s.get('fecha_inicio_tratamiento') or '', row.get('fecha') or '')
        if d is not None:
            row['dias_de_tratamiento'] = d
            meta.append('dias_de_tratamiento')
        row['validado'] = 'Sí' if v.get('validado') else 'No'
        row['meta_cols'] = meta
        row['meta_labels'] = dict(self.campos() + [('dias_de_tratamiento', 'Días de tratamiento al día de la prueba')])
        return row

    def ordenar_jsonl(self, ruta_jsonl=None):
        """Rewrites the results file in session order, with the validated data up to date."""
        p = ruta_jsonl or self.jsonl
        if not os.path.exists(p):
            return 0
        o = self.orden()
        rows = []
        for line in open(p, encoding='utf-8'):
            try:
                rows.append(json.loads(line))
            except Exception:
                pass
        # the same video (and compartment) analysed several times: the last one
        last = {}
        for r in rows:
            last[(os.path.normcase(os.path.abspath(r.get('ruta', ''))), r.get('compartimento') or '')] = r
        rows = list(last.values())
        for r in rows:
            self.aplicar(r)
        rows.sort(key=lambda r: (o.get(os.path.normcase(os.path.abspath(r.get('ruta', ''))), 10 ** 6),
                                 _comp_key(r.get('compartimento'))))
        tmp = p + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False, default=str) + '\n')
        os.replace(tmp, p)
        return len(rows)

    def actualizar_dato(self, ruta, compartimento, clave, valor):
        """Changes a subject's field from the analysis tab (Animal, Strain, Genotype, Treatment), so that the
        session, the results and the Excel file keep a single value."""
        clave = {'animal': 'numero_animal'}.get(clave, clave)
        if clave in ('tiempo_meses', 'caja'):
            pat = r'\bmes(es)?\b' if clave == 'tiempo_meses' else r'\bcaja\b'
            ex = [k for k, lab in self.campos() if k.startswith('x_') and re.search(pat, lab.lower())]
            if not ex:
                return False                     # with no equivalent field in the session: it stays in the metadata table
            clave = ex[0]
        v, s = self.sujeto(ruta, compartimento or '')
        if v is None:
            return False
        if s is None:
            s = dict(compartimento=compartimento or '')
            v.setdefault('sujetos', []).append(s)
        s[clave] = valor
        self.guardar()
        return True

    def pendientes_validar(self):
        return [i for i, v in enumerate(self.videos) if not v.get('validado')]


def _numero(v):
    """User-added data: a number if it is one (e.g. weight 27,5 → 27.5), so that it can be filtered and averaged."""
    t = str(v).strip()
    if re.fullmatch(r'[-+]?\d+([.,]\d+)?', t) and not (len(t) > 1 and t[0] == '0' and t[1].isdigit()):
        x = float(t.replace(',', '.'))
        return int(x) if x.is_integer() and '.' not in t and ',' not in t else x
    return t


def _comp_key(c):
    m = re.search(r'\d+', str(c or ''))
    return int(m.group()) if m else 0


def meta_columns(rows):
    """Subject-data columns present in the rows (stable order) and their headers."""
    cols, labels = [], {}
    for r in rows:
        for k in r.get('meta_cols') or []:
            if k not in cols:
                cols.append(k)
        labels.update(r.get('meta_labels') or {})
    return cols, labels
