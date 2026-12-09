"""Choose the punctuality weight w1 on the tuning batches only, then report it on the test batches.

Selection rule: among w1 in {1, 2, 4, 8, 16} (weight 1 on each other criterion), take
the smallest w1 at which the tournament's total weighted tardiness over the 216 tuning
batches is no higher than that of the single best rule (itself chosen on the same
tuning batches). The smallest such weight leaves the most influence to the other four
criteria without giving up punctuality to the best fixed rule. If no weight qualifies,
the largest is taken. Only the tuning batches are read for the selection.

Also reports how often the same rule picks each weight when the tuning batches are
resampled with replacement, and paired Wilcoxon signed-rank tests on the test batches
for the selected weight against the single best rule.

Writes results/weight_selection.json.
"""
import json, os
from collections import Counter
import numpy as np
from scipy.stats import wilcoxon
from analyze_weights import winner

R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
GRID = (1, 2, 4, 8, 16)


def weights(w1):
    return {"tardiness": w1, "changeover": 1, "throughput": 1, "maintenance": 1, "stability": 1}


def select(tune, sbr):
    sbr_wt = sum(r["rules"][sbr]["weighted_tardiness"] for r in tune)
    sbr_co = sum(r["rules"][sbr]["changeover_minutes"] for r in tune)
    grid = []
    for w1 in GRID:
        ws = [winner(r, weights(w1)) for r in tune]
        wt = sum(r["rules"][x]["weighted_tardiness"] for r, x in zip(tune, ws))
        co = sum(r["rules"][x]["changeover_minutes"] for r, x in zip(tune, ws))
        grid.append(dict(w1=w1, wt_total=wt, co_total=co,
                         wt_vs_sbr_pct=100 * (wt - sbr_wt) / sbr_wt, co_vs_sbr_pct=100 * (co - sbr_co) / sbr_co,
                         wt_better=sum(r["rules"][x]["weighted_tardiness"] < r["rules"][sbr]["weighted_tardiness"] for r, x in zip(tune, ws)),
                         wt_worse=sum(r["rules"][x]["weighted_tardiness"] > r["rules"][sbr]["weighted_tardiness"] for r, x in zip(tune, ws)),
                         qualifies=wt <= sbr_wt))
    chosen = next((g["w1"] for g in grid if g["qualifies"]), GRID[-1])
    return chosen, grid, sbr_wt, sbr_co


def stability(tune, sbr, B=2000, seed=7):
    """Share of bootstrap resamples of the tuning batches in which the rule picks each w1."""
    sb = np.array([r["rules"][sbr]["weighted_tardiness"] for r in tune], float)
    wt = {w1: np.array([r["rules"][winner(r, weights(w1))]["weighted_tardiness"] for r in tune], float) for w1 in GRID}
    rng = np.random.default_rng(seed)
    c = Counter()
    for _ in range(B):
        i = rng.integers(0, len(tune), len(tune))
        c[next((w1 for w1 in GRID if wt[w1][i].sum() <= sb[i].sum()), GRID[-1])] += 1
    return {str(k): v / B for k, v in sorted(c.items())}


def test_report(test, sbr, w1):
    ws = [winner(r, weights(w1)) for r in test]
    out = {}
    for key in ("weighted_tardiness", "changeover_minutes", "quantity_flow", "late_orders", "forced_services"):
        a = np.array([r["rules"][x][key] for r, x in zip(test, ws)], float)
        b = np.array([r["rules"][sbr][key] for r in test], float)
        d = a - b
        nz = d[d != 0]
        out[key] = dict(better=int((d < 0).sum()), worse=int((d > 0).sum()), equal=int((d == 0).sum()),
                        total_change_pct=float(100 * (a.sum() - b.sum()) / b.sum()) if b.sum() > 0 else None,
                        wilcoxon_p=float(wilcoxon(nz).pvalue) if len(nz) else None)
    return out, sum(x == sbr for x in ws)


if __name__ == "__main__":
    rows = json.load(open(os.path.join(R, "static.json")))
    tune = [r for r in rows if r["set"] == "tuning"]
    sbr = json.load(open(os.path.join(R, "single_best_rule.json")))
    chosen, grid, sbr_wt, sbr_co = select(tune, sbr)          # tuning batches only
    res = dict(rule="smallest w1 in {1,2,4,8,16} with tuning total weighted tardiness <= single best rule's",
               n_tuning=len(tune), single_best_rule=sbr, sbr_wt_total=sbr_wt, sbr_co_total=sbr_co,
               grid=grid, selected_w1=chosen, bootstrap_B=2000, bootstrap_selection_share=stability(tune, sbr))
    test = [r for r in rows if r["set"] == "test"]              # test batches: reporting only
    res["test_vs_sbr"], res["test_same_as_sbr"] = test_report(test, sbr, chosen)
    res["n_test"] = len(test)
    print(json.dumps(res, indent=1))
    json.dump(res, open(os.path.join(R, "weight_selection.json"), "w"), indent=1)
