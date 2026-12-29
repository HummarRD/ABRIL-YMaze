# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""Name and version of ABRIL-YMaze, shown in every window, workbook, report and figure."""
EDICION = "ABRIL-YMaze"
VERSION_EDICION = "1.0.0"


def etiqueta(version=None):
    """«ABRIL-YMaze 1.0.0»."""
    return "%s %s" % (EDICION, VERSION_EDICION)


def etiqueta_larga(version=None):
    """Version written in the settings sheets (the same label: «ABRIL-YMaze 1.0.0»)."""
    return etiqueta(version)
