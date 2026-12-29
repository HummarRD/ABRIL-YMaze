# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL-YMaze · «Detection and validation» window (base): one row per video with the animal's data, the preview
of the apparatus of the selected video, the animal list (Excel) and the columns shown. The Y-maze window
(abril_gui_ymaze_val) adds the detection of the Y and its editor.
Author: Humberto Martínez-Orozco."""
import os
import io
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog

import abril_sesion as SS

AZUL = "#1F3F8C"; TURQ = "#0E7490"; GRIS = "#6B7280"; ROJO = "#C00000"; VERDE = "#1E7B4F"
CHK, UNCHK = "■", "□"


def _resource(name):
    import sys
    base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


class ValidacionBase(tk.Toplevel):
    def __init__(self, master, ses, start=None, on_close=None, read_params=None):
        super().__init__(master)
        self.ses = ses; self.on_close = on_close; self.read_params = read_params
        self.title("ABRIL-YMaze · Detección y validación — %s" % ses.nombre)
        try:
            self.iconbitmap(_resource("abril.ico"))
        except Exception:
            pass
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        W, H = min(1500, sw - 30), min(880, sh - 80)
        self.geometry("%dx%d+%d+%d" % (W, H, max(0, (sw - W) // 2), max(0, (sh - H) // 3)))
        # preview size according to the available height and the Windows display scale (125 %, 150 %…):
        # the texts and buttons below take ~ 330 px at 100 % and grow with the scale
        try:
            esc = max(1.0, float(self.tk.call('tk', 'scaling')) / (96 / 72.0))
        except Exception:
            esc = 1.0
        self.PV = int(max(220, min(470, H - 360 * esc)))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.prev_dir = os.path.join(ses.carpeta, 'previas'); os.makedirs(self.prev_dir, exist_ok=True)
        self.q = queue.Queue(); self.req = queue.LifoQueue(); self._img = None; self.info = {}
        self.marcadas = set(); self.sel = None; self._editor = None
        # animal list (Excel): typing the animal number fills sex, strain, genotype, treatment…
        self.lista = (ses.d.get('parametros') or {}).get('lista_animales') or {}
        if self.read_params:
            try:
                self.read_params()
            except Exception:
                pass
        self._init_sujetos()
        self._build()
        self._fill()
        threading.Thread(target=self._worker, daemon=True).start()
        self.after(150, self._poll)
        self.after(1500, self._vigilar_lista)
        i0 = start if start is not None else next((i for i, v in enumerate(ses.videos) if not v.get('validado')), 0)
        if ses.videos:
            iid = ses.videos[min(i0, len(ses.videos) - 1)]['ruta']
            self.tv.selection_set(iid); self.tv.see(iid)
        # the previews of all the samples are computed in the background
        for v in ses.videos:
            self.req.put(v['ruta'])
        self.grab_set()

    # ---------------------------------------------------------------- datos
    def _cols(self):
        return self.ses.campos()

    def _contar(self):
        nv = sum(1 for v in self.ses.videos if v.get('validado'))
        t = "%d de %d muestras validadas · %d marcadas" % (nv, len(self.ses.videos), len(self.marcadas))
        f = getattr(self, 'filtro', None)
        if f is not None and f.activo():
            t += " · se muestran %d · %s" % (len(f.visibles()), f.resumen())
        self.lbl_prog.config(text=t)

    def _id_rep(self, v, s):
        """Identifier under which the animal appears in Reports: the animal number or, if that number is repeated in another
        box or group of the list, the number with what distinguishes it (e.g. «R1 · 00B»)."""
        try:
            return self.ses.ids_animales().get(os.path.normcase(os.path.abspath(v['ruta'])), s.get('numero_animal', '')) or ''
        except Exception:
            return s.get('numero_animal', '') or ''

    # ---------------------------------------------------------------- table: tick boxes and editing
    def _on_click(self, ev):
        if self.tv.identify_region(ev.x, ev.y) != 'cell':
            return
        if self.tv.identify_column(ev.x) == '#1':
            r = self.tv.identify_row(ev.y)
            if r:
                self._alternar(r)

    def _alternar(self, r):
        self.marcadas.symmetric_difference_update({r}); self._refresh_row(r)
        self._contar()

    def _obtener(self, r, k):
        if k == 'chk':
            return CHK if r in self.marcadas else UNCHK
        return self.suj[r].get(k, '') or ''

    def _guardar_celda(self, r, k, val):
        return self._set(r, k, val)

    def _marcar(self, modo):
        # with an active filter, the buttons act only on the visible rows
        vis = set(self.filtro.visibles()) if getattr(self, 'filtro', None) is not None and self.filtro.activo() else None
        base = [v['ruta'] for v in self.ses.videos if vis is None or v['ruta'] in vis]
        if modo == 'todas':
            self.marcadas = set(base) if vis is None else (self.marcadas | set(base))
        elif modo == 'pend':
            pend = {r for r in base if not next(v for v in self.ses.videos if v['ruta'] == r).get('validado')}
            self.marcadas = pend if vis is None else ((self.marcadas - set(base)) | pend)
        else:
            self.marcadas = set() if vis is None else (self.marcadas - set(base))
        self._fill()

    def _set(self, ruta, k, val):
        if k == 'fecha_inicio_tratamiento' and not SS.fecha_valida(val):
            self.msg.config(fg=ROJO, text="La fecha debe ser DD-MM-AAAA."); return False
        previo = self.suj[ruta].get('numero_animal')
        self.suj[ruta][k] = val
        if k == 'numero_animal' and self.lista:
            import abril_lista_animales as OS
            n = OS.aplicar_lista(self.suj[ruta], self.lista, previo)
            if val and val not in self.lista:
                self.msg.config(fg=ROJO, text="El animal %s no está en la lista de animales: capture sus datos a mano o agréguelo a la lista." % val)
            elif n:
                self.after(10, lambda: self._ok("Datos del animal %s tomados de la lista (%d)." % (val, n)))
        v = next(x for x in self.ses.videos if x['ruta'] == ruta)
        v['sujetos'] = [dict(self.suj[ruta], compartimento='')]
        self.ses.guardar(); self._refresh_row(ruta)
        if not (k == 'numero_animal' and self.lista):
            self.msg.config(fg=ROJO, text="")
        return True

    POR_VIDEO = ()                         # data of each video (not of the animal): they do not go in the list

    def _ok(self, t):
        """Confirmation message in green; after 4 s it is cleared if nothing replaced it (warnings stay in red)."""
        self._ok_n = getattr(self, '_ok_n', 0) + 1
        n = self._ok_n
        self.msg.config(text=t, fg=VERDE)

        def limpiar():
            if self.msg.winfo_exists() and n == self._ok_n and self.msg.cget('text') == t:
                self.msg.config(fg=ROJO, text='')
            if self.msg.winfo_exists() and n == self._ok_n:
                self.msg.config(fg=ROJO)
        self.after(4000, limpiar)

    def _opciones(self, k):
        if k == 'sexo':
            return ['Macho', 'Hembra']
        if k == 'numero_animal' and self.lista:
            return sorted(self.lista)
        return None

    def _texto_lista(self):
        p = (self.ses.d.get('parametros') or {}).get('lista_animales_ruta')
        self.lbl_lista.config(text=("%d animales en la lista (%s): escriba el número del animal y se llenan sus demás datos"
                                    % (len(self.lista), os.path.basename(p) if p else 'lista')) if self.lista else
                               "sin lista: genere la plantilla, llénela en Excel (una fila por animal) e impórtela")

    def _cargar_lista(self, lista, ruta=None, mtime=None):
        self.lista = lista
        par = self.ses.d.setdefault('parametros', {})
        par['lista_animales'] = lista
        if ruta:
            par['lista_animales_ruta'] = os.path.abspath(ruta)
            par['lista_animales_mtime'] = mtime if mtime is not None else os.path.getmtime(ruta)
        self.ses.guardar()
        self._texto_lista()

    def _aplicar_lista_todas(self):
        """Applies the list to all the rows that already have an animal number; returns the changed (rows, fields)."""
        import abril_lista_animales as OS
        nf = nc = 0
        for v in self.ses.videos:
            s = self.suj[v['ruta']]
            if str(s.get('numero_animal') or '').strip():
                c = OS.aplicar_lista(s, self.lista)
                if c:
                    nf += 1; nc += c
                    v['sujetos'] = [dict(s, compartimento='')]
        self.ses.guardar()
        return nf, nc

    def importar_lista(self):
        import abril_lista_animales as OS
        p = filedialog.askopenfilename(parent=self, title="Lista de animales", filetypes=[("Excel o CSV", "*.xlsx *.csv"), ("Todos", "*.*")])
        if not p:
            return
        try:
            lista = OS.leer_lista(self.ses, p, excluir=self.POR_VIDEO)
        except Exception as e:
            messagebox.showerror("ABRIL-YMaze", "No se pudo leer la lista:\n%s" % e, parent=self); return
        self._cargar_lista(lista, p)
        nf, nc = self._aplicar_lista_todas()
        self._fill()
        messagebox.showinfo("ABRIL-YMaze", "Lista con %d animales. Se actualizaron %d filas que ya tenían número (%d datos).\n\n"
                                     "Al escribir o corregir el número de un animal, sus demás datos (sexo, cepa, genotipo, "
                                     "tratamiento…) se toman de la lista. Si corrige y "
                                     "guarda el Excel de la lista, ABRIL-YMaze detecta el cambio y actualiza la tabla sola."
                            % (len(lista), nf, nc), parent=self)

    def _vigilar_lista(self):
        """If the list file changed (a corrected version was saved), it is read again and the changes applied."""
        if not self.winfo_exists():
            return
        try:
            par = self.ses.d.get('parametros') or {}
            p = par.get('lista_animales_ruta')
            if p and os.path.exists(p) and os.path.getmtime(p) != par.get('lista_animales_mtime'):
                import abril_lista_animales as OS
                lista = OS.leer_lista(self.ses, p, excluir=self.POR_VIDEO)
                self._cargar_lista(lista, p, os.path.getmtime(p))
                nf, nc = self._aplicar_lista_todas(); self._fill()
                self._ok("Lista de animales actualizada (%s): %d animales; %d filas cambiaron (%d datos)."
                         % (os.path.basename(p), len(lista), nf, nc))
        except Exception:
            pass                       # the file may be half-saved: it is tried again at the next check
        self.after(2000, self._vigilar_lista)

    def dato_a_marcadas(self):
        if not self.marcadas:
            self.msg.config(fg=ROJO, text="Marque primero las muestras (casilla de la primera columna)."); return
        cols = self._cols()
        d = tk.Toplevel(self); d.title("Aplicar un dato a las muestras marcadas"); d.transient(self); d.grab_set()
        f = ttk.Frame(d, padding=12); f.pack()
        ttk.Label(f, text="Dato:").grid(row=0, column=0, sticky="w")
        vk = tk.StringVar(value=cols[0][1]); ttk.Combobox(f, textvariable=vk, values=[l for _, l in cols], state="readonly", width=34).grid(row=0, column=1, padx=6)
        ttk.Label(f, text="Valor:").grid(row=1, column=0, sticky="w", pady=6)
        vv = tk.StringVar(); ttk.Entry(f, textvariable=vv, width=36).grid(row=1, column=1, padx=6)

        def ok():
            k = next(k for k, l in cols if l == vk.get())
            for r in list(self.marcadas):
                self._set(r, k, vv.get().strip())
            d.destroy()
        ttk.Button(f, text="Aplicar a %d muestras" % len(self.marcadas), command=ok).grid(row=2, column=1, sticky="e", pady=(6, 0))

    def add_field(self):
        n = simpledialog.askstring("ABRIL", "Nombre del nuevo dato (p. ej., Peso (g), Lote):", parent=self)
        if not n:
            return
        self.ses.agregar_campo(n)
        self._reconstruir()

    FIJAS = ('numero_animal',)          # needed for the analysis: it is neither hidden nor deleted

    def _ocultas(self):
        return list(((self.ses.d.get('parametros') or {}).get('columnas_ocultas_validacion') or []))

    def _reconstruir(self):
        filtros = dict(self.filtro.filtros) if getattr(self, 'filtro', None) is not None else {}
        for w in self.winfo_children():
            w.destroy()
        self._build()
        self.filtro.filtros = {c: v for c, v in filtros.items() if c in self.tv['columns']}
        self._fill()

    def columnas(self):
        """Choose which data columns are shown and delete user-added fields no longer used."""
        d = tk.Toplevel(self); d.title("Columnas de la tabla"); d.transient(self); d.grab_set()
        f = ttk.Frame(d, padding=12); f.pack(fill="both", expand=True)
        tk.Label(f, text="Desmarque las columnas que no quiere ver (los datos se conservan). Los datos agregados con «＋ Añadir dato…»\n"
                         "o importados de la lista de animales se pueden eliminar por completo de la sesión.",
                 justify="left", fg=GRIS).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        extra = {c['clave'] for c in self.ses.d.get('campos_extra', [])}
        ocultas = set(self._ocultas()); vs = {}
        for i, (k, lab) in enumerate(self._cols(), 1):
            vs[k] = tk.BooleanVar(value=k not in ocultas)
            cb = ttk.Checkbutton(f, text=lab, variable=vs[k]); cb.grid(row=i, column=0, sticky="w")
            if k in self.FIJAS:
                cb.state(['disabled']); vs[k].set(True)
                ttk.Label(f, text="necesaria", foreground=GRIS).grid(row=i, column=1, sticky="w", padx=8)
            elif k in extra:
                ttk.Label(f, text="dato agregado", foreground=GRIS).grid(row=i, column=1, sticky="w", padx=8)
                ttk.Button(f, text="Eliminar…", command=lambda k_=k, l_=lab: eliminar(k_, l_)).grid(row=i, column=2, sticky="e")

        def eliminar(k, lab):
            n = sum(1 for v in list(self.ses.d.get('videos', []))
                    for s_ in v.get('sujetos', []) if str(s_.get(k) or '').strip())
            if not messagebox.askyesno("ABRIL-YMaze", "¿Eliminar la columna «%s» y sus valores (%d muestras con dato) de toda la sesión?\n\n"
                                                "Esta acción no se puede deshacer." % (lab, n), parent=d):
                return
            self.ses.quitar_campo(k)
            for s_ in self.suj.values():
                s_.pop(k, None)
            par = self.ses.d.setdefault('parametros', {})
            par['columnas_ocultas_validacion'] = [c for c in self._ocultas() if c != k]
            self.ses.guardar(); d.destroy(); self._reconstruir()
            self._ok("Columna «%s» eliminada de la sesión." % lab)

        def aceptar():
            par = self.ses.d.setdefault('parametros', {})
            par['columnas_ocultas_validacion'] = [k for k, v in vs.items() if not v.get() and k not in self.FIJAS]
            self.ses.guardar(); d.destroy(); self._reconstruir()
        bf = ttk.Frame(f); bf.grid(row=len(vs) + 2, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ttk.Button(bf, text="Mostrar todas", command=lambda: [v.set(True) for v in vs.values()]).pack(side="left", padx=(0, 12))
        ttk.Button(bf, text="Cancelar", command=d.destroy).pack(side="left")
        ttk.Button(bf, text="Aceptar", command=aceptar).pack(side="left", padx=(6, 0))

    def _poll(self):
        try:
            while True:
                m = self.q.get_nowait()
                if m[0] == 'prev':
                    _, ruta, data, info = m
                    self.info[ruta] = info
                    v = next((x for x in self.ses.videos if x['ruta'] == ruta), None)
                    if v is not None:
                        v['aparato'] = info.get('aparato', {})
                    self._refresh_row(ruta)
                    if ruta == self.sel:
                        self._show(data, info)
                elif m[0] == 'err':
                    self.info[m[1]] = dict(ok=False, texto=m[2])
                    self._refresh_row(m[1])
                    if m[1] == self.sel:
                        self.view.config(image="", text="No se pudo detectar el aparato:\n" + m[2]); self.cap.config(text="")
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(150, self._poll)

    def _show(self, data, info):
        from PIL import Image, ImageTk
        im = Image.open(io.BytesIO(data))
        sc = min((self.PV - 6) / im.width, (self.PV - 6) / im.height)
        im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))))
        self._img = ImageTk.PhotoImage(im)
        self.view.config(image=self._img, text="")
        self.cap.config(text=info.get('texto', ''), fg=("#374151" if info.get('ok', True) else ROJO))

    def _invalidar(self, rutas):
        for r in rutas:
            for ext in ('.png', '.json'):
                try:
                    os.remove(self._base(r) + ext)
                except OSError:
                    pass
            self.info.pop(r, None)
            self.req.put(r)
            self._refresh_row(r)

    def usar_auto(self):
        if self.sel and messagebox.askyesno("ABRIL-YMaze", "¿Descartar el ajuste de esta muestra y usar la detección automática?", parent=self):
            self._set_geom([self.sel], None)

    def close(self):
        for v in self.ses.videos:
            v['sujetos'] = [dict(self.suj[v['ruta']], compartimento='')]
        self.ses.guardar()
        self.req.put(None)
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()
        if self.on_close:
            self.on_close()

