"""Figure: share of batches won by each rule, by setup severity and load."""
import json, os
from collections import Counter
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import rcParams, font_manager

_have = {f.name for f in font_manager.fontManager.ttflist}
rcParams["font.family"] = next((f for f in ("Liberation Sans", "Arial", "Helvetica") if f in _have), "DejaVu Sans")
rcParams["pdf.fonttype"] = 42
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "figures", "fig_wins.pdf")
rows = [r for r in json.load(open(os.path.join(HERE, "results", "static.json"))) if r["set"] == "test"]

ORDER = [("ATCS (k1=2, k2=1)", "#257de0"), ("Minimum changeover", "#f47230"),
         ("ATCS (k1=1, k2=2)", "#00b894"), ("Balanced", "#f2a600")]
groups = [(s, j) for s in ("low", "high") for j in (10, 20, 30)]
share = {}
for g in groups:
    c = Counter(r["winner"] for r in rows if (r["severity"], r["jobs_per_line"]) == g)
    tot = sum(c.values())
    share[g] = {name: 100 * c.get(name, 0) / tot for name, _ in ORDER}
    assert abs(sum(share[g].values()) - 100) < 1e-6, "a rule outside ORDER won"

TEXT, GRID, AXIS = "#000000", "#e6e6e6", "#9a9a9a"   # all text black
fig, ax = plt.subplots(figsize=(3.45, 2.55))
xs = [0, 1, 2, 3.6, 4.6, 5.6]
width = 0.62
for x, g in zip(xs, groups):
    bottom = 0
    for name, col in ORDER:
        h = share[g][name]
        if h <= 0:
            continue
        ax.bar(x, h, width, bottom=bottom, color=col, edgecolor="white", linewidth=1.0, zorder=3)
        if h >= 9:
            ax.text(x, bottom + h / 2, f"{h:.0f}", ha="center", va="center", fontsize=6.5, color=TEXT, zorder=4)
        bottom += h
ax.set_xticks(xs)
ax.set_xticklabels(["10", "20", "30"] * 2, fontsize=7, color=TEXT)
ax.set_xlim(-0.6, 6.2)
ax.set_ylim(0, 100)
ax.set_yticks([0, 25, 50, 75, 100])
ax.tick_params(axis="y", labelsize=7, colors=TEXT, length=0)
ax.tick_params(axis="x", length=0, pad=2)
ax.set_ylabel("Share of batches won (%)", fontsize=7, color=TEXT)
ax.yaxis.grid(True, color=GRID, linewidth=0.6, zorder=0)
for side in ("top", "right", "left"):
    ax.spines[side].set_visible(False)
ax.spines["bottom"].set_color(AXIS)
ax.spines["bottom"].set_linewidth(0.6)
ax.text(1, -17, "Low setup severity", ha="center", fontsize=7, color=TEXT)
ax.text(4.6, -17, "High setup severity", ha="center", fontsize=7, color=TEXT)
ax.text(2.8, -26, "Orders per line in the weekly batch", ha="center", fontsize=7, color=TEXT)
handles = [plt.Rectangle((0, 0), 1, 1, color=col) for _, col in ORDER]
ax.legend(handles, [n for n, _ in ORDER], loc="lower center", bbox_to_anchor=(0.45, 1.0), ncol=2, fontsize=6.6,
          frameon=False, handlelength=1.0, handleheight=0.9, columnspacing=1.2, labelcolor=TEXT)
fig.subplots_adjust(left=0.14, right=0.99, top=0.83, bottom=0.25)
fig.savefig(OUT)
fig.savefig(os.path.join(HERE, "results", "fig_wins_check.png"), dpi=200)
print("saved", OUT)
