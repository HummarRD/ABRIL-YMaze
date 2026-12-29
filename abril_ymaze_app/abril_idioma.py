# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""Interface language (Spanish / English) for ABRIL-YMaze.

The program is written in Spanish. When English is selected, every text is translated at the point where it is shown:
Tk/ttk widgets, window titles, dialogs, the analysis log, Excel workbooks, PDF reports and figures. Program logic,
internal keys, column identifiers and saved sessions are never changed, so a session can be opened in either language.

The translations are in ``abril_idioma_en.json``: ``exact`` maps whole Spanish strings to English, and ``plantillas``
holds templates whose ``{0}``, ``{1}``... slots stand for the variable parts of a message (numbers, names, paths).
A text with no translation is shown as it is (in Spanish), so a missing entry never stops the program.

The language is stored as ``idioma`` ("es" or "en") in the same preferences file as the theme; the first time, it
follows the language of the operating system. A change takes effect when the program is restarted."""
import os
import re
import sys
import json
import locale

IDIOMAS = ('es', 'en')
NOMBRE_IDIOMA = {'es': 'Español', 'en': 'English'}

_estado = dict(idioma=None, exact={}, plantillas=[], cargado=False, instalado=False, registro=None)


# ---------------------------------------------------------------- language choice
def _idioma_sistema():
    """'es' if the operating system's interface language is Spanish, otherwise 'en'."""
    try:
        if sys.platform.startswith('win'):
            import ctypes
            lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return 'es' if (lid & 0x3FF) == 0x0A else 'en'
    except Exception:
        pass
    for v in ('LC_ALL', 'LC_MESSAGES', 'LANG', 'LANGUAGE'):
        x = os.environ.get(v, '')
        if x:
            return 'es' if x.lower().startswith('es') else 'en'
    try:
        x = locale.getlocale()[0] or ''
        return 'es' if x.lower().startswith(('es', 'spanish')) else 'en'
    except Exception:
        return 'es'


def idioma():
    """Language in use for this run ('es' or 'en'). Fixed at the first call, so a change applies after a restart."""
    if _estado['idioma'] is None:
        v = os.environ.get('ABRIL_IDIOMA', '').strip().lower()
        if v not in IDIOMAS:
            try:
                import abril_tema as T
                v = T.preferencias().get('idioma')
            except Exception:
                v = None
        _estado['idioma'] = v if v in IDIOMAS else _idioma_sistema()
    return _estado['idioma']


def idioma_guardado():
    """Language saved in the preferences (the one the next run will use)."""
    try:
        import abril_tema as T
        v = T.preferencias().get('idioma')
    except Exception:
        v = None
    return v if v in IDIOMAS else idioma()


def guardar_idioma(cod):
    import abril_tema as T
    if cod in IDIOMAS:
        T.guardar_preferencia('idioma', cod)


def ingles():
    return idioma() == 'en'


# ---------------------------------------------------------------- catalogue
def _ruta_catalogo():
    for base in (getattr(sys, '_MEIPASS', None), os.path.dirname(os.path.abspath(__file__))):
        if base:
            p = os.path.join(base, 'abril_idioma_en.json')
            if os.path.exists(p):
                return p
    return None


_HUECO = re.compile(r'\{(\d+)!?\}')


def _compilar(es):
    """Regular expression for a Spanish template ('{0}' slots match any text). A template written with a leading «~»
    keeps wide slots even when it has little fixed text (e.g. «~{0}. {1} ({2}): {3}» for numbered notes)."""
    ancho = es.startswith('~')
    if ancho:
        es = es[1:]
    partes = _HUECO.split(es)
    rx, orden = '', []
    # a template with little fixed text (e.g. «{0} de {1}») only takes single words in its slots, so that it cannot
    # swallow a longer message that merely contains « de »
    letras = sum(ch.isalpha() for i in range(0, len(partes), 2) for ch in partes[i])
    hueco = '(.*?)' if (letras >= 8 or ancho) else r'(\S{1,400}?)'
    if '\n' not in es and hueco == '(.*?)':
        hueco = '([^\n]*?)'           # a one-line template never swallows a multi-line text
    estrechos = set(re.findall(r'\{(\d+)!\}', es))     # «{1!}»: a short label without ( ) : ;
    for i, p in enumerate(partes):
        if i % 2:
            orden.append(int(p)); rx += r'([^():;]{1,80}?)' if p in estrechos else hueco
        else:
            rx += re.escape(p)
    fijo = max((partes[i] for i in range(0, len(partes), 2)), key=lambda p: len(p.strip()))
    return re.compile(rx + r'\Z', re.S), orden, fijo


def _cargar():
    if _estado['cargado']:
        return
    _estado['cargado'] = True
    p = _ruta_catalogo()
    if not p:
        return
    try:
        with open(p, encoding='utf-8') as f:
            d = json.load(f)
    except Exception:
        return
    _estado['exact'] = {k: v for k, v in d.get('exact', {}).items() if v}
    pl = []
    for es, en in d.get('plantillas', []):
        if not en or not _HUECO.search(es):
            continue
        try:
            rx, orden, fijo = _compilar(es)
        except re.error:
            continue
        if len(fijo.strip()) < 2 and not es.startswith('~'):   # almost no fixed text would match anything
            continue
        pl.append((len(es.lstrip('~')) - 3 * len(orden), fijo, rx, orden, en))
    pl.sort(key=lambda t: -t[0])          # the most specific template first
    _estado['plantillas'] = pl


# ---------------------------------------------------------------- translation
_BORDE = re.compile(r'^([\s•·▶►◀✔✓✗✘☐☑⚠■●▲▼⟳✥⬚→←↑↓…:\-–—*#()\[\]0-9.,%＋－]*)(.*?)([\s•·:…\-–—*()\[\]✎⚠▸▾]*)$', re.S)
_SEP = re.compile(r'(\s+[·›|]\s+)')
_PYC = re.compile(r'(;\s+)')
_COMA = re.compile(r'(,\s+)')


def _buscar(s, prof=0):
    ex = _estado['exact']
    t = ex.get(s)
    if t is not None:
        return t
    for _, fijo, rx, orden, en in _estado['plantillas']:
        if fijo not in s:
            continue
        m = rx.match(s)
        if not m:
            continue
        vals = {}
        for k, g in zip(orden, m.groups()):
            vals[str(k)] = _tr(g, prof + 1) if prof < 4 else g
        try:
            return _HUECO.sub(lambda mm: vals.get(mm.group(1), mm.group(0)), en)
        except Exception:
            return None
    return None


def _tr(s, prof=0):
    if not s or len(s) > 20000:
        return s
    t = _buscar(s, prof)
    if t is not None:
        return t
    st = s.strip()
    if st != s and st:
        t = _buscar(st, prof)
        if t is not None:
            i = s.index(st)
            return s[:i] + t + s[i + len(st):]
    m = _BORDE.match(s)
    if m and (m.group(1) or m.group(3)) and m.group(2):
        t = _buscar(m.group(2), prof)
        if t is not None:
            return m.group(1) + t + m.group(3)
        if m.group(1) and m.group(3):
            t = _buscar(m.group(2) + m.group(3), prof)       # e.g. «●  Analizando…»: keep the final «…»
            if t is not None:
                return m.group(1) + t
    if '\n' in s:
        lineas = s.split('\n')
        # a label wrapped over several lines (textwrap): translate it whole and wrap it again
        junto = ' '.join(x.strip() for x in lineas if x.strip())
        t = _estado['exact'].get(junto)          # whole texts only: a template could match the joined lines by chance
        if t is not None and len(lineas) > 1:
            import textwrap
            ancho = max(len(x) for x in lineas)
            return '\n'.join(textwrap.wrap(t, max(ancho, 8))) if ancho else t
        nuevas = [_tr(x, prof) for x in lineas]
        if nuevas != lineas:
            return '\n'.join(nuevas)
        return s
    if prof < 4:
        # texts joined with « · », « › » or «; » (a help line plus a hint, several quality-control notes), or a list
        # of names joined with «, » (translated only if most of its items are known)
        for sep, minimo in ((_SEP, 0.0), (_PYC, 0.0), (_COMA, 0.5)):
            if not sep.search(s):
                continue
            partes = sep.split(s)
            nuevas = [p if i % 2 else _tr(p, prof + 1) for i, p in enumerate(partes)]
            cambiadas = sum(1 for i, (a, b) in enumerate(zip(partes, nuevas)) if i % 2 == 0 and a != b)
            if cambiadas and cambiadas >= minimo * ((len(partes) + 1) // 2):
                return ''.join(nuevas)
    return s


def tr(s):
    """English text for a Spanish string when English is selected; otherwise (or with no translation) the same text."""
    if not isinstance(s, str) or idioma() != 'en':
        return s
    _cargar()
    t = _tr(s)
    reg = _estado['registro']
    if reg is not None and t == s and any(c.isalpha() for c in s):
        reg.add(s)
    return t


def en(s):
    """English text of a Spanish string whatever the language in use (e.g. to recognise the headers of a file that
    was written in English)."""
    if not isinstance(s, str):
        return s
    _cargar()
    return _tr(s)


def tr_hoja(nombre):
    """Excel sheet name (at most 31 characters). A Spanish name cut at 31 characters is matched to the full text."""
    if not isinstance(nombre, str) or idioma() != 'en':
        return nombre
    t = tr(nombre)
    if t == nombre and len(nombre) >= 28:
        for es, en in _estado['exact'].items():
            if es.startswith(nombre) and len(es) > len(nombre):
                t = en
                break
    return re.sub(r'[\[\]\*\?\\:/]', ' ', t)[:31]


def tr_lista(xs):
    return [tr(x) for x in xs]


def registrar(conjunto):
    """Testing aid: collect every shown text that had no translation into ``conjunto``."""
    _estado['registro'] = conjunto


# ---------------------------------------------------------------- hooks
def _tr_opciones(d, claves=('text', 'title', 'label', 'message', 'detail')):
    if not d:
        return d
    if isinstance(d, dict):
        for k in claves:
            if isinstance(d.get(k), str):
                d[k] = tr(d[k])
            elif isinstance(d.get('-' + k), str):
                d['-' + k] = tr(d['-' + k])
    return d


def _hooks_tk():
    import tkinter as tk
    from tkinter import ttk, messagebox, commondialog

    base_init = tk.BaseWidget.__init__

    def init(self, master, widgetName, cnf={}, kw={}, extra=()):
        cnf = _tr_opciones(dict(cnf)) if cnf else cnf
        kw = _tr_opciones(dict(kw)) if kw else kw
        base_init(self, master, widgetName, cnf, kw, extra)
    tk.BaseWidget.__init__ = init

    conf = tk.Misc._configure

    def _configure(self, cmd, cnf, kw):
        if isinstance(cnf, dict):
            cnf = _tr_opciones(dict(cnf))
        kw = _tr_opciones(dict(kw)) if kw else kw
        return conf(self, cmd, cnf, kw)
    tk.Misc._configure = _configure

    titulo = tk.Wm.wm_title

    def wm_title(self, string=None):
        return titulo(self, tr(string) if isinstance(string, str) else string)
    tk.Wm.wm_title = tk.Wm.title = wm_title

    # menus
    madd = tk.Menu.add

    def menu_add(self, itemType, cnf={}, **kw):
        return madd(self, itemType, _tr_opciones(dict(cnf)) if cnf else cnf, **_tr_opciones(kw))
    tk.Menu.add = menu_add
    mcfg = tk.Menu.entryconfigure

    def menu_cfg(self, index, cnf=None, **kw):
        return mcfg(self, index, _tr_opciones(dict(cnf)) if cnf else cnf, **_tr_opciones(kw))
    tk.Menu.entryconfigure = tk.Menu.entryconfig = menu_cfg

    # canvas text, listbox rows, text widgets used as logs
    ccreate = tk.Canvas._create

    def c_create(self, itemType, args, kw):
        if itemType == 'text':
            kw = _tr_opciones(dict(kw)) if kw else kw
            if args and isinstance(args[-1], dict):
                args = args[:-1] + (_tr_opciones(dict(args[-1])),)
        return ccreate(self, itemType, args, kw)
    tk.Canvas._create = c_create
    citem = tk.Canvas.itemconfigure

    def c_item(self, tagOrId, cnf=None, **kw):
        return citem(self, tagOrId, _tr_opciones(dict(cnf)) if isinstance(cnf, dict) else cnf, **_tr_opciones(kw))
    tk.Canvas.itemconfigure = tk.Canvas.itemconfig = c_item

    lins = tk.Listbox.insert

    def l_insert(self, index, *elements):
        return lins(self, index, *[tr(e) for e in elements])
    tk.Listbox.insert = l_insert

    tins = tk.Text.insert

    def t_insert(self, index, chars, *args):
        if getattr(self, '_abril_traducir', True):
            chars = tr(chars)
        return tins(self, index, chars, *args)
    tk.Text.insert = t_insert

    # ttk: notebook tabs, tree headings
    nadd = ttk.Notebook.add

    def nb_add(self, child, **kw):
        return nadd(self, child, **_tr_opciones(kw))
    ttk.Notebook.add = nb_add
    ntab = ttk.Notebook.tab

    def nb_tab(self, tab_id, option=None, **kw):
        return ntab(self, tab_id, option, **_tr_opciones(kw))
    ttk.Notebook.tab = nb_tab
    nins = ttk.Notebook.insert

    def nb_ins(self, pos, child, **kw):
        return nins(self, pos, child, **_tr_opciones(kw))
    ttk.Notebook.insert = nb_ins

    # tree rows: shown values are translated (e.g. «Macho», «validada»); a tree can opt out with _abril_traducir = False
    def _vals(tv, kw):
        if getattr(tv, '_abril_traducir', True):
            if isinstance(kw.get('text'), str):
                kw['text'] = tr(kw['text'])
            v = kw.get('values')
            if isinstance(v, (list, tuple)):
                kw['values'] = [tr(x) if isinstance(x, str) else x for x in v]
        return kw
    tins_ = ttk.Treeview.insert

    def tv_insert(self, parent, index, iid=None, **kw):
        return tins_(self, parent, index, iid, **_vals(self, kw))
    ttk.Treeview.insert = tv_insert
    titem = ttk.Treeview.item

    def tv_item(self, item, option=None, **kw):
        return titem(self, item, option, **_vals(self, kw))
    ttk.Treeview.item = tv_item
    tset = ttk.Treeview.set

    def tv_set(self, item, column=None, value=None):
        if isinstance(value, str) and getattr(self, '_abril_traducir', True):
            value = tr(value)
        return tset(self, item, column, value)
    ttk.Treeview.set = tv_set

    thead = ttk.Treeview.heading

    def tv_heading(self, column, option=None, **kw):
        return thead(self, column, option, **_tr_opciones(kw))
    ttk.Treeview.heading = tv_heading

    # read-only combo boxes: the list shows English, the program keeps reading and writing the Spanish values
    _hook_combobox(tk, ttk)

    # message boxes and file dialogs
    mshow = messagebox._show

    def m_show(title=None, message=None, _icon=None, _type=None, **options):
        return mshow(tr(title), tr(message), _icon, _type, **_tr_opciones(options))
    messagebox._show = m_show
    dinit = commondialog.Dialog.__init__

    def d_init(self, master=None, **options):
        _tr_opciones(options)
        ft = options.get('filetypes')
        if ft:
            try:
                options['filetypes'] = [(tr(a), b) for a, b in ft]
            except Exception:
                pass
        dinit(self, master, **options)
    commondialog.Dialog.__init__ = d_init


def _hook_combobox(tk, ttk):
    cinit = ttk.Combobox.__init__

    def init(self, master=None, **kw):
        estado = str(kw.get('state', ''))
        vals = kw.get('values')
        var = kw.get('textvariable')
        if estado != 'readonly' or vals is None:
            return cinit(self, master, **kw)
        vals = list(vals)
        self._abril_vals = vals
        kw['values'] = [tr(v) for v in vals]
        if isinstance(var, tk.Variable):
            vis = tk.StringVar(master)
            self._abril_var, self._abril_vis = var, vis
            kw['textvariable'] = vis
            bloqueo = [False]

            def de_programa(*_a):
                if bloqueo[0]:
                    return
                bloqueo[0] = True
                try: vis.set(tr(var.get()))
                finally: bloqueo[0] = False

            def de_usuario(*_a):
                if bloqueo[0]:
                    return
                bloqueo[0] = True
                try: var.set(self._abril_es(vis.get()))
                finally: bloqueo[0] = False
            var.trace_add('write', de_programa)
            vis.trace_add('write', de_usuario)
            de_programa()
        cinit(self, master, **kw)
    ttk.Combobox.__init__ = init

    def a_es(self, v):
        for x in getattr(self, '_abril_vals', ()):
            if tr(x) == v:
                return x
        return v
    ttk.Combobox._abril_es = a_es

    cget_ = ttk.Combobox.get

    def get(self):
        v = cget_(self)
        return self._abril_es(v) if hasattr(self, '_abril_vals') else v
    ttk.Combobox.get = get

    cset = ttk.Combobox.set

    def set_(self, value):
        return cset(self, tr(value) if hasattr(self, '_abril_vals') else value)
    ttk.Combobox.set = set_

    conf = ttk.Combobox.configure

    def configure(self, cnf=None, **kw):
        if hasattr(self, '_abril_vals') and 'values' in kw:
            self._abril_vals = list(kw['values'])
            kw['values'] = [tr(v) for v in self._abril_vals]
        return conf(self, cnf, **kw)
    ttk.Combobox.configure = ttk.Combobox.config = configure


def _hooks_salidas():
    """Excel (openpyxl), figures (matplotlib) and PDF (reportlab)."""
    try:
        from openpyxl.cell.cell import Cell
        from openpyxl.worksheet.worksheet import Worksheet
        from openpyxl.workbook.workbook import Workbook
        bind = Cell._bind_value

        def _bind_value(self, value):
            return bind(self, tr(value) if isinstance(value, str) and not value.startswith('=') else value)
        Cell._bind_value = _bind_value
        hl = Cell.hyperlink

        def hl_set(self, val):
            if isinstance(val, str) and val.startswith('#'):
                val = re.sub(r"#'(.+?)'!", lambda m: "#'%s'!" % tr_hoja(m.group(1)), val)
            hl.fset(self, val)
        Cell.hyperlink = property(hl.fget, hl_set)
        tit = Worksheet.title

        def t_set(self, v):
            tit.fset(self, tr_hoja(v) if isinstance(v, str) else v)
        Worksheet.title = property(tit.fget, t_set)
        gi = Workbook.__getitem__

        def w_get(self, key):
            try:
                return gi(self, key)
            except KeyError:
                return gi(self, tr_hoja(key))
        Workbook.__getitem__ = w_get
        ci = Workbook.__contains__
        Workbook.__contains__ = lambda self, key: ci(self, key) or (isinstance(key, str) and ci(self, tr_hoja(key)))
        mv = Workbook.move_sheet

        def w_move(self, sheet, offset=0):
            return mv(self, self[sheet] if isinstance(sheet, str) else sheet, offset)
        Workbook.move_sheet = w_move
    except Exception:
        pass
    try:
        import matplotlib.text as mtext
        st = mtext.Text.set_text

        def set_text(self, s):
            return st(self, tr(s) if isinstance(s, str) else s)
        mtext.Text.set_text = set_text
    except Exception:
        pass
    try:
        from reportlab.platypus import paragraph, tables
        from reportlab.pdfgen import canvas as rcanvas
        pinit = paragraph.Paragraph.__init__

        def p_init(self, text, *a, **k):
            return pinit(self, tr(text) if isinstance(text, str) else text, *a, **k)
        paragraph.Paragraph.__init__ = p_init
        tinit = tables.Table.__init__

        def t_init(self, data, *a, **k):
            try:
                data = [[tr(c) if isinstance(c, str) else c for c in fila] for fila in data]
            except Exception:
                pass
            return tinit(self, data, *a, **k)
        tables.Table.__init__ = t_init
        for nombre in ('drawString', 'drawCentredString', 'drawRightString'):
            f0 = getattr(rcanvas.Canvas, nombre)

            def f(self, x, y, text, *a, _f0=f0, **k):
                return _f0(self, x, y, tr(text) if isinstance(text, str) else text, *a, **k)
            setattr(rcanvas.Canvas, nombre, f)
        sti = rcanvas.Canvas.setTitle
        rcanvas.Canvas.setTitle = lambda self, t: sti(self, tr(t))
    except Exception:
        pass


def instalar(tk_tambien=True):
    """Install the translation hooks (only when English is selected). Call before the windows are built; the
    modules that write Excel, PDF or figures call it with ``tk_tambien=False`` so that worker processes translate too."""
    if idioma() != 'en':
        return
    _cargar()
    if not _estado['instalado']:
        _estado['instalado'] = True
        _hooks_salidas()
    if tk_tambien and not _estado.get('tk'):
        _estado['tk'] = True
        try:
            _hooks_tk()
        except Exception:
            pass


# ---------------------------------------------------------------- language selector
_AVISO = {
    'es': ('Idioma', 'La interfaz cambiará a español al reiniciar ABRIL-YMaze.\n\n¿Reiniciar ahora?',
           'La interfaz cambiará a español la próxima vez que abra ABRIL-YMaze (hay un análisis en curso).'),
    'en': ('Language', 'The interface will change to English when ABRIL-YMaze restarts.\n\nRestart now?',
           'The interface will change to English the next time you open ABRIL-YMaze (an analysis is running).'),
}


def reiniciar(raiz):
    """Start a new copy of the program (same arguments) and close this one."""
    import subprocess
    env = dict(os.environ); env.pop('ABRIL_IDIOMA', None)
    args = [sys.executable] + (sys.argv[1:] if getattr(sys, 'frozen', False) else sys.argv)
    try:
        subprocess.Popen(args, env=env, close_fds=True)
    except Exception:
        return False
    try:
        raiz.destroy()
    except Exception:
        pass
    return True


def selector(master, raiz=None, ocupado=None, **kw):
    """Drop-down «Español / English». The choice is saved; the program offers to restart so that it takes effect.
    ``ocupado`` is a function that returns True while work is running (then the change waits for the next start)."""
    import tkinter as tk
    from tkinter import ttk, messagebox
    nombres = [NOMBRE_IDIOMA[c] for c in IDIOMAS]
    cb = ttk.Combobox(master, values=nombres, state='readonly', **kw)
    cb.set(NOMBRE_IDIOMA[idioma_guardado()])

    def elegir(_e=None):
        cod = {v: k for k, v in NOMBRE_IDIOMA.items()}.get(cb.get())
        cb.selection_clear()
        if cod not in IDIOMAS or cod == idioma_guardado():
            return
        guardar_idioma(cod)
        if cod == idioma():
            return
        tit, preg, luego = _AVISO[cod]
        ventana = master.winfo_toplevel()
        if ocupado is not None and ocupado():
            messagebox.showinfo(tit, luego, parent=ventana)
            return
        if messagebox.askyesno(tit, preg, parent=ventana):
            reiniciar(raiz or ventana)
    cb.bind('<<ComboboxSelected>>', elegir)
    return cb
