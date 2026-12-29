# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""Pruebas del criterio de entrada y de las medidas derivadas con trayectorias sintéticas."""
import numpy as np
import abril_ymaze as Y

HW, AREA = 16.0, 21.0 ** 2               # media-anchura del corredor y área del ratón (px)
G = dict(c=[200.0, 200.0], dirs=[0.0, 240.0, 120.0], hw=HW, area_raton_mediana=AREA)


def _tray(brazos, prof):
    """Recorre centro -> brazo -> centro para cada brazo de la lista, a la profundidad `prof` (px desde el centro)."""
    U = Y.arm_axes(G); c = np.array(G["c"]); pts = []
    for a in brazos:
        k = "ABC".index(a)
        for d in list(np.linspace(0, prof, 25)) + list(np.linspace(prof, 0, 25)):
            pts.append(c + d * U[k])
    pts = np.array(pts); n = len(pts); t = np.arange(n) / 30.0
    return np.column_stack([np.arange(n), t, pts[:, 0], pts[:, 1], np.full(n, AREA), np.zeros(n)])


def test_umbral_documentado():
    ent, ext = Y.entry_exit(G)
    b = np.sqrt(AREA)
    assert np.isclose(ent, 0.577 * HW + 1.52 * b) and np.isclose(ext, 0.24 * b)


def test_entradas_profundas_se_cuentan():
    ent, _ = Y.entry_exit(G)
    r = _tray("ABCABA", ent + 10)
    _, _, _, seq = Y.classify(r, G, 0.0)
    assert "".join(a for _, a in seq) == "ABCABA"


def test_asomadas_no_se_cuentan():
    ent, _ = Y.entry_exit(G)
    r = _tray("ABC", ent - 3)            # se queda antes del umbral: no es entrada
    _, _, _, seq = Y.classify(r, G, 0.0)
    assert seq == []


def test_alternancia():
    ent, _ = Y.entry_exit(G)
    r = _tray("ABCABA", ent + 10)
    rr, xy, zone, seq = Y.classify(r, G, 0.0)
    m = Y.metrics(rr, xy, zone, seq, 0.0)
    # tripletas: ABC, BCA, CAB (alternancias), ABA (no)  -> 3 de 4
    assert m["entradas_totales"] == 6 and m["alternancias"] == 3 and m["pct_alternancia"] == 75.0
