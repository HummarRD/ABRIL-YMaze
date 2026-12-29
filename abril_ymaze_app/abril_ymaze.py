#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL (Animal Behavior Real-time Intelligent Lab-tracker)
Module: Y-maze — spontaneous alternation
Author: Humberto Martínez-Orozco

Basic use (processes every .mp4 in a folder and its subfolders):
    python abril_ymaze.py "D:\\path\\to\\Y-MAZE" --salida "D:\\path\\results"

Useful options:
    --duracion 240      analyse only the first N seconds after the mouse is released
    --video-qc          also write an accelerated video with the tracking overlaid
    --procesos 4        number of videos processed in parallel
    --solo-nuevos       do not reprocess videos that already have results in the output folder

Method (summary):
  1. Background = per-pixel high percentile of frames sampled across the video (the mouse moves, the maze does not).
  2. Y geometry: a Y template (centre + 3 directions) is fitted automatically to the sawdust in the background.
     Arms: A = top, B = bottom-left, C = bottom-right.
  3. Mouse = largest object darker than the background (> threshold) inside the maze; morphological opening
     removes the tail and sawdust grains. Position = centroid.
  4. Test start = half a second after the experimenter's hand leaves the maze (last frame with a large dark
     object within the first 120 s).
  5. Arm entry: the centroid, projected onto the arm axis, passes the arm mouth (0.577·hw, side of the central
     triangle) by 1.52·b, with b = √(median mouse area in that video). At that moment the whole body except the
     tail is inside the arm (≈ four-paws criterion).
     Exit: the centroid returns to within 0.24·b of the centre along the axis of that same arm; peeking or
     staying at the mouth is not an exit.
     The hysteresis prevents counting "peeks". Re-entries into the same arm do count as entries.
  6. Alternation = consecutive triplet of entries into three different arms (ABC, BCA...).
     % alternation = alternations / (total entries − 2) × 100.
"""
import argparse, glob, json, math, os, re, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed
import numpy as np
import cv2
import abril_analisis as AN

APP_NAME = "ABRIL"
MODULE_NAME = "Laberinto en Y — alternancia espontánea"
VERSION = "1.0.0"
# version of the apparatus-detection algorithm: saved previews stay valid as long as it does not change
VERSION_DETECCION = "1.0.0"
# previews saved by versions from this one onwards are reused (same detection algorithm)
VERSION_DETECCION_MIN = "1.0.0"
LIVE_Q = None          # queue for the real-time view (set by the graphical interface)
# All distances are expressed in multiples of hw = half-width of the sawdust corridor, measured
# in every video, so the criteria hold for any resolution, zoom or camera position.
P = dict(step=2,            # analyse 1 of every N frames (60 fps -> 30 fps)
         thr_frac=0.30,     # mouse threshold = 30% of the median sawdust grey level (min. 25)
         roi_hw=1.6,        # search region per arm (includes walls)
         # Entry/exit as a function of the arm mouth (0.577·hw, Y geometry) and of the mouse size
         # (b = √median mouse area in that video). Calibrated against manual counts: with 1.52·b the whole body
         # except the tail is inside the arm when the entry is recorded (≈ four-paws criterion).
         entry_mouth=0.577, entry_body=1.52, exit_body=0.24,
         min_area_hw2=0.45, hand_area_hw2=5.6, start_search_s=120,
         geom_score_min=0.6, bg_percentile=85,
         raton_max_s=120,   # safety stop: if the mouse does not appear within the first N s of the video, that video is stopped
         margen_fin_s=6,    # extra seconds read after the end of the analysis window
         verificar_aparato=True,   # check for a complete/homogeneous Y and verification with the mouse track
         fuera_max=0.03,           # maximum fraction of mouse detections outside the configured apparatus
         # entry criterion: 'calibrado' (centroid; equivalent to 100 % of the body without the tail inside the arm, the
         # four-paws criterion) or 'cuerpo' (percentage of the body without the tail inside the arm, measured on the silhouette)
         criterio_entrada='calibrado', pct_cuerpo_entrada=100.0, pct_cuerpo_salida=10.0,
         # working resolution: videos whose longer side > lado_max_px are reduced when
         # read. Reference videos (360–480 px) are unchanged; a 1080-px or 4K video is processed 5–30 times faster.
         lado_max_px=640)
HILOS_DEC = 0         # decoding threads per video (0 = OpenCV's choice); limited when measuring in parallel


def factor_trabajo(w, h):
    L = P.get('lado_max_px') or 0
    return min(1.0, float(L) / max(w, h)) if L and max(w, h) > 0 else 1.0


def reducir(im, f):
    """Reduce a frame by factor f (area averaging: no aliasing)."""
    if im is None or f >= 0.999:
        return im
    h, w = im.shape[:2]
    return cv2.resize(im, (max(1, int(round(w * f))), max(1, int(round(h * f)))), interpolation=cv2.INTER_AREA)


def abrir_video(path):
    """VideoCapture with a limited number of decoding threads when several processes read at once (if every
    process uses all cores to decode, the processes get in each other's way and everything slows down)."""
    if HILOS_DEC:
        try:
            cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, int(HILOS_DEC)])
            if cap.isOpened():
                return cap
        except Exception:
            pass
    return cv2.VideoCapture(path)


def tam_trabajo(path):
    """(height, width, factor) of a video's working resolution."""
    c = cv2.VideoCapture(path); w, h = int(c.get(3)), int(c.get(4)); c.release()
    f = factor_trabajo(w, h)
    return int(round(h * f)), int(round(w * f)), f

# ---------------------------------------------------------------- geometry (apparatus pre-detection)
def _soft_otsu(feat, ok):
    t, _ = cv2.threshold(np.clip(feat[ok]*255, 0, 255).astype(np.uint8), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    p = 1 / (1 + np.exp(-(feat - t/255) / 0.03)); p[~ok] = 0
    return cv2.GaussianBlur(p.astype(np.float32), (5, 5), 0)

def sawdust_maps(bg):
    """Candidate 'sawdust' maps. Each one is fitted and the one that draws the best Y is kept:
        yellowness (R−B)/V, yellowness after white balance (white-patch), and light or dark brightness (Otsu).
      This makes the detector tolerate a white or black base, warm/cold light, under/over-exposure and shadows."""
    out = {}
    def yellow(im):
        b, g, r = [im[..., i].astype(float) for i in range(3)]; v = im.max(axis=2).astype(float)
        return (r - b) / (v + 1), v > 40
    y, ok = yellow(bg); out['amarillez'] = _soft_otsu(y, ok)
    wp = np.percentile(bg.reshape(-1, 3), 99, axis=0); bal = np.clip(bg * (wp.mean() / np.maximum(wp, 1)), 0, 255).astype(np.uint8)
    y2, ok2 = yellow(bal); out['amarillez_balanceada'] = _soft_otsu(y2, ok2)
    v = cv2.GaussianBlur(cv2.cvtColor(bg, cv2.COLOR_BGR2GRAY), (0, 0), 1.5).astype(float) / 255
    # normalise slow illumination changes (broad shadows) by dividing by a heavily smoothed background
    lo = cv2.GaussianBlur(v, (0, 0), bg.shape[0] / 6) + 1e-3; vn = np.clip(v / lo / 2, 0, 1)
    allok = np.ones_like(v, bool)
    out['claro'] = _soft_otsu(vn, allok); out['oscuro'] = _soft_otsu(1 - vn, allok)
    return out

def sawdust_prob(bg):
    return sawdust_maps(bg)['amarillez']

def y_polygon_mask(shape, c, dirs, hw, L, center_r=0):
    m = np.zeros(shape, np.uint8); c = np.asarray(c, float)
    Ls = np.broadcast_to(np.asarray(L, float), (len(dirs),))          # common length or one per arm
    for a, L in zip(dirs, Ls):
        t = np.radians(a); u = np.array([np.sin(t), -np.cos(t)]); v = np.array([u[1], -u[0]])
        p = [c + v*hw, c + v*hw + u*L, c - v*hw + u*L, c - v*hw]
        cv2.fillPoly(m, [np.round(p).astype(np.int32)], 1)
    if center_r: cv2.circle(m, (int(c[0]), int(c[1])), int(center_r), 1, -1)
    return m

def _init_from_mask(m):
    ys, xs = np.nonzero(m)
    if len(xs) < 50: return None
    cx, cy = xs.mean(), ys.mean()
    dx, dy = xs - cx, ys - cy; r = np.hypot(dx, dy)
    sel = r > 0.35*np.percentile(r, 95); ang = np.degrees(np.arctan2(dx[sel], -dy[sel])) % 360
    # Y orientation: the angle a0 (0–119°) with most pixels within 10° of a0, a0+120 or a0+240.
    # Equivalent to counting, for the angle modulo 120°, the pixels in the circular window (a0−10°, a0+10°):
    # with the angles sorted, one binary search per a0 suffices (previously: 120 passes over all pixels).
    ms = np.sort(np.mod(ang, 120.0)); ms3 = np.concatenate([ms - 120.0, ms, ms + 120.0])
    aa = np.arange(0, 120, 1.0)
    cnt = np.searchsorted(ms3, aa + 10.0, side='left') - np.searchsorted(ms3, aa - 10.0, side='right')
    a0 = float(aa[np.flatnonzero(cnt == cnt.max())[-1]])          # same tie-break as max((n, a)): the largest angle
    dt = cv2.distanceTransform(m, cv2.DIST_L2, 3)
    return cx, cy, a0, float(np.percentile(dt[dt > 0], 95)), float(np.percentile(r, 99))

def _initial_geometry(p):
    """Initial candidates for the Y fit. Regions touching the image border (table, floor or walls with a tone
    similar to the sawdust) are discarded and the largest remaining regions are tried."""
    m = (p > 0.5).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    k = max(3, int(m.shape[0] / 40)); m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    n, l, st, _ = cv2.connectedComponentsWithStats(m)
    H, W = m.shape; cands = []
    order = sorted(range(1, n), key=lambda i: -st[i, 4])
    inner = [i for i in order if st[i, 0] > 1 and st[i, 1] > 1 and st[i, 0] + st[i, 2] < W - 1 and st[i, 1] + st[i, 3] < H - 1
             and st[i, 4] > 0.005*H*W]
    for i in inner[:3] + order[:1]:
        c = _init_from_mask((l == i).astype(np.uint8))
        if c: cands.append(c)
    if not cands:
        c = _init_from_mask(m)
        if c: cands.append(c)
    return cands

def _rect_sums(ii, P, H, W, dy0, dy1, dx0, dx1):
    """Sum of the map over the rectangle [dy0, dy1] × [dx0, dx1] (integer offsets, inclusive) around each pixel,
    using the integral image ii of the image padded with P zero pixels on each side."""
    y0, y1 = P + dy0, P + dy1 + 1; x0, x1 = P + dx0, P + dx1 + 1
    return (ii[y1:y1+H, x1:x1+W] - ii[y0:y0+H, x1:x1+W] - ii[y1:y1+H, x0:x0+W] + ii[y0:y0+H, x0:x0+W])

def _arm_response(ps, theta, hw, Lk):
    """Response of an arm strip oriented at theta (degrees, 0 = up, clockwise) with its origin at each pixel:
    mean of the map inside the strip (width 2·hw, from 0.8·hw to Lk) minus that of its flanks."""
    H, W = ps.shape; c = (W / 2.0, H / 2.0)
    M = cv2.getRotationMatrix2D(c, theta, 1.0)            # rotate the image so that the arm points up
    rot = cv2.warpAffine(ps, M, (W, H), flags=cv2.INTER_LINEAR, borderValue=0)
    P = int(np.ceil(Lk + 3*hw)) + 2
    ii = cv2.integral(cv2.copyMakeBorder(rot, P, P, P, P, cv2.BORDER_CONSTANT, value=0), sdepth=cv2.CV_64F)
    h = int(round(hw)); L0 = int(round(0.8*hw)); L1 = int(round(Lk)); f0 = int(round(1.4*hw)); f1 = int(round(2.4*hw))
    pos = _rect_sums(ii, P, H, W, -L1, -L0, -h, h) / ((L1 - L0 + 1) * (2*h + 1))
    a0 = int(round(1.8*hw)); nf = (L1 - a0 + 1) * (f1 - f0 + 1) * 2
    neg = (_rect_sums(ii, P, H, W, -L1, -a0, -f1, -f0) + _rect_sums(ii, P, H, W, -L1, -a0, f0, f1)) / max(1, nf)
    r = (pos - neg).astype(np.float32)
    return cv2.warpAffine(r, M, (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderValue=-1)

def _global_inits(p, W, n_out=4):
    """Global search for the Y (independent of connected regions): for each arm width and orientation the map is
    correlated with three strips at 120° and the points where all three agree are found.
    Works even if the arms leave the frame or the background (wood) has a tone similar to the sawdust."""
    s = 90 / W; ps = cv2.resize(p.astype(np.float32), None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    Hs, Ws = ps.shape; res = []
    for hw in (1.7, 2.3, 3.0, 3.8, 4.7, 5.8):
        Lk = 4.5*hw; resp = {}
        for th in range(0, 360, 3):
            resp[th] = _arm_response(ps, th, hw, Lk)
        for a0 in range(0, 120, 3):
            r3 = [resp[a0], resp[a0 + 120], resp[a0 + 240]]
            tot = (r3[0] + r3[1] + r3[2]) / 3 * 0.5 + np.minimum(np.minimum(r3[0], r3[1]), r3[2]) * 0.5
            m = int(0.10*Ws); tot[:m] = tot[-m:] = -9; tot[:, :m] = tot[:, -m:] = -9   # centre inside the frame
            iy, ix = np.unravel_index(int(np.argmax(tot)), tot.shape)
            res.append((float(tot[iy, ix]), ix, iy, a0, hw))
    res.sort(key=lambda r: -r[0]); out = []
    for sc, ix, iy, a0, hw in res:
        if any(np.hypot(ix - o[1], iy - o[2]) < 2*hw and abs(((a0 - o[3] + 60) % 120) - 60) < 10 for o in out): continue
        out.append((sc, ix, iy, a0, hw))
        if len(out) >= n_out: break
    return [(ix/s, iy/s, float(a0), hw/s, 9*hw/s) for sc, ix, iy, a0, hw in out]

def _plausible(x, H, W):
    """Penalty for geometries impossible for a Y-maze (arms too short/wide, centre outside)."""
    hw, L = x[3], x[4]; pen = 0.0
    if not (6.5 <= L / max(hw, 1e-3) <= 16): pen += 0.5
    if not (0.12*W < x[0] < 0.88*W and 0.12*H < x[1] < 0.88*H): pen += 0.5
    if not (0.015*W < hw < 0.10*W): pen += 0.5
    return pen

def _fit_on_map(p, W, fix=None):
    s = 160 / W; ps = cv2.resize(p, None, fx=s, fy=s, interpolation=cv2.INTER_AREA); Hs, Ws = ps.shape
    def raw(x):
        if x[3] < 2 or x[4] < 4*x[3]: return -9
        d = (x[2], x[2]+120, x[2]+240)
        inn = y_polygon_mask(ps.shape, x[:2], d, x[3], x[4])
        out = y_polygon_mask(ps.shape, x[:2], d, x[3]*1.5+3, x[4]+x[3]*0.5+3) - inn
        return ps[inn > 0].mean() - ps[out > 0].mean() if inn.any() and out.any() else -9
    def score(x): return raw(x) - _plausible(x, Hs, Ws)
    try: cands = _initial_geometry(p)
    except Exception: cands = []
    try: cands = cands + _global_inits(p, W)
    except Exception: pass
    if not cands: return None
    best = None
    for cx, cy, a0, hw, L in cands:
        if fix: hw, L = fix
        x = np.array([cx*s, cy*s, a0, hw*s, L*s]); sc = score(x); steps = np.array([2, 2, 3, 1, 4.0])
        free = range(3) if fix else range(5)
        for _ in range(6):
            improved = True
            while improved:
                improved = False
                for i in free:
                    for sg in (1, -1):
                        y = x.copy(); y[i] += sg*steps[i]; v = score(y)
                        if v > sc: x, sc, improved = y, v, True
            steps /= 2
        if best is None or sc > best[1]: best = (x, sc)
    if best is None: return None
    x, sc = best
    return x/np.array([s, s, 1, s, s]), sc

def arm_lengths(g):
    """Length (sawdust extent) of each arm A, B, C; if not measured per arm, the common length."""
    return np.asarray(g.get('Ls') or [g['L']]*3, float)

def roi_lengths(g):
    """Length of the tracking zone of each arm: 1.05 × sawdust extent, or more if the verification with the
    mouse itself found that the animal reaches further."""
    return np.maximum(arm_lengths(g)*1.05, np.asarray(g.get('roi_L') or [0, 0, 0], float))

def arm_extents(p, g):
    """Sawdust extent of each arm separately: profile along the axis (strip − flanks) and last stretch with
    sawdust, tolerating short gaps (light reflections, displaced sawdust) of up to 3·hw."""
    H, W = p.shape; c = np.array(g['c'], float); hw = g['hw']; out = []
    for a in g['dirs']:
        t = np.radians(a); u = np.array([np.sin(t), -np.cos(t)]); v = np.array([u[1], -u[0]])
        ds = np.arange(int(1.5*hw), int(2.2*g['L'])); prof = []
        for d in ds:
            q = c + u*d; vin = []; vout = []
            for w in np.linspace(-0.7, 0.7, 5)*hw:
                x, y = q + v*w
                if 0 <= x < W and 0 <= y < H: vin.append(p[int(y), int(x)])
            for w in (-2.2, -1.8, 1.8, 2.2):
                x, y = q + v*w*hw
                if 0 <= x < W and 0 <= y < H: vout.append(p[int(y), int(x)])
            prof.append(np.mean(vin) - (np.mean(vout) if vout else 0) if len(vin) >= 3 else np.nan)
        prof = np.array(prof, float)
        k = max(1, int(hw/2)); sm = np.convolve(np.nan_to_num(prof, nan=-1), np.ones(k)/k, mode='same')
        prox = sm[(ds <= g['L']) & np.isfinite(prof)]
        ref = float(np.median(prox)) if len(prox) else 0.5
        good = sm > max(0.2, 0.5*ref); last = None; gap = 0
        for i, gd in enumerate(good):
            if gd: last = i; gap = 0
            else:
                gap += 1
                if last is not None and gap > 2.5*hw: break
            if np.isnan(prof[i]): break                                   # leaves the frame
        L = float(ds[last]) if last is not None else g['L']
        out.append(L)
    return out

def geometry_check(bg, g, maps=None):
    """Quality control of the detected apparatus: was a complete, homogeneous Y recovered?
    For each arm it measures (on the sawdust map used in the fit) the strip/flank contrast, the real width
    (cross profile at half height) and the visible length inside the frame. Returns (ok, problems, measures)."""
    p = (maps or sawdust_maps(bg))[g.get('mapa', 'amarillez')]
    H, W = p.shape; c = np.array(g['c'], float); hw = g['hw']; Ls = arm_lengths(g)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); probs = []; med = dict(contraste=[], ancho=[], visible=[], cortado=[])
    for k, a in enumerate(g['dirs']):
        L = Ls[k]
        t = np.radians(a); u = np.array([np.sin(t), -np.cos(t)])
        along = (xx - c[0])*u[0] + (yy - c[1])*u[1]; perp = (xx - c[0])*u[1] - (yy - c[1])*u[0]
        rng = (along > 1.2*hw) & (along < L)
        band = rng & (np.abs(perp) <= hw); fl = rng & (np.abs(perp) >= 1.5*hw) & (np.abs(perp) <= 2.5*hw)
        con = float(p[band].mean() - p[fl].mean()) if band.sum() > 20 and fl.sum() > 20 else 0.0
        # cross profile: width at half height between the sawdust and the flanks
        bins = np.arange(-3*hw, 3*hw + 1e-6, max(1.0, hw/8)); idx = np.digitize(perp[rng], bins)
        pr_ = p[rng]
        def _width(stat):
            prof = np.array([stat(pr_[idx == i]) if (idx == i).sum() > 3 else np.nan for i in range(1, len(bins))])
            ctr = (bins[:-1] + bins[1:]) / 2; ok = np.isfinite(prof)
            if ok.sum() <= 6: return 0.0
            lo = np.nanpercentile(prof, 10); hi = np.nanmax(prof[np.abs(ctr) < hw]) if (np.abs(ctr) < hw).any() else np.nanmax(prof)
            inside = ok & (prof >= lo + 0.5*(hi - lo)); cen = np.nonzero(inside & (np.abs(ctr) < hw))[0]
            if not len(cen): return 0.0
            i0 = i1 = cen[len(cen)//2]
            while i0 > 0 and inside[i0-1]: i0 -= 1
            while i1 < len(inside)-1 and inside[i1+1]: i1 += 1
            return float(ctr[i1] - ctr[i0] + (bins[1]-bins[0]))
        # two width measurements: 75th percentile along the arm (bright reflections or light sawdust patches do not
        # reduce it) and mean (loose sawdust next to the arm does not increase it); the check uses the more favourable of each
        width = _width(lambda v: np.percentile(v, 75)); width_m = _width(np.mean)
        med.setdefault('ancho_media', []).append(round(width_m, 1))
        # visible arm length inside the frame and whether the arm end leaves the frame
        d = np.arange(0, 1.3*L, 1.0); px = c[0] + u[0]*d; py = c[1] + u[1]*d
        inside_f = (px >= 1) & (px < W-1) & (py >= 1) & (py < H-1)
        vis = float(d[inside_f].max()) if inside_f.any() else 0.0
        med['contraste'].append(round(con, 3)); med['ancho'].append(round(width, 1))
        med['visible'].append(round(min(vis, L), 1)); med['cortado'].append(bool(vis < 1.05*L))
        if con < 0.18: probs.append(f"brazo {'ABC'[k]} poco definido (contraste {con:.2f})")
        nxt = (along > L + 0.3*hw) & (along < L + 2.3*hw) & (np.abs(perp) <= 0.8*hw)
        nfl = (along > L + 0.3*hw) & (along < L + 2.3*hw) & (np.abs(perp) >= 1.5*hw) & (np.abs(perp) <= 2.5*hw)
        if vis > L + 2.3*hw and nxt.sum() > 20 and nfl.sum() > 20 and con > 0:
            cont = float(p[nxt].mean() - p[nfl].mean())
            if cont > 0.75*con: probs.append(f"el aserrín del brazo {'ABC'[k]} continúa más allá del largo detectado")
        if min(vis, L) < 3*hw: probs.append(f"brazo {'ABC'[k]} casi fuera del cuadro")
    ws = [w for w in med['ancho'] if w > 0]
    if len(ws) < 3: probs.append('no se pudo medir el ancho de los tres brazos')
    else:
        wm = [w for w in med.get('ancho_media', []) if w > 0] or ws
        if min(max(ws), max(wm)) / min(ws) > 1.60: probs.append(f"brazos de ancho desigual ({', '.join(f'{w:.0f}' for w in ws)} px)")
        if not (0.65 <= np.median(ws) / (2*hw) <= 1.45): probs.append(f"ancho de los brazos no coincide con la Y ajustada ({np.median(ws):.0f} vs {2*hw:.0f} px)")
    if g['score'] < 0.40: probs.append(f"ajuste de la Y bajo ({g['score']:.2f})")
    return (len(probs) == 0), probs, med

def fit_geometry(bg, fix=None, maps=None):
    """Maze pre-detection: centre, angles, half-width (hw) and length (L) of the arms.
    Estimated in every video (independent of resolution, camera position, base colour and light)."""
    # The yellowness map is the main one (the most accurate for the corridor width). The alternatives are only
    # used if the main one fails (score < 0.7) and one of them clearly beats it.
    maps = maps or sawdust_maps(bg); fits = {}
    r = _fit_on_map(maps['amarillez'], bg.shape[1], fix)
    if r: fits['amarillez'] = r
    if not r or r[1] < 0.7:
        # the alternative maps can only win if yellowness fails: only then are they fitted
        for name, p in maps.items():
            if name == 'amarillez': continue
            r = _fit_on_map(p, bg.shape[1], fix)
            if r: fits[name] = r
    name = 'amarillez'
    if 'amarillez' not in fits or fits['amarillez'][1] < 0.7:
        alt = max(fits, key=lambda k: fits[k][1])
        if 'amarillez' not in fits or fits[alt][1] > fits['amarillez'][1] + 0.05: name = alt
    x, sc = fits[name]
    dirs = sorted([(x[2] + 120*k) % 360 for k in range(3)])
    # A = the arm whose angle falls in the sector [−90°, +30°) relative to "up" (exactly one of the three):
    # in a normal Y it is the top one; in an inverted Y it is the top-left one. B and C follow counter-clockwise.
    i0 = int(np.argmin([((d + 90) % 360) for d in dirs]))
    dirs = [dirs[(i0-k) % 3] for k in range(3)]
    g = dict(c=[float(x[0]), float(x[1])], dirs=[float(d) for d in dirs],
             hw=float(x[3]), L=float(x[4]), score=float(sc), mapa=name)
    try:
        Ls = arm_extents(maps[name], g)
        # no arm can be shorter than the common fit (the fit already tested that length) nor absurdly long
        g['Ls'] = [float(min(max(l, g['L']), 1.6*g['L'])) for l in Ls]
    except Exception: pass
    return g

# ---------------------------------------------------------------- tracking
def _clean_background(fr):
    """Mouse-free background from a set of frames (high percentile + filling in an immobile animal)."""
    bg = np.percentile(fr, P['bg_percentile'], axis=0).astype(np.uint8)
    try:
        g = cv2.cvtColor(bg, cv2.COLOR_BGR2GRAY).astype(np.float32)
        hi = fr.max(axis=0); ghi = cv2.cvtColor(hi, cv2.COLOR_BGR2GRAY).astype(np.float32)
        diff = cv2.GaussianBlur(ghi - g, (5, 5), 0)
        m = (diff > max(30.0, 0.3*float(np.median(ghi)))).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        nn, l, st, _ = cv2.connectedComponentsWithStats(m)
        A = bg.shape[0]*bg.shape[1]
        for j in range(1, nn):
            if 0.0005*A < st[j, 4] < 0.02*A:                  # mouse-sized, not a large region (shadows, light)
                reg = cv2.dilate((l == j).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
                bright = fr[:, reg].astype(np.float32).mean(axis=1).mean(axis=1)
                good = bright >= np.percentile(bright, 90) - 5          # samples in which the zone was empty
                bg[reg] = np.median(fr[good][:, reg], axis=0).astype(np.uint8)
    except Exception:
        pass
    return bg

def cuadros_clave(path, n=None, k=None):
    """Fast sampling for the background: decodes only the video's key frames with PyAV, without decoding the
    others (≈ 20 times faster than reading the whole video). Returns (indices, BGR frames) within the first n
    frames, or None if PyAV is not installed or the video has very few key frames (OpenCV reading is then used)."""
    try:
        import av
    except Exception:
        return None
    try:
        c = av.open(path)
        st = c.streams.video[0]; st.codec_context.skip_frame = "NONKEY"; st.thread_type = "AUTO"
        if HILOS_DEC:
            st.codec_context.thread_count = int(HILOS_DEC)
        fps = float(st.average_rate or st.guessed_rate or 30)
        idx, fr = [], []
        for f in c.decode(st):
            i = int(round((f.time or 0.0) * fps))
            if n is not None and i > n:
                break
            im = f.to_ndarray(format='bgr24')
            idx.append(i); fr.append(reducir(im, factor_trabajo(im.shape[1], im.shape[0])))
        c.close()
    except Exception:
        return None
    if len(fr) < 24:
        return None
    if k and len(fr) > k:
        sel = np.unique(np.linspace(0, len(fr) - 1, k).astype(int))
        idx = [idx[j] for j in sel]; fr = [fr[j] for j in sel]
    return idx, fr


def background_segments(cap, n, fps=30, k=None, path=None):
    """Background(s) of the apparatus. The whole video is sampled (including the seconds before the mouse is placed)
    and abrupt illumination changes are detected (sunlight, curtains, lamps, camera readjustment). If there are any,
    one background is computed for each illumination segment.
    Returns [(start_frame, end_frame, background)], [change times in s]."""
    dur = n / max(fps, 1); k = k or int(min(120, max(60, dur / 2)))
    want = set(np.linspace(0, n-1, k).astype(int).tolist()); fr = []; keep = []; last = max(want)
    rap = cuadros_clave(path, n, 2 * k) if path else None
    if rap is not None:                                 # key frames only: the whole video is not decoded
        keep, fr = list(rap[0]), list(rap[1]); last = -1
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0); i = 0
    while i <= last and cap.grab():                     # sequential reading (faster than seeking in the video)
        if i in want:
            ok, x = cap.retrieve()
            if ok: fr.append(reducir(x, factor_trabajo(x.shape[1], x.shape[0]))); keep.append(i)
        i += 1
    if len(fr) < 10:                                   # fallback if the file's frame count is wrong
        for j in sorted(want):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(j)); ok, x = cap.read()
            if ok: fr.append(reducir(x, factor_trabajo(x.shape[1], x.shape[0]))); keep.append(j)
    fr = np.array(fr); idx = np.array(keep)
    small = np.array([cv2.GaussianBlur(cv2.resize(cv2.cvtColor(x, cv2.COLOR_BGR2GRAY), (32, 32), interpolation=cv2.INTER_AREA),
                                       (3, 3), 0).astype(np.float32) for x in fr])
    w = 4; D = np.zeros(len(fr))
    for i in range(w, len(fr) - w + 1):
        D[i] = np.abs(np.median(small[i-w:i], axis=0) - np.median(small[i:i+w], axis=0)).mean()
    base = np.median(D[w:len(fr)-w+1]) if len(fr) > 2*w else 0
    cps = []
    for i in np.argsort(-D):
        if D[i] < max(6.0, 5*base): break
        if all(abs(i - c) >= 2*w for c in cps) and w <= i <= len(fr) - w: cps.append(int(i))
    cps = sorted(cps)
    bounds = [0] + cps + [len(fr)]; segs = []
    for s0, s1 in zip(bounds[:-1], bounds[1:]):
        f0 = 0 if s0 == 0 else int((idx[s0-1] + idx[s0]) // 2)
        f1 = n if s1 == len(fr) else int((idx[s1-1] + idx[s1]) // 2)
        segs.append((f0, f1, _clean_background(fr[s0:s1])))
    return segs, [round(segs[j][0] / fps, 1) for j in range(1, len(segs))]

def background(cap, n, k=40, a=0, fps=None, quick=True, path=None):
    """Fast background (per-folder pre-detection and preview): k frames from the whole video.
    With quick=False it uses the segmentation by illumination segments (longest segment)."""
    if not quick:
        fps = fps or cap.get(cv2.CAP_PROP_FPS) or 30
        segs, _ = background_segments(cap, n, fps, path=path)
        return max(segs, key=lambda s: s[1] - s[0])[2]
    rap = cuadros_clave(path, n, k) if path else None
    if rap is not None:
        return _clean_background(np.array(rap[1]))
    fr = []
    for i in np.linspace(0, n-1, k).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i)); ok, x = cap.read()
        if ok: fr.append(reducir(x, factor_trabajo(x.shape[1], x.shape[0])))
    return _clean_background(np.array(fr))

class VideoAbortado(Exception):
    """Stops the analysis of a video (e.g. mouse not detected in time)."""
    pass

class LiveView:
    """Real-time view: while a video is processed, sends annotated frames to the interface (apparatus,
    trajectory, current zone, preliminary entry and alternation counts) ~8 times per second.
    The live count uses the same criteria as the final analysis, estimated on the fly;
    the definitive result is the one written to the Excel/PDF."""
    def __init__(self, q, path, g, fps, dur):
        self.q, self.g, self.fps, self.dur = q, dict(g), fps, dur
        self.name = os.path.splitext(os.path.basename(path))[0]; self.id = path
        self.every = max(1, int(round(fps / P['step'] / 8)))
        self.k = 0; self.hand_last = None; self.t0 = None; self.areas = []
        self.g['area_raton_mediana'] = (1.3*g['hw'])**2
        self.state = -1; self.seq = ''; self.trail = []; self.hand_thr = P['hand_area_hw2']*g['hw']**2
        c = np.array(g['c']); self.c = c
        self.U = np.array([[np.sin(np.radians(a)), -np.cos(np.radians(a))] for a in g['dirs']])

    def _reset(self):
        self.t0 = None; self.state = -1; self.seq = ''; self.trail = []

    def _puntos(self, kp):
        """Nose, head, centre, tail base and tail tip for the live view: the head is the end opposite the visible
        tail or, without a tail, the end closest to the previous head (the final orientation is computed at the end)."""
        if kp is None or not np.isfinite(kp[0]):
            return None
        A_, B_ = np.array(kp[0:2]), np.array(kp[2:4]); ts = kp[6]
        if ts == 1: headA = False
        elif ts == -1: headA = True
        elif getattr(self, '_head', None) is not None:
            headA = np.hypot(*(A_ - self._head)) <= np.hypot(*(B_ - self._head))
        else:
            headA = True
        head, base = (A_, B_) if headA else (B_, A_)
        nose = np.array(kp[13:15]) if headA else np.array(kp[15:17])
        tip = np.array(kp[7:9]) if np.isfinite(kp[7]) and ts == (-1 if headA else 1) else None
        self._head = head
        return [nose, head, (A_ + B_) / 2, base, tip]

    def update(self, f, t, x, y, a, changed, n_frames_total, i, kp=None, parte=None, t_ini=None, ini=0, n_tot=None):
        pts = self._puntos(kp) if kp is not None else None
        par = getattr(self, 'n_partes', 1) > 1           # segment of a video measured in parallel: no live count
        if changed > self.hand_thr and t < P['start_search_s']:
            self.hand_last = t; self._reset()
        ok = np.isfinite(x)
        if self.t0 is None and ok and (self.hand_last is None or t - self.hand_last >= 0.5):
            self.t0 = t
        in_win = self.t0 is not None and (not self.dur or t <= self.t0 + self.dur)
        if ok and len(self.areas) >= 30 and a > 3.5*self.g['area_raton_mediana']:
            ok = False                                   # object much larger than the mouse (hand, shadow): ignored
        if ok:
            self.areas.append(a)                         # running median of the mouse area (as in the final analysis)
            if len(self.areas) % 15 == 0 or len(self.areas) < 30:
                self.g['area_raton_mediana'] = float(np.median(self.areas))
        if ok and in_win:
            ent, ext = entry_exit(self.g)
            al = (np.array([x, y]) - self.c) @ self.U.T; arm = int(np.argmax(al)); along = al[arm]
            if self.state == -1:
                if along > ent: self.state = arm; self.seq += 'ABC'[arm]
            else:
                if al[self.state] < ext: self.state = -1
                if arm != self.state and along > ent: self.state = arm; self.seq += 'ABC'[arm]
            self.trail.append((int(x), int(y))); self.trail = self.trail[-90:]
        self.k += 1
        if self.k % self.every: return
        im = f.copy(); draw_maze(im, self.g, 1.0)
        for p, q in zip(self.trail[:-1], self.trail[1:]): cv2.line(im, p, q, (255, 90, 0), 1, cv2.LINE_AA)
        if ok:
            col = ARM_COL[self.state] if self.state >= 0 else (0, 0, 0)
            if pts is not None:
                q = [None if p is None or not np.isfinite(p).all() else tuple(np.int32(p)) for p in pts]
                for a_, b_ in ((0, 1), (1, 2), (2, 3), (3, 4)):
                    if q[a_] is not None and q[b_] is not None:
                        cv2.line(im, q[a_], q[b_], (255, 255, 255), 1, cv2.LINE_AA)
                for p, cc in zip(q, BP_COL):
                    if p is not None:
                        cv2.circle(im, p, 3, cc, -1, cv2.LINE_AA)
            else:
                cv2.circle(im, (int(x), int(y)), max(5, int(self.g['hw']*0.45)), col, 2, cv2.LINE_AA)
        n = len(self.seq); alt = sum(1 for j in range(n-2) if len(set(self.seq[j:j+3])) == 3)
        W = im.shape[1]; H = im.shape[0]; s = 400 / max(W, H); im = cv2.resize(im, None, fx=s, fy=s)
        H2, W2 = im.shape[:2]; cv2.rectangle(im, (0, H2-44), (W2, H2), (255, 255, 255), -1)
        vel = (t - ini / self.fps) / max(1e-3, time.time() - t_ini) if t_ini else None
        if par:
            l1 = f"tramo {parte[1] + 1}/{self.n_partes}  t={t:6.1f}s" + (f"  x{vel:.1f} tiempo real" if vel else '')
        elif self.t0 is None: l1 = f"t={t:6.1f}s  esperando inicio (mano)" + (f"  x{vel:.1f}" if vel else '')
        else:
            tt = t - self.t0; l1 = f"prueba {tt:5.1f}s  entradas={n}  alt={100*alt/(n-2):.1f}%" if n > 2 else f"prueba {tt:5.1f}s  entradas={n}"
            if self.dur and tt > self.dur: l1 += "  (fin de ventana)"
            if vel: l1 += f"  x{vel:.1f}"
        if True:
            if kp is not None and np.isfinite(kp[-1]):
                fr = np.array(kp[-3:]); k_ = int(np.argmax(fr))
                tb = f"cuerpo en {'ABC'[k_]}: {100*fr[k_]:.0f}%" if fr[k_] > 0.02 else "cuerpo en el centro"
                cv2.rectangle(im, (0, 0), (8 + 8*len(tb), 20), (255, 255, 255), -1)
                cv2.putText(im, tb, (5, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45, ARM_COL[k_] if fr[k_] > 0.02 else (0, 0, 0), 1, cv2.LINE_AA)
        cv2.putText(im, l1, (6, H2-26), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
        l2 = ("medicion en paralelo: entradas y alternancia al final" if par else self.seq[-34:])
        cv2.putText(im, l2, (6, H2-8), cv2.FONT_HERSHEY_SIMPLEX, 0.42 if par else 0.45, (0, 0, 180), 1, cv2.LINE_AA)
        ok2, buf = cv2.imencode('.jpg', im, [cv2.IMWRITE_JPEG_QUALITY, 75])
        prog = (i - ini) / max(1, n_frames_total - ini) if par else i / max(1, n_tot or n_frames_total)
        if ok2: self.send(('frame', self.id, self.name, buf.tobytes(), prog, parte if par else None))

    def send(self, msg):
        try: self.q.put_nowait(msg)
        except Exception: pass

# body points (nose, head, centre, tail base and tail tip): functions in abril_cuerpo.
# fA, fB, fC: fraction of the body (silhouette WITHOUT the tail) inside each arm, i.e. beyond the side of the
# central triangle (arm mouth, at hw·tan30° = 0.577·hw from the centre along the arm axis).
KP_COLS = ['ax', 'ay', 'bx', 'by', 'ux', 'uy', 'tside', 'ttx', 'tty', 'tlen', 'taper', 'maj', 'area',
           'atx', 'aty', 'btx', 'bty', 'fA', 'fB', 'fC']
KP_NAN = tuple([np.nan] * len(KP_COLS))


def arm_axes(g):
    return np.array([[np.sin(np.radians(a)), -np.cos(np.radians(a))] for a in g['dirs']])


def body_in_arms(xs, ys, c, U, mouth):
    """Fraction of the body pixels inside each arm (A, B, C). A pixel is in arm k if its projection onto
    the axis of k exceeds the arm mouth (side of the central triangle) and k is the nearest arm."""
    if len(xs) == 0:
        return (np.nan, np.nan, np.nan)
    al = np.column_stack([xs - c[0], ys - c[1]]) @ U.T
    arm = np.argmax(al, axis=1); inside = al[np.arange(len(al)), arm] > mouth
    return tuple(float(np.mean(inside & (arm == k))) for k in range(3))


def _kp_row(gr, bgg, lab, k, stk, roi, hw, geo=None, roi_dil=None):
    """Body points of component k in the crop around the mouse and fraction of the body in each arm."""
    try:
        import abril_cuerpo as CF
        H, W = gr.shape
        pad = int(2.5 * hw)
        x0, y0 = max(0, stk[0] - pad), max(0, stk[1] - pad)
        x1, y1 = min(W, stk[0] + stk[2] + pad), min(H, stk[1] + stk[3] + pad)
        body = lab[y0:y1, x0:x1] == k
        ys, xs = np.nonzero(body)
        fr = body_in_arms(xs + x0, ys + y0, *geo) if geo is not None else (np.nan,) * 3
        Rc = gr[y0:y1, x0:x1] / np.maximum(bgg[y0:y1, x0:x1], 1.0)
        rr = (roi_dil if roi_dil is not None else cv2.dilate(roi, np.ones((int(hw), int(hw)), np.uint8)))[y0:y1, x0:x1] > 0
        kp = CF.keypoints(Rc.astype(np.float32), body, rr)
        if kp is None:
            return KP_NAN[:-3] + fr
        cov = np.cov(np.vstack([xs, ys]))
        maj = 4 * np.sqrt(max(np.linalg.eigvalsh(cov).max(), 0))
        tip = kp['tail_tip']
        # ends of the major axis: the nose is the end on the side chosen as head
        u = kp['u']; c0 = kp['center']
        pr = (xs - c0[0]) * u[0] + (ys - c0[1]) * u[1]
        qa, qb = CF.cuantiles(pr, (0.985, 0.015))
        return (kp['capA'][0] + x0, kp['capA'][1] + y0, kp['capB'][0] + x0, kp['capB'][1] + y0, u[0], u[1],
                kp['tail_side'], (tip[0] + x0) if tip is not None else np.nan, (tip[1] + y0) if tip is not None else np.nan,
                kp['tail_len'], kp['taper'], maj, float(body.sum()),
                xs[pr >= qa].mean() + x0, ys[pr >= qa].mean() + y0, xs[pr <= qb].mean() + x0, ys[pr <= qb].mean() + y0) + fr
    except Exception:
        return KP_NAN


NUCLEOS = 0           # cores assigned to this video (set by run_batch)
PARTES = 1            # parallel segments for ONE video (assigned by run_batch according to the available cores)
_EN_TRAMO = False     # True in the processes that measure a segment
_POOL_TRAMOS = None   # segment processes (created once per video process and reused)


def _pool_tramos(n):
    global _POOL_TRAMOS
    if _POOL_TRAMOS is None or getattr(_POOL_TRAMOS, '_n', 0) != n:
        import multiprocessing as mp
        try:
            if _POOL_TRAMOS is not None:
                _POOL_TRAMOS.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        _POOL_TRAMOS = ProcessPoolExecutor(n, mp_context=mp.get_context('spawn'))
        _POOL_TRAMOS._n = n
    return _POOL_TRAMOS


def _cerrar_pool_tramos():
    global _POOL_TRAMOS
    if _POOL_TRAMOS is not None:
        try:
            _POOL_TRAMOS.shutdown(wait=True)
        except Exception:
            pass
        _POOL_TRAMOS = None


def _preparar(bg_segs, g):
    """Masks, crops and backgrounds of each illumination segment, to measure the mouse frame by frame."""
    segs = bg_segs
    bg = max(segs, key=lambda s: s[1] - s[0])[2]
    hw = g['hw']; H, W = bg.shape[:2]
    bm = max(2, int(0.02*min(H, W))); frame_in = np.zeros((H, W), np.uint8); frame_in[bm:H-bm, bm:W-bm] = 1
    saw = y_polygon_mask(bg.shape[:2], g['c'], g['dirs'], hw*0.8, arm_lengths(g)*0.95)
    saw_pts = np.nonzero(saw)
    if len(saw_pts[0]) > 4000:                        # subsample so that the median is fast
        ii = np.linspace(0, len(saw_pts[0])-1, 4000).astype(int); saw_pts = (saw_pts[0][ii], saw_pts[1][ii])
    S = []
    for f0, f1, b in segs:
        bgg = cv2.GaussianBlur(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), (5, 5), 0).astype(np.float32)
        gs = float(np.median(bgg[saw_pts])); S.append((f0, f1, bgg, gs, max(25.0, P['thr_frac']*gs)))
    roi = y_polygon_mask(bg.shape[:2], g['c'], g['dirs'], hw*P['roi_hw'], roi_lengths(g), hw*P['roi_hw']*1.6)
    big = cv2.dilate(roi, np.ones((int(hw), int(hw)), np.uint8))          # zone for detecting the hand
    ys_, xs_ = np.nonzero(big)
    Y0, Y1 = max(0, int(ys_.min()) - 2), min(H, int(ys_.max()) + 3); X0, X1 = max(0, int(xs_.min()) - 2), min(W, int(xs_.max()) + 3)
    return dict(S=S, frame_in=frame_in, saw_pts=saw_pts, roi=roi, big=big, crop=(Y0, Y1, X0, X1), hw=hw, H=H, W=W)


def _medir_tramo(path, a, b, prep, g, fps, lv=None, parte=None, n_tot=None):
    """Measures the mouse in frames [a, b) of the video (centroid, area, hand, body points and apparatus check).
    Each frame is measured independently, so several segments of the same video can be measured in parallel."""
    S, frame_in, saw_pts, roi, big = prep['S'], prep['frame_in'], prep['saw_pts'], prep['roi'], prep['big']
    hw = prep['hw']; Y0, Y1, X0, X1 = prep['crop']
    ks = max(3, int(round(hw/3.3)) | 1); kern = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ks, ks))
    min_area = P['min_area_hw2']*hw*hw; hand_thr = P['hand_area_hw2']*hw*hw; max_area = 4.5*hw*hw
    roi_c, big_c = roi[Y0:Y1, X0:X1], big[Y0:Y1, X0:X1]
    roi_dil_c = cv2.dilate(roi_c, np.ones((int(hw), int(hw)), np.uint8))
    saw_c = (saw_pts[0] - Y0, saw_pts[1] - X0)
    Sc = [(f0, f1, bgg[Y0:Y1, X0:X1], gs, thr) for f0, f1, bgg, gs, thr in S]
    off = np.array([X0, Y0], float)
    KP_XY = [0, 2, 7, 13, 15]                         # x columns of the body points (y is the next one)
    near_change = [(int((c - 2.0)*fps), int((c + 2.0)*fps)) for c in g.get('cambios_luz_s', [])]
    geo = (np.array(g['c'], float) - off, arm_axes(g), P['entry_mouth']*hw)
    step = P['step']
    a = int(math.ceil(a / step) * step)
    cap = abrir_video(path)
    if a > 0:
        cap.set(cv2.CAP_PROP_POS_FRAMES, a)
    Wt, Ht = prep['W'], prep['H']
    i = a; si = 0
    rows, kprows, samples = [], [], []
    t_ini = time.time()
    while si < len(Sc) - 1 and i >= Sc[si][1]: si += 1
    import multiprocessing as _mp
    padre = _mp.parent_process() if _EN_TRAMO else None
    while i < b and cap.grab():
        if padre is not None and (i - a) % 240 == 0 and not padre.is_alive():
            break                                         # analysis stopped (the video's process no longer exists)
        if i % step == 0:
            while si < len(Sc) - 1 and i >= Sc[si][1]: si += 1
            _, bgg, gs, thr = Sc[si][0], Sc[si][2], Sc[si][3], Sc[si][4]
            _, f = cap.retrieve()
            if f.shape[1] != Wt or f.shape[0] != Ht:
                f = cv2.resize(f, (Wt, Ht), interpolation=cv2.INTER_AREA)     # working resolution
            gr = cv2.GaussianBlur(cv2.cvtColor(f[Y0:Y1, X0:X1], cv2.COLOR_BGR2GRAY), (5, 5), 0)
            gain = gs / max(1.0, float(np.median(gr[saw_c])))   # correct slow light/exposure changes
            gain = gain if 0.7 < gain < 1.4 else 1.0
            gr = gr.astype(np.float32) * gain
            diff = bgg - gr
            changed = int(((np.abs(diff) > thr) & (big_c > 0)).sum())     # experimenter's hand/arm (light or dark)
            if any(a0 <= i <= a1 for a0, a1 in near_change): changed = 0  # a light change is not the hand
            d = ((diff > thr) * 255).astype(np.uint8); d[roi_c == 0] = 0
            d = cv2.morphologyEx(d, cv2.MORPH_OPEN, kern)
            nn, lab, st, cen = cv2.connectedComponentsWithStats(d)
            kprow = KP_NAN
            if nn > 1:
                k = 1 + np.argmax(st[1:, 4]); ar = st[k, 4]; x, y = cen[k][0] + X0, cen[k][1] + Y0
                if ar < min_area: x = y = np.nan
                elif P.get('puntos_cuerpo', True) and ar <= max_area and changed <= hand_thr:
                    kprow = _kp_row(gr, bgg, lab, k, st[k], roi_c, hw, geo, roi_dil_c)
                    if np.isfinite(kprow[0]):
                        kl = list(kprow)
                        for cx_ in KP_XY:
                            kl[cx_] += X0; kl[cx_ + 1] += Y0
                        kprow = tuple(kl)
            else:
                ar = 0; x = y = np.nan
            rows.append((i, i/fps, x, y, ar, changed)); kprows.append(kprow)
            if (i // step + 1) % 4 == 0 and changed <= hand_thr:
                # does the mouse appear outside the tracking zone? (longer arm or misplaced Y)
                bgf = S[si][2]
                grf = cv2.GaussianBlur(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (5, 5), 0).astype(np.float32) * gain
                dfull = (((bgf - grf) > thr) * 255).astype(np.uint8); dfull[frame_in == 0] = 0
                dfull = cv2.morphologyEx(dfull, cv2.MORPH_OPEN, kern)
                n2, _, st2, cen2 = cv2.connectedComponentsWithStats(dfull)
                if n2 > 1:
                    k2 = 1 + int(np.argmax(st2[1:, 4])); a2 = int(st2[k2, 4])
                    if min_area <= a2 <= max_area:
                        x2, y2 = cen2[k2]
                        samples.append((i/fps, float(x2), float(y2), a2, int(roi[int(y2), int(x2)] > 0), int(np.isfinite(x))))
            if lv is not None:
                lv.update(f, i/fps, x, y, ar, changed, b, i, kprow, parte=parte, t_ini=t_ini, ini=a, n_tot=n_tot)
        i += 1
    cap.release()
    return rows, kprows, samples


def _job_tramo(args):
    """Process for one segment (in parallel): receives the current parameters and the live-view queue."""
    global LIVE_Q, _EN_TRAMO
    _EN_TRAMO = True
    global HILOS_DEC
    path, a, b, prep, g, fps, params, A_, live_q, parte, n_partes, hilos = args
    P.update(params); AN.A.update(A_); LIVE_Q = live_q
    HILOS_DEC = hilos
    try:
        cv2.setNumThreads(1)                          # one computation thread per segment process
    except Exception:
        pass
    lv = None
    if live_q is not None:
        lv = LiveView(live_q, path, g, fps, None); lv.n_partes = n_partes
    out = _medir_tramo(path, a, b, prep, g, fps, lv, parte)
    if lv is not None:
        lv.send(('parte_fin', path, lv.name, parte, 1.0))
    return out


def _medir(path, rng, prep, g, fps, partes, fase, n_tot, lv_seq=None):
    """Measures the frames of the interval rng = (a, b): in a single process or split into segments in parallel."""
    a, b = rng
    if b <= a:
        return [], [], []
    gl = {k: v for k, v in g.items() if not k.startswith('_')}
    step = P['step']
    if partes <= 1 or (b - a) < 20 * fps:
        return _medir_tramo(path, a, b, prep, gl, fps, lv_seq, (fase, 0), n_tot)
    k = int(min(partes, max(1, (b - a) // int(15 * fps))))
    cortes = [a + int(round((b - a) * j / k / step)) * step for j in range(k)] + [b]
    pool = _pool_tramos(partes)
    hilos = max(1, NUCLEOS // max(1, partes)) if NUCLEOS else 1
    futs = [pool.submit(_job_tramo, (path, cortes[j], cortes[j + 1], prep, gl, fps, dict(P), dict(AN.A), LIVE_Q, (fase, j), k, hilos))
            for j in range(k)]
    rows, kprows, samples = [], [], []
    for f in futs:
        r_, k_, s_ = f.result()
        rows += r_; kprows += k_; samples += s_
    return rows, kprows, samples


def detect(path, geom=None, dur=None, force=None, _segs=None, previa=None):
    """Background, apparatus and mouse measurement over the whole useful interval of the video. The measurement has two
    phases: first the frames of the search for the mouse placement (start_search_s) and, once the test start is known,
    only the frames up to the end of the analysis window. Each phase can be split into segments measured in parallel (PARTES)."""
    cap = cv2.VideoCapture(path)
    n_file = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); fps = cap.get(cv2.CAP_PROP_FPS) or 30
    if not (0 < fps < 1000): fps = 30.0
    win_s = P['start_search_s'] + (dur if dur else 600) + 30
    n = int(min(n_file if n_file > 0 else 10**9, win_s * fps))
    if _segs is not None:                                 # second pass (corrected apparatus): same background
        segs, cambios = _segs
    else:
        segs, cambios = background_segments(cap, n, fps, path=path)
    cap.release()
    bg = max(segs, key=lambda s: s[1] - s[0])[2]
    if force is not None:
        g = dict(force); g['cambios_luz_s'] = cambios
    elif previa is not None:
        # apparatus already detected (and reviewed) in «Detección y validación»: not detected again
        g = geometria_desde_manual(previa, bg.shape)
        g.update(score=float(previa.get('score', 1.0)), mapa=previa.get('mapa', 'amarillez'),
                 geom_origen='detección y validación')
        for k in ('brazo_cortado', 'ancho_brazos_px'):
            if previa.get(k) is not None:
                g[k] = list(previa[k])
    else:
        g = choose_geometry(bg, geom, cambios)
    g['cambios_luz_s'] = cambios
    prep = _preparar(segs, g)
    S = prep['S']; main = max(S, key=lambda s: s[1] - s[0])
    g['gris_aserrin'] = main[3]; g['umbral'] = main[4]
    hw = g['hw']; hand_thr = P['hand_area_hw2']*hw*hw; max_area = 4.5*hw*hw
    need = max(1, int(round(1.0*fps/P['step'])))
    partes = max(1, int(PARTES))
    lv_seq = None
    if LIVE_Q is not None:
        lv_seq = LiveView(LIVE_Q, path, {k: v for k, v in g.items() if not k.startswith('_')}, fps, dur); lv_seq.n_partes = 1
    # ---- phase 1: search for the mouse placement (experimenter's hand)
    n1 = int(min(n, max(P['start_search_s'], P['raton_max_s']) * fps))
    rows, kprows, samples = _medir(path, (0, n1), prep, g, fps, partes, 1, n, lv_seq)
    hand_last = None; first_mouse = None; run_ok = 0
    for (i, t, x, y, a, changed) in rows:
        if changed > hand_thr and t < P['start_search_s']: hand_last = t
        if first_mouse is None:
            plaus = np.isfinite(x) and a <= max_area and changed <= hand_thr
            run_ok = run_ok + 1 if plaus else 0
            if run_ok >= need: first_mouse = t - need*P['step']/fps
            elif t >= P['raton_max_s']:
                break
    if first_mouse is None and any(r_[1] >= P['raton_max_s'] for r_ in rows):
        if LIVE_Q is not None:
            try: LIVE_Q.put_nowait(('end', path, os.path.splitext(os.path.basename(path))[0], (f"DETENIDO: ratón no detectado en los primeros {P['raton_max_s']:.0f} s", None), 1.0))
            except Exception: pass
        raise VideoAbortado(f"ratón no detectado en los primeros {P['raton_max_s']:.0f} s del video: análisis de este video detenido")
    # ---- phase 2: up to the end of the analysis window
    fin = n
    g['detenido_por'] = ''
    if dur and first_mouse is not None:
        t0c = (hand_last + 0.5) if hand_last is not None else first_mouse
        fin = int(min(n, (t0c + dur + P['margen_fin_s']) * fps + 2 * P['step']))
    if fin > n1:
        r2, k2, s2 = _medir(path, (n1, fin), prep, g, fps, partes, 2, n, lv_seq)
        rows += r2; kprows += k2; samples += s2
    # same cut as the sequential reading: reading stops at the end of the analysis window
    if dur and first_mouse is not None:
        t0c = (hand_last + 0.5) if hand_last is not None else first_mouse
        for j, (i, t, x, y, a, changed) in enumerate(rows):
            if t > t0c + dur + P['margen_fin_s'] and (t >= P['start_search_s'] or t - (hand_last or 0) > 20):
                rows = rows[:j + 1]; kprows = kprows[:j + 1]; samples = [s_ for s_ in samples if s_[0] <= t]
                g['detenido_por'] = 'fin de la ventana de análisis'
                break
    r = np.array(rows, float).reshape(-1, 6)
    ok = ~np.isnan(r[:, 2]); g['area_raton_mediana'] = float(np.median(r[ok, 4])) if ok.any() else 0.0
    # objects much larger than the mouse (hand, experimenter's shadow) are not valid positions
    bad = ok & (r[:, 4] > 3.5*g['area_raton_mediana']); r[bad, 2:4] = np.nan
    g['_muestras'] = np.array(samples, float).reshape(-1, 6)
    g['_kp'] = np.array(kprows, float).reshape(-1, len(KP_NAN))
    g['_segs'] = (segs, cambios)
    return r, bg, g, fps, n


def verify_with_mouse(g, r, bg, t0, dur):
    """Verification of the apparatus with the mouse itself (during the analysis window): in ~4 frames/s the mouse
    is searched for in the WHOLE frame. If it appears outside the tracking zone when it is not seen inside, the Y was
    too short or misplaced: the corresponding arm is lengthened or the Y is refitted with the mouse's occupancy.
    Returns (fraction outside, n samples, corrected geometry or None, note)."""
    S = g.get('_muestras')
    if S is None or not len(S): return 0.0, 0, None, ''
    med = max(1.0, g.get('area_raton_mediana', 0)); b = np.sqrt(med); hw = g['hw']
    win = (S[:, 0] >= t0) & (S[:, 0] <= t0 + (dur or 1e9))
    val = win & (S[:, 3] >= 0.4*med) & (S[:, 3] <= 2.5*med)
    out = val & (S[:, 4] == 0) & (S[:, 5] == 0)
    n = int(val.sum()); frac = float(out.sum()) / max(1, n)
    c = np.array(g['c']); U = np.array([[np.sin(np.radians(a)), -np.cos(np.radians(a))] for a in g['dirs']])
    # does the mouse walk centred in each arm? A systematic lateral offset indicates a misplaced Y
    rw = r[(r[:, 1] >= t0) & (r[:, 1] <= t0 + (dur or 1e9)) & np.isfinite(r[:, 2])][:, 2:4] - c
    off = []
    if len(rw) > 100:
        alr = rw @ U.T; ar = np.argmax(alr, axis=1)
        for k in range(3):
            sel = (ar == k) & (alr[np.arange(len(ar)), k] > 2.5*hw)
            if sel.sum() > 30: off.append(float(np.median(rw[sel, 0]*U[k, 1] - rw[sel, 1]*U[k, 0])))
    desc = len(off) >= 2 and max(abs(o) for o in off) > 0.45*hw
    if not desc and (n < 30 or out.sum() < 5 or frac <= P['fuera_max']): return frac, n, None, ''
    P_out = S[out, 1:3] - c; al = P_out @ U.T; arm = np.argmax(al, axis=1)
    perp = np.abs(P_out[:, 0]*U[arm, 1] - P_out[:, 1]*U[arm, 0]); along = al[np.arange(len(arm)), arm]
    g2 = {k: v for k, v in g.items() if k != '_muestras'}
    rl = roi_lengths(g)
    lat = ~((along > 0.9*rl[arm]) & (perp <= 2.2*hw))       # outside on one side (not beyond the end of the arm)
    if desc or lat.sum() >= max(3, 0.3*out.sum()):
        # misplaced Y: refit with the mouse's occupancy (where it walked) + sawdust map
        H, W = bg.shape[:2]; occ = np.zeros((H, W), np.float32)
        pts = np.vstack([r[np.isfinite(r[:, 2])][:, 2:4], S[val, 1:3]])
        for x, y in pts.astype(int):
            if 0 <= x < W and 0 <= y < H: occ[y, x] += 1
        occ = cv2.GaussianBlur(occ, (0, 0), max(2.0, hw*0.6)); occ = np.clip(occ / (np.percentile(occ[occ > 0], 60) + 1e-6), 0, 1)
        maps_ = sawdust_maps(bg); p = maps_.get(g.get('mapa', 'amarillez'))
        if p is None: p = next(iter(maps_.values()))
        comb = 0.5*p + 0.5*occ
        fit = _fit_on_map(comb, W, fix=(hw, g['L']))              # width and length are kept; the Y is relocated
        if fit is None: return frac, n, None, ''
        x, sc = fit; dirs = sorted([(x[2] + 120*k) % 360 for k in range(3)])
        i0 = int(np.argmin([((d + 90) % 360) for d in dirs])); dirs = [dirs[(i0-k) % 3] for k in range(3)]
        g2.update(c=[float(x[0]), float(x[1])], dirs=[float(d) for d in dirs], roi_L=None,
                  geom_origen=g.get('geom_origen', '') + ' + reajuste con la ocupación del ratón')
        return frac, n, g2, ('Y reubicada: el ratón no caminaba centrado en los brazos' if desc else f'Y reubicada; {100*frac:.0f}% de detecciones fuera')
    # arm(s) longer than detected: the tracking zone of that arm is extended to where the mouse reached
    roiL = list(roi_lengths(g)); arms = []
    for k in range(3):
        sel = (arm == k) & ~lat
        if sel.sum() >= 2:
            roiL[k] = max(roiL[k], float(np.max(along[sel]) + 1.2*b)); arms.append('ABC'[k])
    if not arms: return frac, n, None, ''
    g2['roi_L'] = roiL
    return frac, n, g2, f"brazo {', '.join(arms)} alargado; {100*frac:.0f}% de detecciones fuera"

def choose_geometry(bg, geom=None, cambios=()):
    """Chooses the apparatus geometry and checks that it is a complete, homogeneous Y (geometry_check).
    Order: the video's own fit → own fit with the folder's width/length → the folder's geometry.
    If none passes the check, the video is not analysed (VideoAbortado) and the image is saved for review."""
    maps = sawdust_maps(bg); tried = []
    g = fit_geometry(bg, maps=maps); g['geom_origen'] = 'video'; tried.append(g)
    if geom:
        if abs(g['hw'] - geom['hw']) > 0.10*geom['hw'] or abs(g['L'] - geom['L']) > 0.10*geom['L']:
            g2 = fit_geometry(bg, fix=(geom['hw'], geom['L']), maps=maps); g2['geom_origen'] = 'video (ancho/largo de la carpeta)'
            if g2['score'] >= P['geom_score_min'] or g2['score'] >= g['score'] - 0.05: tried.insert(0, g2)
            else: tried.append(g2)
        gf = dict(geom); gf['geom_origen'] = 'carpeta'
        if g['score'] < P['geom_score_min'] and geom['score'] > g['score']: tried.insert(0, gf)
        else: tried.append(gf)
    first_probs = None
    for cand in tried:
        ok, probs, med = geometry_check(bg, cand, maps)
        cand['brazo_cortado'] = med['cortado']; cand['ancho_brazos_px'] = med['ancho']
        if first_probs is None: first_probs = probs
        if ok or not P.get('verificar_aparato', True):
            return dict(cand, cambios_luz_s=list(cambios))
    im = bg.copy(); draw_maze(im, tried[0], 1.0)
    e = VideoAbortado('no se detectó una Y completa y homogénea (' + ', '.join(first_probs) +
                      '): video no analizado, revise la imagen _aparato_no_detectado.png en la carpeta qc')
    e.imagen = im; e.g = tried[0]; raise e

def find_end(r, g, t0):
    """Early end of the test: the experimenter's hand re-enters (≥30 s after the start) and the mouse then
    disappears (it was removed). Returns the end time, or None if the test continues."""
    t, full = r[:, 1], r[:, 5]; seen = ~np.isnan(r[:, 2])
    hand = (t > t0 + 30) & (full > P['hand_area_hw2']*g['hw']**2)
    for k in np.nonzero(hand)[0]:
        w = (t > t[k] + 1.0) & (t < t[k] + 6.0)
        if w.sum() > 5 and seen[w].mean() < 0.2: return float(t[k] - 0.5)
    return None

def find_start(r, g):
    t, full = r[:, 1], r[:, 5]
    w = (t < P['start_search_s']) & (full > P['hand_area_hw2']*g['hw']**2)
    if w.any(): return float(t[w].max() + 0.5), True
    ok = ~np.isnan(r[:, 2])
    return (float(t[ok][0]) if ok.any() else 0.0), False

def entry_exit(g):
    b = np.sqrt(max(g.get('area_raton_mediana', 0), 1.0)) or 1.0
    return P['entry_mouth']*g['hw'] + P['entry_body']*b, P['exit_body']*b

def classify(r, g, t0, dur=None, kp=None):
    """Zone (−1 = centre, 0/1/2 = arm A/B/C) of each sample and sequence of entries.
    Default criterion («calibrado»): entry when the mouse centroid passes the arm mouth plus entry_body·b
    (b = √mouse area); calibrated against manual counts: at that moment 100 % of the body (without the tail) is
    inside the arm, equivalent to the four-paws criterion. Exit: the centroid returns to the centre.
    Criterion «cuerpo»: entry when ≥ pct_cuerpo_entrada % of the body (without the tail) is inside the arm;
    exit when < pct_cuerpo_salida % remains (requires the body points)."""
    c = np.array(g['c']); ent, ext = entry_exit(g)
    U = arm_axes(g)
    sel = r[:, 1] >= t0
    if dur: sel &= r[:, 1] <= t0 + dur
    rr = r[sel]; xy = rr[:, 2:4].copy()
    for k in range(1, len(xy)):                     # fill short gaps with the last position
        if np.isnan(xy[k, 0]): xy[k] = xy[k-1]
    al = (xy - c) @ U.T
    arm = np.argmax(np.nan_to_num(al, nan=-1e9), axis=1); along = al[np.arange(len(al)), arm]
    F = None
    if kp is not None and len(kp) == len(rr) and kp.shape[1] >= 3:
        F = kp[:, -3:]
    usar_cuerpo = P.get('criterio_entrada', 'calibrado') == 'cuerpo' and F is not None and np.isfinite(F[:, 0]).mean() > 0.5
    fe, fs = P.get('pct_cuerpo_entrada', 100.0) / 100.0 - 1e-6, P.get('pct_cuerpo_salida', 10.0) / 100.0
    state = -1; seq = []; zone = []
    for k in range(len(xy)):
        if usar_cuerpo and np.isfinite(F[k]).all():
            a = int(np.argmax(F[k]))
            if state != -1 and F[k, state] < fs:
                state = -1
            if a != state and F[k, a] >= fe:
                state = a; seq.append((float(rr[k, 1]), 'ABC'[a]))
        elif not np.isnan(along[k]):
            if state == -1 and along[k] > ent:
                state = arm[k]; seq.append((float(rr[k, 1]), 'ABC'[arm[k]]))
            elif state != -1:
                # leaves the arm only when its centroid returns close to the centre along the axis of THAT arm
                if al[k, state] < ext:
                    state = -1
                if arm[k] != state and along[k] > ent:
                    state = arm[k]; seq.append((float(rr[k, 1]), 'ABC'[arm[k]]))
        zone.append(state)
    return rr, xy, np.array(zone), seq


def entry_details(rr, zone, seq, kp, t0):
    """Detail of each entry: time, arm, % of the body (without the tail) inside the arm on entering, dwell time and
    type of the triplet it closes (S = SAP, a = AAR, r = SAR)."""
    t = rr[:, 1]; out = []
    F = kp[:, -3:] if kp is not None and len(kp) == len(rr) else None
    s = ''.join(a for _, a in seq)
    for i, (te, a) in enumerate(seq):
        k = int(np.searchsorted(t, te)); arm = 'ABC'.index(a)
        j = k
        while j < len(zone) and zone[j] == arm:
            j += 1
        pc = float(F[k, arm]) * 100 if F is not None and k < len(F) and np.isfinite(F[k, arm]) else None
        tri = ''
        if i >= 2:
            x, y, z = s[i - 2:i + 1]
            tri = 'S' if len({x, y, z}) == 3 else ('r' if (y == z or x == y) else 'a')
        out.append([round(te - t0, 2), a, None if pc is None else round(pc, 1), round(float(t[min(j, len(t) - 1)] - te), 2), tri])
    return out


def metrics(rr, xy, zone, seq, t0, px_per_cm=None, hw=16.0):
    s = ''.join(a for _, a in seq); n = len(s)
    alt = sum(1 for i in range(n-2) if len(set(s[i:i+3])) == 3)
    dt = np.diff(rr[:, 1], append=rr[-1, 1] + (rr[1, 1]-rr[0, 1] if len(rr) > 1 else 0))
    step = np.r_[0, np.hypot(*np.diff(xy, axis=0).T)]; step[~np.isfinite(step) | (step > 2.5*hw)] = 0
    dist = float(step.sum())
    o = dict(inicio_prueba_s=round(t0, 2), duracion_analizada_s=round(float(rr[-1, 1]-t0), 1),
             entradas_totales=n, alternancias=alt,
             pct_alternancia=round(100*alt/(n-2), 1) if n > 2 else None,
             reentradas_mismo_brazo=sum(1 for i in range(n-1) if s[i] == s[i+1]),
             entradas_A=s.count('A'), entradas_B=s.count('B'), entradas_C=s.count('C'),
             tiempo_A_s=round(float(dt[zone == 0].sum()), 1), tiempo_B_s=round(float(dt[zone == 1].sum()), 1),
             tiempo_C_s=round(float(dt[zone == 2].sum()), 1), tiempo_centro_s=round(float(dt[zone == -1].sum()), 1),
             latencia_primera_entrada_s=round(seq[0][0]-t0, 2) if seq else None,
             primer_brazo=s[0] if s else '',
             distancia_px=round(dist, 0),
             pct_fotogramas_detectados=round(100*float(np.mean(~np.isnan(rr[:, 2]))), 1),
             secuencia=s)
    return o

# ---------------------------------------------------------------- metadatos
GEN_TOK = {'HO': 'Homocigoto', 'HOM': 'Homocigoto', 'HE': 'Heterocigoto', 'HET': 'Heterocigoto', 'WT': 'Wild-type'}
TRAT_TOK = {'V': 'Vehículo', 'VEH': 'Vehículo', 'VEHICULO': 'Vehículo', 'T': 'Tratamiento', 'TRAT': 'Tratamiento'}
SEX_TOK = {'FEMALE': 'Hembra', 'FEM': 'Hembra', 'F': 'Hembra', 'HEMBRA': 'Hembra',
           'MALE': 'Macho', 'MAC': 'Macho', 'MASC': 'Macho', 'MACHO': 'Macho'}
KNOWN = set(GEN_TOK) | set(TRAT_TOK) | set(SEX_TOK) | {'SET', 'PRUEBA', 'M'}

def parse_meta(path):
    """Extracts box, animal, genotype, treatment, sex, set, date and time (months) from the file name and the
    folder. Fields are accepted in any order (e.g. MOUSE_R1_WT_V_FEMALE_SET_A, R2_HE_T_MALE_SET_B_4M,
    R3_WT_VEH_FEM_3M)."""
    b = os.path.splitext(os.path.basename(path))[0]; folder = os.path.basename(os.path.dirname(path))
    if folder.upper() in ('AVI', 'MP4', 'VIDEOS'): folder = os.path.basename(os.path.dirname(os.path.dirname(path))) + '/' + folder
    up = re.split(r'_PRUEBA', b.upper())[0]; tok = [t for t in re.split(r'[_\s]+', up) if t]
    m = dict(archivo=os.path.basename(path), carpeta=folder)
    ra = [int(t[1:]) for t in tok if re.fullmatch(r'R\d+', t)]; m['animal'] = ra[0] if ra else None
    first = tok[0] if tok else ''
    m['caja'] = first if (m['animal'] is not None and re.fullmatch(r'[A-Z]{2,4}', first) and first not in KNOWN) else ''
    m['sexo'] = next((SEX_TOK[t] for t in tok if t in SEX_TOK), '')
    gen = next((GEN_TOK[t] for t in tok if t in GEN_TOK), '')
    m['genotipo'] = gen
    m['tratamiento'] = next((TRAT_TOK[t] for t in tok if t in TRAT_TOK and t not in ('F',)), '')
    mm = re.search(r'SET[_\s]*([A-Z0-9])(?:_|$)', up); m['set'] = mm.group(1) if mm else ''
    if not m['set']:
        mm = re.search(r'SET([A-Z0-9])(?:_|\s|$)', (folder or '').upper()); m['set'] = mm.group(1) if mm else ''
    mm = re.search(r'(\d{4}-\d{2}-\d{2})', b); m['fecha'] = mm.group(1) if mm else ''
    mm = (re.search(r'(\d+)\s*MES', folder.upper()) or re.search(r'(\d+)\s*MES', up)
          or next((re.fullmatch(r'M?(\d{1,2})M?', t) for t in tok if re.fullmatch(r'(M\d{1,2}|\d{1,2}M)', t)), None))
    m['tiempo_meses'] = int(mm.group(1)) if mm else None
    if m['animal'] is not None:
        m['id_unico'] = f"{m['caja']}_{m['animal']}" if m['caja'] else \
            '_'.join(x for x in [f"R{m['animal']}", {'Homocigoto': 'HO', 'Heterocigoto': 'HE', 'Wild-type': 'WT'}.get(gen, ''),
                                  {'Vehículo': 'VEH', 'Tratamiento': 'TRAT'}.get(m['tratamiento'], '')] if x)
    else:
        m['id_unico'] = b                                     # no pattern: file name
    return m

# ---------------------------------------------------------------- per-video outputs
ARM_COL = [(60, 60, 230), (60, 170, 60), (220, 120, 30)]
# nose, head, centre, tail base and tail tip (BGR)
BP_COL = [(0, 0, 255), (0, 150, 255), (44, 160, 44), (214, 111, 31), (209, 59, 196)]
BP_NOMBRES = ['Nariz', 'Cabeza', 'Centro', 'Base de la cola', 'Punta de la cola']

def mouth_triangle(g):
    """Vertices of the central triangle of the Y: intersections of the mouths of neighbouring arms. Each arm's mouth
    is the side of the triangle, perpendicular to its axis at hw·tan30° (= 0.577·hw) from the centre: the arm begins there."""
    c = np.array(g['c'], float); U = arm_axes(g); m = P['entry_mouth'] * g['hw']; V = []
    for k in range(3):
        j = (k + 1) % 3
        try:
            V.append(c + np.linalg.solve(np.array([U[k], U[j]]), np.array([m, m])))
        except np.linalg.LinAlgError:
            V.append(c)
    return np.array(V)            # V[k] = vertex between arms k and k+1


_ZONAS_CACHE = {}


def zone_overlay(shape, g, scale=1.0):
    """Zone mask (−1 = outside, 3 = centre, 0/1/2 = arms A/B/C) to colour the apparatus in the view."""
    key = (shape[:2], tuple(np.round(np.array(g['c'], float) * scale, 1)), tuple(np.round(g['dirs'], 2)),
           round(g['hw'] * scale, 2), tuple(np.round(np.asarray(arm_lengths(g)) * scale, 1)))
    z = _ZONAS_CACHE.get(key)
    if z is not None:
        return z
    H, W = shape[:2]
    ym = y_polygon_mask((H, W), np.array(g['c'], float) * scale, g['dirs'], g['hw'] * scale, arm_lengths(g) * scale) > 0
    yy, xx = np.nonzero(ym)
    al = np.column_stack([xx - g['c'][0] * scale, yy - g['c'][1] * scale]) @ arm_axes(g).T
    arm = np.argmax(al, axis=1); inside = al[np.arange(len(al)), arm] > P['entry_mouth'] * g['hw'] * scale
    z = np.full((H, W), -1, np.int8); z[yy, xx] = np.where(inside, arm, 3)
    if len(_ZONAS_CACHE) > 16:
        _ZONAS_CACHE.clear()
    _ZONAS_CACHE[key] = z
    return z


def draw_maze(im, g, scale=1.0, zonas=True, letras=True):
    """Apparatus: Y outline, arm zones (each arm begins flush with the side of the central triangle) and their letters."""
    c = np.array(g['c'], float)
    if zonas:
        try:
            z = zone_overlay(im.shape, g, scale)
            for k in range(3):
                m = z == k
                if m.any():
                    im[m] = (0.72 * im[m] + 0.28 * np.array(ARM_COL[k])).astype(im.dtype)
        except Exception:
            pass
    ym = y_polygon_mask(im.shape[:2], c*scale, g['dirs'], g['hw']*scale, arm_lengths(g)*scale)
    cs, _ = cv2.findContours(ym, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(im, cs, -1, (0, 215, 255), 1, cv2.LINE_AA)       # outline of the detected apparatus
    T = mouth_triangle(g) * scale
    lw = max(1, int(round(1.4 * scale)))
    for k, a in enumerate(g['dirs']):
        # mouth of arm k = side of the triangle between vertices (k−1, k) and (k, k+1)
        p1, p2 = T[(k - 1) % 3], T[k]
        cv2.line(im, tuple(np.int32(p1)), tuple(np.int32(p2)), ARM_COL[k], lw + 1, cv2.LINE_AA)
        if not letras:
            continue
        u = arm_axes(g)[k]
        lp = (c + u*(arm_lengths(g)[k]*1.05+18))*scale
        cv2.putText(im, 'ABC'[k], (int(lp[0])-8, int(lp[1])+8), cv2.FONT_HERSHEY_SIMPLEX, 0.9*scale/1.5+0.3, ARM_COL[k], 2, cv2.LINE_AA)


def qc_image(bg, g, xy, out, path):
    s = 1.5; im = cv2.resize(bg, None, fx=s, fy=s)
    pts = np.int32(xy[~np.isnan(xy[:, 0])]*s)
    for p, q in zip(pts[:-1], pts[1:]): cv2.line(im, tuple(p), tuple(q), (255, 90, 0), 1, cv2.LINE_AA)
    draw_maze(im, g, s)
    txt = f"Entradas {out['entradas_totales']}   Alternancia {out['pct_alternancia']}%"
    cv2.rectangle(im, (0, 0), (im.shape[1], 32), (255, 255, 255), -1)
    cv2.putText(im, txt, (10, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    cv2.imwrite(path, im)

def qc_video(path, g, rr, zone, seq, out_path, speed=4, bp=None):
    cap = cv2.VideoCapture(path); fps = cap.get(cv2.CAP_PROP_FPS) or 30
    t_by_frame = {int(f): k for k, f in enumerate(rr[:, 0])}
    H, W, f_trab = tam_trabajo(path)
    vw = cv2.VideoWriter(out_path, cv2.VideoWriter_fourcc(*'mp4v'), 30, (W, H))
    every = max(1, int(round(fps*speed/30)))
    seq_t = [t for t, _ in seq]; i = 0; trail = []
    f0 = int(rr[0, 0]); cap.set(cv2.CAP_PROP_POS_FRAMES, f0); i = f0
    last = None
    while cap.grab():
        if i > rr[-1, 0]: break
        k = t_by_frame.get(i)
        if k is not None: last = k
        if (i - f0) % every == 0 and last is not None:
            _, f = cap.retrieve(); f = reducir(f, f_trab); draw_maze(f, g, 1.0)
            x, y = rr[last, 2], rr[last, 3]
            if np.isfinite(x):
                trail.append((int(x), int(y))); trail = trail[-60:]
                for p, q in zip(trail[:-1], trail[1:]): cv2.line(f, p, q, (255, 90, 0), 1)
                z = zone[last]; col = ARM_COL[z] if z >= 0 else (0, 0, 0)
                cv2.circle(f, (int(x), int(y)), 6, col, 2)
            if bp is not None:
                pts = [bp.get('nose', bp['head'])[last], bp['head'][last], bp['center'][last], bp['base'][last], bp['tip'][last]]
                pts = [None if not np.isfinite(p).all() else tuple(np.int32(p)) for p in pts]
                for a_, b_ in ((0, 1), (1, 2), (2, 3), (3, 4)):
                    if pts[a_] is not None and pts[b_] is not None:
                        cv2.line(f, pts[a_], pts[b_], (255, 255, 255), 1, cv2.LINE_AA)
                for p, cc in zip(pts, BP_COL):
                    if p is not None:
                        cv2.circle(f, p, 3, cc, -1, cv2.LINE_AA)
            t = rr[last, 1]; nent = sum(1 for tt in seq_t if tt <= t)
            s = ''.join(a for tt, a in seq if tt <= t)
            cv2.rectangle(f, (0, H-50), (W, H), (255, 255, 255), -1)
            cv2.putText(f, f"t={t-rr[0,1]:6.1f}s  entradas={nent}  x{speed}", (8, H-30), 0, 0.55, (0, 0, 0), 1)
            cv2.putText(f, s[-28:], (8, H-8), 0, 0.55, (0, 0, 180), 1)
            vw.write(f)
        i += 1
    vw.release(); cap.release()

def geometria_desde_manual(m, shape=None):
    """Complete geometry from the apparatus adjusted by hand in «Detección y validación» (c, dirs, hw, Ls; in px of the
    video resolution). If it was adjusted on an image of another resolution, it is rescaled."""
    g = dict(c=[float(m['c'][0]), float(m['c'][1])], dirs=[float(d) for d in m['dirs']], hw=float(m['hw']))
    Ls = [float(x) for x in (m.get('Ls') or [m['L']] * 3)]
    if shape is not None and m.get('res'):
        sx = shape[1] / float(m['res'][0]); sy = shape[0] / float(m['res'][1]); sc = (sx + sy) / 2
        if abs(sc - 1) > 1e-3:
            g['c'] = [g['c'][0] * sx, g['c'][1] * sy]; g['hw'] *= sc; Ls = [x * sc for x in Ls]
    g.update(Ls=Ls, L=float(np.median(Ls)), roi_L=None, score=1.0, mapa='manual', geom_origen='manual',
             brazo_cortado=[False] * 3, ancho_brazos_px=[2 * g['hw']] * 3)
    return g


def process(path, outdir, dur=None, make_video=False, px_per_cm=None, geom=None, manual=None, previa=None):
    t_start = time.time()
    base = os.path.splitext(os.path.basename(path))[0]
    if LIVE_Q is not None:
        try: LIVE_Q.put_nowait(('start', path, os.path.splitext(os.path.basename(path))[0], None, 0.0))
        except Exception: pass
    gman = None
    if manual:
        Ht_, Wt_, _ = tam_trabajo(path)
        gman = geometria_desde_manual(manual, (Ht_, Wt_))
    try:
        r, bg, g, fps, n = detect(path, geom, dur, force=gman, previa=None if gman is not None else previa)
    except VideoAbortado as e:
        if getattr(e, 'imagen', None) is not None:
            qdir = os.path.join(outdir, 'qc'); os.makedirs(qdir, exist_ok=True)
            cv2.imwrite(os.path.join(qdir, base + '_aparato_no_detectado.png'), e.imagen)
            if LIVE_Q is not None:
                try:
                    im = e.imagen; sc = 400 / max(im.shape[:2]); ok3, b3 = cv2.imencode('.jpg', cv2.resize(im, None, fx=sc, fy=sc))
                    LIVE_Q.put(('end', path, base, ("NO ANALIZADO: aparato no detectado", b3.tobytes() if ok3 else None), 1.0), timeout=5)
                except Exception: pass
        raise
    verif = ''
    for paso in range(2):
        t0, hand = find_start(r, g)
        t_end = find_end(r, g, t0); dur_eff = dur
        if t_end is not None and (dur is None or t_end - t0 < dur): dur_eff = t_end - t0
        frac, n_s, g_new, nota = verify_with_mouse(g, r, bg, t0, dur_eff or dur)
        if paso == 0 and g_new is not None and P.get('verificar_aparato', True) and gman is None:
            verif = nota
            r, bg, g, fps, n = detect(path, geom, dur, force=g_new, _segs=g.get('_segs'))   # the tracking is repeated with the corrected apparatus
            continue
        break
    sel = r[:, 1] >= t0
    if dur_eff: sel &= r[:, 1] <= t0 + dur_eff
    kpa = g.get('_kp')
    kps = kpa[sel] if kpa is not None and len(kpa) == len(r) else None
    rr, xy, zone, seq = classify(r, g, t0, dur_eff, kps)
    o = parse_meta(path)
    o.update(metrics(rr, xy, zone, seq, t0, px_per_cm, g['hw']))
    # --- locomotion (m), immobility, sequence patterns and heat map
    H0_, W0_, f_trab = tam_trabajo(path)
    if px_per_cm:
        px_per_cm = float(px_per_cm) * f_trab              # the scale given by the user is in px of the original video
    px_cm, metodo_escala = AN.scale_px_per_cm(bg, g, px_per_cm)
    xy_valid = xy.copy(); xy_valid[np.isnan(rr[:, 2])] = np.nan
    loc, immob = AN.locomotion(rr, xy, zone, px_cm); o.update(loc); o['metodo_escala'] = metodo_escala
    o.pop('distancia_cm', None)
    o.update(AN.sequence_patterns(seq, t0, dur_eff or dur))
    # --- extended locomotion, trajectory shape and body points
    bp = None
    try:
        ext, bp = AN.extended_locomotion(rr, xy, zone, kps, px_cm, g, t0)
        o.update(ext)
    except Exception as e:
        o['revisar_puntos'] = f'no se calcularon los puntos del cuerpo ({e})'
    ddir = os.path.join(outdir, 'datos'); os.makedirs(ddir, exist_ok=True)
    try:   # raw data for the Análisis tab (heat maps, trajectories, pre-detection)
        cv2.imwrite(os.path.join(ddir, base + '_fondo.jpg'), bg, [cv2.IMWRITE_JPEG_QUALITY, 92])
    except Exception: pass
    flags = []
    o['pct_raton_fuera_aparato'] = round(100*frac, 1); o['verificacion_aparato'] = verif or ('sin corrección' if n_s else 'sin muestras')
    if verif: flags.append(f'aparato corregido con el rastreo del ratón ({verif})')
    if frac > P['fuera_max']:
        flags.append(f'el ratón se detectó fuera del aparato configurado en {100*frac:.0f}% de las muestras: revisar configuración del aparato')
    if any(g.get('brazo_cortado') or []):
        flags.append('brazo(s) ' + ''.join('ABC'[k] for k, x in enumerate(g['brazo_cortado']) if x) + ' cortado(s) por el borde del video')
    if g['score'] < 0.45: flags.append('geometría dudosa')
    if g.get('geom_origen') == 'carpeta': flags.append('geometría tomada de otro video de la carpeta')
    rel = g['area_raton_mediana'] / g['hw']**2
    if not (0.6 < rel < 3.5): flags.append(f'tamaño del ratón atípico ({rel:.1f} hw²): revisar detección')
    if not hand: flags.append('no se detectó la mano: inicio = primera detección')
    if o['pct_fotogramas_detectados'] < 95: flags.append('ratón no detectado en >5% de fotogramas')
    if o['entradas_totales'] == 0 and o['pct_fotogramas_detectados'] >= 95:
        flags.append("sin entradas: el ratón se detectó, pero no salió de la zona central (animal inmóvil), verifique en el video de control")
    elif o['entradas_totales'] < 8:
        flags.append(f"pocas entradas ({o['entradas_totales']}): baja exploración, % de alternancia poco confiable")
    if t_end is not None and dur and t_end - t0 < dur - 1:
        flags.append(f"el ratón fue retirado a los {t_end - t0:.0f} s de prueba: se analizó hasta ese momento")
    elif dur and o['duracion_analizada_s'] < dur - 1: flags.append(f'video más corto que {dur} s')
    if not (3.0 < px_cm * 480 / max(bg.shape[1], 1) < 10.0) and metodo_escala != 'manual':
        flags.append(f'escala px/cm atípica ({px_cm:.2f}): revisar calibración')
    o['revisar'] = '; '.join(flags)
    o['geom_score'] = round(g['score'], 3); o['fps'] = round(fps, 2)
    o['centro_x'] = round(g['c'][0], 1); o['centro_y'] = round(g['c'][1], 1)
    o['angulos_ABC'] = ', '.join(f"{a:.1f}" for a in g['dirs'])
    o['media_anchura_brazo_px'] = round(g['hw'], 1); o['largo_brazo_px'] = round(g['L'], 1)
    o['gris_aserrin'] = round(g['gris_aserrin'], 1); o['umbral_raton'] = round(g['umbral'], 1)
    o['area_raton_px'] = round(g['area_raton_mediana'], 0); o['origen_geometria'] = g.get('geom_origen', ''); o['mapa_deteccion'] = g.get('mapa', '')
    o['resolucion'] = f"{bg.shape[1]}x{bg.shape[0]}"
    c_ = cv2.VideoCapture(path); o['resolucion_original'] = f"{int(c_.get(3))}x{int(c_.get(4))}"; c_.release()
    o['factor_resolucion_trabajo'] = round(f_trab, 4)
    o['brazos_cortados'] = ''.join('ABC'[k] for k, x in enumerate(g.get('brazo_cortado') or []) if x) or 'ninguno'
    o['cambios_iluminacion_s'] = ', '.join(str(c) for c in g.get('cambios_luz_s', []))
    o['fin_anticipado_s'] = round(t_end - t0, 1) if t_end is not None and dur and t_end - t0 < dur else None
    o['ruta'] = os.path.abspath(path)
    o['geom'] = json.dumps(dict(c=[round(v, 2) for v in g['c']], dirs=[round(v, 2) for v in g['dirs']], hw=round(g['hw'], 2),
                                L=round(g['L'], 2), Ls=[round(v, 2) for v in (g.get('Ls') or [g['L']]*3)],
                                roi_L=[round(v, 2) for v in g['roi_L']] if g.get('roi_L') else None, res=[int(bg.shape[1]), int(bg.shape[0])]))
    with open(os.path.join(ddir, base + '_trayectoria.csv'), 'w', encoding='utf-8') as fh:
        fh.write('fotograma,tiempo_s,tiempo_prueba_s,x_px,y_px,area_px,zona,nariz_x_px,nariz_y_px,cabeza_x_px,cabeza_y_px,'
                 'base_cola_x_px,base_cola_y_px,punta_cola_x_px,punta_cola_y_px,largo_cabeza_base_cola_cm,'
                 'pct_cuerpo_A,pct_cuerpo_B,pct_cuerpo_C\n')
        fz = lambda v: '' if v is None or not np.isfinite(v) else round(float(v), 1)
        F = kps[:, -3:] if kps is not None and len(kps) == len(rr) else None
        for j, ((fr, t, x, y, a, _), z) in enumerate(zip(rr, zone)):
            if bp is not None:
                extra = ','.join(str(fz(v)) for v in (bp['nose'][j, 0], bp['nose'][j, 1], bp['head'][j, 0], bp['head'][j, 1],
                                                       bp['base'][j, 0], bp['base'][j, 1], bp['tip'][j, 0], bp['tip'][j, 1],
                                                       bp['largo'][j]))
            else:
                extra = ',,,,,,,,'
            extra += ',' + (','.join(str(fz(100 * v)) for v in F[j]) if F is not None else ',,')
            fh.write(f"{int(fr)},{t:.3f},{t-t0:.3f},{'' if np.isnan(x) else round(x,1)},{'' if np.isnan(y) else round(y,1)},{int(a)},{'centro' if z<0 else 'ABC'[z]},{extra}\n")
    # detail of each entry (% of the body inside the arm on entering, dwell time and triplet)
    det = entry_details(rr, zone, seq, kps, t0)
    o['entradas_detalle'] = json.dumps(det)
    pcs = [d_[2] for d_ in det if d_[2] is not None]
    o['pct_cuerpo_al_entrar_mediana'] = round(float(np.median(pcs)), 1) if pcs else None
    o['pct_cuerpo_al_entrar_min'] = round(float(np.min(pcs)), 1) if pcs else None
    o['criterio_entrada'] = ('calibrado (cuerpo completo dentro del brazo, ≈ 4 patas)' if P.get('criterio_entrada', 'calibrado') != 'cuerpo'
                             else f"≥ {P.get('pct_cuerpo_entrada', 100):g} % del cuerpo sin la cola")
    perm = [d_[3] for d_ in det]
    o['permanencia_media_brazo_s'] = round(float(np.mean(perm)), 2) if perm else None
    if F is not None and np.isfinite(F[:, 0]).any():
        dtm = float(np.median(np.diff(rr[:, 1]))) if len(rr) > 1 else 1 / 30
        for k_, a_ in enumerate('ABC'):
            o[f'tiempo_cuerpo50_{a_}_s'] = round(float((np.nan_to_num(F[:, k_]) >= 0.5).sum() * dtm), 1)
        o['tiempo_cuerpo_entre_brazo_y_centro_s'] = round(float(((np.nanmax(np.nan_to_num(F), axis=1) > 0.05) &
                                                                  (np.nanmax(np.nan_to_num(F), axis=1) < 0.95)).sum() * dtm), 1)
    o['entradas_tiempos'] = json.dumps([[round(t-t0, 2), a] for t, a in seq])
    if make_video:
        vdir = os.path.join(outdir, 'videos_qc'); os.makedirs(vdir, exist_ok=True)
        qc_video(path, g, rr, zone, seq, os.path.join(vdir, base + '_qc.mp4'), bp=bp)
    o['segundos_proceso'] = round(time.time() - t_start, 1)
    if LIVE_Q is not None:
        try:
            qp = os.path.join(ddir, '_tmp_live.png'); qc_image(bg, g, xy, o, qp); qi = cv2.imread(qp); jb = None
            try: os.remove(qp)
            except Exception: pass
            if qi is not None:
                sc = 400 / max(qi.shape[:2]); ok3, b3 = cv2.imencode('.jpg', cv2.resize(qi, None, fx=sc, fy=sc), [cv2.IMWRITE_JPEG_QUALITY, 80])
                jb = b3.tobytes() if ok3 else None
            LIVE_Q.put(('end', path, base, (f"FINAL: entradas={o['entradas_totales']}  alt={o['pct_alternancia']}%", jb), 1.0), timeout=5)
        except Exception: pass
    return o

# ---------------------------------------------------------------- reportes
ID_COLS = ['id_unico', 'genotipo', 'tratamiento', 'sexo', 'tiempo_meses']
COLS_LOCO = ['escala_px_cm', 'metodo_escala', 'distancia_total_m', 'velocidad_media_cm_s', 'velocidad_en_movimiento_cm_s',
             'tiempo_inmovil_s', 'pct_tiempo_inmovil', 'episodios_inmovilidad', 'episodio_inmovil_mas_largo_s',
             'tiempo_A_s', 'distancia_A_m', 'tiempo_inmovil_A_s', 'pct_inmovil_en_A',
             'tiempo_B_s', 'distancia_B_m', 'tiempo_inmovil_B_s', 'pct_inmovil_en_B',
             'tiempo_C_s', 'distancia_C_m', 'tiempo_inmovil_C_s', 'pct_inmovil_en_C',
             'tiempo_centro_s', 'distancia_centro_m', 'tiempo_inmovil_centro_s', 'pct_inmovil_en_centro',
             'rectitud', 'sinuosidad_deg_cm', 'giros_90_por_m', 'regresos_n', 'levantamientos_n', 'asomadas_total', 'archivo']
COLS_PAT = ['entradas_totales', 'n_tripletas', 'SAP_n', 'SAP_pct', 'AAR_n', 'AAR_pct', 'SAR_n', 'SAR_pct',
            'racha_alternancias_max', 'racha_alternancias_media', 'n_rachas_alternancia', 'interrupciones_n',
            'interrupciones_por_AAR', 'interrupciones_por_SAR', 'pct_recuperacion_inmediata', 'racha_errores_max',
            'estrategia', 'sesgo_giro_derecha', 'fuerza_sesgo_giro', 'SAP_esperado_por_sesgo_pct', 'alternancia_sobre_sesgo_pp',
            'P_repetir_giro', 'p_permutacion',
            'pct_giros_derecha', 'giro_constante_max', 'circuitos_repetitivos_n', 'vaiven_max', 'vaiven_repetitivo_n',
            'par_vaiven_dominante', 'motivos_frecuentes', 'entropia_brazos',
            'alt_min1_pct', 'alt_min2_pct', 'alt_min3_pct', 'entradas_min1', 'entradas_min2', 'entradas_min3',
            'trans_AA', 'trans_AB', 'trans_AC', 'trans_BA', 'trans_BB', 'trans_BC', 'trans_CA', 'trans_CB', 'trans_CC',
            'secuencia', 'tripletas', 'giros', 'archivo']
GLOSARIO = [
 ('SAP', 'Alternancia espontánea: tres entradas consecutivas a tres brazos distintos (p. ej. A-B-C), contadas en tripletas solapadas. % de alternancia = SAP / (entradas totales − 2) × 100 (Wall y Messier, 2000, 2002; Kraeuter et al., 2019). Azar: 22.2 % (2/9) si cada entrada eligiera al azar entre los tres brazos (6 de las 27 tripletas posibles) y 50 % si el animal nunca reentra al mismo brazo; ambos valores son una derivación propia.'),
 ('AAR', 'Regreso al brazo alterno: la tercera entrada repite el brazo de la primera (p. ej. A-B-A). Término de Wall y Messier (2002); en ABRIL-YMaze se expresa como % de las tripletas (SAP + AAR + SAR = 100 %), no como % del total de entradas como en ese trabajo, por lo que los valores no son directamente comparables.'),
 ('SAR', 'Regreso al mismo brazo: dos entradas consecutivas al mismo brazo dentro de la tripleta (p. ej. A-A-B o A-B-B). Término de Wall y Messier (2002); en ABRIL-YMaze se expresa como % de las tripletas (ver AAR).'),
 ('racha_alternancias', 'Número de tripletas SAP consecutivas sin interrupción.'),
 ('interrupciones', 'Veces que una racha de alternancias se rompe; se indica si la rompió un AAR o un SAR.'),
 ('pct_recuperacion_inmediata', '% de interrupciones seguidas inmediatamente por una alternancia (error aislado).'),
 ('racha_errores_max', 'Mayor número de tripletas no-SAP consecutivas.'),
 ('giros', 'Cada transición codificada como D (derecha = siguiente brazo en sentido antihorario de la Y), I (izquierda) o M (mismo brazo).'),
 ('giro_constante / circuitos_repetitivos', 'Giros iguales seguidos (DDDD o IIII): el animal recorre la Y en círculo (A→B→C→A…). Alterna, pero con una estrategia repetitiva de giro, no necesariamente por memoria.'),
 ('vaiven / vaiven_repetitivo', 'Giros alternados seguidos (DIDI): vaivén entre dos brazos (A→B→A→B). Es la forma repetitiva de interrumpir la alternancia.'),
 ('motivos_frecuentes', 'Las 3 secuencias de 4 giros más repetidas por el animal.'),
 ('SAP_esperado_por_sesgo_pct', 'Alternancia que tendría el animal si eligiera cada giro solo según su sesgo derecha/izquierda, sin recordar el brazo anterior: pD² + pI². (SAP ocurre cuando dos giros seguidos son iguales.)'),
 ('alternancia_sobre_sesgo_pp', 'SAP observado − SAP esperado por sesgo (puntos porcentuales). > 0: alterna más de lo que explica su sesgo = memoria de trabajo (evita el brazo recién visitado). ≈ 0: la alternancia se explica por la estrategia de giro. < 0: perseverativo / vaivén.'),
 ('sesgo_giro_derecha / fuerza_sesgo_giro', 'Proporción de giros a la derecha (0.5 = sin sesgo). Fuerza = |sesgo − 0.5| × 2 (0 = ninguno, 1 = siempre el mismo giro). Si un video estuviera espejado, derecha/izquierda se invierten; la fuerza no cambia.'),
 ('P_repetir_giro', 'Probabilidad de repetir el giro anterior (derecha tras derecha o izquierda tras izquierda).'),
 ('p_permutacion', 'Probabilidad de obtener por azar un SAP igual o mayor, barajando los giros del propio animal (conserva el sesgo, destruye el orden). Con 15-35 entradas por animal la potencia individual es baja: úsese sobre todo a nivel de grupo.'),
 ('estrategia', 'Clasificación descriptiva: memoria (exceso ≥ +10 pp), perseverativo / vaivén (≤ −10 pp), estrategia de giro (exceso < 10 pp y ≥ 70% de giros a un lado), sin patrón claro, o insuficiente (< 10 tripletas). Umbrales ajustables.'),
 ('entropia_brazos', 'Uniformidad del uso de los brazos (1 = uso igual de los tres; 0 = un solo brazo).'),
 ('alt_minN_pct', '% de alternancia en el minuto N de la prueba.'),
 ('tripletas', 'Cadena de tipos de tripleta en orden: S = SAP, a = AAR, r = SAR.'),
 ('inmovilidad', f"Velocidad < {AN.A['immob_speed_cm_s']} cm/s durante ≥ {AN.A['immob_min_s']} s (trayectoria suavizada {AN.A['smooth_s']} s)."),
 ('escala', f"px/cm calculada en cada video con el largo del brazo ({AN.A['arm_len_cm']} cm del centro de la Y a la pared del extremo). Si los extremos de los brazos quedan fuera del video, o el largo no es coherente con el ancho, se usa el ancho del corredor de aserrín (≈ {AN.A['ancho_aserrin_cm']} cm; precisión aprox. ±7%)."),
 ('control del aparato', 'Antes de analizar se verifica que la Y detectada sea completa y homogénea (tres brazos definidos, del mismo ancho y coherentes con la Y ajustada). Si no lo es, el video NO se analiza y se guarda la imagen qc/<video>_aparato_no_detectado.png para revisarla.'),
 ('verificación con el rastreo', 'Unas 4 veces por segundo se busca al ratón en todo el cuadro. Si aparece fuera de la zona de rastreo (brazo más largo de lo detectado) o no camina centrado en los brazos (Y desplazada), la Y se corrige y el video se rastrea de nuevo; el % que queda fuera se reporta en Control de calidad.'),
 ('IACG', 'Índice de Alternancia Corregido por Giro = (SAP observado − SAP esperado por el sesgo de giro) / (100 − SAP esperado). 1 = memoria de trabajo (alterna todo lo posible más allá de su sesgo), 0 = la alternancia se explica por el sesgo de giro, < 0 = perseverante. Índice propio de ABRIL-YMaze, con normalización tipo kappa (Cohen, 1960). Motivación: Bak et al. (2017) mostraron que la preferencia de giro eleva el % de alternancia; ellos proponen otra corrección (la entropía de la alternancia espontánea). Requiere ≥ 10 tripletas.'),
 ('zonas', 'A, B, C y centro con el mismo criterio de las entradas (cuerpo completo sin la cola dentro del brazo, ≈ cuatro patas).'),
 ('puntos del cuerpo', 'Cabeza, centro del cuerpo, base y punta de la cola en cada fotograma. La cola se reconoce como una línea delgada y oscura que nace de un extremo del cuerpo; la cabeza es el extremo opuesto. Sin cola visible, la cabeza se asigna combinando el sentido del movimiento, la forma del cuerpo (hocico más angosto) y la continuidad en el tiempo. Concordancia cola–cabeza = % de fotogramas con cola visible en que la cabeza queda en el extremo opuesto (control de calidad).'),
 ('rectitud / sinuosidad', 'Rectitud: distancia neta / distancia recorrida en episodios de locomoción ≥ 10 cm (1 = línea recta). Sinuosidad: cambio de dirección medio por cm (trayectoria remuestreada cada 2 cm).'),
 ('giros ≥ 90° / regresos', 'Cambios de dirección ≥ 90° (dentro de un episodio de locomoción o entre dos episodios separados por una detención), por metro recorrido. Regreso (vaivén): episodio que parte en dirección opuesta (> 135°) al anterior.'),
 ('índice de habituación', 'Distancia en el último minuto completo / distancia en el primero (< 1 = disminución de la actividad).'),
 ('levantamientos', 'Ratón erguido: la distancia cabeza–base de la cola baja a < 62 % de su valor típico en locomoción y la silueta se reduce, sin desplazarse (≥ 0.3 s). Estimación a partir de la vista cenital. Estimación no validada: se infiere de la silueta vista desde arriba con umbrales heurísticos y no se ha comparado con un observador.'),
 ('asomadas', 'La cabeza cruza la boca de un brazo (más allá del cruce de las paredes) mientras el cuerpo permanece en el centro (≥ 0.2 s) y no sigue una entrada a ese brazo: exploración sin entrar. Estimación no validada: se infiere de la silueta vista desde arriba con umbrales heurísticos y no se ha comparado con un observador.'),
 ('barridos de cabeza', 'Estando inmóvil, giros rápidos del eje cabeza–base de la cola (> 90 °/s durante ≥ 0.2 s). Estimación no validada: se infiere de la silueta vista desde arriba con umbrales heurísticos y no se ha comparado con un observador.'),
 ('posturas estiradas', 'Cuerpo > 1.25 veces su largo típico sin desplazarse (≥ 0.5 s): postura de evaluación de riesgo. Estimación. Estimación no validada: se infiere de la silueta vista desde arriba con umbrales heurísticos y no se ha comparado con un observador.')]

COLS_MAIN = ['id_unico', 'caja', 'animal', 'genotipo', 'tratamiento', 'sexo', 'set', 'tiempo_meses', 'fecha',
             'entradas_totales', 'alternancias', 'pct_alternancia', 'reentradas_mismo_brazo',
             'entradas_A', 'entradas_B', 'entradas_C', 'tiempo_A_s', 'tiempo_B_s', 'tiempo_C_s', 'tiempo_centro_s',
             'latencia_primera_entrada_s', 'primer_brazo', 'distancia_total_m', 'velocidad_media_cm_s', 'tiempo_inmovil_s',
             'SAP_pct', 'AAR_pct', 'SAR_pct', 'racha_alternancias_max', 'alternancia_sobre_sesgo_pp', 'estrategia',
             'inicio_prueba_s', 'duracion_analizada_s', 'pct_fotogramas_detectados', 'revisar', 'archivo']

def write_excel(rows, path, avisos=None, por_grupo=False):
    """Excel workbook with a professional finish (see abril_excel.py). At the end of the video analysis it is generated
    with the raw data only; the Análisis tab generates it with the assigned groups (por_grupo=True)."""
    import abril_excel as XL
    return XL.write_workbook(rows, path, P, AN.A, VERSION, GLOSARIO, avisos, por_grupo=por_grupo)

def write_pdf(rows, outdir, path):
    import matplotlib; matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    import pandas as pd
    df = pd.DataFrame(rows).sort_values(['tiempo_meses', 'caja', 'animal'], na_position='last')
    with PdfPages(path) as pdf:
        fig = plt.figure(figsize=(8.5, 11)); fig.text(0.08, 0.94, __import__('abril_edicion').etiqueta(VERSION) + ' · Laberinto en Y — alternancia espontánea', fontsize=14, weight='bold', color='#1F3F8C')
        try:
            lp = os.path.join(getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__))), 'abril_logo.png')
            lax = fig.add_axes([0.82, 0.885, 0.13, 0.1]); lax.imshow(plt.imread(lp)); lax.axis('off')
        except Exception:
            pass
        fig.text(0.08, 0.915, f'Animal Behavior Real-time Intelligent Lab-tracker · {__import__("abril_edicion").etiqueta(VERSION)}', fontsize=9, color='#2B8CC4')
        fig.text(0.08, 0.897, f'Humberto Martínez-Orozco · {time.strftime("%Y-%m-%d")} · {len(df)} videos', fontsize=9, color='0.4')
        meth = ("Tracking por sustracción de fondo (mediana) y detección del objeto oscuro de mayor área dentro de la plantilla en Y "
                "ajustada automáticamente. Inicio: 0.5 s después de que la mano sale del laberinto. Entrada: centroide a más de "
                f"{P['entry_mouth']}·hw + {P['entry_body']}·√área del ratón desde el centro sobre el eje del brazo (cuerpo completo sin la cola dentro, ≈ cuatro patas); salida: < {P['exit_body']}·√área. "
                "% alternancia = tripletas ABC distintas / (entradas − 2) × 100.")
        import textwrap
        fig.text(0.08, 0.86, textwrap.fill(meth, 105), fontsize=8, va='top')
        cols = ['id_unico', 'genotipo', 'tratamiento', 'sexo', 'tiempo_meses', 'entradas_totales', 'pct_alternancia',
                'duracion_analizada_s', 'revisar']
        lab = ['ID', 'Genotipo', 'Trat.', 'Sexo', 'Mes', 'Entradas', '% Alt.', 'Dur. (s)', 'Revisar']
        dd = df[cols].copy()
        dd['tiempo_meses'] = dd['tiempo_meses'].map(lambda v: '' if pd.isna(v) else str(int(v)))
        dd['revisar'] = dd['revisar'].fillna('').map(lambda v: 'sí (ver Excel)' if v else '')
        t = dd.fillna('').astype(str).values.tolist()
        per = 38
        for p0 in range(0, max(1, len(t)), per):
            if p0 > 0: fig = plt.figure(figsize=(8.5, 11))
            ax = fig.add_axes([0.05, 0.05, 0.9, 0.76 if p0 == 0 else 0.88]); ax.axis('off')
            chunk = t[p0:p0+per] or [['']*len(lab)]
            tb = ax.table(cellText=[[c[:22] for c in r] for r in chunk], colLabels=lab, loc='upper center', cellLoc='center',
                          colWidths=[0.2, 0.11, 0.1, 0.08, 0.06, 0.08, 0.08, 0.08, 0.12])
            tb.auto_set_font_size(False); tb.set_fontsize(7); tb.scale(1, 1.25)
            for (i, j), cell in tb.get_celld().items():
                if i == 0: cell.set_facecolor('#2F5597'); cell.set_text_props(color='white', weight='bold')
                elif chunk[i-1][-1]: cell.set_facecolor('#FCE4D6')
            pdf.savefig(fig); plt.close(fig)
        # apparatus pre-detection page (parameters fitted automatically in each video)
        pc = ['id_unico', 'resolucion', 'mapa_deteccion', 'geom_score', 'media_anchura_brazo_px', 'largo_brazo_px',
              'gris_aserrin', 'umbral_raton', 'area_raton_px', 'inicio_prueba_s']
        pl = ['ID', 'Resolución', 'Mapa', 'Ajuste', 'hw (px)', 'L (px)', 'Gris aserrín', 'Umbral', 'Área ratón', 'Inicio (s)']
        pt = df[[c for c in pc if c in df.columns]].fillna('').astype(str).values.tolist()
        for p0 in range(0, len(pt), 40):
            fig = plt.figure(figsize=(8.5, 11)); fig.text(0.06, 0.95, 'Predetección del aparato por video', fontsize=13, weight='bold')
            fig.text(0.06, 0.925, textwrap.fill("Para cada video se estima el fondo (mediana), se localiza el aserrín con el índice de amarillez "
                "(Otsu por video; si falla se prueban balance de blancos y brillo), y se ajusta una Y: centro, ángulos, media-anchura (hw) "
                "y largo (L) de brazo. El umbral del ratón es el 30% del gris del aserrín, y la luz se normaliza fotograma a fotograma. "
                "Ajuste = contraste del aserrín dentro vs. fuera de la Y (<0.6 = dudoso).", 120), fontsize=7.5, va='top')
            ax = fig.add_axes([0.04, 0.05, 0.92, 0.8]); ax.axis('off')
            tb = ax.table(cellText=[[c[:22] for c in r] for r in pt[p0:p0+40]], colLabels=pl, loc='upper center', cellLoc='center')
            tb.auto_set_font_size(False); tb.set_fontsize(6.5); tb.scale(1, 1.2)
            for (i, j), cell in tb.get_celld().items():
                if i == 0: cell.set_facecolor('#2F5597'); cell.set_text_props(color='white', weight='bold')
            pdf.savefig(fig); plt.close(fig)
        # plot by group if there is more than one group
        if df['genotipo'].nunique() + df['tratamiento'].nunique() > 2:
            fig, axs = plt.subplots(1, 2, figsize=(11, 5))
            df['grupo'] = [f"{g} / {t}" if (g or t) else 'Sin metadatos' for g, t in zip(df['genotipo'].fillna(''), df['tratamiento'].fillna(''))]
            for ax, var, yl in [(axs[0], 'pct_alternancia', '% alternancia'), (axs[1], 'entradas_totales', 'Entradas totales')]:
                gs = sorted(df['grupo'].unique())
                for k, gname in enumerate(gs):
                    v = pd.to_numeric(df.loc[df.grupo == gname, var], errors='coerce').dropna()
                    ax.bar(k, v.mean(), color='#9DB4DE', edgecolor='#2F5597', width=0.6)
                    ax.scatter(np.full(len(v), k) + np.random.uniform(-.12, .12, len(v)), v, color='#1F3864', s=14, zorder=3)
                _eje_letras(ax, gs); ax.set_ylabel(yl)
                ax.spines[['top', 'right']].set_visible(False)
            fig.tight_layout(rect=(0, 0.1, 1, 1)); _leyenda_letras(fig, gs, '#9DB4DE'); pdf.savefig(fig); plt.close(fig)
        # ---------------- new sections: locomotion, heat maps, patterns
        try:
            AN_pdf_pages(pdf, df, outdir)
        except Exception as e:
            fig = plt.figure(figsize=(8.5, 11)); fig.text(0.1, 0.9, f'No se pudieron generar las secciones de análisis: {e!r}', fontsize=9)
            pdf.savefig(fig); plt.close(fig)
        # quality-control sheets: 6 trajectories per page
        imgs = [(r['id_unico'], r['tiempo_meses'], os.path.join(outdir, 'qc', os.path.splitext(r['archivo'])[0] + '_trayectoria.png'), r)
                for _, r in df.iterrows()]
        for p0 in range(0, len(imgs), 6):
            fig, axs = plt.subplots(3, 2, figsize=(8.5, 11)); axs = axs.ravel()
            for ax in axs: ax.axis('off')
            for ax, (i, tm, f, r) in zip(axs, imgs[p0:p0+6]):
                if os.path.exists(f): ax.imshow(plt.imread(f)[..., ::-1] if f.endswith('.jpg') else plt.imread(f))
                ax.set_title(f"{i} · mes {tm} · {r['secuencia'][:30]}{'…' if len(r['secuencia'])>30 else ''}", fontsize=7)
            fig.suptitle('Control de calidad: trayectorias', fontsize=11); fig.tight_layout(); pdf.savefig(fig); plt.close(fig)

# ---------------------------------------------------------------- analysis pages in the PDF
def _groups(df):
    import pandas as pd
    lab = [f"{g} / {t}" if (g or t) else 'Sin metadatos' for g, t in zip(df['genotipo'].fillna(''), df['tratamiento'].fillna(''))]
    meses = df['tiempo_meses'].dropna().unique() if 'tiempo_meses' in df else []
    if len(meses) > 1:
        lab = [f"{l} · mes {int(m)}" if pd.notna(m) else l for l, m in zip(lab, df['tiempo_meses'])]
    return pd.Series(lab, index=df.index)

def _eje_letras(ax, gs):
    """Group X axis with letters (A, B, C…); full names go in the legend under the figure."""
    import abril_graf as GR
    ax.set_xticks(range(len(gs))); ax.set_xticklabels([GR.codigo(i) for i in range(len(gs))], fontsize=8, fontweight='bold')
    ax.tick_params(axis='x', length=0)


def _leyenda_letras(fig, gs, color, y=0.07):
    import abril_graf as GR
    GR.leyenda_grupos(fig, list(gs), [color] * len(gs), titulo='Grupos', fontsize=7.5, y=y)


def _dotbar(ax, df, grp, col, ylabel, color='#2a78d6'):
    import pandas as pd
    gs = sorted(grp.unique()); rng = np.random.default_rng(1)
    for k, gname in enumerate(gs):
        v = pd.to_numeric(df.loc[grp == gname, col], errors='coerce').dropna()
        if len(v):
            ax.bar(k, v.mean(), color=color, alpha=0.35, width=0.62, edgecolor='none')
            ax.errorbar(k, v.mean(), yerr=v.std(ddof=1) / np.sqrt(len(v)) if len(v) > 1 else 0, color='#1f2937', capsize=3, lw=1)
            ax.scatter(np.full(len(v), k) + rng.uniform(-.13, .13, len(v)), v, s=12, color=color, zorder=3, edgecolor='white', linewidth=0.5)
    _eje_letras(ax, gs)
    ax.set_ylabel(ylabel, fontsize=8); ax.tick_params(axis='y', labelsize=7)
    ax.spines[['top', 'right']].set_visible(False); ax.grid(axis='y', color='#e5e7eb', lw=0.6); ax.set_axisbelow(True)

def _save_group_heatmap(M, mask, R, vmax, name, n, outdir):
    """Mean heat map of a group as an individual JPEG (300 dpi)."""
    import matplotlib.pyplot as plt, re as _re
    from matplotlib.colors import PowerNorm
    fig, ax = plt.subplots(figsize=(4.4, 4.0))
    ax.imshow(np.where(mask, 0.93, 1.0), cmap='gray', vmin=0, vmax=1, extent=(-R, R, R, -R))
    im = ax.imshow(np.ma.masked_where(~mask, M), cmap='cividis', norm=PowerNorm(0.5, vmin=0, vmax=vmax), extent=(-R, R, R, -R))
    for lab, ang in [('A', 0), ('B', 240), ('C', 120)]:
        u = AN._unit(ang); ax.text(*(u*(AN.A['arm_len_cm'] + 5.5)), lab, ha='center', va='center', fontsize=11, weight='bold', color='#1f2937')
    ax.set_xlim(-R*1.2, R*1.2); ax.set_ylim(R*0.85, -R*1.15); ax.axis('off'); ax.set_title(f'{name}  (n={n})', fontsize=9)
    cb = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02); cb.set_label('% del tiempo por celda de 0.5 × 0.5 cm', fontsize=7); cb.ax.tick_params(labelsize=6)
    import unicodedata
    fn = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode()
    fn = _re.sub(r'[^A-Za-z0-9_-]+', '_', fn).strip('_')
    fig.tight_layout(); fig.savefig(os.path.join(outdir, 'mapas_calor', f'GRUPO_{fn}_mapa_calor.jpg'), dpi=AN.A['heat_dpi'], format='jpeg', pil_kwargs={'quality': 92})
    plt.close(fig)

def AN_pdf_pages(pdf, df, outdir):
    import matplotlib.pyplot as plt, pandas as pd
    grp = _groups(df); gs = sorted(grp.unique())
    # 1) locomotion and immobility
    fig, axs = plt.subplots(2, 2, figsize=(8.5, 11)); fig.suptitle('Locomoción e inmovilidad (media ± EE; puntos = animales)', fontsize=12, color='#1F3F8C')
    _dotbar(axs[0, 0], df, grp, 'distancia_total_m', 'Distancia total (m)')
    _dotbar(axs[0, 1], df, grp, 'velocidad_en_movimiento_cm_s', 'Velocidad en movimiento (cm/s)')
    _dotbar(axs[1, 0], df, grp, 'tiempo_inmovil_s', 'Tiempo inmóvil (s)', '#eb6834')
    ax = axs[1, 1]; zc = {'A': '#2a78d6', 'B': '#eb6834', 'C': '#1baf7a', 'centro': '#6b7280'}; w = 0.2
    for j, z in enumerate(['A', 'B', 'C', 'centro']):
        m = [pd.to_numeric(df.loc[grp == g_, f'distancia_{z}_m'], errors='coerce').mean() for g_ in gs]
        ax.bar(np.arange(len(gs)) + (j - 1.5)*w, m, width=w - 0.02, color=zc[z], label=z)
    _eje_letras(ax, gs); ax.set_ylabel('Distancia por zona (m, media)', fontsize=8)
    ax.legend(fontsize=7, frameon=False, ncol=4, loc='upper center', bbox_to_anchor=(0.5, 1.12)); ax.spines[['top', 'right']].set_visible(False)
    ax.tick_params(axis='y', labelsize=7)
    fig.text(0.07, 0.02, f"Inmovilidad: velocidad < {AN.A['immob_speed_cm_s']} cm/s durante ≥ {AN.A['immob_min_s']} s. Escala: brazo de {AN.A['arm_len_cm']} cm "
             "(centro de la Y → pared) medido en cada video. Valores por zona en la hoja Locomocion.", fontsize=7, color='0.35')
    fig.tight_layout(rect=(0, 0.1, 1, 0.96)); _leyenda_letras(fig, gs, '#2a78d6', y=0.085); pdf.savefig(fig); plt.close(fig)

    # 2) mean heat maps by group (canonical maze)
    dens = {}
    for idx, r in df.iterrows():
        f = os.path.join(outdir, 'mapas_calor', os.path.splitext(r['archivo'])[0] + '_canon.npz')
        if not os.path.exists(f): continue
        z = np.load(f); D, edges = AN.canonical_density(z['cxy'], float(z['dt']))
        if D.sum() > 0: dens.setdefault(grp[idx], []).append(D / D.sum())
    if dens:
        keys = [k for k in gs if k in dens]; nc = 1 if len(keys) == 1 else 2; nr = int(np.ceil(len(keys) / nc))
        fig, axs = plt.subplots(nr, nc, figsize=(8.5, min(11, 4.2*nr + 1.0)), squeeze=False)
        mask = AN.canonical_outline_mask(edges); R = edges[-1]
        vmax = max(np.percentile(np.mean(dens[k], axis=0)[mask], 99.5) for k in keys)
        for ax in axs.ravel(): ax.axis('off')
        for ax, k in zip(axs.ravel(), keys):
            M = np.mean(dens[k], axis=0) * 100; Mm = np.ma.masked_where(~mask, M)
            ax.imshow(np.where(mask, 0.93, 1.0), cmap='gray', vmin=0, vmax=1, extent=(-R, R, R, -R))
            from matplotlib.colors import PowerNorm
            im = ax.imshow(Mm, cmap='cividis', norm=PowerNorm(0.5, vmin=0, vmax=vmax*100), extent=(-R, R, R, -R))
            for lab, ang in [('A', 0), ('B', 240), ('C', 120)]:
                u = AN._unit(ang); ax.text(*(u*(AN.A['arm_len_cm'] + 5.5)), lab, ha='center', va='center', fontsize=9, color='#1f2937', weight='bold')
            ax.set_title(f"{k}  (n={len(dens[k])})", fontsize=9); ax.axis('off'); ax.set_xlim(-R*1.2, R*1.2); ax.set_ylim(R*0.85, -R*1.15)
            _save_group_heatmap(M, mask, R, vmax*100, k, len(dens[k]), outdir)
        cb = fig.colorbar(im, ax=axs.ravel().tolist(), fraction=0.03, pad=0.02, shrink=0.8); cb.set_label('% del tiempo por celda de 0.5 × 0.5 cm', fontsize=8); cb.ax.tick_params(labelsize=7)
        fig.suptitle('Mapas de calor promedio por grupo\n(laberinto normalizado en cm: A arriba, B abajo-izquierda, C abajo-derecha)', fontsize=11, color='#1F3F8C')
        pdf.savefig(fig); plt.close(fig)

    # 3) exploration patterns by group
    fig = plt.figure(figsize=(8.5, 11)); fig.suptitle('Patrones de exploración de los brazos', fontsize=12, color='#1F3F8C')
    ax = fig.add_axes([0.28, 0.72, 0.66, 0.17])
    left = np.zeros(len(gs))
    for k, col, lab in [('SAP_pct', AN.COL_SAP, 'SAP alternancia'), ('AAR_pct', AN.COL_AAR, 'AAR regreso al brazo alterno'), ('SAR_pct', AN.COL_SAR, 'SAR regreso al mismo brazo')]:
        v = np.array([pd.to_numeric(df.loc[grp == g_, k], errors='coerce').mean() for g_ in gs]); v = np.nan_to_num(v)
        ax.barh(range(len(gs)), v, left=left, color=col, edgecolor='white', linewidth=2, label=lab)
        for i_, (l_, w_) in enumerate(zip(left, v)):
            if w_ >= 7: ax.text(l_ + w_/2, i_, f'{w_:.0f}%', ha='center', va='center', fontsize=7, color='white', weight='bold')
        left += v
    ax.set_yticks(range(len(gs))); ax.set_yticklabels(gs, fontsize=7); ax.invert_yaxis(); ax.set_xlim(0, 100); ax.set_xlabel('% de tripletas (media del grupo)', fontsize=8)
    ax.legend(fontsize=7, frameon=False, ncol=3, loc='upper center', bbox_to_anchor=(0.5, 1.25)); ax.spines[['top', 'right']].set_visible(False); ax.tick_params(axis='x', labelsize=7)
    specs = [('racha_alternancias_max', 'Racha máxima de alternancias', AN.COL_SAP), ('interrupciones_por_AAR', 'Interrupciones por AAR (n)', AN.COL_AAR),
             ('interrupciones_por_SAR', 'Interrupciones por SAR (n)', AN.COL_SAR), ('vaiven_repetitivo_n', 'Vaivén repetitivo entre 2 brazos (n)', AN.COL_AAR),
             ('circuitos_repetitivos_n', 'Circuitos de giro constante (n)', AN.COL_SAP), ('pct_giros_derecha', '% giros a la derecha', '#6b7280')]
    for i_, (col, lab, c_) in enumerate(specs):
        ax = fig.add_axes([0.11 + (i_ % 2)*0.47, 0.545 - (i_ // 2)*0.195, 0.36, 0.105]); _dotbar(ax, df, grp, col, lab, c_)
        ax.set_title(lab, fontsize=8, loc='left'); ax.set_ylabel('')
        if col == 'pct_giros_derecha': ax.axhline(50, color='#9ca3af', lw=0.8, ls='--')
    fig.text(0.07, 0.025, "SAP = A-B-C; AAR = A-B-A; SAR = A-A. Circuito = giros iguales seguidos (DDDD: recorre la Y en círculo).\n"
             "Vaivén = giros alternados (DIDI: va y viene entre dos brazos). Definiciones completas en la hoja Glosario del Excel.", fontsize=7, color='0.35')
    pdf.savefig(fig); plt.close(fig)

    # 3b) memory vs turn strategy
    fig = plt.figure(figsize=(8.5, 11)); fig.suptitle('¿Alternancia por memoria o por estrategia de giro?', fontsize=12, color='#1F3F8C')
    ax = fig.add_axes([0.12, 0.52, 0.8, 0.36])
    p = np.linspace(0, 1, 200); ax.plot(p*100, 100*(p**2 + (1-p)**2), color='#6b7280', lw=1.5, ls='--', label='esperado solo por sesgo de giro')
    ax.fill_between(p*100, 100*(p**2 + (1-p)**2) + AN.A['exceso_memoria_pp'], 100, color='#2a78d6', alpha=0.06, lw=0)
    ax.text(50, 96, 'zona de memoria (≥ +10 pp sobre lo esperado)', ha='center', fontsize=7, color='#1c5cab')
    mk = ['o', 's', '^', 'D', 'v', 'P', 'X', '*']
    for j_, g_ in enumerate(gs):
        d_ = df[grp == g_]
        xv = pd.to_numeric(d_['sesgo_giro_derecha'], errors='coerce')*100; yv = pd.to_numeric(d_['SAP_pct'], errors='coerce')
        ax.scatter(xv, yv, s=34, marker=mk[j_ % len(mk)], color='#2a78d6', edgecolor='white', linewidth=0.6, label=g_, zorder=3, alpha=0.85)
    ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.set_xlabel('% de giros a la derecha (sesgo de giro)', fontsize=8); ax.set_ylabel('% de alternancia (SAP) observado', fontsize=8)
    ax.axvline(50, color='#e5e7eb', lw=0.8, zorder=0); ax.tick_params(labelsize=7); ax.spines[['top', 'right']].set_visible(False)
    ax.legend(fontsize=7, frameon=False, loc='lower center', ncol=2)
    ax2 = fig.add_axes([0.12, 0.25, 0.36, 0.17]); _dotbar(ax2, df, grp, 'alternancia_sobre_sesgo_pp', '', '#2a78d6')
    ax2.axhline(0, color='#6b7280', lw=0.8); ax2.set_title('Alternancia sobre el sesgo de giro (pp)', fontsize=8, loc='left')
    ax3 = fig.add_axes([0.58, 0.25, 0.36, 0.17]); _dotbar(ax3, df, grp, 'fuerza_sesgo_giro', '', '#6b7280')
    ax3.set_title('Fuerza del sesgo de giro (0–1)', fontsize=8, loc='left')
    cats = ['memoria', 'estrategia de giro', 'perseverativo', 'sin patrón', 'insuficiente']
    tab = [[g_] + [str(int(df.loc[grp == g_, 'estrategia'].fillna('').str.startswith(c_).sum())) for c_ in cats] for g_ in gs]
    ax4 = fig.add_axes([0.08, 0.08, 0.86, 0.1]); ax4.axis('off')
    tb = ax4.table(cellText=tab, colLabels=['Grupo'] + ['Memoria', 'Estr. de giro', 'Perseverativo', 'Sin patrón', 'Insuficiente'], loc='center', cellLoc='center')
    tb.auto_set_font_size(False); tb.set_fontsize(7); tb.scale(1, 1.3)
    for (i_, j_), c_ in tb.get_celld().items():
        if i_ == 0: c_.set_facecolor('#1F3F8C'); c_.set_text_props(color='white', weight='bold')
    fig.text(0.08, 0.03, "Curva: alternancia de un animal que solo sigue su preferencia de giro, sin recordar el brazo anterior (pD² + pI²).\n"
             "Por encima: alterna más de lo que explica su sesgo (memoria de trabajo). Sobre la curva: estrategia de giro.\n"
             "Por debajo: perseverancia / vaivén. Tabla: número de animales por estrategia (clasificación descriptiva).", fontsize=6.8, color='0.35')
    pdf.savefig(fig); plt.close(fig)

    # 4) triplet barcode per animal (where and how alternations are interrupted)
    dd = df.assign(_g=grp).sort_values(['_g', 'id_unico'])
    per = 34
    for p0 in range(0, len(dd), per):
        chunk = dd.iloc[p0:p0+per]
        fig = plt.figure(figsize=(8.5, 11)); ax = fig.add_axes([0.3, 0.07, 0.66, 0.85])
        T = 0
        for i_, (_, r) in enumerate(chunk.iterrows()):
            tr = r.get('tripletas') or ''; tt = json.loads(r.get('tiempos_tripletas') or '[]')
            for ch, t_ in zip(tr, tt):
                ax.plot([t_, t_], [i_ - 0.36, i_ + 0.36], color={'S': AN.COL_SAP, 'a': AN.COL_AAR, 'r': AN.COL_SAR}[ch], lw=2.2, solid_capstyle='butt')
            T = max(T, float(r.get('duracion_analizada_s') or 0))
        ax.set_yticks(range(len(chunk)))
        ax.set_yticklabels([f"{r['id_unico'][:22]}  ({r['_g'][:20]})" for _, r in chunk.iterrows()], fontsize=6)
        ax.set_ylim(len(chunk) - 0.5, -0.5); ax.set_xlim(0, max(T, 60)); ax.set_xlabel('tiempo de prueba (s)', fontsize=8)
        ax.spines[['top', 'right', 'left']].set_visible(False); ax.tick_params(axis='y', length=0); ax.tick_params(axis='x', labelsize=7)
        for x_ in range(60, int(max(T, 60)) + 1, 60): ax.axvline(x_, color='#e5e7eb', lw=0.8, zorder=0)
        fig.text(0.3, 0.955, 'Secuencia de tripletas por animal', fontsize=11, color='#1F3F8C')
        for j_, (lab, c_) in enumerate([('SAP alternancia', AN.COL_SAP), ('AAR regreso al brazo alterno', AN.COL_AAR), ('SAR regreso al mismo brazo', AN.COL_SAR)]):
            fig.patches.append(plt.Rectangle((0.3 + j_*0.22, 0.935), 0.012, 0.008, color=c_, transform=fig.transFigure, figure=fig))
            fig.text(0.316 + j_*0.22, 0.935, lab, fontsize=7)
        pdf.savefig(fig); plt.close(fig)

    # 5) individual heat maps (6 per page)
    ims = [(r['id_unico'], os.path.join(outdir, 'mapas_calor', os.path.splitext(r['archivo'])[0] + '_mapa_calor_prev.png')) for _, r in dd.iterrows()]
    ims = [x for x in ims if os.path.exists(x[1])]
    for p0 in range(0, len(ims), 6):
        fig, axs = plt.subplots(3, 2, figsize=(8.5, 11)); axs = axs.ravel()
        for ax in axs: ax.axis('off')
        for ax, (i_, f_) in zip(axs, ims[p0:p0+6]): ax.imshow(plt.imread(f_))
        fig.suptitle('Mapas de calor individuales (permanencia; azul = poco, amarillo = mucho)', fontsize=10, color='#1F3F8C')
        fig.tight_layout(); pdf.savefig(fig); plt.close(fig)

# ---------------------------------------------------------------- per-folder geometry
def useful_frames(cap, dur=180):
    """Useful frames: start search + test + margin (protects against hour-long videos
    or videos whose duration is recorded wrongly in the file)."""
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); fps = cap.get(cv2.CAP_PROP_FPS) or 30
    if not (0 < fps < 1000): fps = 30.0
    lim = int((P['start_search_s'] + (dur or 600) + 30) * fps)
    return min(n, lim) if n > 0 else lim

def _fit_one(v):
    cap = cv2.VideoCapture(v); n = useful_frames(cap)
    bg = background(cap, n, path=v); cap.release(); g = fit_geometry(bg)
    try: g['_ok'] = geometry_check(bg, g)[0]
    except Exception: g['_ok'] = False
    return g

def folder_geometries(vids, k=3, log=print):
    """Fallback: each video is fitted separately, but if its fit is doubtful (shadows, reflections)
    the best fit among up to k videos from the same folder is used."""
    by = {}
    for v in vids: by.setdefault(os.path.dirname(v), []).append(v)
    out = {}
    for d, vs in by.items():
        sel = [vs[int(i)] for i in np.linspace(0, len(vs)-1, min(k, len(vs)))]
        gs = [_fit_one(v) for v in sel]
        good = [g for g in gs if g.get('_ok')] or gs          # only fits that passed the Y check
        out[d] = dict(max(good, key=lambda g: g['score']))
        out[d]['hw'] = float(np.median([g['hw'] for g in good])); out[d]['L'] = float(np.median([g['L'] for g in good]))
        if not any(g.get('_ok') for g in gs): out[d]['score'] = min(out[d]['score'], 0.0)   # not usable as a fallback
        log(f'Geometría {os.path.basename(d)}: centro=({out[d]["c"][0]:.0f},{out[d]["c"][1]:.0f}) hw={out[d]["hw"]:.1f} px, L={out[d]["L"]:.0f} px, ajuste={out[d]["score"]:.2f}')
    return out

# ---------------------------------------------------------------- batch execution (CLI and GUI)
VIDEO_EXTS = ('.mp4', '.avi', '.mov', '.mkv', '.MP4', '.AVI', '.MOV', '.MKV')

def _job(a):
    global LIVE_Q, PARTES
    args, params, live_q = a[:3]
    P.update(params); LIVE_Q = live_q
    if len(a) > 3: AN.A.update(a[3])                               # child processes receive the current parameters
    if len(a) > 4: PARTES = a[4]                                   # parallel segments for each video
    global NUCLEOS, HILOS_DEC
    if len(a) > 5:
        NUCLEOS = a[5]
        if PARTES <= 1 and a[6] > 1:                                # several videos at once: the threads are shared out
            HILOS_DEC = max(1, NUCLEOS); cv2.setNumThreads(max(1, NUCLEOS))
    try: return process(*args)
    except VideoAbortado as e: return dict(archivo=os.path.basename(args[0]), carpeta=os.path.basename(os.path.dirname(args[0])), error=str(e), abortado=True)
    except Exception as e: return dict(archivo=os.path.basename(args[0]), carpeta=os.path.basename(os.path.dirname(args[0])), error=repr(e))
    finally:
        _cerrar_pool_tramos()          # segment processes are closed at the end of each video (otherwise shutdown hangs)

def _dup_key(stem):
    up = re.split(r'_PRUEBA', stem.upper())[0]
    return re.sub(r'[^A-Z0-9]', '', up), re.findall(r'(?:^|_)R(\d+)(?:_|$)', stem.upper())

def find_duplicates(vids):
    """Detects the same test saved in two formats (e.g. the original .mp4 and an exported/trimmed .avi in a
    subfolder). The .mp4 is kept (complete video, with the mouse placement) and the copy is skipped."""
    import difflib
    mp4 = [v for v in vids if v.lower().endswith('.mp4')]; dup = {}
    for v in vids:
        if v in mp4: continue
        kv, rv = _dup_key(os.path.splitext(os.path.basename(v))[0]); dv = os.path.dirname(v)
        for m in mp4:
            dm = os.path.dirname(m)
            if dm not in (dv, os.path.dirname(dv)): continue
            km, rm = _dup_key(os.path.splitext(os.path.basename(m))[0])
            if rv == rm and difflib.SequenceMatcher(None, kv, km).ratio() >= 0.9:
                dup[v] = m; break
    return dup

def find_videos(entradas, exts=VIDEO_EXTS, dedupe=False):
    # order of addition: entries in the given order; within each folder, alphabetical order
    vids, seen = [], set()
    for e in entradas:
        if os.path.isfile(e): fs = [e]
        elif os.path.isdir(e):
            fs = sorted(f for f in glob.glob(os.path.join(e, '**', '*'), recursive=True)
                        if f.endswith(exts) and 'videos_qc' not in f and 'resultados_ymaze' not in f and 'resultados_ABRIL' not in f)
        else: fs = []
        for f in fs:
            f = os.path.normpath(f)
            if os.path.normcase(f) not in seen: seen.add(os.path.normcase(f)); vids.append(f)
    if dedupe:
        dup = find_duplicates(vids)
        return [v for v in vids if v not in dup], dup
    return vids

def default_output(entradas):
    """One folder: results inside it. Several folders: in the folder that contains them all."""
    ds = [os.path.dirname(e) if os.path.isfile(e) else e for e in entradas] or ['.']
    if len(set(os.path.normcase(os.path.abspath(d)) for d in ds)) == 1:
        return os.path.join(ds[0], 'resultados_ABRIL')
    try: base = os.path.commonpath([os.path.abspath(d) for d in ds])
    except ValueError: base = ds[0]                          # different drives (C:, D:): the first one is used
    if os.path.dirname(base) == base: base = ds[0]           # drive root: the first folder is used
    return os.path.join(base, 'resultados_ABRIL')

def run_batch(entradas, salida=None, duracion=180, video_qc=False, procesos=None, px_por_cm=None,
              solo_nuevos=False, log=print, progress=None, stop=None, live_q=None, omitir_duplicados=True, meta=None,
              ordenar=None, forzar=(), excel=True, manuales=None, previas=None):
    """Processes all videos in the order in which they were added. log(text), progress(done, total) and stop
    (threading.Event) are optional. meta(row): completes each row with the session's validated data;
    ordenar(jsonl_path): rewrites the results in the session's order."""
    procesos = procesos or max(1, (os.cpu_count() or 2) - 1)
    avisos = []
    if omitir_duplicados:
        vids, dups = find_videos(entradas, dedupe=True)
        for v, m in dups.items():
            log(f'Omitido (misma prueba que {os.path.basename(m)}): {os.path.basename(v)}')
            avisos.append(f'Video omitido por ser copia de la misma prueba: {os.path.basename(os.path.dirname(v))}/{os.path.basename(v)} '
                          f'(se analizó {os.path.basename(m)})')
    else:
        vids = find_videos(entradas)
    out = salida or default_output(entradas); os.makedirs(out, exist_ok=True)
    cache = os.path.join(out, 'resultados.jsonl'); done = {}
    # key of each video: its full path (two folders can hold videos with the same name); old results
    # without a path are identified by the file name
    def _k(ruta=None, archivo=None):
        return os.path.normcase(os.path.abspath(ruta)) if ruta else (archivo or '').lower()
    rutas_v = {_k(v) for v in vids}
    if solo_nuevos and os.path.exists(cache):
        for line in open(cache, encoding='utf-8'):
            try:
                d = json.loads(line)
                if 'error' in d: continue
                # a result is valid only for the video at that same path: a video with the same name in another folder
                # (e.g. another download of the same videos) is a different video and stays pending.
                done[_k(d.get('ruta'), d['archivo'])] = d
            except Exception: pass
        # forzar: file names or paths of the videos that must be reanalysed
        fzb = {os.path.basename(str(b)).lower() for b in forzar}
        for k_ in [k_ for k_, d in done.items() if d.get('archivo', '').lower() in fzb]:
            done.pop(k_, None)
    ferr = os.path.join(out, 'videos_detenidos.jsonl')
    # Videos that stopped in an earlier analysis (e.g. apparatus not detected before it was adjusted and validated)
    # remain pending and are retried, also under «solo pendientes».
    if os.path.exists(ferr):
        if solo_nuevos:
            antes = set()
            for line in open(ferr, encoding='utf-8'):
                try:
                    d = json.loads(line)
                    if d.get('abortado') and d['archivo'] not in done: antes.add(d['archivo'])
                except Exception: pass
            antes &= {os.path.basename(v) for v in vids}
            if antes:
                log(f'{len(antes)} videos que se detuvieron en un análisis anterior se vuelven a analizar: ' + ', '.join(sorted(antes)))
        try: os.remove(ferr)
        except OSError: pass
    todo = [v for v in vids if _k(v) not in done and os.path.basename(v).lower() not in done]
    log(f'{len(vids)} videos encontrados; se procesarán {len(todo)} con {procesos} procesos.')
    rows = dict(done)
    if todo:
        log('Predetección del aparato por carpeta…')
        sin_manual = [v for v in todo if os.path.normcase(os.path.abspath(v)) not in
                      {os.path.normcase(os.path.abspath(k)) for k in (manuales or {})}]
        # if «Detección y validación» already detected the apparatus of a folder's videos, that detection is reused
        # as the folder's fallback (no video is read again)
        geoms = {}
        prev = {os.path.normcase(os.path.abspath(k)): g for k, g in (previas or {}).items() if g}
        por_c = {}
        for v in sin_manual:
            por_c.setdefault(os.path.dirname(v), []).append(v)
        faltan = []
        for dct, vs in por_c.items():
            gs_ = [prev[os.path.normcase(os.path.abspath(v))] for v in vs if os.path.normcase(os.path.abspath(v)) in prev]
            if gs_:
                b = dict(max(gs_, key=lambda x: x.get('score', 0)))
                b['hw'] = float(np.median([x['hw'] for x in gs_])); b['L'] = float(np.median([x['L'] for x in gs_]))
                b['Ls'] = b.get('Ls') or [b['L']] * 3; b.setdefault('roi_L', None)
                geoms[dct] = b
                log(f'Geometría {os.path.basename(dct)}: tomada de «Detección y validación» ({len(gs_)} videos)')
            else:
                faltan += vs
        if faltan:
            geoms.update(folder_geometries(faltan, log=log))
        man = {os.path.normcase(os.path.abspath(k)): g for k, g in (manuales or {}).items()}
        # cores: «videos en paralelo» video processes and, within each one, segments of the same video in parallel
        nucleos = max(1, int(os.environ.get('ABRIL_NUCLEOS') or ((os.cpu_count() or 2) - 1)))
        partes = max(1, nucleos // max(1, min(procesos, len(todo))))
        if partes > 1:
            log(f'Cada video se mide en {partes} tramos en paralelo ({nucleos} núcleos disponibles).')
        if prev:
            n_prev = sum(1 for v in todo if os.path.normcase(os.path.abspath(v)) in prev and os.path.normcase(os.path.abspath(v)) not in man)
            if n_prev:
                log(f'{n_prev} videos usan el aparato ya detectado en «Detección y validación» (no se vuelve a detectar).')
        jobs = [((v, out, duracion, video_qc, px_por_cm, geoms.get(os.path.dirname(v)), man.get(os.path.normcase(os.path.abspath(v))),
                  prev.get(os.path.normcase(os.path.abspath(v)))),
                 dict(P), live_q, dict(AN.A), partes, max(1, nucleos // max(1, min(procesos, len(todo)))), procesos) for v in todo]
        if progress: progress(0, len(jobs))
        from concurrent.futures import wait, FIRST_COMPLETED
        ex = ProcessPoolExecutor(procesos); stopped = False; k = 0
        fh = open(cache, 'a' if solo_nuevos else 'w', encoding='utf-8')
        try:
            pending = {ex.submit(_job, j): j[0][0] for j in jobs}
            while pending:
                done_set, _ = wait(list(pending), timeout=0.5, return_when=FIRST_COMPLETED)
                for f in done_set:
                    vpath = pending.pop(f); k += 1
                    try: o = f.result()
                    except Exception as e: o = dict(archivo=os.path.basename(vpath), error=repr(e))
                    if progress: progress(k, len(jobs))
                    if 'error' in o:
                        log(f'[{k}/{len(jobs)}] DETENIDO/ERROR {o["archivo"]}: {o["error"]}')
                        avisos.append(f'No se analizó el video {o.get("carpeta", "")}/{o["archivo"]}: {o["error"]}')
                        with open(os.path.join(out, 'videos_detenidos.jsonl'), 'a', encoding='utf-8') as fe:
                            fe.write(json.dumps(o, ensure_ascii=False, default=str) + '\n')
                        continue
                    if meta: meta(o)
                    rows[_k(o.get('ruta'), o['archivo'])] = o; fh.write(json.dumps(o, ensure_ascii=False, default=str) + '\n'); fh.flush()
                    vel = ''
                    if o.get('segundos_proceso') and o.get('duracion_analizada_s'):
                        vel = f"  [{o['segundos_proceso']:.0f} s de proceso = {o['segundos_proceso'] / max(1.0, o['duracion_analizada_s'] + o.get('inicio_prueba_s', 0)):.2f} × la duración leída]"
                    log(f"[{k}/{len(jobs)}] {o['id_unico']}  entradas={o['entradas_totales']}  alt={o['pct_alternancia']}%{vel}  {o['revisar']}")
                if stop is not None and stop.is_set():
                    stopped = True; break
        finally:
            fh.close()
            if stopped:
                faltan = sorted(os.path.basename(v) for v in pending.values())
                for p_ in list(getattr(ex, '_processes', {}).values()):
                    try: p_.terminate()
                    except Exception: pass
                ex.shutdown(wait=False, cancel_futures=True)
                log(f'Análisis detenido por el usuario: {len(rows)} videos terminados se incluyen en el reporte; '
                    f'{len(faltan)} quedaron sin analizar.')
                avisos.append(f'Análisis detenido por el usuario. Videos sin analizar ({len(faltan)}): ' + ', '.join(faltan))
            else:
                ex.shutdown(wait=True)
    rows = list(rows.values())
    if meta:
        for o in rows: meta(o)
    pos = {os.path.basename(v): i for i, v in enumerate(vids)}
    rows.sort(key=lambda o: (o.get('orden') or 10 ** 6, pos.get(o.get('archivo'), 10 ** 6)))
    if ordenar and os.path.exists(cache): ordenar(cache)
    by = {}
    for o in rows: by.setdefault(o.get('carpeta'), []).append(o)
    for grp in by.values():
        med = np.median([o['media_anchura_brazo_px'] for o in grp])
        for o in grp:
            if len(grp) >= 3 and abs(o['media_anchura_brazo_px'] - med) > 0.12*med and 'ancho de brazo' not in o['revisar']:
                o['revisar'] = '; '.join(x for x in [o['revisar'], f"ancho de brazo atípico vs. carpeta ({o['media_anchura_brazo_px']} vs {med:.1f} px)"] if x)
    res = {}
    if rows and not excel:
        # session: only each video's data are saved; the Excel, plots and reports are generated in «Reportes»
        res['jsonl'] = cache
        log(f'Listo: datos de {len(rows)} videos guardados. Los reportes se generan en la pestaña «Reportes».')
    elif rows:
        log('Generando el Excel con los datos crudos…')
        res['excel'] = os.path.join(out, 'ABRIL_Ymaze_resultados.xlsx'); res['jsonl'] = cache
        write_excel(rows, res['excel'], avisos)
        log('Listo: ' + res['excel'])
    res['salida'] = out; res['n'] = len(rows); res['avisos'] = avisos
    return res

def _check_one(v):
    try:
        cap = cv2.VideoCapture(v); n = useful_frames(cap); bg = background(cap, n, path=v); cap.release()
        try:
            g = choose_geometry(bg); ok, msg = True, f"ajuste {g['score']:.2f}"
        except VideoAbortado as e:
            g = fit_geometry(bg); ok, msg = False, str(e).split(': video no analizado')[0]
        im = bg.copy(); draw_maze(im, g, 1.0)
        s = 300 / max(im.shape[:2]); im = cv2.resize(im, None, fx=s, fy=s)
        return v, ok, msg, im
    except Exception as e:
        return v, False, f'no se pudo leer el video ({e})', None

def check_apparatus(entradas, salida=None, log=print, progress=None, procesos=None, stop=None):
    """Preliminary review (no analysis): detects the apparatus in every video and generates JPG contact sheets
    (green = complete, homogeneous Y, will be analysed; red = will not be analysed) and a list of videos to review."""
    vids = find_videos(entradas); out = salida or default_output(entradas); os.makedirs(out, exist_ok=True)
    procesos = procesos or max(1, (os.cpu_count() or 2) - 1); res = []
    log(f'Revisión del aparato en {len(vids)} videos…')
    with ProcessPoolExecutor(procesos) as ex:
        for k, r in enumerate(ex.map(_check_one, vids), 1):
            res.append(r); v, ok, msg = r[:3]
            log(f"[{k}/{len(vids)}] {'OK ' if ok else 'REVISAR'}  {os.path.basename(os.path.dirname(v))}/{os.path.basename(v)}  {'' if ok else msg}")
            if progress: progress(k, len(vids))
            if stop is not None and stop.is_set(): break
    tiles = []
    for i, (v, ok, msg, im) in enumerate(res, 1):
        t = np.full((340, 300, 3), 255, np.uint8)
        if im is not None: t[:im.shape[0], :im.shape[1]] = im[:300, :300]
        col = (0, 150, 0) if ok else (0, 0, 210)
        cv2.rectangle(t, (0, 0), (299, 339), col, 3)
        cv2.putText(t, f"{i}. {'OK' if ok else 'REVISAR'}", (6, 318), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 2, cv2.LINE_AA)
        cv2.putText(t, os.path.basename(v)[:44], (6, 334), cv2.FONT_HERSHEY_SIMPLEX, 0.33, (0, 0, 0), 1, cv2.LINE_AA)
        tiles.append(t)
    pages = []
    for p0 in range(0, len(tiles), 20):
        pg = tiles[p0:p0+20]
        while len(pg) % 5: pg.append(np.full_like(tiles[0], 255))
        sheet = np.vstack([np.hstack(pg[j:j+5]) for j in range(0, len(pg), 5)])
        f = os.path.join(out, f'revision_aparato_{p0//20 + 1:02d}.jpg'); cv2.imwrite(f, sheet, [cv2.IMWRITE_JPEG_QUALITY, 85]); pages.append(f)
    malos = [(i, v, msg) for i, (v, ok, msg, _) in enumerate(res, 1) if not ok]
    with open(os.path.join(out, 'revision_aparato.txt'), 'w', encoding='utf-8') as fh:
        fh.write(f'Revisión del aparato: {len(res) - len(malos)} de {len(res)} videos con Y completa y homogénea.\n\n')
        for i, v, msg in malos: fh.write(f'{i}. {v}\n   {msg}\n')
    log(f'{len(res) - len(malos)} de {len(res)} videos listos para analizar; {len(malos)} por revisar. Hojas: {out}')
    return dict(salida=out, paginas=pages, n=len(res), malos=len(malos))

def report_from_saved(carpeta_resultados, log=print, meta=None):
    """Rescue: generates the Excel and the PDF from the finished videos saved in resultados.jsonl
    (one row is written as each video finishes), even if the analysis was interrupted."""
    cache = os.path.join(carpeta_resultados, 'resultados.jsonl')
    if not os.path.exists(cache): raise FileNotFoundError(f'No existe {cache}')
    rows = {}; malas = 0
    for line in open(cache, encoding='utf-8'):
        try: d = json.loads(line); rows[os.path.normcase(d.get('ruta') or d['archivo'])] = d
        except Exception: malas += 1
    rows = list(rows.values())
    if meta:
        for o in rows: meta(o)
    avisos = [] if meta else ['Reporte generado a partir de resultados guardados (análisis interrumpido).']
    if malas: avisos.append(f'{malas} renglón(es) incompletos en resultados.jsonl se ignoraron.')
    ferr = os.path.join(carpeta_resultados, 'videos_detenidos.jsonl')
    if os.path.exists(ferr):
        for line in open(ferr, encoding='utf-8'):
            try: o = json.loads(line); avisos.append(f'No se analizó el video {o.get("carpeta", "")}/{o["archivo"]}: {o["error"]}')
            except Exception: pass
    if not rows: raise ValueError('resultados.jsonl no contiene videos terminados.')
    log(f'{len(rows)} videos terminados encontrados; generando el Excel…')
    res = dict(excel=os.path.join(carpeta_resultados, 'ABRIL_Ymaze_resultados.xlsx'), jsonl=cache, salida=carpeta_resultados, n=len(rows))
    write_excel(rows, res['excel'], avisos)
    log('Listo: ' + res['excel'])
    return res

def geometria_serializable(g, shape=None):
    out = dict(c=[round(float(g['c'][0]), 2), round(float(g['c'][1]), 2)], dirs=[round(float(d), 2) for d in g['dirs']],
               hw=round(float(g['hw']), 2), L=round(float(g['L']), 2), Ls=[round(float(x), 2) for x in arm_lengths(g)],
               score=round(float(g.get('score', 1.0)), 3))
    for k in ('mapa', 'brazo_cortado', 'ancho_brazos_px'):
        if g.get(k) is not None:
            out[k] = g[k]
    if shape is not None:
        out['res'] = [int(shape[1]), int(shape[0])]
    return out


def preview_aparato(path, manual=None, size=520):
    """Detection and validation: detects the apparatus in a video (or uses the manual adjustment) and returns
    (preview PNG, info, BGR background, serialisable automatic geometry)."""
    cap = cv2.VideoCapture(path); n = useful_frames(cap)
    bg = background(cap, n, path=path); cap.release()
    if bg is None or not bg.size:
        raise ValueError('no se pudo leer el video')
    ok = True; motivo = ''
    try:
        g = choose_geometry(bg)
    except VideoAbortado as e:
        g = getattr(e, 'g', None) or fit_geometry(bg); ok = False
        motivo = str(e).split(': video no analizado')[0]
    auto = geometria_serializable(g, bg.shape)
    data, info = previa_render(bg, auto, ok, motivo, manual, size)
    return data, info, bg, auto


def previa_render(bg, auto, ok=True, motivo='', manual=None, size=520):
    """Preview image and text from the background and the apparatus (automatic or adjusted by hand). Nothing is
    detected again: with the saved background, a manual adjustment is shown instantly."""
    g = geometria_desde_manual(auto, bg.shape); g['score'] = auto.get('score', 1.0)
    gd = geometria_desde_manual(manual, bg.shape) if manual else g
    s = max(1.0, size / max(bg.shape[:2]))
    im = cv2.resize(bg, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC); draw_maze(im, gd, s)
    ok2, buf = cv2.imencode('.png', im)
    if manual:
        texto = ("Aparato ajustado a mano. Cada brazo (zona de color) empieza al ras del lado del triángulo central; "
                 f"media-anchura del corredor {gd['hw']:.1f} px, largo de los brazos {', '.join('%.0f' % x for x in gd['Ls'])} px.")
    elif ok:
        texto = (f"Y completa y homogénea (ajuste {g['score']:.2f}). Cada brazo (zona de color) empieza al ras del lado del "
                 f"triángulo central. Media-anchura del corredor {g['hw']:.1f} px; largo de los brazos "
                 f"{', '.join('%.0f' % x for x in arm_lengths(g))} px.")
    else:
        texto = (f"La detección automática no pasó el control ({motivo}). Ajuste el aparato a mano o cópielo de otra muestra "
                 "grabada con la misma cámara; si no, este video no se analizará.")
    info = dict(ok=bool(ok or manual), ok_auto=bool(ok), motivo=motivo, texto=texto, auto=auto, ver=VERSION_DETECCION,
                aparato=dict(score=auto['score'], hw=auto['hw']))
    return buf.tobytes(), info


def preview(path):
    """Apparatus pre-detection image for one video (background + fitted Y + entry lines)."""
    cap = cv2.VideoCapture(path); n = useful_frames(cap)
    bg = background(cap, n, path=path); cap.release()
    g = fit_geometry(bg); g.setdefault('area_raton_mediana', (1.3*g['hw'])**2)
    pad = int(0.08*bg.shape[1]); bgp = cv2.copyMakeBorder(bg, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    gp = dict(g); gp['c'] = [g['c'][0]+pad, g['c'][1]+pad]
    s = max(1.0, 560 / bgp.shape[1]); im = cv2.resize(bgp, None, fx=s, fy=s); draw_maze(im, gp, s)
    return im, g

def main():
    ap = argparse.ArgumentParser(description='Tracking automatizado de laberinto en Y')
    ap.add_argument('entrada', nargs='*', help='una o varias carpetas con videos (se busca en subcarpetas) o archivos de video')
    ap.add_argument('--salida', default=None, help='carpeta de resultados (por defecto <entrada>/resultados_ABRIL)')
    ap.add_argument('--duracion', type=float, default=180, help='segundos a analizar desde la detección del ratón (por defecto 180 = 3 min)')
    ap.add_argument('--video-qc', action='store_true', help='genera video acelerado con el tracking superpuesto')
    ap.add_argument('--procesos', type=int, default=None)
    ap.add_argument('--px-por-cm', type=float, default=None, help='escala para reportar distancia en cm')
    ap.add_argument('--solo-nuevos', action='store_true')
    ap.add_argument('--largo-brazo-cm', type=float, default=AN.A['arm_len_cm'], help='largo interno del brazo (centro de la Y a la pared), cm')
    ap.add_argument('--inmovil-cm-s', type=float, default=AN.A['immob_speed_cm_s'])
    ap.add_argument('--inmovil-min-s', type=float, default=AN.A['immob_min_s'])
    ap.add_argument('--reporte-desde', default=None, help='carpeta de resultados: genera Excel y PDF con los videos ya terminados (rescate)')
    ap.add_argument('--revisar-aparato', action='store_true', help='solo detecta el aparato en todos los videos y genera hojas de revisión (no analiza)')
    ap.add_argument('--incluir-duplicados', action='store_true', help='analiza también copias de la misma prueba en otro formato (p. ej. AVI)')
    a = ap.parse_args()
    AN.A.update(arm_len_cm=a.largo_brazo_cm, immob_speed_cm_s=a.inmovil_cm_s, immob_min_s=a.inmovil_min_s)
    if a.reporte_desde:
        report_from_saved(a.reporte_desde); return
    if not a.entrada: ap.error('indique al menos una carpeta o video')
    if a.revisar_aparato:
        check_apparatus(a.entrada, a.salida, procesos=a.procesos); return
    run_batch(a.entrada, a.salida, a.duracion, a.video_qc, a.procesos, a.px_por_cm, a.solo_nuevos,
              omitir_duplicados=not a.incluir_duplicados)

if __name__ == '__main__':
    import multiprocessing; multiprocessing.freeze_support()
    main()
