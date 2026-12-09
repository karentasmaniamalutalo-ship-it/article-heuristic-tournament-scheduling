"""Summarise results/moser.json: total tardiness and makespan (days) per instance and method."""
import json, os
from analyze_weights import winner as rescored_winner
from engine import RULE_NAMES
HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.join(HERE, "results")
rows = json.load(open(os.path.join(R, "moser.json")))
sbr = json.load(open(os.path.join(R, "single_best_rule.json")))
# punctuality weight selected on the tuning batches by select_weight.py
W1 = json.load(open(os.path.join(R, "weight_selection.json")))["selected_w1"]
D = 86400.0
out = []
for r in rows:
    lex = min(RULE_NAMES, key=lambda k: (r["rules"][k]["total_tardiness"], r["rules"][k]["makespan"]))
    w8 = rescored_winner(r, {"tardiness": W1, "changeover": 1, "throughput": 1, "maintenance": 1, "stability": 1})
    pick = lambda k: dict(rule=k, T=r["rules"][k]["total_tardiness"] / D, Cmax=r["rules"][k]["makespan"] / D,
                          late=r["rules"][k]["late_orders"], co=r["rules"][k]["changeover_minutes"] / 3600.0)
    out.append(dict(instance=r["instance"], n=r["n"], m=r["m"], seconds=r["seconds"],
                    tournament=pick(r["winner"]), tournament_w8=pick(w8), single_best=pick(sbr), best_rule=pick(lex),
                    all={k: pick(k) for k in RULE_NAMES}))
json.dump(out, open(os.path.join(R, "moser_summary.json"), "w"), indent=1)
for o in out:
    print(f"{o['instance']:16s} n={o['n']:5d} t={o['seconds']:6.2f}s | "
          f"tour {o['tournament']['rule'][:14]:14s} T={o['tournament']['T']:9.1f} C={o['tournament']['Cmax']:6.1f} | "
          f"w{W1} {o['tournament_w8']['rule'][:14]:14s} T={o['tournament_w8']['T']:9.1f} | "
          f"SBR T={o['single_best']['T']:9.1f} | best {o['best_rule']['rule'][:14]:14s} T={o['best_rule']['T']:9.1f} C={o['best_rule']['Cmax']:6.1f}")
