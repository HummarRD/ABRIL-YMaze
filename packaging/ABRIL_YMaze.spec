# -*- mode: python ; coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
# PyInstaller: ejecutable de ABRIL-YMaze (carpeta con ABRIL-YMaze.exe; no requiere Python instalado).
# Uso (desde la raíz del repositorio):  pyinstaller packaging/ABRIL_YMaze.spec --noconfirm
import os, glob
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
APP = os.path.join(ROOT, "abril_ymaze_app")
modulos = sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(APP, "abril_*.py")))
datas = [(os.path.join(APP, f), ".") for f in ("abril.ico", "abril_ymaze_v1.ico", "abril_logo.png", "abril_mouse.png", "abril_btn_ymaze.png", "abril_idioma_en.json", "abril_mouse_claro.png", "abril_logo_claro.png")]
datas += [(os.path.join(APP, "sv_ttk"), "sv_ttk")]
datas += [(os.path.join(APP, "ejemplos_graficos"), "ejemplos_graficos")]
datas += [(os.path.join(ROOT, f), ".") for f in ("LICENSE", "README.md", "CITATION.cff")]
datas += collect_data_files("matplotlib")

a = Analysis(
    [os.path.join(ROOT, "ABRIL_YMaze.pyw")],
    pathex=[APP],
    binaries=[],
    datas=datas,
    hiddenimports=modulos + ["sv_ttk", "matplotlib.backends.backend_tkagg", "matplotlib.backends.backend_agg",
                             "openpyxl", "reportlab", "PIL.ImageTk"] + collect_submodules("av"),
    excludes=["pytest", "IPython", "jupyter"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ABRIL-YMaze", console=False,
          icon=os.path.join(APP, "abril_ymaze_v1.ico"), version=None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="ABRIL-YMaze")
