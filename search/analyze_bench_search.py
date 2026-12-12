"""Table of the NP-hard core problems with the final search (improvement phase).
Cicirello: gaps to the optimum by tightness group, for the rule-based methods (results/bench_cicirello.json) and the
search (final_10runs.json: median gap of single runs, best of 10 runs, optimal count). IP-SDS-DD: gaps to the best value
any method found (rules, earlier iterated greedy, search), by n; the search's comparisons with Lee-Pinedo ATCS."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import HERE, PKG, BIN, INPUTS, RESULTS, CICIRELLO_DIR, IPSDSDD_DIR, MOSER_DIR  # noqa: E402,F401
import json, os, statistics as st, sys
from collections import defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PKG)
from analyze_bench import values  # noqa: E402
gap = lambda v, f: 100.0 * (v - f) / f
out = {}
cic = {r["k"]: r for r in json.load(open(os.path.join(PKG, "results", "bench_cicirello.json")))}
runs = defaultdict(list)
for r in json.load(open(os.path.join(RESULTS, "cicirello_15s_x10.json"))): runs[r["k"]].append(r)
grp = lambda k: "0.3" if k <= 40 else "0.6" if k <= 80 else "0.9"
G = defaultdict(list)
for k in cic: G[grp(k)].append(k); G["all"].append(k)
out["cicirello"] = {}
for g, ks in G.items():
    pos = [k for k in ks if cic[k]["optimum"] > 0]
    d = {m: st.median(gap(values(cic[k])[m], cic[k]["optimum"]) for k in pos) for m in ("Tournament", "Tournament (w1=8)", "Best of 7", "ATCS (Lee-Pinedo)", "Best of 16", "Improved")}
    d["search_run_median"] = st.median(gap(r["obj"], r["opt"]) for k in pos for r in runs[k])
    d["search_best10_median"] = st.median(gap(min(x["obj"] for x in runs[k]), cic[k]["optimum"]) for k in pos)
    d["search_best10_mean"] = st.mean(gap(min(x["obj"] for x in runs[k]), cic[k]["optimum"]) for k in pos)
    d["search_optimal_best10"] = sum(min(x["obj"] for x in runs[k]) == cic[k]["optimum"] for k in ks)
    d["search_runs_optimal"] = sum(r["obj"] == r["opt"] for k in ks for r in runs[k])
    d.update(n=len(ks), n_pos=len(pos))
    out["cicirello"][g] = d
ipo = {r["instance"]: r for r in json.load(open(os.path.join(PKG, "results", "bench_ipsdsdd.json")))}
ipn = {r["instance"]: r for r in json.load(open(os.path.join(RESULTS, "ipsdsdd_1s.json")))}
assert set(ipo) == set(ipn)
G = defaultdict(list)
for name, r in ipo.items(): G[f"n={r['n']}"].append(name); G["all"].append(name)
out["ipsdsdd"] = {}
for g, names in G.items():
    ref = {x: min(min(values(ipo[x]).values()), ipn[x]["ils"]) for x in names}
    pos = [x for x in names if ref[x] > 0]
    d = {m: st.median(gap(values(ipo[x])[m], ref[x]) for x in pos) for m in ("Tournament", "Tournament (w1=8)", "Best of 7", "ATCS (Lee-Pinedo)", "Best of 16", "Improved")}
    d["search"] = st.median(gap(ipn[x]["ils"], ref[x]) for x in pos)
    d["search_reached"] = sum(ipn[x]["ils"] == ref[x] for x in names)
    d["search_vs_lp"] = dict(lower=sum(ipn[x]["ils"] < ipn[x]["lp"] for x in names), equal=sum(ipn[x]["ils"] == ipn[x]["lp"] for x in names), higher=sum(ipn[x]["ils"] > ipn[x]["lp"] for x in names),
                             total_pct=gap(sum(ipn[x]["ils"] for x in names), sum(ipn[x]["lp"] for x in names)))
    d["search_vs_ig"] = dict(lower=sum(ipn[x]["ils"] < ipo[x]["ig_wt"] for x in names), higher=sum(ipn[x]["ils"] > ipo[x]["ig_wt"] for x in names),
                             total_pct=gap(sum(ipn[x]["ils"] for x in names), sum(ipo[x]["ig_wt"] for x in names)))
    lpv = lambda x: ipo[x]["extra"]["ATCS (Lee-Pinedo)"]
    d["tournament_vs_lp"] = dict(lower=sum(ipo[x]["winner_wt"] < lpv(x) for x in names), higher=sum(ipo[x]["winner_wt"] > lpv(x) for x in names))
    d["t_best_max"] = max(ipn[x]["t_best"] for x in names); d["t_best_median"] = st.median(ipn[x]["t_best"] for x in names)
    d.update(n=len(names), n_pos=len(pos))
    out["ipsdsdd"][g] = d
json.dump(out, open(os.path.join(RESULTS, "bench_search_summary.json"), "w"), indent=1)
for s in out:
    for g, d in out[s].items(): print(s, g, {k: (round(v, 2) if isinstance(v, float) else v) for k, v in d.items()})
