"""Sensitivity of the tournament's choice to the punctuality weight (re-scores stored metrics)."""
import json, os, statistics as st
from engine import RULE_NAMES, FACTORS
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")

def winner(r, weights):
    active = [(k, m) for k, m in FACTORS if weights.get(k, 0) > 0]
    W = sum(weights[k] for k, _ in active)
    spans = {}
    for k, m in active:
        v = [float(r["rules"][x].get(m) or 0) for x in RULE_NAMES]
        spans[k] = (min(v), max(v) - min(v))
    best = None
    for x in RULE_NAMES:
        tot = 0.0
        for k, m in active:
            lo, sp = spans[k]
            share = 0.0 if sp <= 0 else (float(r["rules"][x].get(m) or 0) - lo) / sp
            tot += round(100 * weights[k] * share / W, 1)
        tot = round(tot, 1)
        if best is None or tot < best[0]:
            best = (tot, x)
    return best[1]


if __name__ == "__main__":
    rows = [r for r in json.load(open(os.path.join(R, "static.json"))) if r["set"] == "test"]
    sbr = json.load(open(os.path.join(R, "single_best_rule.json")))
    out = []
    for w1 in (1, 2, 4, 8, 16):
        weights = {"tardiness": w1, "changeover": 1, "throughput": 1, "maintenance": 1, "stability": 1}
        ws = [winner(r, weights) for r in rows]
        f1o = sum(r["rules"][w]["weighted_tardiness"] == min(r["rules"][k]["weighted_tardiness"] for k in RULE_NAMES) for r, w in zip(rows, ws))
        co_vs_sbr = [100 * (r["rules"][w]["changeover_minutes"] - r["rules"][sbr]["changeover_minutes"]) / r["rules"][sbr]["changeover_minutes"]
                     for r, w in zip(rows, ws) if r["rules"][sbr]["changeover_minutes"] > 0]
        wt_vs_sbr = [100 * (r["rules"][w]["weighted_tardiness"] - r["rules"][sbr]["weighted_tardiness"]) / r["rules"][sbr]["weighted_tardiness"]
                     for r, w in zip(rows, ws) if r["rules"][sbr]["weighted_tardiness"] > 0]
        out.append(dict(w1=w1, same_as_sbr=sum(w == sbr for w in ws), f1_oracle=f1o,
                        wt_better=sum(r["rules"][w]["weighted_tardiness"] < r["rules"][sbr]["weighted_tardiness"] for r, w in zip(rows, ws)),
                        wt_worse=sum(r["rules"][w]["weighted_tardiness"] > r["rules"][sbr]["weighted_tardiness"] for r, w in zip(rows, ws)),
                        mean_co_change=st.mean(co_vs_sbr), mean_wt_change=st.mean(wt_vs_sbr),
                        forced=sum(r["rules"][w]["forced_services"] for r, w in zip(rows, ws)),
                        tardy_mean=st.mean(r["rules"][w]["late_orders"] for r, w in zip(rows, ws)),
                        co_total=sum(r["rules"][w]["changeover_minutes"] for r, w in zip(rows, ws)),
                        wt_total=sum(r["rules"][w]["weighted_tardiness"] for r, w in zip(rows, ws))))
    sb = dict(co_total=sum(r["rules"][sbr]["changeover_minutes"] for r in rows), wt_total=sum(r["rules"][sbr]["weighted_tardiness"] for r in rows),
              forced=sum(r["rules"][sbr]["forced_services"] for r in rows), tardy_mean=st.mean(r["rules"][sbr]["late_orders"] for r in rows),
              f1_oracle=sum(r["rules"][sbr]["weighted_tardiness"] == min(r["rules"][k]["weighted_tardiness"] for k in RULE_NAMES) for r in rows))
    res = dict(sensitivity=out, single_best=sb, N=len(rows))
    print(json.dumps(res, indent=1))
    json.dump(res, open(os.path.join(R, "weights.json"), "w"), indent=1)
