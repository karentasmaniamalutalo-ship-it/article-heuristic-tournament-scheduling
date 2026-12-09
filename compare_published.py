"""Compare with the best solutions published by Moser et al. (results record, Zenodo 10.5281/zenodo.4284100).

Usage: python compare_published.py path/to/real-life.xlsx   -> results/moser_published.json
Needs openpyxl. Reads sheet 'Tardiness - Makespan' (one 'tardiness / makespan' pair in seconds per run)
and takes, per instance, the lexicographically best run (lowest total tardiness, then makespan).
"""
import json, os, statistics as st, sys
import openpyxl

HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.join(HERE, "results")
ws = openpyxl.load_workbook(sys.argv[1], read_only=True, data_only=True)["Tardiness - Makespan"]
rows = list(ws.iter_rows(values_only=True))
head = rows[0]
pub = {}
for r in rows[1:]:
    if not r or r[0] is None:
        continue
    runs = [tuple(int(x) for x in str(c).split("/")) + (h,) for h, c in zip(head[1:], r[1:]) if c is not None]
    t, m, h = min(runs)
    pub[r[0]] = dict(best_T=t, best_Cmax=m, best_run=h, runs=len(runs))
M = {r["instance"]: r for r in json.load(open(os.path.join(R, "moser.json")))}
S = {o["instance"]: o for o in json.load(open(os.path.join(R, "moser_summary.json")))}
out = {}
for name, p in pub.items():
    o, r = S[name], M[name]
    get = lambda rule: (r["rules"][rule]["total_tardiness"], r["rules"][rule]["makespan"])
    gap = lambda t: 100.0 * (t - p["best_T"]) / p["best_T"]
    t_tour, c_tour = get(o["tournament"]["rule"])
    t_w8, c_w8 = get(o["tournament_w8"]["rule"])
    t_sbr, _ = get("ATCS (k1=2, k2=1)")
    t_best, c_best = get(o["best_rule"]["rule"])
    out[name] = dict(pub_T_days=p["best_T"] / 86400, pub_Cmax_days=p["best_Cmax"] / 86400, pub_runs=p["runs"],
                     gap_tournament=gap(t_tour), gap_w8=gap(t_w8), gap_atcs21=gap(t_sbr), gap_best_rule=gap(t_best),
                     cmax_best_rule_vs_pub=100.0 * (c_best - p["best_Cmax"]) / p["best_Cmax"],
                     cmax_w8_vs_pub=100.0 * (c_w8 - p["best_Cmax"]) / p["best_Cmax"])
json.dump(dict(published=pub, comparison=out), open(os.path.join(R, "moser_published.json"), "w"), indent=1)
for k, v in out.items():
    print(f"{k:15s} best rule {v['gap_best_rule']:6.2f}%  w1=8 {v['gap_w8']:6.2f}%  default {v['gap_tournament']:7.1f}%  "
          f"makespan best rule {v['cmax_best_rule_vs_pub']:+.1f}%")
