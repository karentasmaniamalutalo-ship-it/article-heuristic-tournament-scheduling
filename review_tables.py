"""Numbers for the revised tables (prints them; the manuscript tables are typed from this output)."""
import json, os, numpy as np
from analyze_review import BASE, SBR, W, minmax_scores, pick
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
S = json.load(open(os.path.join(R, "static.json")))
test = [r for r in S if r["set"] == "test"]
picks = [pick(minmax_scores(r["rules"], BASE, W(2)), BASE) for r in test]
def col(fn):
    return np.array([fn(r, p) for r, p in zip(test, picks)], float)
best = np.array([min(r["rules"][x]["weighted_tardiness"] for x in BASE) for r in test], float)
pos = best > 0
def stats(get):
    f1 = col(lambda r, p: get(r, p)["weighted_tardiness"])
    tot = lambda m: col(lambda r, p: get(r, p)[m]).sum()
    sb = lambda m: sum(r["rules"][SBR][m] for r in test)
    return dict(within5=100 * np.mean(f1[pos] <= 1.05 * best[pos]), best=100 * np.mean(f1 <= best),
                f1=100 * (tot("weighted_tardiness") / sb("weighted_tardiness") - 1), f2=100 * (tot("changeover_minutes") / sb("changeover_minutes") - 1),
                f3=100 * (tot("quantity_flow") / sb("quantity_flow") - 1), f4=col(lambda r, p: get(r, p)["forced_services"]).mean(),
                tardy=col(lambda r, p: get(r, p)["late_orders"]).mean())
rows = {"Tournament": stats(lambda r, p: r["rules"][p])}
for x in BASE:
    rows[x] = stats(lambda r, p, x=x: r["rules"][x])
rand = {k: np.mean([rows[x][k] for x in BASE]) for k in rows["Tournament"]}
rows["Random rule (expected)"] = rand
for k, v in rows.items():
    print(f"{k:28s} " + " ".join(f"{n}={v[n]:7.1f}" for n in ("within5", "best", "f1", "f2", "f3", "f4", "tardy")))
