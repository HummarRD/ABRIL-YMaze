# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL — additional analysis modules for the Y-maze.
Author: Humberto Martínez-Orozco

  1. Pixel→cm calibration per video (arm length, from the centre of the Y to the end wall).
  2. Locomotion: distance travelled (m), speed, immobility; in the whole maze and by zone (A, B, C, centre).
  3. Occupancy heat maps (blue→yellow palette, 'cividis'): per video (over the real image) and per group
     (on a common canonical maze: arm A top, B bottom-left, C bottom-right, in cm).
  4. Exploration patterns from the entry sequence: triplet types (alternation / alternate arm
     return / same arm return), alternation runs and their interruptions, right/left turns,
     repetitive circuits (constant turn) and back-and-forth between two arms (ping-pong), transition matrix,
     alternation per minute.
"""
import os, json, math
import numpy as np
import cv2

A = dict(arm_len_cm=35.0,          # inner length of each arm (centre of the Y → end wall)
         arm_width_cm=8.0,         # ancho interno
         ancho_aserrin_cm=6.3,     # width of the detected bedding corridor (2·hw) in the reference videos
         immob_speed_cm_s=2.0,     # speed below which the animal is considered immobile
         immob_min_s=2.0,          # minimum duration of an immobility period
         smooth_s=0.2,             # trajectory smoothing before measuring distance
         speed_win_s=0.5,          # window for estimating the speed
         max_speed_cm_s=100.0,     # faster displacements = tracking error (ignored)
         heat_bin_cm=0.5, heat_sigma_cm=1.2, heat_dpi=300,
         # descriptive classification of the exploration strategy (see strategy_metrics)
         min_tripletas_estrategia=10, exceso_memoria_pp=10.0, sesgo_fuerte=0.70, n_permutaciones=5000)

ZONAS = ['A', 'B', 'C', 'centro']
CANON = {0: 0.0, 1: 240.0, 2: 120.0}      # A arriba, B abajo-izquierda, C abajo-derecha (sentido antihorario)
COL_SAP, COL_AAR, COL_SAR = '#3b528b', '#21918c', '#bddf26'   # viridis (as the trajectory maps; CVD-safe)


# ------------------------------------------------------------------------------------------ calibration
def _unit(a):
    t = np.radians(a); return np.array([np.sin(t), -np.cos(t)])

def arm_end_px(bg, g):
    """Distance (px) from the centre of the Y to the end wall of each arm: grey minimum (base of the wall)
    in a strip along the axis, beyond the end of the bedding."""
    gray = cv2.GaussianBlur(cv2.cvtColor(bg, cv2.COLOR_BGR2GRAY), (3, 3), 0).astype(float)
    c = np.array(g['c']); H, W = gray.shape; out = []
    for a, Lk in zip(g['dirs'], g.get('Ls') or [g['L']]*3):
        u = _unit(a); v = np.array([u[1], -u[0]])
        ds = np.arange(int(Lk*0.95), int(Lk*1.3)); prof = []
        for d in ds:
            vals = []
            for w in np.linspace(-0.6, 0.6, 7) * g['hw']:
                x, y = c + u*d + v*w
                if 0 <= int(y) < H and 0 <= int(x) < W: vals.append(gray[int(y), int(x)])
            prof.append(np.mean(vals) if vals else np.nan)
        prof = np.array(prof)
        out.append(float(ds[np.nanargmin(prof)]) if np.isfinite(prof).any() else np.nan)
    return out

def scale_px_per_cm(bg, g, override=None):
    """Scale per video. It uses the arm length (larger dimension, small relative error) measured up to the
    end wall; if the wall is not located consistently, it uses the bedding reach × 1.117
    (ratio measured in the reference videos)."""
    if override: return float(override), 'manual'
    cut = list(g.get('brazo_cortado') or [False]*3)
    Ls = list(g.get('Ls') or [g['L']]*3)
    w_scale = float(2*g['hw']) / A['ancho_aserrin_cm']           # approximate scale from the corridor width
    if sum(1 for ct in cut if not ct) < 2:
        # the arm ends fall outside the video: scale from the width of the bedding corridor
        # (2·hw ≈ 6.3 cm in the reference videos, arm 8 cm wide inside)
        return w_scale, 'ancho del brazo (extremos fuera del video)'
    ends = [e for e, ct, L in zip(arm_end_px(bg, g), cut, Ls) if not ct and np.isfinite(e) and 1.03*L <= e <= 1.25*L]
    if len(ends) >= 2 and (max(ends) - min(ends)) < 0.12*np.median(ends):
        sc, met = float(np.median(ends)) / A['arm_len_cm'], 'pared del extremo'
    elif len(ends) >= 2:
        sc, met = float(np.median(ends)) / A['arm_len_cm'], 'pared del extremo (mediana)'
    else:
        Lok = [L for L, ct in zip(Ls, cut) if not ct]
        sc, met = float(np.median(Lok) * 1.117) / A['arm_len_cm'], 'alcance del aserrín'
    # cross-check: if the scale from the length differs >25% from that of the width, the length is not reliable
    if not (0.75 < sc / w_scale < 1.33):
        return w_scale, f'ancho del brazo (la escala por el largo, {sc:.2f} px/cm, no era coherente)'
    return sc, met


# ------------------------------------------------------------------------------------------ locomotion
def _smooth(v, k):
    if k <= 1: return v
    ker = np.ones(k) / k; pad = k // 2
    vp = np.pad(v, (pad, k - 1 - pad), mode='edge'); return np.convolve(vp, ker, mode='valid')

def locomotion(rr, xy, zone, px_cm):
    """Distance (m), speed and immobility, total and by zone. 'zone' is the zone of each frame with the same
    criterion as the entries (0=A, 1=B, 2=C, -1=centre)."""
    t = rr[:, 1]; n = len(t)
    if n < 3: return {}, np.zeros(n, bool)
    dt = float(np.median(np.diff(t))); x = xy[:, 0].astype(float); y = xy[:, 1].astype(float)
    ok = np.isfinite(x)
    if not ok.any(): return {}, np.zeros(n, bool)
    first = np.argmax(ok); x[:first] = x[first]; y[:first] = y[first]
    k = max(1, int(round(A['smooth_s'] / dt)))
    xs = _smooth(x, k) / px_cm; ys = _smooth(y, k) / px_cm             # cm
    step = np.r_[0.0, np.hypot(np.diff(xs), np.diff(ys))]
    step[step > A['max_speed_cm_s'] * dt] = 0.0                        # impossible jumps = tracking error
    h = max(1, int(round(A['speed_win_s'] / dt / 2)))
    xp = np.pad(xs, h, mode='edge'); yp = np.pad(ys, h, mode='edge')
    speed = np.hypot(xp[2*h:] - xp[:-2*h], yp[2*h:] - yp[:-2*h]) / (2*h*dt)
    low = speed < A['immob_speed_cm_s']; immob = np.zeros(n, bool); bouts = []
    i = 0
    while i < n:
        if low[i]:
            j = i
            while j < n and low[j]: j += 1
            if (j - i) * dt >= A['immob_min_s']: immob[i:j] = True; bouts.append((j - i) * dt)
            i = j
        else:
            i += 1
    o = dict(escala_px_cm=round(px_cm, 3),
             distancia_total_m=round(float(step.sum()) / 100, 3),
             velocidad_media_cm_s=round(float(step.sum()) / max(dt*n, 1e-9), 2),
             velocidad_en_movimiento_cm_s=round(float(step[~immob].sum()) / max(dt*(~immob).sum(), 1e-9), 2),
             tiempo_inmovil_s=round(float(immob.sum()*dt), 1),
             pct_tiempo_inmovil=round(100*float(immob.mean()), 1),
             episodios_inmovilidad=len(bouts),
             episodio_inmovil_mas_largo_s=round(max(bouts), 1) if bouts else 0.0)
    for zi, zn in zip([0, 1, 2, -1], ZONAS):
        m = zone == zi
        o[f'distancia_{zn}_m'] = round(float(step[m].sum()) / 100, 3)
        o[f'tiempo_inmovil_{zn}_s'] = round(float((immob & m).sum()*dt), 1)
        o[f'pct_inmovil_en_{zn}'] = round(100*float((immob & m).sum()) / max(m.sum(), 1), 1)
    return o, immob


# ------------------------------------------------------------------------------------------ heat maps
def canonical_xy(xy, g, px_cm):
    """Positions on a common canonical maze (cm; arm A top, B bottom-left, C bottom-right),
    so that animals recorded with different cameras, zoom or orientation can be averaged."""
    ok = np.isfinite(xy[:, 0]); p = (xy[ok] - np.array(g['c'])) / px_cm
    U = np.array([_unit(a) for a in g['dirs']]); V = np.array([[u[1], -u[0]] for u in U])
    al = p @ U.T; arm = np.argmax(al, axis=1)
    along = al[np.arange(len(p)), arm]; perp = np.einsum('ij,ij->i', p, V[arm])
    Uc = np.array([_unit(CANON[k]) for k in range(3)]); Vc = np.array([[u[1], -u[0]] for u in Uc])
    return along[:, None]*Uc[arm] + perp[:, None]*Vc[arm]

def canonical_density(cxy, dt):
    """Occupancy density (s per cell) on the canonical grid."""
    R = A['arm_len_cm'] + 3; b = A['heat_bin_cm']; edges = np.arange(-R, R + b, b)
    H, _, _ = np.histogram2d(cxy[:, 1], cxy[:, 0], bins=[edges, edges]) if len(cxy) else (np.zeros((len(edges)-1,)*2), 0, 0)
    H = H * dt; s = A['heat_sigma_cm'] / b
    return cv2.GaussianBlur(H.astype(np.float32), (0, 0), s), edges

def canonical_outline_mask(edges):
    ctr = (edges[:-1] + edges[1:]) / 2; X, Y = np.meshgrid(ctr, ctr); inside = np.zeros_like(X, bool)
    hw = A['arm_width_cm'] / 2 + 0.6
    for k in range(3):
        u = _unit(CANON[k]); v = np.array([u[1], -u[0]])
        al = X*u[0] + Y*u[1]; pe = X*v[0] + Y*v[1]
        inside |= (al >= -hw) & (al <= A['arm_len_cm'] + 0.5) & (np.abs(pe) <= hw)
    return inside

def heatmap_video(bg, g, xy, dt, path, title='', prev=True):
    """Heat map over the real video image (time spent, blue→yellow palette).
    It is saved as an individual JPEG (300 dpi) and a light PNG version is also returned for the PDF."""
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    H, W = bg.shape[:2]; ok = np.isfinite(xy[:, 0]); occ = np.zeros((H, W), np.float32)
    xi = np.clip(xy[ok, 0].astype(int), 0, W-1); yi = np.clip(xy[ok, 1].astype(int), 0, H-1)
    np.add.at(occ, (yi, xi), dt)
    occ = cv2.GaussianBlur(occ, (0, 0), max(2.0, g['hw']*0.45))
    from abril_ymaze import y_polygon_mask
    mask = y_polygon_mask((H, W), g['c'], g['dirs'], g['hw']*1.35, np.asarray(g.get('Ls') or [g['L']]*3)*1.08, g['hw']*1.9) > 0
    gray = cv2.cvtColor(bg, cv2.COLOR_BGR2GRAY)
    fig, ax = plt.subplots(figsize=(4.2, 4.2))
    ax.imshow(gray, cmap='gray', vmin=0, vmax=255)
    m = np.ma.masked_where(~mask | (occ < occ.max()*0.02), occ)
    im = ax.imshow(m, cmap='cividis', alpha=0.85, vmin=0, vmax=np.percentile(occ[mask], 99.5) if mask.any() else None)
    ax.set_axis_off(); ax.set_title(title, fontsize=8)
    cb = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.02); cb.set_label('tiempo de permanencia (s, suavizado)', fontsize=7); cb.ax.tick_params(labelsize=6)
    fig.tight_layout()
    fig.savefig(path, dpi=A['heat_dpi'], format='jpeg', pil_kwargs={'quality': 92})
    if prev: fig.savefig(os.path.splitext(path)[0] + '_prev.png', dpi=110)
    plt.close(fig)


# ------------------------------------------------------------------------------------------ sequence patterns
def _triplet_type(a, b, c):
    if a == b or b == c: return 'SAR'            # same arm return (immediate re-entry)
    if a == c: return 'AAR'                      # alternate arm return (A-B-A)
    return 'SAP'                                 # spontaneous alternation (three different arms)

def _turns(s):
    """Codes each transition as a turn: 'D' right (derecha; next arm counter-clockwise in the Y),
    'I' left (izquierda; clockwise), 'M' same arm (mismo). With an overhead camera without mirroring, moving
    counter-clockwise around the Y is equivalent to turning right at the centre."""
    idx = {'A': 0, 'B': 1, 'C': 2}; out = []
    for p, q in zip(s[:-1], s[1:]):
        d = (idx[q] - idx[p]) % 3; out.append('M' if d == 0 else ('D' if d == 1 else 'I'))
    return ''.join(out)

def _runs(seq, pred):
    runs = []; cur = 0
    for x in seq:
        if pred(x): cur += 1
        else:
            if cur: runs.append(cur)
            cur = 0
    if cur: runs.append(cur)
    return runs

def sequence_patterns(seq, t0, dur):
    """seq: [(time, arm)]. Returns pattern metrics and the string of triplet types."""
    s = ''.join(a for _, a in seq); ts = [t - t0 for t, _ in seq]; n = len(s)
    o = dict(n_tripletas=max(0, n - 2))
    trip = [_triplet_type(*s[i:i+3]) for i in range(n - 2)]
    for k in ('SAP', 'AAR', 'SAR'):
        o[f'{k}_n'] = trip.count(k); o[f'{k}_pct'] = round(100*trip.count(k)/len(trip), 1) if trip else None
    sap_runs = _runs(trip, lambda x: x == 'SAP')
    o['racha_alternancias_max'] = max(sap_runs) if sap_runs else 0
    o['racha_alternancias_media'] = round(float(np.mean(sap_runs)), 2) if sap_runs else 0
    o['n_rachas_alternancia'] = len(sap_runs)
    # interruptions: first non-SAP triplet after a SAP
    inter = [trip[i] for i in range(1, len(trip)) if trip[i] != 'SAP' and trip[i-1] == 'SAP']
    o['interrupciones_n'] = len(inter)
    o['interrupciones_por_AAR'] = inter.count('AAR'); o['interrupciones_por_SAR'] = inter.count('SAR')
    rec = [trip[i+1] == 'SAP' for i in range(1, len(trip)-1) if trip[i] != 'SAP' and trip[i-1] == 'SAP']
    o['pct_recuperacion_inmediata'] = round(100*np.mean(rec), 1) if rec else None
    err_runs = _runs(trip, lambda x: x != 'SAP')
    o['racha_errores_max'] = max(err_runs) if err_runs else 0
    # giros
    tu = _turns(s); nt = tu.replace('M', '')
    o['giros'] = tu
    o['pct_giros_derecha'] = round(100*nt.count('D')/len(nt), 1) if nt else None
    same = _runs(list(tu), lambda x: x != 'M')           # segments without re-entries
    circ = []; pp = []
    for part in [p for p in tu.split('M') if p]:
        circ += [len(r) for r in _split_same(part)]
        pp += _pingpong(part)
    o['giro_constante_max'] = max(circ) if circ else 0                     # p. ej. DDDD = A→B→C→A→B (circuito)
    o['circuitos_repetitivos_n'] = sum(1 for c in circ if c >= 4)          # ≥4 identical turns in a row (≥2 alternation laps)
    o['vaiven_max'] = max(pp) if pp else 0                                 # p. ej. DIDI = A→B→A→B→A (dos brazos)
    o['vaiven_repetitivo_n'] = sum(1 for c in pp if c >= 4)                # ≥4 giros alternados seguidos
    pairs = {}
    for i in range(n - 3):
        w = s[i:i+4]
        if w[0] == w[2] and w[1] == w[3] and w[0] != w[1]:
            key = ''.join(sorted(w[:2])); pairs[key] = pairs.get(key, 0) + 1
    o['par_vaiven_dominante'] = max(pairs, key=pairs.get) if pairs else ''
    # most frequent 4-turn motifs (repetitive pattern)
    mot = {}
    for i in range(len(tu) - 3):
        w = tu[i:i+4]; mot[w] = mot.get(w, 0) + 1
    top = sorted(mot.items(), key=lambda kv: -kv[1])[:3]
    o['motivos_frecuentes'] = ', '.join(f'{k}×{v}' for k, v in top)
    # transitions and arm preference
    for p in 'ABC':
        for q in 'ABC':
            o[f'trans_{p}{q}'] = sum(1 for i in range(n-1) if s[i] == p and s[i+1] == q)
    cnt = np.array([s.count(x) for x in 'ABC'], float)
    if cnt.sum():
        pr = cnt / cnt.sum(); o['entropia_brazos'] = round(float(-(pr[pr > 0]*np.log2(pr[pr > 0])).sum()) / math.log2(3), 3)
    else:
        o['entropia_brazos'] = None
    # alternation per minute (according to the moment of the third entry of each triplet)
    nb = int(math.ceil((dur or (ts[-1] if ts else 60)) / 60))
    for b in range(nb):
        tt = [trip[i] for i in range(len(trip)) if b*60 <= ts[i+2] < (b+1)*60]
        o[f'alt_min{b+1}_pct'] = round(100*tt.count('SAP')/len(tt), 1) if tt else None
        o[f'entradas_min{b+1}'] = sum(1 for x in ts if b*60 <= x < (b+1)*60)
    o.update(strategy_metrics(s))
    o['tripletas'] = ''.join({'SAP': 'S', 'AAR': 'a', 'SAR': 'r'}[x] for x in trip)
    o['tiempos_tripletas'] = json.dumps([round(ts[i+2], 2) for i in range(len(trip))])
    return o

def _split_same(part):
    out = []; cur = part[:1]
    for ch in part[1:]:
        if ch == cur[-1]: cur += ch
        else: out.append(cur); cur = ch
    if cur: out.append(cur)
    return out

def _pingpong(part):
    out = []; cur = 1
    for i in range(1, len(part)):
        if part[i] != part[i-1]: cur += 1
        else:
            if cur >= 2: out.append(cur)
            cur = 1
    if cur >= 2: out.append(cur)
    return out


# ------------------------------------------------------------------------------------------ memory vs turn strategy
def iacg(sap_obs_pct, sap_esp_pct):
    """Turn-Corrected Alternation Index (IACG), Cohen's (1960) kappa-type normalisation:
    (observed SAP − SAP expected from the turn bias) / (100 − expected SAP).
    1 = all the alternation possible beyond the bias was performed; 0 = the alternation is explained by the bias;
    < 0 = it alternates less than its own bias predicts (perseveration / back-and-forth)."""
    try:
        o, e = float(sap_obs_pct), float(sap_esp_pct)
    except (TypeError, ValueError):
        return None
    if not (np.isfinite(o) and np.isfinite(e)) or e >= 99.5: return None
    return round((o - e) / (100.0 - e), 3)

def strategy_metrics(s, seed=0):
    """Does it alternate from memory or from a turn strategy?

    In the Y, a triplet is SAP exactly when the two consecutive turns that form it are the same
    (D-D or I-I); it is AAR if they are opposite (D-I or I-D) and SAR if there is a re-entry (M). Therefore, an animal that
    chooses each turn WITHOUT remembering where it has been (only from its right/left bias) would have:
        expected SAP = pD² + pI²      (pD, pI, pM = the animal's own turn frequencies)
    An animal with 90% right turns alternates ~82% "for free", without memory. Working memory (avoiding the
    arm just visited) shows as alternation ABOVE that expected value (dependence between consecutive
    turns). A permutation test is also run: the animal's turns are shuffled (keeps its bias,
    destroys the order) and the probability of obtaining by chance a SAP equal to or above the observed one is computed."""
    idx = {'A': 0, 'B': 1, 'C': 2}
    turns = []
    for p, q in zip(s[:-1], s[1:]):
        d = (idx[q] - idx[p]) % 3; turns.append(0 if d == 0 else (1 if d == 1 else 2))   # 0=M, 1=D, 2=I
    turns = np.array(turns, int); nT = len(turns); o = {}
    if nT < 2:
        return dict(sesgo_giro_derecha=None, fuerza_sesgo_giro=None, SAP_esperado_por_sesgo_pct=None,
                    alternancia_sobre_sesgo_pp=None, p_permutacion=None, estrategia='insuficiente (<10 tripletas)')
    pD, pI, pM = [float(np.mean(turns == k)) for k in (1, 2, 0)]
    lr = pD + pI
    o['sesgo_giro_derecha'] = round(pD / lr, 3) if lr else None
    o['fuerza_sesgo_giro'] = round(abs(pD / lr - 0.5) * 2, 3) if lr else None           # 0 = no bias, 1 = always the same turn
    exp_sap = pD**2 + pI**2
    obs = float(np.mean((turns[1:] == turns[:-1]) & (turns[1:] != 0)))
    o['SAP_esperado_por_sesgo_pct'] = round(100*exp_sap, 1)
    o['AAR_esperado_por_sesgo_pct'] = round(100*2*pD*pI, 1)
    o['alternancia_sobre_sesgo_pp'] = round(100*(obs - exp_sap), 1)
    o['IACG'] = iacg(100*obs, 100*exp_sap) if nT - 1 >= A['min_tripletas_estrategia'] else None
    # conditional probability of repeating the previous turn (sequential dependence)
    prevLR = turns[:-1] != 0
    same = (turns[1:] == turns[:-1]) & prevLR
    o['P_repetir_giro'] = round(float(same.sum() / max(prevLR.sum(), 1)), 3)
    # permutation test (one-tailed: more alternation than the bias explains?)
    rng = np.random.default_rng(seed); k = A['n_permutaciones']; cnt = 0
    for _ in range(k):
        t = rng.permutation(turns)
        if np.mean((t[1:] == t[:-1]) & (t[1:] != 0)) >= obs - 1e-12: cnt += 1
    o['p_permutacion'] = round((cnt + 1) / (k + 1), 4)
    # descriptive classification
    ntrip = nT - 1; bias = max(pD, pI) / lr if lr else 0.5; exc = 100*(obs - exp_sap)
    if ntrip < A['min_tripletas_estrategia']:
        est = f'insuficiente (<{A["min_tripletas_estrategia"]} tripletas)'
    elif exc >= A['exceso_memoria_pp']:
        est = 'memoria (alterna por encima de su sesgo de giro)'
    elif exc <= -A['exceso_memoria_pp']:
        est = 'perseverativo / vaivén (alterna menos que su sesgo de giro)'
    elif bias >= A['sesgo_fuerte']:
        est = 'estrategia de giro (la alternancia se explica por el sesgo)'
    else:
        est = 'sin patrón claro (compatible con elección al azar)'
    o['estrategia'] = est
    return o


# ------------------------------------------------------------------------------------------ extended locomotion
def _speed_cm(xy, t, px_cm):
    """Smoothed trajectory (cm), speed (cm/s) and steps (cm), with the same criteria as locomotion()."""
    n = len(t)
    dt = float(np.median(np.diff(t))) if n > 1 else 1 / 30
    x = xy[:, 0].astype(float).copy(); y = xy[:, 1].astype(float).copy()
    ok = np.isfinite(x)
    first = int(np.argmax(ok)); x[:first] = x[first]; y[:first] = y[first]
    k = max(1, int(round(A['smooth_s'] / dt)))
    xs = _smooth(x, k) / px_cm; ys = _smooth(y, k) / px_cm
    step = np.r_[0.0, np.hypot(np.diff(xs), np.diff(ys))]
    step[step > A['max_speed_cm_s'] * dt] = 0.0
    h = max(1, int(round(A['speed_win_s'] / dt / 2)))
    xp = np.pad(xs, h, mode='edge'); yp = np.pad(ys, h, mode='edge')
    speed = np.hypot(xp[2*h:] - xp[:-2*h], yp[2*h:] - yp[:-2*h]) / (2*h*dt)
    return np.column_stack([xs, ys]), speed, step, dt


def extended_locomotion(rr, xy, zone, kp, px_cm, g, t0):
    """Additional measures of locomotion, trajectory shape and posture (body points)
    with the same criteria as the open-field module. kp: body points per frame
    (abril_ymaze.KP_COLS columns), aligned with rr."""
    import abril_cuerpo as CF
    o = {}
    t = rr[:, 1]; n = len(t)
    if n < 10:
        return o, None
    sm, v, step, dt = _speed_cm(xy, t, px_cm)
    pat = CF.path_patterns(sm, v, dt)
    o.update(rectitud=round(pat['rectitud'], 3) if pat['rectitud'] == pat['rectitud'] else None,
             sinuosidad_deg_cm=round(pat['sinuosidad_deg_cm'], 2) if pat['sinuosidad_deg_cm'] == pat['sinuosidad_deg_cm'] else None,
             giros_90_por_m=round(pat['giros_90_por_m'], 2) if pat['giros_90_por_m'] == pat['giros_90_por_m'] else None,
             regresos_n=pat['regresos'], pct_regresos=round(pat['pct_regresos'], 1),
             pct_giros_horario=round(pat['pct_giros_horario'], 1) if pat['pct_giros_horario'] == pat['pct_giros_horario'] else None,
             rotaciones_horario=pat['rotaciones_horario'], rotaciones_antihorario=pat['rotaciones_antihorario'],
             episodios_locomocion=pat['bouts'],
             recorrido_medio_episodio_cm=round(pat['recorrido_medio_episodio_cm'], 1) if pat['recorrido_medio_episodio_cm'] == pat['recorrido_medio_episodio_cm'] else None)
    # distance per minute and habituation index
    T = n * dt; nmin = int(T // 60) + (1 if (T % 60) >= 30 else 0); dmin = []
    for m in range(nmin):
        s_ = slice(int(m * 60 / dt), int(min(T, (m + 1) * 60) / dt))
        dmin.append(float(step[s_].sum()) / 100)
        o[f'dist_min{m + 1}_m'] = round(dmin[-1], 3)
    if len(dmin) >= 2 and dmin[0] > 0:
        o['indice_habituacion'] = round(dmin[-1] / dmin[0], 3)
    # body points
    bp = None
    if kp is not None and len(kp) == n and np.isfinite(kp[:, 0]).any():
        A_ = kp[:, 0:2]; B_ = kp[:, 2:4]; U = kp[:, 4:6].copy(); ts = np.nan_to_num(kp[:, 6]).astype(int)
        good = np.isfinite(A_).all(1) & np.isfinite(B_).all(1) & np.isfinite(rr[:, 2])
        U[~good] = np.nan; ts[~good] = 0
        # speed (cm/s) in x, y
        vel = np.zeros_like(sm); hh = max(1, int(0.15 / dt))
        vel[hh:-hh] = (sm[2*hh:] - sm[:-2*hh]) / (2 * hh * dt)
        state = CF.orient_track(U, ts, vel, np.nan_to_num(kp[:, 10]))
        head = np.where(state[:, None] > 0, A_, B_); base = np.where(state[:, None] > 0, B_, A_)
        tip = kp[:, 7:9].copy(); tail_ok = good & (ts != 0) & (ts == -state); tip[~tail_ok] = np.nan
        head[~good] = np.nan; base[~good] = np.nan
        # nose: tip of the major axis on the head side
        if kp.shape[1] >= 17:
            nose = np.where(state[:, None] > 0, kp[:, 13:15], kp[:, 15:17])
            nose[~good] = np.nan
        else:
            nose = head.copy()
        L = np.linalg.norm(head - base, axis=1) / px_cm
        mov = v > 3
        Lm = float(np.nanmedian(L[mov])) if (mov & np.isfinite(L)).sum() > 20 else float(np.nanmedian(L))
        concord = float(np.mean(ts[ts != 0] == -state[ts != 0])) if (ts != 0).any() else np.nan
        imm = np.zeros(n, bool)
        for a_, b_ in CF._runs(v < A['immob_speed_cm_s']):
            if (b_ - a_) * dt >= A['immob_min_s']:
                imm[a_:b_] = True
        ang = np.degrees(np.arctan2(head[:, 1] - base[:, 1], head[:, 0] - base[:, 0]))
        dang = np.r_[0, np.abs((np.diff(ang) + 180.0) % 360.0 - 180.0)] / dt          # no complex numbers
        scan = CF._drop_short(imm & good & (np.nan_to_num(dang) > 90), max(1, int(0.2 / dt)))
        nscan = len(CF._runs(scan))
        # rearings: shortened body (head–tail base) and reduced silhouette, without moving
        area = kp[:, 12]; aref = float(np.nanmedian(area[mov])) if mov.sum() > 20 else float(np.nanmedian(area))
        lev_p = (np.nan_to_num(L / Lm, nan=1.0) < CF.PB.lev_largo_kp) & (np.nan_to_num(area / aref, nan=1.0) < 0.9) & (v < CF.PB.lev_v_max) & good
        lev = CF._drop_short(CF._merge_short(lev_p, int(CF.PB.union_s / dt)), max(1, int(CF.PB.lev_min_s / dt)))
        est = CF._drop_short(CF._merge_short((np.nan_to_num(L / Lm, nan=1.0) > CF.PB.estir_largo) & (v < A['immob_speed_cm_s']) & good,
                                             int(CF.PB.union_s / dt)), max(1, int(CF.PB.estir_min_s / dt)))
        # peeks: the head passes an arm mouth without the body entering
        c = np.array(g['c']); hw = g['hw']
        Udir = np.array([[np.sin(np.radians(a)), -np.cos(np.radians(a))] for a in g['dirs']])
        hal = (nose - c) @ Udir.T
        b_px = np.sqrt(max(g.get('area_raton_mediana', hw * hw), 1.0))
        mouth = 0.577 * hw + 0.3 * b_px
        pokes = {0: 0, 1: 0, 2: 0}
        for k_ in range(3):
            inside = CF._drop_short((np.nan_to_num(hal[:, k_], nan=-1e9) > mouth) & (zone == -1), max(1, int(0.2 / dt)))
            for a_, b_ in CF._runs(inside):
                nxt = zone[b_:min(n, b_ + int(0.5 / dt))]
                if not (nxt == k_).any():
                    pokes[k_] += 1
        o.update(largo_cuerpo_cm=round(Lm, 2), pct_cola_visible=round(100 * float(tail_ok.mean()), 1),
                 concordancia_cola_cabeza=round(100 * concord, 1) if concord == concord else None,
                 barridos_cabeza_quieto_n=nscan,
                 barridos_cabeza_por_min_quieto=round(nscan / max(1e-6, imm.sum() * dt / 60.0), 2) if imm.any() else None,
                 levantamientos_n=len(CF._runs(lev)), levantamientos_s=round(float(lev.sum() * dt), 1),
                 estiramientos_n=len(CF._runs(est)), estiramientos_s=round(float(est.sum() * dt), 1),
                 asomadas_total=sum(pokes.values()), asomadas_A=pokes[0], asomadas_B=pokes[1], asomadas_C=pokes[2])
        # posture and open-field-like exploratory activity
        dn = np.r_[0.0, np.hypot(*np.diff(nose, axis=0).T)] / px_cm
        dn[~np.isfinite(dn) | (dn > A['max_speed_cm_s'] * dt * 2)] = 0.0
        o.update(distancia_nariz_m=round(float(dn.sum()) / 100, 3),
                 exploracion_nariz_quieto_cm=round(float(dn[imm].sum()), 1),
                 pct_fotogramas_con_puntos=round(100 * float(good.mean()), 1))
        bp = dict(head=head, base=base, center=rr[:, 2:4], tip=tip, tail_ok=tail_ok, largo=L, nose=nose)
    return o, bp
