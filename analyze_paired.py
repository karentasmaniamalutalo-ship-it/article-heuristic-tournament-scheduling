"""Paired comparisons between the tournament and the single best rule (prints JSON)."""
import json, os, statistics as st
from collections import Counter
from engine import RULE_NAMES
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
rows = [r for r in json.load(open(os.path.join(R, "static.json"))) if r["set"] == "test"]
sbr = json.load(open(os.path.join(R, "single_best_rule.json")))

def pct(a, b):  # relative change of a vs b, in %
    return 100.0 * (a - b) / b if b > 0 else None

def q(xs):
    xs = sorted(x for x in xs if x is not None)
    n = len(xs)
    return dict(n=n, median=st.median(xs), q1=xs[n // 4], q3=xs[(3 * n) // 4], mean=st.mean(xs))

out = {}
diff = [r for r in rows if r["winner"] != sbr]
out["n_test"] = len(rows)
out["n_diff"] = len(diff)
out["diff_winners"] = dict(Counter(r["winner"] for r in diff))
for label, subset in (("all", rows), ("diff", diff)):
    d = {}
    for key in ("weighted_tardiness", "changeover_minutes", "quantity_flow", "late_orders"):
        d[key] = q(pct(r["rules"][r["winner"]][key], r["rules"][sbr][key]) for r in subset)
    d["forced_services_sum"] = (sum(r["rules"][r["winner"]]["forced_services"] for r in subset),
                                sum(r["rules"][sbr]["forced_services"] for r in subset))
    d["wt_better_worse_equal"] = (sum(r["rules"][r["winner"]]["weighted_tardiness"] < r["rules"][sbr]["weighted_tardiness"] for r in subset),
                                  sum(r["rules"][r["winner"]]["weighted_tardiness"] > r["rules"][sbr]["weighted_tardiness"] for r in subset),
                                  sum(r["rules"][r["winner"]]["weighted_tardiness"] == r["rules"][sbr]["weighted_tardiness"] for r in subset))
    d["co_better"] = sum(r["rules"][r["winner"]]["changeover_minutes"] < r["rules"][sbr]["changeover_minutes"] for r in subset)
    d["late_orders_mean"] = (st.mean(r["rules"][r["winner"]]["late_orders"] for r in subset), st.mean(r["rules"][sbr]["late_orders"] for r in subset))
    out[label] = d
# direction of the f1 comparison tournament vs each rule
dirn = {}
for k in RULE_NAMES:
    b = sum(r["rules"][r["winner"]]["weighted_tardiness"] < r["rules"][k]["weighted_tardiness"] for r in rows)
    w = sum(r["rules"][r["winner"]]["weighted_tardiness"] > r["rules"][k]["weighted_tardiness"] for r in rows)
    dirn[k] = dict(tournament_better=b, tournament_worse=w)
out["f1_direction"] = dirn
# wins by load (jobs per line) x severity
by = {}
for r in rows:
    by.setdefault(f"{r['severity']}/{r['jobs_per_line']}", Counter())[r["winner"]] += 1
out["wins_sev_load"] = {k: dict(v) for k, v in sorted(by.items())}
print(json.dumps(out, indent=1))
json.dump(out, open(os.path.join(R, "paired.json"), "w"), indent=1)
