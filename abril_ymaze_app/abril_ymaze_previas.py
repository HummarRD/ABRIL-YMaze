# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL · Y-maze: automatic apparatus detection in the background («pre-detection»).

As soon as videos are added to the session, the apparatus of each one is detected in separate processes (one per free
core), without waiting for «Detection and validation» to be opened. Each result is saved in the session's «previas»
folder (PNG preview, JPG background and JSON information), so that when the window opens the samples already detected
appear at once. The sample selected in the window moves to the front of the queue. Author: Humberto Martínez-Orozco."""
import os
import json
import hashlib
import threading
import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor

TAM = 520                      # side of the preview (px)


def carpeta(ses):
    d = os.path.join(ses.carpeta, 'previas')
    os.makedirs(d, exist_ok=True)
    return d


def base(ses, ruta):
    """Names of the preview files of a video (independent of the order of the videos in the session)."""
    h = hashlib.md5(os.path.normcase(os.path.abspath(ruta)).encode('utf-8')).hexdigest()[:8]
    return os.path.join(carpeta(ses), '%s_%s' % (os.path.splitext(os.path.basename(ruta))[0][:60], h))


def leer(ses, ruta, clave=''):
    """Saved information of a video's automatic detection, if it is complete and from this version."""
    import abril_ymaze as Y
    b = base(ses, ruta)
    try:
        if not (os.path.exists(b + '.png') and os.path.exists(b + '_frame.jpg') and os.path.exists(b + '.json')):
            return None
        info = json.load(open(b + '.json', encoding='utf-8'))
    except Exception:
        return None
    if info.get('ruta') == ruta and info.get('clave', '') == clave and compatible(info.get('ver')) and info.get('auto'):
        return info
    return None


def _v(t):
    try:
        return tuple(int(x) for x in str(t).split('.')[:3])
    except Exception:
        return None


# detections saved by the earlier ABRIL program (its own numbering) that use the same algorithm as this one: they are reused
# instead of detecting the apparatus again; this numbering is internal and never shown
PREVIO_MIN, PREVIO_FIN = (2, 12, 3), (2, 12, 9)


def compatible(ver):
    """The saved detection is still valid if it was made with the same algorithm, so a preview is not repeated when
    ABRIL-YMaze is updated. If the algorithm ever changes, VERSION_DETECCION_MIN is raised."""
    import abril_ymaze as Y
    v = _v(ver)
    if v is not None and len(v) == 3 and PREVIO_MIN <= v < PREVIO_FIN:
        return True                   # saved by the earlier ABRIL program with this same detection algorithm
    vmin = _v(getattr(Y, 'VERSION_DETECCION_MIN', getattr(Y, 'VERSION_DETECCION', Y.VERSION)))
    vmax = _v(Y.VERSION)
    return v is not None and vmin is not None and vmin <= v <= (vmax or v)


def _trabajo(ruta, b, params, A_):
    """Separate process: detects the apparatus of a video and saves its preview."""
    import cv2
    import abril_ymaze as Y
    import abril_analisis as AN
    Y.P.update(params); AN.A.update(A_)
    try:
        cv2.setNumThreads(1)              # one thread per process: the processes do not get in each other's way
    except Exception:
        pass
    data, info, bg, auto = Y.preview_aparato(ruta, None, size=TAM)
    info['clave'] = ''; info['ruta'] = ruta
    cv2.imwrite(b + '_frame.jpg', bg, [cv2.IMWRITE_JPEG_QUALITY, 95])
    open(b + '.png', 'wb').write(data)
    tmp = b + '.json.tmp'
    json.dump(info, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False)
    os.replace(tmp, b + '.json')          # the JSON is written last: it exists only if the preview is complete
    return info


class Predetector:
    """Apparatus-detection queue of a session, served by a pool of processes."""
    _sesiones = {}

    @classmethod
    def de(cls, ses):
        k = os.path.normcase(os.path.abspath(ses.carpeta))
        p = cls._sesiones.get(k)
        if p is None or p.cerrado:
            p = cls._sesiones[k] = cls(ses)
        p.ses = ses
        return p

    @classmethod
    def cerrar_todos(cls):
        for p in list(cls._sesiones.values()):
            p.cerrar()
        cls._sesiones.clear()

    def __init__(self, ses):
        self.ses = ses
        self.lock = threading.RLock()
        self.pend = []; self.vuelo = {}; self.oyentes = []; self.pool = None; self.cerrado = False
        self.n = max(1, (os.cpu_count() or 2) - 1)

    def pedir(self, rutas, urgente=False):
        """Adds videos to the queue (those already detected are skipped). urgente = at the front (selected sample)."""
        if self.cerrado:
            return
        with self.lock:
            for r in (list(reversed(rutas)) if urgente else list(rutas)):
                if r in self.vuelo:
                    continue
                if r in self.pend:
                    if urgente:
                        self.pend.remove(r); self.pend.insert(0, r)
                    continue
                if leer(self.ses, r) is not None:
                    continue
                if urgente:
                    self.pend.insert(0, r)
                else:
                    self.pend.append(r)
            self._despachar()

    def quitar(self, rutas):
        with self.lock:
            self.pend = [r for r in self.pend if r not in set(rutas)]

    def pendientes(self):
        with self.lock:
            return len(self.pend) + len(self.vuelo)

    def en_proceso(self, ruta):
        with self.lock:
            return ruta in self.vuelo or ruta in self.pend

    def oyente(self, cb, quitar=False):
        with self.lock:
            if quitar:
                if cb in self.oyentes:
                    self.oyentes.remove(cb)
            elif cb not in self.oyentes:
                self.oyentes.append(cb)

    def _despachar(self):
        import abril_ymaze as Y
        import abril_analisis as AN
        if self.cerrado:
            return
        while self.pend and len(self.vuelo) < self.n:
            if self.pool is None:
                self.pool = ProcessPoolExecutor(self.n, mp_context=mp.get_context('spawn'))
            r = self.pend.pop(0)
            try:
                f = self.pool.submit(_trabajo, r, base(self.ses, r), dict(Y.P), dict(AN.A))
            except Exception:
                self.pend.insert(0, r); return
            self.vuelo[r] = f
            f.add_done_callback(lambda f, r=r: self._fin(r, f))

    def _fin(self, r, f):
        try:
            info = f.result(); err = None
        except Exception as e:
            info = None; err = str(e) or repr(e)
        with self.lock:
            self.vuelo.pop(r, None)
            oy = list(self.oyentes)
            self._despachar()
        for cb in oy:
            try:
                cb(r, info, err)
            except Exception:
                pass

    def cerrar(self):
        self.cerrado = True
        with self.lock:
            self.pend = []
            if self.pool is not None:
                try:
                    self.pool.shutdown(wait=False, cancel_futures=True)
                except Exception:
                    pass
                self.pool = None
