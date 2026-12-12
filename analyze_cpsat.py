"""Summarize the CP-SAT runs. Usage: python analyze_cpsat.py   -> results/cpsat_summary.json

Small instances: does CP-SAT prove the optimum found by exhaustive search?
Medium instances (20 or 30 orders): CP-SAT's best solution and lower bound after its time limit, against
the tournament, the best of the 7 and of the 15 rules in hindsight, and the improvement phase
(results/review_medium.json). The best known value of an instance is the lowest of all of these.
Gaps are percent above the best known value, over instances where it is positive (as in Table 7);
the certified gap of a method is (value - lower bound) / value, the most it can be above the optimum.
"""
from __future__ import annotations

import json
import os
import statistics as st
from collections import defaultdict

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def load(name):
    return json.load(open(os.path.join(OUT, name)))


def rpd(f, best):
    return 100.0 * (f - best) / best


def certified(f, lb):
    return 0.0 if f <= 0 else 100.0 * max(0.0, f - lb) / f


def main():
    out = {}
    small = load("cpsat_small.json")
    sm = defaultdict(list)
    for r in small:
        assert r["lb"] <= r["exhaustive_optimum"] + 0.5, r["seed"]        # the bound never cuts off the optimum
        sm[f"m={r['m']},n={r['n']}"].append(r)
    sm["all"] = small
    out["small"] = {g: dict(n=len(rs), proved=sum(r["status"] == "OPTIMAL" for r in rs),
                            proved_and_agrees=sum(r.get("agrees", False) for r in rs),
                            found_optimum=sum(round(r["ub"]) == r["exhaustive_optimum"] for r in rs),
                            seconds_median=st.median(r["seconds"] for r in rs),
                            seconds_max_proved=max([r["seconds"] for r in rs if r["status"] == "OPTIMAL"] or [0]),
                            lb_share_median_unproved=(st.median(r["lb"] / r["exhaustive_optimum"] for r in rs
                                                                if r["status"] != "OPTIMAL" and r["exhaustive_optimum"] > 0)
                                                      if any(r["status"] != "OPTIMAL" for r in rs) else None))
                    for g, rs in sm.items()}

    cp = {r["seed"]: r for r in load("cpsat_medium.json")}
    hs = {r["seed"]: r for r in load("review_medium.json")}
    assert set(cp) == set(hs)
    rows = []
    for seed, h in hs.items():
        c = cp[seed]
        assert (c["m"], c["n"]) == (h["m"], h["n"])
        rules16 = {**h["rules"], **h["extra"]}   # 16 candidates, 15 distinct rules: the ATCS grid repeats the seven's two ATCS settings
        v = {"Tournament": h["winner_wt"], "Best of 7": min(h["rules"].values()),
             "Best of 15": min(rules16.values()), "Improved": h["ig_wt"], "CP-SAT": round(c["ub"])}
        lb = c["lb"]
        best = min(v.values())
        assert lb <= best + 1e-6, (seed, lb, best)
        rows.append(dict(seed=seed, m=h["m"], n=h["n"], v=v, lb=lb, best=best, status=c["status"],
                         seconds=c["seconds"], ig_seconds=h["ig_seconds"]))

    methods = ["Tournament", "Best of 7", "Best of 15", "Improved", "CP-SAT"]
    groups = defaultdict(list)
    for r in rows:
        groups[f"m={r['m']},n={r['n']}"].append(r)
    groups["all"] = rows
    res = {}
    for g, rs in groups.items():
        pos = [r for r in rs if r["best"] > 0]
        d = dict(n=len(rs), n_pos=len(pos), cpsat_optimal=sum(r["status"] == "OPTIMAL" for r in rs),
                 cpsat_seconds_median=st.median(r["seconds"] for r in rs),
                 ig_seconds_max=max(r["ig_seconds"] for r in rs))
        for mth in methods:
            d[mth] = dict(median_gap=st.median(rpd(r["v"][mth], r["best"]) for r in pos) if pos else None,
                          best=sum(r["v"][mth] == r["best"] for r in pos),
                          median_certified=st.median(certified(r["v"][mth], r["lb"]) for r in pos) if pos else None)
        d["Improved_vs_CP-SAT"] = dict(lower=sum(r["v"]["Improved"] < r["v"]["CP-SAT"] for r in rs),
                                       higher=sum(r["v"]["Improved"] > r["v"]["CP-SAT"] for r in rs),
                                       equal=sum(r["v"]["Improved"] == r["v"]["CP-SAT"] for r in rs))
        res[g] = d
    out["medium"] = res
    json.dump(out, open(os.path.join(OUT, "cpsat_summary.json"), "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
