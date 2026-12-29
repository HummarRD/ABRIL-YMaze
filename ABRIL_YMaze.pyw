# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Humberto Martínez-Orozco. ABRIL-YMaze; see LICENSE.
"""ABRIL-YMaze — Y-maze module of ABRIL (Animal Behavior Real-time Intelligent Lab-tracker).
Author: Humberto Martínez-Orozco. Launcher of the graphical interface; with arguments, command-line analysis."""
import os, sys, multiprocessing, traceback
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(getattr(sys, "_MEIPASS", AQUI), "abril_ymaze_app") if not getattr(sys, "frozen", False) else getattr(sys, "_MEIPASS", AQUI))

if __name__ == "__main__":
    multiprocessing.freeze_support()
    # same process start method on all platforms (it is already the default on Windows): with «fork»,
    # video decoding (PyAV/FFmpeg) can hang in the child processes on Linux and macOS
    try:
        multiprocessing.set_start_method("spawn", force=True)
    except RuntimeError:
        pass
    try:
        import abril_ymaze as Y
        if len(sys.argv) > 1 and not sys.argv[1].startswith("--multiprocessing"):
            Y.main()
        else:
            import abril_idioma
            abril_idioma.instalar()          # English interface when selected (Spanish otherwise)
            import abril_gui
            abril_gui.App().mainloop()
    except Exception:
        err = traceback.format_exc()
        try:
            with open(os.path.join(os.path.expanduser("~"), "ABRIL_YMaze_error.txt"), "w", encoding="utf-8") as fh:
                fh.write(err)
            import tkinter as tk
            from tkinter import messagebox
            r = tk.Tk(); r.withdraw(); messagebox.showerror("ABRIL-YMaze", "ABRIL-YMaze no pudo iniciar / could not start:\n\n" + err[-1500:]); r.destroy()
        except Exception:
            pass
