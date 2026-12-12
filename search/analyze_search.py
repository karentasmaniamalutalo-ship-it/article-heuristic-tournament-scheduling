"""Numbers for the paper on the tournament-seeded iterated local search (the improvement phase).

Reads the search's results (this folder) and the package's stored results, and writes search_summary.json:
* small instances: optimal count and median gap per (m, n), against the exhaustive optimum;
* medium instances: the five methods of the gap table with the search as "Improved"; the best known value of an
  instance is the lowest of the five;
* 1080 test batches: the row of the variants table (against the single best rule) and comparisons with the
  tournament's schedule, the earlier iterated greedy, and the best rule per instance in hindsight;
* timing.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import HERE, PKG, BIN, INPUTS, RESULTS, CICIRELLO_DIR, IPSDSDD_DIR, MOSER_DIR  # noqa: E402,F401
import json, os, statistics as st, sys
from collections import defaultdict

sys.path.insert(0, PKG)
from analyze_review import BASE, SBR, compare, c, W, chooser, select_w1  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.join(PKG, "results")
load = lambda p: json.load(open(p))
out = {}

# ---- small instances
small = load(os.path.join(RESULTS, "small_1s.json"))
g = defaultdict(list)
for r in small: g[(r["m"], r["n"])].append(r); g["all"].append(r)
out["small"] = {}
for key, rs in g.items():
    pos = [r for r in rs if r["optimum"] > 0]
    out["small"][str(key)] = dict(n=len(rs), n_pos=len(pos), optimal=sum(r["ils_wt"] == r["optimum"] for r in pos),
                                  optimal_all=sum(r["ils_wt"] == r["optimum"] for r in rs),
                                  median_gap=st.median(100 * (r["ils_wt"] - r["optimum"]) / r["optimum"] for r in pos) if pos else None,
                                  t_best_max=max(r["t_best"] for r in rs))

# ---- medium instances: five methods, best known = lowest of the five
med = {r["seed"]: r for r in load(os.path.join(RESULTS, "medium_10s.json"))}
hs = {r["seed"]: r for r in load(os.path.join(R, "review_medium.json"))}
cp = {r["seed"]: r for r in load(os.path.join(R, "cpsat_medium.json"))}
rows = []
for seed, h in hs.items():
    rules16 = {**h["rules"], **h["extra"]}   # 16 candidates, 15 distinct rules: the ATCS grid repeats the seven's two ATCS settings
    v = {"Tournament": h["winner_wt"], "Best of 7": min(h["rules"].values()), "Best of 15": min(rules16.values()),
         "Improved": med[seed]["ils_wt"], "CP-SAT": round(cp[seed]["ub"]), "Iterated greedy": h["ig_wt"]}
    best = min(v[k] for k in ("Tournament", "Best of 7", "Best of 15", "Improved", "CP-SAT"))
    assert cp[seed]["lb"] <= best + 1e-6
    rows.append(dict(seed=seed, m=h["m"], n=h["n"], v=v, best=best, t_best=med[seed]["t_best"]))
gm = defaultdict(list)
for r in rows: gm[(r["m"], r["n"])].append(r); gm["all"].append(r)
out["medium"] = {}
for key, rs in gm.items():
    pos = [r for r in rs if r["best"] > 0]
    d = {mth: dict(median_gap=st.median(100 * (r["v"][mth] - r["best"]) / r["best"] for r in pos),
                   best=sum(r["v"][mth] == r["best"] for r in pos))
         for mth in ("Tournament", "Best of 7", "Best of 15", "Improved", "CP-SAT", "Iterated greedy")}
    d.update(n=len(rs), n_pos=len(pos), improved_vs_cpsat=dict(lower=sum(r["v"]["Improved"] < r["v"]["CP-SAT"] for r in rs),
                                                                 equal=sum(r["v"]["Improved"] == r["v"]["CP-SAT"] for r in rs),
                                                                 higher=sum(r["v"]["Improved"] > r["v"]["CP-SAT"] for r in rs)),
             improved_vs_ig=dict(lower=sum(r["v"]["Improved"] < r["v"]["Iterated greedy"] for r in rs),
                                 higher=sum(r["v"]["Improved"] > r["v"]["Iterated greedy"] for r in rs)),
             cpsat_gap_by_n={n: st.median(100 * (r["v"]["CP-SAT"] - r["best"]) / r["best"] for r in pos if r["n"] == n) for n in (20, 30) if any(r["n"] == n for r in pos)},
             t_best_max=max(r["t_best"] for r in rs))
    out["medium"][str(key)] = d

# ---- 1080 test batches
S = load(os.path.join(R, "static.json")); E = {e["seed"]: e for e in load(os.path.join(R, "review_static.json"))}
test = [r for r in S if r["set"] == "test"]
B = {r["seed"]: r for r in load(os.path.join(RESULTS, "batches_1s.json"))}
I = {r["seed"]: r for r in load(os.path.join(R, "review_improve.json"))}
picks2 = [chooser("minmax", W(2))(c(r, E), BASE, E[r["seed"]]) for r in test]
M = ("weighted_tardiness", "changeover_minutes", "forced_services", "quantity_flow", "late_orders")
ils = {m: [B[r["seed"]]["ils"][m] for r in test] for m in M}
res = {"vs SBR": {m: compare(ils[m], [r["rules"][SBR][m] for r in test]) for m in M},
       "vs tournament default": {m: compare(ils[m], [r["rules"][p][m] for r, p in zip(test, picks2)]) for m in M},
       "vs iterated greedy": {m: compare(ils[m], [I[r["seed"]]["ig"][m] for r in test]) for m in M if m in I[test[0]["seed"]]["ig"]}}
best7 = [min(r["rules"][x]["weighted_tardiness"] for x in BASE) for r in test]
res["best_on_f1_pct"] = 100 * sum(a <= b for a, b in zip(ils["weighted_tardiness"], best7)) / len(test)
ext_names = list(next(iter(E.values()))["extra"])
o15 = [min(c(r, E)[x]["weighted_tardiness"] for x in BASE + ext_names) for r in test]
res["oracle7 vs SBR"] = compare(best7, [r["rules"][SBR]["weighted_tardiness"] for r in test])
res["oracle15 vs SBR"] = compare(o15, [r["rules"][SBR]["weighted_tardiness"] for r in test])
res["t_best"] = dict(median=st.median(B[r["seed"]]["t_best"] for r in test), max=max(B[r["seed"]]["t_best"] for r in test))
res["ig_seconds"] = dict(median=st.median(I[r["seed"]]["ig_seconds"] for r in test), max=max(I[r["seed"]]["ig_seconds"] for r in test))
out["batches"] = res

json.dump(out, open(os.path.join(RESULTS, "search_summary.json"), "w"), indent=1)
if __name__ == "__main__":
    sm = out["small"]["all"]; print("small:", sm)
    for k in ("(2, 6)", "(2, 8)", "(2, 10)", "(3, 6)", "(3, 8)"): print("  ", k, out["small"][k]["n_pos"], out["small"][k]["optimal"], round(out["small"][k]["median_gap"], 2))
    for k, d in out["medium"].items():
        print("medium", k, d["n_pos"], {m: (round(d[m]["median_gap"], 1), d[m]["best"]) for m in ("Tournament", "Best of 7", "Best of 15", "Improved", "CP-SAT", "Iterated greedy")}, "vs CP-SAT", d["improved_vs_cpsat"], "vs IG", d["improved_vs_ig"], d["cpsat_gap_by_n"], "tmax", round(d["t_best_max"], 3))
    v = res["vs SBR"]
    print("batches vs SBR: f1 lower/higher/equal", v["weighted_tardiness"]["lower"], v["weighted_tardiness"]["higher"], v["weighted_tardiness"]["ties"],
          "f1 %+.1f GMR %.2f f2 %+.1f f4 %+.1f" % (v["weighted_tardiness"]["total_change_pct"], v["weighted_tardiness"]["gm_ratio"], v["changeover_minutes"]["total_change_pct"], v["forced_services"]["total_change_pct"]),
          "best on f1 %.1f%%" % res["best_on_f1_pct"])
    print("  vs tournament %+.1f%%, vs IG %+.1f%% (lower %d higher %d), oracle7 %+.1f%%, oracle15 %+.1f%%, t_best median %.3f max %.3f; IG seconds %s" % (
        res["vs tournament default"]["weighted_tardiness"]["total_change_pct"], res["vs iterated greedy"]["weighted_tardiness"]["total_change_pct"],
        res["vs iterated greedy"]["weighted_tardiness"]["lower"], res["vs iterated greedy"]["weighted_tardiness"]["higher"],
        res["oracle7 vs SBR"]["total_change_pct"], res["oracle15 vs SBR"]["total_change_pct"], res["t_best"]["median"], res["t_best"]["max"], res["ig_seconds"]))
