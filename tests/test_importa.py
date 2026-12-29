# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""Todos los módulos del paquete se importan sin errores (sin abrir ventanas)."""
import glob, importlib, os


def test_importa_modulos():
    app = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "abril_ymaze_app")
    for p in sorted(glob.glob(os.path.join(app, "abril_*.py"))):
        importlib.import_module(os.path.splitext(os.path.basename(p))[0])


def test_edicion():
    import abril_edicion as ED, abril_ymaze as Y
    assert ED.VERSION_EDICION == "1.0.0" and Y.VERSION == ED.VERSION_EDICION
