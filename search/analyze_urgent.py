"""Batches with the engine's urgent-first precedence in the search: the variants-table row and the comparisons,
next to the unconstrained search. Writes urgent_summary.json."""
import json, os, statistics as st, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import HERE, PKG, RESULTS  # noqa: E402
sys.path.insert(0, PKG)
from analyze_review import BASE, SBR, compare, c, W, chooser  # noqa: E402
R = os.path.join(PKG, "results"); load = lambda p: json.load(open(p))
S = load(os.path.join(R, "static.json")); E = {e["seed"]: e for e in load(os.path.join(R, "review_static.json"))}
test = [r for r in S if r["set"] == "test"]
U = {r["seed"]: r for r in load(os.path.join(RESULTS, "batches_urgent_1s.json"))}
B = {r["seed"]: r for r in load(os.path.join(RESULTS, "batches_1s.json"))}
I = {r["seed"]: r for r in load(os.path.join(R, "review_improve.json"))}
picks2 = [chooser("minmax", W(2))(c(r, E), BASE, E[r["seed"]]) for r in test]
M = ("weighted_tardiness", "changeover_minutes", "forced_services", "quantity_flow", "late_orders")
out = {}
for name, D in (("urgent_first", U), ("unconstrained", B)):
    ils = {m: [D[r["seed"]]["ils"][m] for r in test] for m in M}
    res = {"vs SBR": {m: compare(ils[m], [r["rules"][SBR][m] for r in test]) for m in M},
           "vs tournament default": {m: compare(ils[m], [r["rules"][p][m] for r, p in zip(test, picks2)]) for m in M},
           "vs iterated greedy": compare(ils["weighted_tardiness"], [I[r["seed"]]["ig"]["weighted_tardiness"] for r in test])}
    best7 = [min(r["rules"][x]["weighted_tardiness"] for x in BASE) for r in test]
    res["best_on_f1_pct"] = 100 * sum(a <= b for a, b in zip(ils["weighted_tardiness"], best7)) / len(test)
    res["t_best"] = dict(median=st.median(D[r["seed"]]["t_best"] for r in test), max=max(D[r["seed"]]["t_best"] for r in test))
    out[name] = res
ext = list(next(iter(E.values()))["extra"])
o15 = [min(c(r, E)[x]["weighted_tardiness"] for x in BASE + ext) for r in test]
names15 = sorted(set(BASE + ext), key=str)
out["oracle15 vs SBR"] = compare(o15, [r["rules"][SBR]["weighted_tardiness"] for r in test])
# the rules without the precedence (the seven only were run that way)
nou = [min(E[r["seed"]]["no_urgent_first"][x]["weighted_tardiness"] for x in BASE) for r in test]
out["oracle7 without precedence vs SBR"] = compare(nou, [r["rules"][SBR]["weighted_tardiness"] for r in test])
out["oracle7 vs SBR"] = compare([min(r["rules"][x]["weighted_tardiness"] for x in BASE) for r in test], [r["rules"][SBR]["weighted_tardiness"] for r in test])
uf, un = [U[r["seed"]]["ils"]["weighted_tardiness"] for r in test], [B[r["seed"]]["ils"]["weighted_tardiness"] for r in test]
out["urgent_first vs unconstrained"] = compare(uf, un)
out["n_urgent"] = dict(total=sum(U[r["seed"]]["n_urgent"] for r in test), instances_with=sum(U[r["seed"]]["n_urgent"] > 0 for r in test))
out["urgent share of tardiness"] = 100 * sum(U[r["seed"]]["urgent_wt"] for r in test) / sum(uf)
json.dump(out, open(os.path.join(RESULTS, "urgent_summary.json"), "w"), indent=1)
for name in ("urgent_first", "unconstrained"):
    v = out[name]["vs SBR"]; w = v["weighted_tardiness"]
    print(name, "vs SBR lower/higher/ties", w["lower"], w["higher"], w["ties"], "f1 %+.1f GMR %.2f f2 %+.1f f4 %+.1f" % (w["total_change_pct"], w["gm_ratio"], v["changeover_minutes"]["total_change_pct"], v["forced_services"]["total_change_pct"]),
          "best-on-f1 %.1f%%" % out[name]["best_on_f1_pct"], "| vs tournament %+.1f%%" % out[name]["vs tournament default"]["weighted_tardiness"]["total_change_pct"],
          "| vs IG %+.1f%% (lower %d higher %d)" % (out[name]["vs iterated greedy"]["total_change_pct"], out[name]["vs iterated greedy"]["lower"], out[name]["vs iterated greedy"]["higher"]), "t_best", out[name]["t_best"])
for k in ("oracle15 vs SBR", "oracle7 vs SBR", "oracle7 without precedence vs SBR", "urgent_first vs unconstrained"):
    print(k, {x: out[k][x] for x in ("total_change_pct", "lower", "higher", "ties", "gm_ratio")})
print("urgent orders", out["n_urgent"], "urgent share of WT %.1f%%" % out["urgent share of tardiness"])
