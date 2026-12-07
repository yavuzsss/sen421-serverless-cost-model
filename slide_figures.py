"""Slide-sized PNG versions of the report charts (wider aspect, same data and styling).

Run:  python slide_figures.py   -> writes ../slides/img/*.png (or ./figures/slides/ when used alone)
"""
import os
import sys
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cost_model as cm  # noqa: E402
import figures  # noqa: E402

_SLIDES = os.path.join(os.path.dirname(cm.HERE), "slides", "img")
figures.FIG_DIR = _SLIDES if os.path.isdir(_SLIDES) else os.path.join(cm.HERE, "figures", "slides")
figures.SIZE = {"cost": (4.3, 2.75), "heat": (3.7, 2.25), "par": (3.7, 2.25)}
figures.EXT, figures.DPI = "png", 400
figures.plt.rcParams.update({"savefig.facecolor": "#FCFCFA", "figure.facecolor": "#FCFCFA",
                             "axes.facecolor": "#FCFCFA"})

base = cm.Case()
mems = [128, 256, 512, 1024, 2048]
durs = [25, 50, 100, 120, 200, 400, 800]
grid = [[cm.break_even(replace(base, mem_mb=m, dur_ms=d), cm.vm_single) for d in durs] for m in mems]
pars = [1, 2, 3, 5, 7, 10, 15, 20, 30, 40, 50]
par_rows = [[p] + [cm.break_even(replace(base, par=p), cm.ALTS[n]) for n in
                   ("A2 VM (single)", "A3 VM-HA (ASG+ALB)", "A4 Containers (Fargate+ALB)")] for p in pars]
figures.make_all(base, mems, durs, grid, pars, par_rows)
