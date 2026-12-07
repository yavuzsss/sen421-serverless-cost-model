"""Figures for the report (vector PDF, IEEE single-column width). Called by cost_model.py --figures."""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.ticker import FuncFormatter

import cost_model as cm

# Next to the LaTeX report when this folder sits beside it, otherwise in ./figures
_REPORT_FIG = os.path.join(os.path.dirname(cm.HERE), "report", "fig")
FIG_DIR = _REPORT_FIG if os.path.isdir(_REPORT_FIG) else os.path.join(cm.HERE, "figures")
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
# Reference categorical palette, slots 1-5 in fixed order (adjacent pairs validated in the skill's palette)
COL = {"A1": "#257de0", "A1b": "#f47230", "A2": "#00b894", "A3": "#f2a600", "A4": "#ee7fac"}
BLUE_RAMP = ["#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced",
             "#257de0", "#2370cd", "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e"]

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 7.5, "axes.edgecolor": AXIS, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "axes.linewidth": 0.6, "xtick.major.width": 0.6,
    "ytick.major.width": 0.6, "axes.spines.top": False, "axes.spines.right": False,
    "pdf.fonttype": 42, "legend.frameon": False,
})
W = 3.45  # inches, IEEE column
SIZE = {"cost": (W, 2.8), "heat": (W, 2.0), "par": (W, 2.1)}  # overridden for slides
EXT, DPI = "pdf", 300


def _style(ax):
    ax.grid(True, which="major", color=GRID, linewidth=0.5)
    ax.set_axisbelow(True)


def millions(x, _):
    return f"{x:g}"


def cost_vs_volume(base):
    Rs = [10 ** (5 + i / 200) for i in range(0, 701)]   # 0.1 M .. 316 M
    Rs = [r for r in Rs if r <= 3e8]
    fig, ax = plt.subplots(figsize=SIZE["cost"])
    series = [("A1", "A1 FaaS + API Gateway", cm.faas_apigw, "-"),
              ("A1b", "A1b FaaS + function URL", cm.faas_url, (0, (4, 2))),
              ("A2", "A2 single VM", cm.vm_single, "-"),
              ("A3", "A3 VM-HA (ASG + ALB)", cm.vm_ha, (0, (1.5, 1.2))),
              ("A4", "A4 Fargate + ALB", cm.fargate, (0, (5, 1.5, 1.5, 1.5)))]
    for key, label, fn, ls in series:
        xs, ys = [], []
        for r in Rs:
            t = cm.total(fn, base, r)
            if t is None:
                break
            xs.append(r / 1e6)
            ys.append(t)
        ax.plot(xs, ys, color=COL[key], lw=1.6, ls=ls, label=label, solid_capstyle="round")
        if key == "A2":   # end of feasible range
            ax.plot(xs[-1], ys[-1], marker="o", ms=4.5, mfc="white", mec=COL[key], mew=1.4)
            ax.annotate("one VM full", (xs[-1], ys[-1]), xytext=(4, -9), textcoords="offset points",
                        color=INK2, fontsize=6.5)
    for alt in (cm.vm_single, cm.vm_ha):
        be = cm.break_even(base, alt)
        lab = f"{be / 1e6:.1f} M"
        y = cm.total(cm.faas_apigw, base, be)
        ax.plot(be / 1e6, y, marker="o", ms=5, color=INK, mec="white", mew=1.2, zorder=5)
        ax.annotate(lab, (be / 1e6, y), xytext=(-6, 6), textcoords="offset points", ha="right",
                    color=INK, fontsize=6.5)
    ax.axvline(base.requests_month / 1e6, color=INK2, lw=0.7, ls=":")
    ax.text(base.requests_month / 1e6 * 1.08, 0.13, "base case\n3 M", color=INK2, fontsize=6.5, va="bottom")
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlim(0.1, 300); ax.set_ylim(0.1, 2000)
    ax.xaxis.set_major_formatter(FuncFormatter(millions))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.set_xlabel("Requests per month (millions)")
    ax.set_ylabel("Monthly cost (USD)")
    _style(ax)
    fig.tight_layout(pad=0.3, rect=(0, 0, 1, 0.87))
    fig.legend(*ax.get_legend_handles_labels(), loc="upper center", ncol=2, fontsize=6.0,
               handlelength=2.6, labelcolor=INK, columnspacing=1.2, bbox_to_anchor=(0.53, 1.0))
    fig.savefig(os.path.join(FIG_DIR, "cost_vs_volume." + EXT), dpi=DPI)
    plt.close(fig)


def heatmap(base, mems, durs, grid):
    fig, ax = plt.subplots(figsize=SIZE["heat"])
    vals = [[(v / 1e6 if v is not None else float("nan")) for v in row] for row in grid]
    cmap = ListedColormap(BLUE_RAMP[0:11])   # sequential: light = low, dark = high
    im = ax.imshow(vals, cmap=cmap, aspect="auto", vmin=0, vmax=15)
    for i, row in enumerate(vals):
        for j, v in enumerate(row):
            ax.text(j, i, f"{v:.1f}", ha="center", va="center", fontsize=6.5,
                    color="white" if v > 7.5 else INK)
    ax.set_xticks(range(len(durs)), [str(d) for d in durs])
    ax.set_yticks(range(len(mems)), [str(m) for m in mems])
    ax.set_xlabel("Mean billed duration per request (ms)")
    ax.set_ylabel("Function memory (MB)")
    i0, j0 = mems.index(int(base.mem_mb)), durs.index(int(base.dur_ms))
    ax.add_patch(plt.Rectangle((j0 - 0.5, i0 - 0.5), 1, 1, fill=False, ec=INK, lw=1.2))
    for s in ax.spines.values():
        s.set_visible(False)
    cb = fig.colorbar(im, ax=ax, pad=0.02, fraction=0.05)
    cb.set_label("Break-even (M requests/month)", color=INK2, fontsize=6.5)
    cb.outline.set_visible(False)
    cb.ax.tick_params(labelsize=6.5, colors=INK2)
    fig.tight_layout(pad=0.3)
    fig.savefig(os.path.join(FIG_DIR, "sensitivity_mem_dur." + EXT), dpi=DPI)
    plt.close(fig)


def par_chart(pars, par_rows):
    fig, ax = plt.subplots(figsize=SIZE["par"])
    spec = [(1, "A2", "A1 vs A2 single VM", "o"), (2, "A3", "A1 vs A3 VM-HA", "s"),
            (3, "A4", "A1 vs A4 Fargate", "^")]
    for idx, key, label, mk in spec:
        xs = [r[0] for r in par_rows if r[idx] is not None]
        ys = [r[idx] / 1e6 for r in par_rows if r[idx] is not None]
        ax.plot(xs, ys, color=COL[key], lw=1.6, marker=mk, ms=4, mec="white", mew=0.6, label=label)
        last = max(xs)
        nxt = [p for p in pars if p > last]
        if nxt:
            ax.annotate("", xy=(nxt[0], 300), xytext=(last, ys[-1]),
                        arrowprops=dict(arrowstyle="->", color=COL[key], lw=0.9, ls=(0, (2, 1.5))))
    ax.axhline(300, color=AXIS, lw=0.6)
    ax.text(1.05, 330, "no break-even (FaaS cheaper over the feasible range)", color=INK2, fontsize=6.3)
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlim(0.9, 55); ax.set_ylim(5, 600)
    ax.set_xticks([1, 2, 3, 5, 10, 20, 50], ["1", "2", "3", "5", "10", "20", "50"])
    ax.set_yticks([10, 30, 100, 300], ["10", "30", "100", "300"])
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.axvline(10, color=INK2, lw=0.7, ls=":")
    ax.text(10.6, 6, "base case", color=INK2, fontsize=6.3)
    ax.minorticks_off()
    ax.set_xlabel("Peak-to-average request ratio (PAR)")
    ax.set_ylabel("Break-even (M requests/month)")
    _style(ax)
    ax.legend(loc="center left", bbox_to_anchor=(0.0, 0.62), fontsize=6.3, labelcolor=INK)
    fig.tight_layout(pad=0.3)
    fig.savefig(os.path.join(FIG_DIR, "sensitivity_par." + EXT), dpi=DPI)
    plt.close(fig)


def make_all(base, mems, durs, grid, pars, par_rows):
    os.makedirs(FIG_DIR, exist_ok=True)
    cost_vs_volume(base)
    heatmap(base, mems, durs, grid)
    par_chart(pars, par_rows)
    print("figures written to", os.path.relpath(FIG_DIR, cm.HERE))
