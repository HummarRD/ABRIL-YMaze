# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL - Y-maze: «Detection and validation» in a single window.

  · All the session's samples in one table (one row per video) with a selection box and keyboard navigation.
  · On the right, the apparatus detected in the selected sample (computed in the background and saved): outline of the
    Y and zones of arms A, B and C, which start flush with the side of the central triangle.
  · «Adjust this sample's apparatus…» opens the editor (centre, direction and length of each arm, corridor width) when
    the detection is aberrant; «Apply this apparatus to the ticked samples» copies the apparatus of the sample in view to
    the ticked rows (same camera and same maze position).
  · No day or trial: each video is the test of one animal. The animal list (Excel) can be imported.
Author: Humberto Martínez-Orozco."""
import os
import json
import math
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import numpy as np

import abril_sesion as SS
import abril_gui_validacion as MV

AZUL, TURQ, GRIS, ROJO, VERDE = MV.AZUL, MV.TURQ, MV.GRIS, MV.ROJO, MV.VERDE
CHK, UNCHK = MV.CHK, MV.UNCHK
TOL_COPIA_PX = 0.6          # tolerated difference when copying the apparatus, in multiples of the corridor half-width


def diferencia_y(g, auto):
    """Largest displacement between two apparatus (centre and arm ends), in multiples of the corridor
    half-width: warns if an apparatus is copied to a video in which the camera or the maze moved."""
    try:
        if not g or not auto:
            return None
        import abril_ymaze as Y
        sh = (auto['res'][1], auto['res'][0]) if auto.get('res') else None
        a = Y.geometria_desde_manual(g, sh)
        b = Y.geometria_desde_manual(auto, sh)
        pa = [np.array(a['c'])] + [np.array(a['c']) + u * L for u, L in zip(Y.arm_axes(a), a['Ls'])]
        pb = [np.array(b['c'])] + [np.array(b['c']) + u * L for u, L in zip(Y.arm_axes(b), b['Ls'])]
        d = max(float(np.hypot(*(p - q))) for p, q in zip(pa, pb))
        return d / max(1.0, b['hw'])
    except Exception:
        return None


class YmazeValidacion(MV.ValidacionBase):
    POR_VIDEO = ()                       # data of each video that do not go in the animal list
    FIJAS = ('numero_animal',)           # needed for the analysis: it is neither hidden nor deleted

    def __init__(self, master, ses, start=None, on_close=None, read_params=None):
        import abril_ymaze_previas as YP
        self._png = {}
        self._det = YP.Predetector.de(ses)
        super().__init__(master, ses, start=start, on_close=on_close, read_params=read_params)
        self.title("ABRIL-YMaze · Detección y validación (laberinto en Y) — %s" % ses.nombre)
        # progress of the automatic detection (done in the background as soon as the videos are added)
        self.lbl_det = tk.Label(self.lbl_prog.master, text="", font=("Segoe UI", 10), fg=TURQ)
        self.lbl_det.pack(side="right", padx=12)
        self.after(400, self._avance_det)

    def _avance_det(self):
        if not self.winfo_exists():
            return
        n = self._det.pendientes()
        self.lbl_det.config(text=("Detectando aparatos: %d pendientes (%d procesos en paralelo)" % (n, self._det.n)) if n
                            else "Aparatos detectados")
        self.after(500, self._avance_det)

    def _al_detectar(self, ruta, info, err):
        """Comes from the process pool (another thread): it is passed to the window's queue."""
        if err:
            self.q.put(('err', ruta, err)); return
        v = next((x for x in self.ses.videos if x['ruta'] == ruta), None)
        if v is not None and v.get('geometria_manual'):
            self.req.put(ruta)                    # sample adjusted by hand: its apparatus is drawn over the background
        else:
            try:
                data = open(self._base(ruta) + '.png', 'rb').read(); self._png[ruta] = data
                self.q.put(('prev', ruta, data, info))
            except Exception as e:
                self.q.put(('err', ruta, str(e)))

    def close(self):
        try:
            self._det.oyente(self._al_detectar, quitar=True)
        except Exception:
            pass
        super().close()

    def _base(self, ruta):
        import abril_ymaze_previas as YP
        return YP.base(self.ses, ruta)

    # ---------------------------------------------------------------- datos
    def _init_sujetos(self):
        import abril_ymaze as Y
        self.suj = {}
        prev = {}
        for v in self.ses.videos:
            s = dict((v.get('sujetos') or [{}])[0])
            if not s:
                m = Y.parse_meta(v['ruta'])
                s = dict(compartimento='', numero_animal=(m.get('id_unico') or '') if m.get('animal') else '',
                         genotipo=m.get('genotipo') or '', tratamiento=m.get('tratamiento') or '', sexo=m.get('sexo') or '')
                for k in SS.COPIABLES:
                    if not s.get(k):
                        s[k] = prev.get(k, '')
            self.suj[v['ruta']] = s
            prev = s

    # ---------------------------------------------------------------- interfaz
    def _build(self):
        top = ttk.Frame(self, padding=(12, 8)); top.pack(fill="x")
        tk.Label(top, text="Muestras de la sesión", font=("Segoe UI", 14, "bold"), fg=AZUL).pack(side="left")
        self.lbl_prog = tk.Label(top, text="", font=("Segoe UI", 10), fg=GRIS); self.lbl_prog.pack(side="right")
        bar = ttk.Frame(self, padding=(12, 8)); bar.pack(side="bottom", fill="x")
        ttk.Button(bar, text="✓  Validar las marcadas", style="Big.TButton", command=self.validar).pack(side="right")
        ttk.Button(bar, text="✗  Marcadas como sin validar", command=self.desvalidar).pack(side="right", padx=(8, 0))
        ttk.Button(bar, text="Guardar y cerrar", command=self.close).pack(side="right", padx=8)
        self.msg = tk.Label(bar, text="", fg=ROJO, anchor="w", justify="left", wraplength=800); self.msg.pack(side="left", fill="x", expand=True)
        body = ttk.Frame(self, padding=(12, 4)); body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1); body.columnconfigure(1, weight=0, minsize=self.PV + 30); body.rowconfigure(0, weight=1)
        # ---- tabla
        import abril_ayuda as AY
        import abril_gui_tabla as GT
        lf = AY.marco(body, "Muestras",
                      "Cada video es la prueba de un animal. Revise en la vista de la derecha que el aparato detectado coincida "
                      "con el laberinto; si la detección es aberrante, ajústelo a mano o cópielo de otra muestra grabada con la "
                      "misma cámara. Los datos de cada animal se usan en los nombres de los reportes y en los grupos.\n\n"
                      "Casilla o barra espaciadora = marcar · clic o flechas = moverse · Enter = guardar\n"
                      + GT.AYUDA + "\nClic en un encabezado = filtrar esa columna", padding=6)
        lf.grid(row=0, column=0, sticky="nsew", padx=(0, 10)); lf.rowconfigure(1, weight=1); lf.columnconfigure(0, weight=1)
        tb = ttk.Frame(lf); tb.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        ttk.Button(tb, text="Marcar todas", command=lambda: self._marcar('todas')).pack(side="left")
        ttk.Button(tb, text="Marcar las sin validar", command=lambda: self._marcar('pend')).pack(side="left", padx=3)
        ttk.Button(tb, text="Ninguna", command=lambda: self._marcar('nada')).pack(side="left")
        ttk.Separator(tb, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Button(tb, text="Aplicar un dato a las marcadas…", command=self.dato_a_marcadas).pack(side="left")
        ttk.Button(tb, text="＋ Añadir dato…", command=self.add_field).pack(side="left", padx=3)
        ttk.Button(tb, text="Columnas…", command=self.columnas).pack(side="left")
        ttk.Button(tb, text="Quitar filtros", command=lambda: self.filtro.quitar()).pack(side="left", padx=3)
        tl = ttk.Frame(lf); tl.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        tk.Label(tl, text="Lista de animales:", font=("Segoe UI", 9, "bold"), fg=AZUL).pack(side="left")
        ttk.Button(tl, text="Plantilla de lista…", command=self.plantilla_lista).pack(side="left", padx=(6, 3))
        ttk.Button(tl, text="Importar lista de animales…", command=self.importar_lista).pack(side="left")
        self.lbl_lista = tk.Label(tl, text="", fg=VERDE, font=("Segoe UI", 9), anchor="w", justify="left")
        self.lbl_lista.pack(side="left", padx=8, fill="x", expand=True)
        self.lbl_lista.bind("<Configure>", lambda e: self.lbl_lista.config(wraplength=max(150, e.width - 4)))
        self._texto_lista()
        cols = ['chk', 'n', 'video', 'estado', 'id_rep'] + [k for k, _ in self._cols()]
        self.tv = ttk.Treeview(lf, columns=cols, show="headings", selectmode="browse", height=18)
        heads = {'chk': ('✓', 34), 'n': ('N°', 40), 'video': ('Video', 250), 'estado': ('Estado', 210), 'id_rep': ('ID en reportes', 120)}
        for k, lab in self._cols():
            short = {'numero_animal': 'Animal', 'fecha_inicio_tratamiento': 'Inicio trat.', 'sexo': 'Sexo'}.get(k, lab.split(' (')[0])
            heads[k] = (short, 70 if k == 'sexo' else 100)
        for c in cols:
            t, w = heads[c]
            self.tv.heading(c, text=t); self.tv.column(c, width=w, minwidth=30, stretch=(c == 'video'),
                                                        anchor="w" if c in ('video', 'estado') else "center")
        ocultas = set(self._ocultas())
        self.tv['displaycolumns'] = [c for c in cols if c not in ocultas]
        self.tv.grid(row=1, column=0, sticky="nsew")
        sy = ttk.Scrollbar(lf, orient="vertical", command=self.tv.yview); sy.grid(row=1, column=1, sticky="ns")
        sx = ttk.Scrollbar(lf, orient="horizontal", command=self.tv.xview); sx.grid(row=2, column=0, sticky="ew")
        self.tv.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.tv.tag_configure('val', foreground=VERDE); self.tv.tag_configure('pend', foreground="#B45309")
        self.tv.bind("<<TreeviewSelect>>", self._on_select)
        self.tv.bind("<Button-1>", self._on_click, add="+")
        import abril_gui_tabla as GT
        self.nav = GT.EditorTabla(self.tv, ['chk'] + [k for k, _ in self._cols() if k not in ocultas], self._obtener, self._guardar_celda,
                                  opciones=self._opciones, casillas=['chk'], alternar=lambda r, k: self._alternar(r))
        import abril_gui_filtro as GF
        self.filtro = GF.FiltroTabla(self.tv, excluir=('chk',), al_cambiar=self._contar)
        # ---- apparatus preview
        pf = ttk.LabelFrame(body, text=" Aparato detectado en la muestra seleccionada ", padding=6); pf.grid(row=0, column=1, sticky="nsew")
        bc = ttk.Frame(pf); bc.pack(side="bottom", fill="x", pady=(8, 0))
        self.btn_copy = tk.Button(bc, text="Ajustar aparato a las muestras marcadas", command=self.copiar_aparato,
                                  font=("Segoe UI", 10, "bold"), bg=AZUL, fg="white", activebackground=TURQ, activeforeground="white",
                                  relief="flat", bd=0, padx=10, pady=7, cursor="hand2")
        AY.boton(bc, "Copia el aparato de esta muestra (centro, dirección, largo y ancho de los brazos) a todas las filas con "
                     "casilla, p. ej. los videos grabados con la misma cámara y el laberinto en el mismo lugar.").pack(side="right", padx=(6, 0))
        self.btn_copy.pack(side="left", fill="x", expand=True)
        b1 = ttk.Frame(pf); b1.pack(side="bottom", fill="x", pady=(4, 0))
        self.btn_adj = ttk.Button(b1, text="Ajustar aparato de esta muestra…", command=self.ajustar); self.btn_adj.pack(side="left")
        self.btn_auto = ttk.Button(b1, text="Usar detección automática", command=self.usar_auto); self.btn_auto.pack(side="left", padx=6)
        self.cap = tk.Label(pf, text="", justify="left", anchor="nw", wraplength=self.PV, fg="#374151", height=5)
        self.cap.pack(side="bottom", fill="x")
        self.lbl_sel = tk.Label(pf, text="", font=("Segoe UI", 9, "bold"), fg=AZUL, wraplength=self.PV, justify="left")
        self.lbl_sel.pack(side="bottom", anchor="w", pady=(4, 0))
        box = tk.Frame(pf, width=self.PV, height=self.PV, bg="#E5E7EB"); box.pack(side="top")
        box.pack_propagate(False)
        self.view = tk.Label(box, text="Seleccione una muestra", bg="#E5E7EB", fg="#374151", wraplength=self.PV - 20)
        self.view.place(relx=0.5, rely=0.5, anchor="center")
        # navigation between samples from the view (without going back to the table)
        self.bind("<Prior>", lambda e: self._paso(-1)); self.bind("<Next>", lambda e: self._paso(1))

    def _paso(self, d):
        ch = list(self.tv.get_children())
        if not ch:
            return
        s = self.tv.selection()
        i = ch.index(s[0]) if s and s[0] in ch else -1
        j = min(len(ch) - 1, max(0, i + d))
        self.tv.selection_set(ch[j]); self.tv.see(ch[j]); self.tv.focus(ch[j])

    def _fill(self):
        sel = self.tv.selection()
        if getattr(self, 'filtro', None) is not None:
            self.filtro.borrar_todo()
        else:
            self.tv.delete(*self.tv.get_children())
        for i, v in enumerate(self.ses.videos, 1):
            s = self.suj[v['ruta']]
            vals = [CHK if v['ruta'] in self.marcadas else UNCHK, i, os.path.basename(v['ruta']), self._estado(v)] + \
                   [self._id_rep(v, s)] + [s.get(k, '') for k, _ in self._cols()]
            self.tv.insert("", "end", iid=v['ruta'], values=vals, tags=('val' if v.get('validado') else 'pend',))
        if sel and self.tv.exists(sel[0]):
            self.tv.selection_set(sel[0])
        if getattr(self, 'filtro', None) is not None:
            self.filtro.capturar(); self.filtro.aplicar()
        self._contar()
        if getattr(self, 'nav', None) is not None:
            self.nav.refrescar()

    def _refresh_row(self, ruta):
        v = next((x for x in self.ses.videos if x['ruta'] == ruta), None)
        if v is None or not self.tv.exists(ruta):
            return
        s = self.suj[ruta]
        i = self.ses.videos.index(v) + 1
        self.tv.item(ruta, values=[CHK if ruta in self.marcadas else UNCHK, i, os.path.basename(ruta), self._estado(v)] +
                     [self._id_rep(v, s)] + [s.get(k, '') for k, _ in self._cols()], tags=('val' if v.get('validado') else 'pend',))

    def _on_double(self, ev):
        return

    def plantilla_lista(self):
        import abril_lista_animales as OS
        p = filedialog.asksaveasfilename(parent=self, title="Guardar plantilla de lista de animales", defaultextension=".xlsx",
                                         initialfile="ABRIL_lista_de_animales_Ymaze.xlsx", filetypes=[("Excel", "*.xlsx")])
        if not p:
            return
        OS.plantilla_lista(self.ses, p, excluir=self.POR_VIDEO)
        try:
            from abril_gui import open_path
            open_path(p)
        except Exception:
            pass
        self._ok("Plantilla guardada: llénela (una fila por animal), guárdela e impórtela con «Importar lista de animales…».")

    # ---------------------------------------------------------------- preview (in the background)
    def _worker(self):
        """Serves the window's preview requests. The automatic detection is done by the session's process pool
        (Predetector); here the saved results are only read and the manual adjustments drawn."""
        import abril_ymaze as Y
        import abril_ymaze_previas as YP
        import cv2
        self._det.oyente(self._al_detectar)
        while True:
            ruta = self.req.get()
            if ruta is None:
                return
            try:
                v = next((x for x in self.ses.videos if x['ruta'] == ruta), None)
                if v is None:
                    continue
                info = YP.leer(self.ses, ruta)
                if info is None:
                    self._det.pedir([ruta])                       # in the queue (the selected ones go to the front)
                    continue
                manual = v.get('geometria_manual')
                if manual:
                    bg = cv2.imread(self._base(ruta) + '_frame.jpg')
                    data, inf2 = Y.previa_render(bg, info['auto'], info.get('ok_auto', info.get('ok', True)),
                                                 info.get('motivo', ''), manual, size=YP.TAM)
                    inf2['ruta'] = ruta; info = inf2
                else:
                    data = open(self._base(ruta) + '.png', 'rb').read()
                self._png[ruta] = data
                self.q.put(('prev', ruta, data, info))
            except Exception as e:
                self.q.put(('err', ruta, str(e)))

    def _estado(self, v):
        r = v['ruta']
        e = 'validada' if v.get('validado') else 'sin validar'
        if v.get('geometria_manual'):
            e += ' · aparato ' + ('copiado' if v.get('geometria_origen') else 'manual')
        elif r in self.info:
            e += ' · ' + ('auto ✓' if self.info[r].get('ok') else 'auto ⚠ revisar')
        else:
            e += ' · detectando…'
        if v.get('reanalizar'):
            e += ' · reanalizar'
        return e

    def _on_select(self, ev=None):
        s = self.tv.selection()
        if not s:
            return
        self.sel = s[0]
        v = next(x for x in self.ses.videos if x['ruta'] == self.sel)
        sj = self.suj[self.sel]
        grupo = ' · '.join(str(sj.get(k)) for k in ('genotipo', 'tratamiento') if sj.get(k))
        self.lbl_sel.config(text="%s\nAnimal %s · %s%s" % (os.path.basename(self.sel), sj.get('numero_animal') or '?',
                                                           sj.get('sexo') or '—', (' · ' + grupo) if grupo else ''))
        self.btn_auto.config(state=("normal" if v.get('geometria_manual') else "disabled"))
        if self.sel in self.info and self.sel in self._png:
            self._show(self._png[self.sel], self.info[self.sel])
        else:
            self.view.config(image="", text="Detectando el aparato…"); self.cap.config(text="")
            self._det.pedir([self.sel], urgente=True)           # the selected sample moves to the front of the queue
            self.req.put(self.sel)

    def _set_geom(self, rutas, g, origen=None):
        """Manual or copied adjustment: the saved automatic detection is kept (it is not detected again); only the
        preview is redrawn with the new apparatus."""
        hechos = self.ses.analizados()
        for r in rutas:
            v = next(x for x in self.ses.videos if x['ruta'] == r)
            if g:
                v['geometria_manual'] = g
                if origen:
                    v['geometria_origen'] = origen
                else:
                    v.pop('geometria_origen', None)
            else:
                v.pop('geometria_manual', None); v.pop('geometria_origen', None)
            if os.path.normcase(os.path.abspath(r)) in hechos:
                v['reanalizar'] = True
            self.info.pop(r, None); self._png.pop(r, None)
            self.req.put(r)
            self._refresh_row(r)
        self.ses.guardar()
        if self.sel in rutas:
            self._on_select()

    # ---------------------------------------------------------------- apparatus
    def _geom_de(self, ruta):
        v = next(x for x in self.ses.videos if x['ruta'] == ruta)
        return v.get('geometria_manual') or (self.info.get(ruta) or {}).get('auto')

    def ajustar(self):
        if not self.sel:
            return
        import cv2
        info = self.info.get(self.sel)
        fr = cv2.imread(self._base(self.sel) + '_frame.jpg')
        if fr is None or not info or not info.get('auto'):
            self.msg.config(fg=ROJO, text="Espere a que termine la detección automática de esta muestra."); return
        v = next(x for x in self.ses.videos if x['ruta'] == self.sel)
        g0 = v.get('geometria_manual') or info['auto']
        YEditor(self, fr, g0, lambda g, r=self.sel: self._set_geom([r], g, origen=None), auto=info['auto'],
                title=os.path.basename(self.sel))

    def copiar_aparato(self):
        if not self.sel:
            return
        g = self._geom_de(self.sel)
        dest = [r for r in self.marcadas if r != self.sel]
        if not g:
            self.msg.config(fg=ROJO, text="La muestra seleccionada aún no tiene aparato detectado."); return
        if not dest:
            self.msg.config(fg=ROJO, text="Marque (casilla) las muestras que recibirán este aparato."); return
        lejos = []
        for r in dest:
            d = diferencia_y(g, (self.info.get(r) or {}).get('auto'))
            if d is not None and d > TOL_COPIA_PX * 2:
                lejos.append("  · %s: %.1f anchos de brazo" % (os.path.basename(r), d / 2))
        aviso = ""
        if lejos:
            aviso = ("\n\nAtención: en %d muestras la detección automática difiere bastante del aparato que se copiará (¿se movió la "
                     "cámara o el laberinto?):\n%s\nRevise esas muestras antes de validarlas."
                     % (len(lejos), "\n".join(lejos[:8]) + ("\n  …" if len(lejos) > 8 else "")))
        if not messagebox.askyesno("ABRIL-YMaze", "¿Ajustar el aparato de «%s» a %d muestras marcadas?\n\nSe usarán el mismo centro, dirección, "
                                            "largo y ancho de los brazos (misma cámara y misma posición del laberinto).%s"
                                            % (os.path.basename(self.sel), len(dest), aviso), parent=self):
            return
        gg = json.loads(json.dumps(g)); gg.pop('score', None)
        self._set_geom(dest, gg, origen=os.path.basename(self.sel))
        self.msg.config(fg=ROJO, text="Aparato copiado a %d muestras." % len(dest))

    # ---------------------------------------------------------------- validar
    def validar(self):
        import abril_ymaze as Y
        rutas = list(self.marcadas) or ([self.sel] if self.sel else [])
        if not rutas:
            return
        errs = []; vistos = {}
        for r in rutas:
            s = self.suj[r]
            if not str(s.get('numero_animal') or '').strip():
                errs.append("%s: falta el número de animal" % os.path.basename(r))
            inf = self.info.get(r) or {}
            v = next(x for x in self.ses.videos if x['ruta'] == r)
            if inf and not inf.get('ok') and not v.get('geometria_manual'):
                errs.append("%s: el aparato no se detectó bien (ajústelo a mano o cópielo de otra muestra)" % os.path.basename(r))
        # the same animal twice on the same date (probable data-entry error)
        todos = [(v['ruta'], self.suj[v['ruta']]) for v in self.ses.videos if v['ruta'] in rutas or v.get('validado')]
        for r, s in todos:
            key = (self._id_rep(next(x for x in self.ses.videos if x['ruta'] == r), s), (Y.parse_meta(r).get('fecha') or '')[:10])
            if key[0] and key[1]:
                if key in vistos and (r in rutas or vistos[key] in rutas):
                    errs.append("animal %s repetido el %s (%s y %s)" % (key[0], key[1], os.path.basename(vistos[key]), os.path.basename(r)))
                vistos[key] = r
        if errs and not messagebox.askyesno("ABRIL-YMaze", "Revise:\n• " + "\n• ".join(errs[:12]) + ("\n…" if len(errs) > 12 else "") +
                                            "\n\n¿Validar de todos modos?", parent=self):
            return
        for r in rutas:
            v = next(x for x in self.ses.videos if x['ruta'] == r)
            v['sujetos'] = [dict(self.suj[r], compartimento='')]
            v['validado'] = True
            if r in self.info:
                v['aparato'] = self.info[r].get('aparato', {})
        self.ses.guardar(); self.marcadas -= set(rutas); self._fill()
        self.msg.config(fg=ROJO, text="%d muestras validadas." % len(rutas))

    def desvalidar(self):
        """Returns the ticked samples to «not validated» (their data are kept; they only lose the validation)."""
        rutas = [r for r in (list(self.marcadas) or ([self.sel] if self.sel else []))
                 if next((x for x in self.ses.videos if x['ruta'] == r), {}).get('validado')]
        if not rutas:
            self.msg.config(fg=ROJO, text="Ninguna de las muestras marcadas está validada.")
            return
        if not messagebox.askyesno("ABRIL-YMaze", "¿Marcar %d muestra(s) como sin validar?\n\nSus datos (animal, genotipo, tratamiento…) y el "
                                            "aparato se conservan; solo dejan de contar como validadas." % len(rutas), parent=self):
            return
        for r in rutas:
            v = next(x for x in self.ses.videos if x['ruta'] == r)
            v['sujetos'] = [dict(self.suj[r], compartimento='')]
            v['validado'] = False
        self.ses.guardar(); self.marcadas -= set(rutas); self._fill()
        self.msg.config(fg=ROJO, text="%d muestras marcadas como sin validar." % len(rutas))


# ==================================================================================== apparatus editor
class YEditor(tk.Toplevel):
    """Manual adjustment of the Y: ● centre (moves the whole Y), ■ end of each arm (direction and length of that arm) and
    ◆ corridor edge (width). Mouse wheel or ⟲ ⟳ rotate the whole Y; arrows = move 1 px."""

    def __init__(self, master, frame_bgr, geom, on_ok, auto=None, title=""):
        super().__init__(master)
        import cv2
        import abril_ymaze as Y
        self.Y = Y
        self.title("ABRIL-YMaze · Ajustar el aparato (laberinto en Y) — " + title)
        try:
            self.iconbitmap(MV._resource("abril.ico"))
        except Exception:
            pass
        self.on_ok = on_ok
        h, w = frame_bgr.shape[:2]
        self._res = [int(w), int(h)]
        self.auto = Y.geometria_desde_manual(auto or geom, (h, w))
        self.g = Y.geometria_desde_manual(geom, (h, w))
        sh, sw = self.winfo_screenheight(), self.winfo_screenwidth()
        try:
            esc = max(1.0, float(self.tk.call('tk', 'scaling')) / (96 / 72.0))
        except Exception:
            esc = 1.0
        self.z = max(0.3, min(3.0, (sh - 250 * esc) / h, (sw - 60) / w, 820.0 / max(h, w) if max(h, w) < 820 else 1.0))
        from PIL import Image, ImageTk
        self._Image, self._ImageTk = Image, ImageTk
        self._rgb = cv2.cvtColor(cv2.resize(frame_bgr, (int(w * self.z), int(h * self.z)),
                                            interpolation=cv2.INTER_CUBIC if self.z > 1 else cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        top = ttk.Frame(self, padding=8); top.pack(fill="x")
        tk.Label(top, text=("Arrastre los puntos: ● centro de la Y (mueve todo el aparato) · ■ extremo de cada brazo (dirección y "
                            "largo de ese brazo) · ◆ borde del corredor (ancho de los tres brazos). Rueda del ratón = girar la Y; "
                            "flechas = mover 1 px."), fg="#374151", justify="left", wraplength=int(w * self.z)).pack(anchor="w")
        ctl = ttk.Frame(self, padding=(8, 0)); ctl.pack(fill="x")
        ttk.Button(ctl, text="⟲ Girar −1°", command=lambda: self._girar(-1)).pack(side="left")
        ttk.Button(ctl, text="⟳ Girar +1°", command=lambda: self._girar(1)).pack(side="left", padx=4)
        ttk.Button(ctl, text="Brazos a 120°", command=self._simetrico).pack(side="left", padx=(12, 4))
        ttk.Button(ctl, text="Mismo largo en los 3 brazos", command=self._mismo_largo).pack(side="left")
        self.cv = tk.Canvas(self, width=int(w * self.z), height=int(h * self.z), highlightthickness=0, cursor="crosshair")
        self.cv.pack(padx=8, pady=6)
        self._img_id = self.cv.create_image(0, 0, anchor="nw")
        self.lbl = tk.Label(self, text="", fg=AZUL, anchor="w", justify="left"); self.lbl.pack(fill="x", padx=8)
        bar = ttk.Frame(self, padding=8); bar.pack(fill="x")
        ttk.Button(bar, text="Restaurar la detección automática", command=self.reset).pack(side="left")
        ttk.Button(bar, text="Aceptar", style="Big.TButton", command=self.apply).pack(side="right")
        ttk.Button(bar, text="Cancelar", command=self.destroy).pack(side="right", padx=6)
        self.drag = None
        self.cv.bind("<ButtonPress-1>", self._press); self.cv.bind("<B1-Motion>", self._move)
        self.cv.bind("<ButtonRelease-1>", lambda e: (setattr(self, 'drag', None), self.redraw(True)))
        self.cv.bind("<MouseWheel>", lambda e: self._girar(1 if e.delta > 0 else -1))
        self.cv.bind("<Button-4>", lambda e: self._girar(1)); self.cv.bind("<Button-5>", lambda e: self._girar(-1))
        for k, (dx, dy) in {"<Left>": (-1, 0), "<Right>": (1, 0), "<Up>": (0, -1), "<Down>": (0, 1)}.items():
            self.bind(k, lambda e, d=(dx, dy): self._mover(*d))
        self.redraw(True)
        self.transient(master); self.grab_set(); self.focus_set()

    # -------------------------------------------------------------- geometry
    def _U(self):
        return self.Y.arm_axes(self.g)

    def _handles(self):
        g, z = self.g, self.z
        c = np.array(g['c'], float); U = self._U()
        hs = {'c': tuple(c * z)}
        for k in range(3):
            hs['e%d' % k] = tuple((c + U[k] * g['Ls'][k]) * z)
        v = np.array([U[0][1], -U[0][0]])
        hs['w'] = tuple((c + U[0] * g['Ls'][0] * 0.55 + v * g['hw']) * z)
        return hs

    def redraw(self, completo=False):
        g, z, cv = self.g, self.z, self.cv
        if completo:
            # coloured arm zones (each arm starts at the side of the central triangle) over the image
            im = self._rgb[..., ::-1].copy()
            try:
                self.Y.draw_maze(im, g, z, letras=False)
            except Exception:
                pass
            self._ph = self._ImageTk.PhotoImage(self._Image.fromarray(im[..., ::-1]))
            self.cv.itemconfigure(self._img_id, image=self._ph)
        cv.delete("ov")
        c = np.array(g['c'], float); U = self._U()
        if not completo:
            for k in range(3):
                u = U[k]; v = np.array([u[1], -u[0]]); L = g['Ls'][k]
                pts = [c + v * g['hw'], c + v * g['hw'] + u * L, c - v * g['hw'] + u * L, c - v * g['hw']]
                cv.create_polygon(*[q * z for p in pts for q in p], outline="#FFD700", fill="", width=1, tags="ov")
            T = self.Y.mouth_triangle(g)
            cv.create_polygon(*[q * z for p in T for q in p], outline="white", fill="", width=1, tags="ov")
        hs = self._handles()
        col = ['#E63C3C', '#3CAA3C', '#1E78DC']
        r = 7
        x, y = hs['c']; cv.create_oval(x - r, y - r, x + r, y + r, fill="white", outline="black", width=2, tags="ov")
        for k in range(3):
            x, y = hs['e%d' % k]
            cv.create_rectangle(x - r, y - r, x + r, y + r, fill=col[k], outline="white", width=2, tags="ov")
            lx, ly = (np.array(g['c']) + U[k] * (g['Ls'][k] + 22)) * z
            cv.create_text(lx + 1, ly + 1, text='ABC'[k], fill="black", font=("Segoe UI", 13, "bold"), tags="ov")
            cv.create_text(lx, ly, text='ABC'[k], fill=col[k], font=("Segoe UI", 13, "bold"), tags="ov")
        x, y = hs['w']; cv.create_polygon(x, y - r - 1, x + r + 1, y, x, y + r + 1, x - r - 1, y, fill="#FFD700", outline="black", tags="ov")
        ang = [((g['dirs'][(k + 1) % 3] - g['dirs'][k]) % 360) for k in range(3)]
        self.lbl.config(text="Centro (%.0f, %.0f) px · media-anchura del corredor %.1f px · largo A %.0f, B %.0f, C %.0f px · "
                             "ángulos entre brazos %s°" % (g['c'][0], g['c'][1], g['hw'], g['Ls'][0], g['Ls'][1], g['Ls'][2],
                                                           ', '.join('%.0f' % a for a in ang)))

    def _press(self, e):
        hs = self._handles(); best = None
        for k, (x, y) in hs.items():
            d = math.hypot(e.x - x, e.y - y)
            if d <= 14 and (best is None or d < best[0]):
                best = (d, k)
        self.drag = best[1] if best else None
        self._last = (e.x, e.y)

    def _move(self, e):
        if not self.drag:
            return
        g, z = self.g, self.z
        p = np.array([e.x / z, e.y / z]); c = np.array(g['c'], float)
        if self.drag == 'c':
            d = (np.array([e.x, e.y]) - np.array(self._last)) / z
            g['c'] = [float(c[0] + d[0]), float(c[1] + d[1])]
        elif self.drag.startswith('e'):
            k = int(self.drag[1]); d = p - c; L = float(np.hypot(*d))
            if L > 2 * g['hw']:
                g['dirs'][k] = float(math.degrees(math.atan2(d[0], -d[1])) % 360)
                g['Ls'][k] = L; g['L'] = float(np.median(g['Ls']))
        elif self.drag == 'w':
            U = self._U(); v = np.array([U[0][1], -U[0][0]])
            g['hw'] = float(max(3.0, abs((p - c) @ v)))
        self._last = (e.x, e.y)
        self.redraw()

    def _girar(self, d):
        self.g['dirs'] = [float((a + d) % 360) for a in self.g['dirs']]
        self.redraw(True)

    def _mover(self, dx, dy):
        self.g['c'] = [self.g['c'][0] + dx, self.g['c'][1] + dy]
        self.redraw(True)

    def _simetrico(self):
        a0 = self.g['dirs'][0]
        self.g['dirs'] = [float(a0 % 360), float((a0 + 240) % 360), float((a0 + 120) % 360)] \
            if ((self.g['dirs'][1] - a0) % 360) > 180 else [float(a0 % 360), float((a0 + 120) % 360), float((a0 + 240) % 360)]
        self.redraw(True)

    def _mismo_largo(self):
        L = float(np.median(self.g['Ls'])); self.g['Ls'] = [L, L, L]; self.g['L'] = L
        self.redraw(True)

    def reset(self):
        self.g = json.loads(json.dumps(self.auto))
        self.redraw(True)

    def apply(self):
        g = self.g
        out = dict(c=[round(g['c'][0], 2), round(g['c'][1], 2)], dirs=[round(d, 2) for d in g['dirs']], hw=round(g['hw'], 2),
                   L=round(float(np.median(g['Ls'])), 2), Ls=[round(x, 2) for x in g['Ls']], res=self._res)
        self.destroy()
        self.on_ok(out)


def geometrias_previas(ses):
    """{path: automatically detected apparatus} of the «Detection and validation» previews that passed the check
    (they serve as a per-folder fallback in the analysis, without reading the videos again)."""
    import abril_ymaze as Y
    out = {}
    d = os.path.join(ses.carpeta, 'previas')
    if not os.path.isdir(d):
        return out
    for f in os.listdir(d):
        if not f.endswith('.json'):
            continue
        try:
            info = json.load(open(os.path.join(d, f), encoding='utf-8'))
        except Exception:
            continue
        if info.get('ok_auto', info.get('ok')) and info.get('auto') and info.get('ruta') and not info.get('clave'):
            out[info['ruta']] = info['auto']
    return out
