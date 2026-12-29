# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL - Appearance: light or dark theme (Sun Valley, Windows 11 style), «System» mode that follows Windows,
sharp display on high-resolution monitors and colours of the classic Tk widgets.
Author: Humberto Martínez-Orozco."""
import os
import re
import sys
import json
import colorsys
import tkinter as tk
from tkinter import ttk

MODOS = ('sistema', 'claro', 'oscuro')
NOMBRE_MODO = {'sistema': 'Igual que Windows', 'claro': 'Claro', 'oscuro': 'Oscuro'}

# interface palette (sidebar, cards, texts and states) in each theme
PAL = {
    'light': dict(bg='#FAFAFA', card='#FFFFFF', field='#FFFFFF', side='#13294B', side_hi='#1F3F8C', side_card='#1B3560',
                  side_tx='#C7D2E6', side_mut='#7C8BA8', side_mark='#8AB4F8', tx='#111827', mut='#6B7280', line='#E5E7EB',
                  acc='#005FB8', titulo='#1F3F8C', sub='#2B8CC4', ok='#15803D', okbg='#DCFCE7', warn='#B45309',
                  warnbg='#FEF3C7', err='#B91C1C', errbg='#FEE2E2', badge='#FDE68A', badge_tx='#13294B', video='#111827'),
    'dark': dict(bg='#1C1C1C', card='#2B2B2B', field='#2B2B2B', side='#0E1A2E', side_hi='#1F3F8C', side_card='#16253F',
                 side_tx='#AAB6CC', side_mut='#6F7E99', side_mark='#8AB4F8', tx='#F3F4F6', mut='#9CA3AF', line='#3A3A3A',
                 acc='#57C8FF', titulo='#8AB4F8', sub='#7CC4F0', ok='#4ADE80', okbg='#14361F', warn='#FBBF24',
                 warnbg='#3B2F10', err='#F87171', errbg='#3F1D1D', badge='#FDE68A', badge_tx='#13294B', video='#0B0F17'),
}

_estado = dict(tema='light', modo='sistema', escala=1.0, root=None, callbacks=[], sv=False)


# ---------------------------------------------------------------- preferencias
def _ruta_pref():
    base = os.environ.get('APPDATA') or os.path.join(os.path.expanduser('~'), '.config')
    d = os.path.join(base, 'ABRIL')
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return os.path.join(d, 'preferencias.json')


def preferencias():
    try:
        with open(_ruta_pref(), encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def guardar_preferencia(clave, valor):
    p = preferencias()
    p[clave] = valor
    try:
        with open(_ruta_pref(), 'w', encoding='utf-8') as f:
            json.dump(p, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def sistema_oscuro():
    """True if Windows uses dark mode for applications."""
    if not sys.platform.startswith('win'):
        return False
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize')
        v, _ = winreg.QueryValueEx(k, 'AppsUseLightTheme')
        return v == 0
    except Exception:
        return False


def tema_de(modo):
    if modo == 'oscuro':
        return 'dark'
    if modo == 'claro':
        return 'light'
    return 'dark' if sistema_oscuro() else 'light'


# ---------------------------------------------------------------- high resolution
def activar_dpi():
    """Call BEFORE creating the main window: Windows stops enlarging the window as an image (blurry text) and
    ABRIL draws directly at the monitor's resolution. It can be turned off in Appearance."""
    if not sys.platform.startswith('win') or not preferencias().get('nitido', True):
        return False
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
        return True
    except Exception:
        return False


def escala():
    return _estado['escala']


def px(v):
    """Converts design pixels (screen at 100 %) to real monitor pixels."""
    return int(round(v * _estado['escala']))


_GEOM = re.compile(r'^(\d+)x(\d+)(.*)$')


def area_util(w=None):
    """(x, y, width, height) of the usable screen area: without the Windows taskbar."""
    if sys.platform.startswith('win'):
        try:
            import ctypes
            from ctypes import wintypes
            r = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):       # SPI_GETWORKAREA
                return r.left, r.top, r.right - r.left, r.bottom - r.top
        except Exception:
            pass
    w = w or _estado['root']
    try:
        return 0, 0, w.winfo_screenwidth(), w.winfo_screenheight() - 40
    except Exception:
        return 0, 0, 10 ** 5, 10 ** 5


MARCO_W, MARCO_H = 16, 40          # window borders and title bar (approx.)


def _ajustar_a_pantalla(w, h, x=None, y=None, ventana=None):
    ax, ay, aw, ah = area_util(ventana)
    w, h = min(w, aw - MARCO_W), min(h, ah - MARCO_H)
    if x is not None:
        x = max(ax, min(x, ax + aw - w - MARCO_W))
        y = max(ay, min(y, ay + ah - h - MARCO_H))
    return w, h, x, y


def _parchar_geometria():
    """Window sizes written in pixels (e.g. "760x560") are enlarged with the Windows scale (125 %, 150 %…)
    when the sharp display is on and, always, clipped to the usable screen area so that no window
    is taller or wider than the monitor (the bottom buttons always visible)."""
    if getattr(tk.Wm, '_abril_parche', False):
        return
    orig_geom, orig_min = tk.Wm.wm_geometry, tk.Wm.wm_minsize

    def geometry(self, newGeometry=None):
        if newGeometry:
            m = _GEOM.match(str(newGeometry))
            if m:
                s = _estado['escala'] if not getattr(self, '_abril_sin_escala', False) else 1.0
                w, h = int(int(m.group(1)) * s), int(int(m.group(2)) * s)
                pos = m.group(3) or ''
                mp = re.match(r'^\+(-?\d+)\+(-?\d+)$', pos)
                x, y = (int(mp.group(1)), int(mp.group(2))) if mp else (None, None)
                w, h, x, y = _ajustar_a_pantalla(w, h, x, y, self)
                newGeometry = '%dx%d%s' % (w, h, ('+%d+%d' % (x, y)) if mp else pos)
        return orig_geom(self, newGeometry)

    def minsize(self, width=None, height=None):
        if width is not None and height is not None:
            s = _estado['escala']
            ax, ay, aw, ah = area_util(self)
            width, height = min(int(width * s), aw - 60), min(int(height * s), ah - 80)
        return orig_min(self, width, height)

    tk.Wm.wm_geometry = tk.Wm.geometry = geometry
    tk.Wm.wm_minsize = tk.Wm.minsize = minsize
    tk.Wm._abril_parche = True


def _botones_abajo(top):
    """In a window built with pack, the frames that go BELOW the expanding content (button bars) are
    re-packed from the bottom: if the window shrinks to fit the screen, the content shrinks and the
    buttons stay visible."""
    try:
        sl = top.pack_slaves()
    except Exception:
        return
    exp = [i for i, w in enumerate(sl) if str(w.pack_info().get('expand')) in ('1', 'true', 'True')]
    if not exp:
        return
    i0 = exp[-1]
    cuerpo = sl[i0]
    abajo = [w for w in sl[i0 + 1:] if w.pack_info().get('side') in ('top', None)]
    for w in reversed(abajo):
        info = w.pack_info()
        info.pop('in', None)
        w.pack_configure(side='bottom', before=cuerpo, **{k: v for k, v in info.items() if k not in ('side', 'before', 'after')})


def _caber(top):
    """If a window asks for more space than the usable screen area, it is fitted to it (and its buttons stay in view)."""
    if getattr(top, '_abril_cabe', False):
        return
    try:
        top.update_idletasks()
        rw, rh = top.winfo_reqwidth(), top.winfo_reqheight()
        cw, ch = top.winfo_width(), top.winfo_height()
        ax, ay, aw, ah = area_util(top)
        if max(rh, ch) <= ah - MARCO_H and max(rw, cw) <= aw - MARCO_W:
            return
        top._abril_cabe = True
        _botones_abajo(top)
        w, h, x, y = _ajustar_a_pantalla(max(rw, cw), max(rh, ch), top.winfo_rootx(), ay, top)
        top.wm_geometry('%dx%d+%d+%d' % (w, h, x, y))
    except Exception:
        pass


# ---------------------------------------------------------------- colores
def c(nombre):
    return PAL[_estado['tema']][nombre]


def oscuro():
    return _estado['tema'] == 'dark'


def al_cambiar(fn):
    """Registers a function that is called (without arguments) every time the theme changes."""
    _estado['callbacks'].append(fn)


def _rgb(w, col):
    try:
        r, g, b = w.winfo_rgb(col)
        return r / 65535.0, g / 65535.0, b / 65535.0
    except Exception:
        return None


def _hex(r, g, b):
    return '#%02X%02X%02X' % tuple(int(round(max(0, min(1, v)) * 255)) for v in (r, g, b))


_CAMPOS = ('Listbox', 'Text', 'Entry', 'Spinbox')


def _a_oscuro(w, col, fondo, cls=''):
    """Translates a fixed colour meant for the light theme to its equivalent in the dark one (keeps the hue)."""
    rgb = _rgb(w, col)
    if rgb is None:
        return None
    h, l, s = colorsys.rgb_to_hls(*rgb)
    if fondo:
        if l < 0.45:
            return None                               # backgrounds that are already dark (video view, etc.)
        if l > 0.93 or s < 0.12:                      # white, light grey: window or field background
            return PAL['dark']['field'] if cls in _CAMPOS else PAL['dark']['bg']
        return _hex(*colorsys.hls_to_rgb(h, 0.17 + 0.05 * (1 - l), min(s, 0.45)))
    if l > 0.6:
        return None                                   # textos ya claros
    if s < 0.2:
        return PAL['dark']['tx'] if l < 0.3 else PAL['dark']['mut']
    return _hex(*colorsys.hls_to_rgb(h, max(0.68, 1 - l * 0.7), min(1.0, s)))


def _a_claro(w, col, cls):
    """In the light theme, the Tk white and grey of widgets that are not fields take the window background."""
    rgb = _rgb(w, col)
    if rgb is None or cls in _CAMPOS + ('Canvas',):
        return None
    h, l, s = colorsys.rgb_to_hls(*rgb)
    if l > 0.82 and (s < 0.12 or l > 0.97):
        return PAL['light']['bg']
    return None


_OPC_FONDO = ('background', 'selectbackground', 'highlightbackground', 'activebackground', 'disabledbackground',
              'readonlybackground', 'troughcolor', 'selectcolor')
_OPC_TEXTO = ('foreground', 'insertbackground', 'disabledforeground', 'activeforeground', 'selectforeground',
              'highlightcolor')
_CLASES = ('Label', 'Frame', 'Listbox', 'Text', 'Canvas', 'Toplevel', 'Tk', 'Checkbutton', 'Radiobutton', 'Button',
           'Entry', 'Spinbox', 'Message', 'LabelFrame', 'Scale', 'PanedWindow')
_DEF_FONDO_TK = ('#D9D9D9', '#F0F0F0', 'SYSTEMBUTTONFACE', 'SYSTEMWINDOW', '#FFFFFF', 'WHITE')


_DFT = {}


def _por_omision(w, cls):
    """Default colours (current Tk palette) of a widget class."""
    k = (cls, _estado['tema'])
    if k not in _DFT:
        d = {}
        try:
            ctor = {'Label': tk.Label, 'Frame': tk.Frame, 'Listbox': tk.Listbox, 'Text': tk.Text, 'Canvas': tk.Canvas,
                    'Checkbutton': tk.Checkbutton, 'Radiobutton': tk.Radiobutton, 'Button': tk.Button, 'Entry': tk.Entry,
                    'Spinbox': tk.Spinbox, 'Message': tk.Message, 'LabelFrame': tk.LabelFrame, 'Scale': tk.Scale,
                    'PanedWindow': tk.PanedWindow, 'Toplevel': tk.Frame, 'Tk': tk.Frame}[cls]
            p = ctor(_estado['root'])
            for o in _OPC_FONDO + _OPC_TEXTO:
                try:
                    d[o] = str(p.cget(o))
                except Exception:
                    pass
            p.destroy()
        except Exception:
            pass
        _DFT[k] = d
    return _DFT[k]


def _pintar(w):
    """Adjusts a classic Tk widget to the current theme, keeping its original colours."""
    try:
        cls = w.winfo_class()
    except Exception:
        return
    if cls not in _CLASES or getattr(w, '_abril_fijo', False):
        return
    orig = w.__dict__.get('_abril_orig')
    if orig is None:
        # only the colours set by hand in the code; those that match the Tk palette are changed by the theme
        orig = {}
        dft = _por_omision(w, cls)
        for o in _OPC_FONDO + _OPC_TEXTO:
            try:
                v = str(w.cget(o))
            except Exception:
                continue
            if v and v != dft.get(o):
                orig[o] = v
        w._abril_orig = orig
    t = _estado['tema']
    nuevo = {}
    for o, v in orig.items():
        if not v:
            continue
        if t == 'light':
            nuevo[o] = (_a_claro(w, v, cls) if o in ('background', 'highlightbackground') else None) or v
        else:
            if o in _OPC_FONDO:
                if o == 'selectbackground':
                    nuevo[o] = '#3B5A8C'
                    continue
                d = _a_oscuro(w, v, True, cls)
            else:
                if o == 'selectforeground':
                    nuevo[o] = '#FFFFFF'
                    continue
                d = _a_oscuro(w, v, False, cls)
            nuevo[o] = d or v
    try:
        w.configure(**nuevo)
    except Exception:
        for o, v in nuevo.items():
            try:
                w.configure(**{o: v})
            except Exception:
                pass


def pintar_arbol(w):
    _pintar(w)
    _repintar_etiquetas(w)
    try:
        for ch in w.winfo_children():
            pintar_arbol(ch)
    except Exception:
        pass


def fijo(w):
    """Excludes a widget from the automatic colour adjustment (e.g. the sidebar, which has its own palette)."""
    w._abril_fijo = True
    return w


def _al_mapear(e):
    w = e.widget
    if isinstance(w, str):
        return
    if isinstance(w, (tk.Toplevel, tk.Tk)):
        try:
            w.after(60, lambda: _caber(w))
        except Exception:
            pass
    if getattr(w, '_abril_tema', None) == _estado['tema']:
        return
    _pintar(w)
    try:
        w._abril_tema = _estado['tema']
    except Exception:
        pass


# ---------------------------------------------------------------- label colours (table rows, text)
_TC_ORIG = {}


def _color_etiqueta(w, opcion, v):
    if _estado['tema'] == 'light' or not v:
        return v
    rgb = _rgb(w, v)
    if rgb is None:
        return v
    h, l, s = colorsys.rgb_to_hls(*rgb)
    if opcion == 'background':
        if l < 0.45:
            return v
        if l > 0.985 or s < 0.08:
            return PAL['dark']['field']
        return _hex(*colorsys.hls_to_rgb(h, 0.23, min(s, 0.3)))     # colour bands: hue kept, darker
    return _a_oscuro(w, v, False) or v


def _parchar_etiquetas():
    for cls in (ttk.Treeview, tk.Text):
        if cls in _TC_ORIG:
            continue
        orig = cls.tag_configure
        _TC_ORIG[cls] = orig

        def tc(self, tag, cnf=None, _o=orig, **kw):
            col = {k: v for k, v in kw.items() if k in ('background', 'foreground')}
            if col:
                self.__dict__.setdefault('_abril_tags', {}).setdefault(tag, {}).update(col)
                kw.update({k: _color_etiqueta(self, k, v) for k, v in col.items()})
            return _o(self, tag, cnf, **kw)
        cls.tag_configure = cls.tag_config = tc


def _repintar_etiquetas(w):
    tags = w.__dict__.get('_abril_tags')
    if not tags:
        return
    for cls, orig in _TC_ORIG.items():
        if isinstance(w, cls):
            for tag, col in tags.items():
                try:
                    orig(w, tag, None, **{k: _color_etiqueta(w, k, v) for k, v in col.items()})
                except Exception:
                    pass


# ---------------------------------------------------------------- tema
def _cargar_sv(root):
    try:
        import sv_ttk
        sv_ttk.get_theme(root)
        return sv_ttk
    except Exception:
        return None


def _escalar_fuentes_sv(root):
    """The Sun Valley theme fonts are in pixels: with the sharp display at 125–150 % they are enlarged like the rest."""
    if _estado.get('fuentes_escaladas') or _estado['escala'] <= 1.01:
        return
    try:
        import tkinter.font as tkf
        for n in tkf.names(root):
            if n.startswith('SunValley'):
                f = tkf.nametofont(n, root=root)
                sz = int(f.cget('size'))
                if sz < 0:
                    f.configure(size=-int(round(-sz * _estado['escala'])))
        _estado['fuentes_escaladas'] = True
    except Exception:
        pass


def _estilos(root):
    """ABRIL's own styles on top of the base theme."""
    st = ttk.Style(root)
    p = PAL[_estado['tema']]
    fam = 'Segoe UI' if sys.platform.startswith('win') else ('Inter' if 'Inter' in _familias(root) else 'DejaVu Sans')
    _estado['fuente'] = fam
    st.configure('Treeview', rowheight=px(26))
    st.configure('Head.TFrame', background=p['card'])
    st.configure('Card.TFrame', background=p['card'])
    st.configure('Title.TLabel', font=(fam, 22, 'bold'), foreground=p['titulo'], background=p['card'])
    st.configure('Long.TLabel', font=(fam, 10), foreground=p['sub'], background=p['card'])
    st.configure('Mod.TLabel', font=(fam, 10, 'bold'), foreground=p['mut'], background=p['card'])
    st.configure('Sub.TLabel', font=(fam, 9), foreground=p['mut'])
    st.configure('Cap.TLabel', font=(fam, 8), foreground=p['mut'])
    st.configure('Big.TButton', font=(fam, 11, 'bold'), padding=8)
    st.configure('Chico.TButton', padding=(2, 2), font=(fam, 9))
    st.configure('Page.TLabel', font=(fam, 20, 'bold'), foreground=p['tx'])
    st.configure('Crumb.TLabel', font=(fam, 10), foreground=p['mut'])
    st.configure('Warn.TLabel', foreground=p['warn'])
    st.configure('Ok.TLabel', foreground=p['ok'])
    # notebook without tabs: navigation is done by the sidebar
    st.layout('Lateral.TNotebook.Tab', [])
    st.configure('Lateral.TNotebook', borderwidth=0, tabmargins=0, padding=0)
    try:
        st.layout('Lateral.TNotebook', [])
    except Exception:
        pass


def _familias(root):
    try:
        import tkinter.font as tkf
        return set(tkf.families(root))
    except Exception:
        return set()


def iniciar(root):
    """Applies the theme saved in the preferences. Call it once, right after creating the main window."""
    _estado['root'] = root
    _estado['modo'] = preferencias().get('tema', 'sistema')
    if _estado['modo'] not in MODOS:
        _estado['modo'] = 'sistema'
    try:
        _estado['escala'] = max(1.0, float(root.winfo_fpixels('1i')) / 96.0)
    except Exception:
        _estado['escala'] = 1.0
    _parchar_geometria()
    _parchar_etiquetas()
    root.bind_all('<Map>', _al_mapear, add='+')
    aplicar(_estado['modo'], guardar=False)


def modo():
    return _estado['modo']


def aplicar(modo_, guardar=True):
    root = _estado['root']
    if root is None:
        return
    _estado['modo'] = modo_
    _estado['tema'] = tema_de(modo_)
    sv = _cargar_sv(root)
    st = ttk.Style(root)
    if sv is not None:
        sv.set_theme(_estado['tema'], root)
        try:
            root.tk.eval('configure_colors')      # applies the palette at once (does not wait for the <<ThemeChanged>> event)
        except Exception:
            pass
        _estado['sv'] = True
        _escalar_fuentes_sv(root)
    else:
        try:
            st.theme_use('vista' if sys.platform.startswith('win') and _estado['tema'] == 'light' else 'clam')
        except Exception:
            pass
        if _estado['tema'] == 'dark':
            p = PAL['dark']
            st.configure('.', background=p['bg'], foreground=p['tx'], fieldbackground=p['field'], troughcolor=p['bg'])
            st.map('Treeview', background=[('selected', '#3B5A8C')])
    _estilos(root)
    try:
        root.configure(bg=c('bg'))
    except Exception:
        pass
    for w in [root] + _toplevels(root):
        pintar_arbol(w)
        _barra_titulo(w)
    for fn in list(_estado['callbacks']):
        try:
            fn()
        except Exception:
            _estado['callbacks'].remove(fn)       # widgets already destroyed (previous session)
    if guardar:
        guardar_preferencia('tema', modo_)


def _toplevels(root):
    out = []

    def rec(w):
        for ch in w.winfo_children():
            if isinstance(ch, tk.Toplevel):
                out.append(ch)
            rec(ch)
    try:
        rec(root)
    except Exception:
        pass
    return out


def _barra_titulo(w):
    """Dark Windows 10/11 title bar when the theme is dark."""
    if not sys.platform.startswith('win'):
        return
    try:
        import ctypes
        w.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(w.winfo_id())
        v = ctypes.c_int(1 if oscuro() else 0)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v)) == 0:
                break
    except Exception:
        pass


def selector(master, **kw):
    """Drop-down «Theme: Light / Dark / Same as Windows» that applies and saves the choice."""
    var = tk.StringVar(master, value=NOMBRE_MODO[_estado['modo']])
    cb = ttk.Combobox(master, textvariable=var, values=[NOMBRE_MODO[m] for m in MODOS], state='readonly', **kw)

    def elegir(_e=None):
        inv = {v: k for k, v in NOMBRE_MODO.items()}
        aplicar(inv.get(var.get(), 'sistema'))
        cb.selection_clear()
    cb.bind('<<ComboboxSelected>>', elegir)
    al_cambiar(lambda: var.set(NOMBRE_MODO[_estado['modo']]))
    return cb


def ajustar_texto(lbl, margen=8):
    """The text of a label is spread over lines according to the available width (instead of a fixed width)."""
    lbl.bind('<Configure>', lambda e: lbl.configure(wraplength=max(120, e.width - margen)), add='+')
    return lbl


def boton_principal():
    """Style of the main-action button (accent colour)."""
    return 'Accent.TButton' if _estado.get('sv') else 'Big.TButton'
