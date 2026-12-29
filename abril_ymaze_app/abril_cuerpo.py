# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL-YMaze · body points of the mouse and shape of the trajectory.

Nose, head, body centre, tail base and tail tip in each frame (from the silhouette of the mouse), orientation of the
head–tail axis along the track, and trajectory measures (straightness, sinuosity, turns ≥ 90°, returns).
Author: Humberto Martínez-Orozco."""
import math


import numpy as np


import cv2


def _runs(mask):
    """Tramos contiguos verdaderos: lista de (inicio, fin_exclusivo)."""
    m = np.concatenate([[0], np.asarray(mask, int), [0]])
    d = np.diff(m)
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0]))


def _merge_short(mask, gap):
    """Joins true segments separated by gaps of less than `gap` samples."""
    m = np.asarray(mask, bool).copy()
    for a, b in _runs(~m):
        if a > 0 and b < len(m) and (b - a) < gap:
            m[a:b] = True
    return m


def _drop_short(mask, mn):
    m = np.asarray(mask, bool).copy()
    for a, b in _runs(m):
        if (b - a) < mn:
            m[a:b] = False
    return m


V_INMOVIL = 2.0           # cm/s: below this speed the mouse is still (used to split the trajectory into episodes)


class PB:
    """Posture criteria from the body points (estimates; not validated against a human observer)."""
    lev_largo_kp = 0.62     # rearing: head–tail base distance < fraction of the typical length
    lev_v_max = 6.0         # cm/s: maximum speed during a rearing
    lev_min_s = 0.3         # minimum duration of a rearing (s)
    union_s = 0.3           # episodes closer than this are joined (s)
    estir_largo = 1.25      # stretched posture: length > fraction of the typical length
    estir_min_s = 0.5       # minimum duration of a stretched posture (s)


def path_patterns(sm, v, dt, step_cm=2.0):
    """Resamples the trajectory every `step_cm` of path (only while moving) and
    computes straightness, sinuosity, turns, reversals (back-and-forth) and rotations."""
    mov = _drop_short(v >= V_INMOVIL, int(0.5 / dt))
    bouts = []
    pts_all, idx_all = [], []
    for s_, e_ in _runs(mov):
        seg = sm[s_:e_]
        d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(seg, axis=0), axis=1))]
        if d[-1] < 3 * step_cm:
            continue
        q = np.arange(0, d[-1], step_cm)
        ii = np.searchsorted(d, q).clip(0, len(seg) - 1)
        p = seg[ii]
        bouts.append(dict(net=float(np.linalg.norm(seg[-1] - seg[0])), path=float(d[-1]), pts=p, idx=ii + s_))
    turns, signed, where, rot_cw, rot_ccw, rev, n_steps, gir = [], [], [], 0, 0, 0, 0, []
    for b in bouts:
        p = b['pts']
        if len(p) < 3:
            continue
        h = np.arctan2(np.diff(p[:, 1]), np.diff(p[:, 0]))
        dth = (np.diff(h) + np.pi) % (2 * np.pi) - np.pi
        n_steps += len(dth)
        turns.extend(np.abs(np.degrees(dth)).tolist())
        signed.extend(np.degrees(dth).tolist())
        where.extend(b['idx'][1:-1].tolist())
        # turns: change of direction between the previous 4 cm and the next 4 cm
        if len(p) >= 5:
            a_ = p[2:-2] - p[:-4]
            b_ = p[4:] - p[2:-2]
            ang = np.degrees(np.abs(np.arctan2(a_[:, 0] * b_[:, 1] - a_[:, 1] * b_[:, 0], (a_ * b_).sum(1))))
            big_i = np.where(ang >= 90)[0]
            # one turn per event: separate by at least 2 samples
            sel = []
            for q in big_i:
                if not sel or q - sel[-1] > 2:
                    sel.append(q)
            gir.extend((b['idx'][2:-2][sel]).tolist())
        cum = np.degrees(dth).sum()
        # image: y downwards -> positive angle = clockwise in the overhead view
        if cum >= 360:
            rot_cw += int(cum // 360)
        elif cum <= -360:
            rot_ccw += int(-cum // 360)
        rev += int((np.abs(np.degrees(dth)) >= 150).sum())
    # returns between consecutive locomotion episodes (back-and-forth): the new
    # episode starts in the direction opposite (> 135 degrees) to the previous one
    regresos = 0
    for b1, b2 in zip(bouts[:-1], bouts[1:]):
        p1, p2 = b1['pts'], b2['pts']
        if len(p1) < 2 or len(p2) < 2:
            continue
        h1 = math.atan2(p1[-1, 1] - p1[-2, 1], p1[-1, 0] - p1[-2, 0])
        h2 = math.atan2(p2[1, 1] - p2[0, 1], p2[1, 0] - p2[0, 0])
        dang = abs(math.degrees(math.atan2(math.sin(h2 - h1), math.cos(h2 - h1))))
        if dang >= 90:
            gir.append(int(b1['idx'][-1]))
        if dang >= 135:
            regresos += 1
    turns, signed = np.array(turns), np.array(signed)
    big = np.abs(signed) >= 30
    long_b = [b for b in bouts if b['path'] >= 10]
    tot_path = sum(b['path'] for b in bouts)
    return dict(
        bouts=len(bouts), regresos=regresos,
        pct_regresos=float(100 * regresos / max(1, len(bouts) - 1)),
        rectitud=float(np.mean([b['net'] / b['path'] for b in long_b])) if long_b else np.nan,
        sinuosidad_deg_cm=float(turns.mean() / step_cm) if len(turns) else np.nan,
        giros_90_por_m=float(len(gir) / max(1e-6, tot_path / 100)) if tot_path > 0 else np.nan,
        inversiones_por_m=float(rev / max(1e-6, tot_path / 100)) if len(turns) else np.nan,
        pct_giros_horario=float(100 * (signed[big] > 0).mean()) if big.any() else np.nan,
        rotaciones_horario=rot_cw, rotaciones_antihorario=rot_ccw,
        recorrido_medio_episodio_cm=float(np.mean([b['path'] for b in bouts])) if bouts else np.nan,
        turn_idx=np.array(gir, int),
    )


class PK:
    cola_contraste = 0.10     # the tail is a thin line darker than its surroundings (fraction of the background)
    cola_max = 0.88           # maximum I / background for tail pixels
    cola_min_px = 6           # minimum length (px) to accept the tail
    cabeza_frac = 0.18        # fraction of the body (from the end) averaged as the head


def mediana(a):
    """np.median of a 1-D vector without NaN, with exactly the same result and less work."""
    a = np.asarray(a).ravel()
    n = a.size
    if n == 0:
        return np.median(a)
    k = n // 2
    if n % 2:
        return np.partition(a, k)[k]
    p = np.partition(a, (k - 1, k))
    return np.mean(p[k - 1:k + 1])


def cuantiles(a, qs):
    """np.quantile (linear method) of a 1-D vector for several q at once, with a single partition."""
    a = np.asarray(a, dtype=float).ravel()
    n = a.size
    vi = [(n - 1) * q for q in qs]
    lo = [int(np.floor(v)) for v in vi]
    hi = [min(l + 1, n - 1) for l in lo]
    p = np.partition(a, sorted(set(lo + hi)))
    out = []
    for v, l, h in zip(vi, lo, hi):
        g = v - l
        A, B = p[l], p[h]
        d = B - A
        out.append(B - d * (1 - g) if g >= 0.5 else A + d * g)
    return out


_K5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))


_K3 = np.ones((3, 3), np.uint8)


def keypoints(Rc, body, roi):
    """Body points in a crop. Rc: I/background image; body: body mask
    (without tail); roi: mask of the apparatus.
    Returns the centre, the two ends of the major axis (capA at +u, capB at -u) and, if
    visible, the tail (base, tip, length and which end it starts from: +1 = capA, -1 = capB).
    The head is the end opposite the tail; the final choice is made over time
    (see orient_track)."""
    ys, xs = np.nonzero(body)
    if len(xs) < 10:
        return None
    c = np.array([xs.mean(), ys.mean()])
    cov = np.cov(np.vstack([xs - c[0], ys - c[1]]))
    w, v = np.linalg.eigh(cov)
    u = v[:, np.argmax(w)]
    proj = (xs - c[0]) * u[0] + (ys - c[1]) * u[1]
    qa, qb = cuantiles(proj, (1 - PK.cabeza_frac, PK.cabeza_frac))
    capA = np.array([xs[proj >= qa].mean(), ys[proj >= qa].mean()])
    capB = np.array([xs[proj <= qb].mean(), ys[proj <= qb].mean()])
    # taper: body width near each end (the snout is narrower)
    vperp = np.array([-u[1], u[0]])
    perp = (xs - c[0]) * vperp[0] + (ys - c[1]) * vperp[1]
    half = (proj.max() - proj.min()) / 2
    def _w(sel):
        return float(np.ptp(perp[sel])) if sel.sum() > 2 else np.nan
    wA = _w(proj > 0.45 * half)
    wB = _w(proj < -0.45 * half)
    taper = (wA - wB) / max(1.0, 0.5 * (wA + wB)) if np.isfinite(wA) and np.isfinite(wB) else 0.0
    out = dict(center=c, capA=capA, capB=capB, u=u, tail_side=0, tail_base=None, tail_tip=None, tail_len=0.0, taper=taper)
    # tail: thin dark line that starts at one end of the body
    b8 = body.astype(np.uint8)
    bdil = cv2.dilate(b8, _K5) > 0
    Rf = Rc.copy()
    nb = ~bdil
    Rf[bdil] = mediana(Rc[nb]) if nb.any() else 1.0
    loc = cv2.blur(Rf, (9, 9))
    thin = ((loc - Rf) > PK.cola_contraste) & (Rf < PK.cola_max) & roi & ~(cv2.dilate(b8, _K3) > 0)
    thin = cv2.morphologyEx(thin.astype(np.uint8), cv2.MORPH_CLOSE, _K3)
    n, lab = cv2.connectedComponents(thin, connectivity=8)
    if n <= 1:
        return out
    dist_body = cv2.distanceTransform((~bdil).astype(np.uint8), cv2.DIST_L2, 3)
    best = None
    for k in range(1, n):
        ty, tx = np.nonzero(lab == k)
        if len(tx) < 4:
            continue
        db = dist_body[ty, tx]
        j = int(np.argmin(db))
        if db[j] > 3.5:                 # it must start attached to the body
            continue
        base = np.array([tx[j], ty[j]], float)
        ext = np.hypot(tx - base[0], ty - base[1])
        L = float(ext.max())
        # the tail moves away from the body: its tip lies far from the centre
        tip = np.array([tx[np.argmax(ext)], ty[np.argmax(ext)]], float)
        away = np.hypot(*(tip - c)) - np.hypot(*(base - c))
        if L < PK.cola_min_px or away < 0.6 * L:
            continue
        # it must start at one end of the axis, not on a side
        pb = (base - c) @ u
        if abs(pb) < 0.45 * (proj.max() - proj.min()) / 2:
            continue
        sc = L * (1.0 - min(1.0, float(np.mean(Rf[ty, tx]))))
        if best is None or sc > best[0]:
            best = (sc, base, tip, L, 1 if pb > 0 else -1)
    if best is not None:
        _, base, tip, L, side = best
        out.update(tail_side=side, tail_tip=tip, tail_len=L,
                   tail_base=capA if side > 0 else capB)
    return out


def orient_track(axis_u, tail_side, vel, taper=None, w_tail=2.0, w_move=1.0, w_taper=1.5, w_flip=4.0):
    """Chooses, for each sample, which end of the axis is the head (+1: capA, -1: capB)
    combining: visible tail (the head is the opposite end), direction of
    movement (the head goes in front) and continuity (2-state dynamic programming;
    a change of side costs w_flip)."""
    n = len(axis_u)
    cost = np.zeros((n, 2))       # estado 0: cabeza = capA (+u); estado 1: cabeza = capB
    for i in range(n):
        u = axis_u[i]
        if not np.isfinite(u).all():
            continue
        if tail_side[i] != 0:
            # tail at +u -> head at -u (state 1)
            if tail_side[i] > 0:
                cost[i, 0] += w_tail
            else:
                cost[i, 1] += w_tail
        if taper is not None and np.isfinite(taper[i]) and taper[i] != 0:
            # end A wider -> head at B (state 1)
            wt = w_taper * min(1.0, abs(taper[i]) / 0.3)
            if taper[i] > 0:
                cost[i, 0] += wt
            else:
                cost[i, 1] += wt
        sp = np.hypot(*vel[i]) if np.isfinite(vel[i]).all() else 0.0
        if sp > 0:
            al = float(np.dot(u, vel[i]) / sp)          # +1: moverse hacia +u
            wm = w_move * min(1.0, sp / 10.0) * abs(al)
            if al > 0:
                cost[i, 1] += wm
            else:
                cost[i, 0] += wm
    # continuity: the axis may flip its sign between samples; it is compared with the previous one
    D = np.zeros((n, 2))
    bp = np.zeros((n, 2), int)
    D[0] = cost[0]
    for i in range(1, n):
        u0, u1 = axis_u[i - 1], axis_u[i]
        same = 1.0 if not (np.isfinite(u0).all() and np.isfinite(u1).all()) else np.sign(np.dot(u0, u1) or 1.0)
        for s in (0, 1):
            # state s at i is equivalent to state s' at i-1 if the axis keeps its sign
            cand = []
            for sp_ in (0, 1):
                keep = (s == sp_) if same > 0 else (s != sp_)
                cand.append(D[i - 1, sp_] + (0.0 if keep else w_flip))
            bp[i, s] = int(np.argmin(cand))
            D[i, s] = min(cand) + cost[i, s]
    st = np.zeros(n, int)
    st[-1] = int(np.argmin(D[-1]))
    for i in range(n - 1, 0, -1):
        st[i - 1] = bp[i, st[i]]
    return np.where(st == 0, 1, -1)
