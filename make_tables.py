"""Write the LaTeX table bodies used in the article from the result files (results/tables/*.tex)."""
import json, os
from engine import RULE_NAMES
HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.join(HERE, "results")
T = os.path.join(R, "tables"); os.makedirs(T, exist_ok=True)
S = json.load(open(os.path.join(R, "summary.json")))
W = json.load(open(os.path.join(R, "weights.json")))
sbr = S["static"]["single_best_rule"]
tex = lambda s: s.replace("k1=", "$k_1{=}$").replace("k2=", "$k_2{=}$").replace("ATCS ($k_1{=}$2, $k_2{=}$1)", "ATCS ($k_1{=}2$, $k_2{=}1$)").replace("ATCS ($k_1{=}$1, $k_2{=}$2)", "ATCS ($k_1{=}1$, $k_2{=}2$)")

# Table 5 -- static results
tab = S["static"]["table"]
lines = []
for m in ["Tournament"] + RULE_NAMES + ["Random rule"]:
    t = tab[m]
    name = {"Random rule": "Random rule (expected)"}.get(m, m)
    name = tex(name) + (r"$^{\dagger}$" if m == sbr else "")
    lines.append(f"{name} & {t['f1']:.1f} & {t['tardy']:.1f} & {t['f2']:.1f} & {t['f3']:.1f} & {t['f4']:.2f} & {t['best_f1']:.1f} \\\\")
open(os.path.join(T, "static.tex"), "w").write("\n".join(lines) + "\n")

# Table 6 -- exact
E = S["exact"]
lines = []
for key in ["m=2,n=6", "m=2,n=8", "m=2,n=10", "m=3,n=6", "m=3,n=8"]:
    g = E[key]
    m, n = key.split(",")
    npos = g["Tournament"]["n_pos"]
    cells = []
    for lab in ("Tournament", "Best rule (f1 oracle)", "Single best rule"):
        cells.append(f"{g[lab]['median_gap']:.1f} & {g[lab]['optimal']}")
    lines.append(f"{m[2:]} & {n[2:]} & {g['Tournament']['n']} ({npos}) & " + " & ".join(cells) + " \\\\")
a = E["all"]
npos_all = sum(E[k]["Tournament"]["n_pos"] for k in E if k != "all")
lines.append(r"\midrule")
lines.append(f"\\multicolumn{{2}}{{@{{}}l}}{{All}} & {a['Tournament']['n']} ({npos_all}) & " + " & ".join(
    f"{a[lab]['median_gap']:.1f} & {a[lab]['optimal']}" for lab in ("Tournament", "Best rule (f1 oracle)", "Single best rule")) + " \\\\")
open(os.path.join(T, "exact.tex"), "w").write("\n".join(lines) + "\n")

# Table 7 -- dynamic
D = S["dynamic"]
lines = []
def row(event, pol, key, best=None):
    d = D[key]
    lines.append(f"{event} & {pol} & {d['wt_increase_pct']:.1f} & {d['moved']:g} & {d['shift_h']:.1f}" + (f" & {best}" if best is not None else " & --") + " \\\\")
u_f, u_r = D["urgent/fit-in_better_wt"], D["urgent/rebuild_better_wt"]
row("Urgent order", "Fit-in insertion", "urgent/fit-in", u_f)
row("", "Full rebuild", "urgent/rebuild", u_r)
for h, Dk in (("4", "240"), ("12", "720"), ("48", "2880")):
    bc = D[f"breakdown{Dk}/best_counts"]
    lines.append(r"\midrule")
    row(f"Breakdown, {h} h", "Wait for repair", f"breakdown{Dk}/wait", bc.get("wait", 0))
    row("", "Fit-in reallocation", f"breakdown{Dk}/fit-in", bc.get("fit-in", 0))
    row("", "Rebuild without the line", f"breakdown{Dk}/rebuild", bc.get("rebuild", 0))
open(os.path.join(T, "dynamic.tex"), "w").write("\n".join(lines) + "\n")

# Table 8 -- weight sensitivity
sb = W["single_best"]; N = W["N"]
W1 = json.load(open(os.path.join(R, "weight_selection.json")))["selected_w1"]
lines = []
for x in W["sensitivity"]:
    lines.append(f"{x['w1']}{' (default)' if x['w1'] == 2 else ' (tuned)' if x['w1'] == W1 else ''} & {100*x['same_as_sbr']/N:.0f} & {100*x['f1_oracle']/N:.0f} & {x['wt_better']}/{x['wt_worse']} & "
                 f"{100*(x['wt_total']-sb['wt_total'])/sb['wt_total']:+.1f} & {100*(x['co_total']-sb['co_total'])/sb['co_total']:+.1f} & "
                 f"{100*(x['forced']-sb['forced'])/sb['forced']:+.1f} \\\\")
lines.append(r"\midrule")
lines.append(f"\\multicolumn{{2}}{{@{{}}l}}{{{tex(sbr)} alone}} & {100*sb['f1_oracle']/N:.0f} & -- & 0.0 & 0.0 & 0.0 \\\\")
open(os.path.join(T, "weights.tex"), "w").write("\n".join(lines) + "\n")
for f in sorted(os.listdir(T)):
    print("=====", f); print(open(os.path.join(T, f)).read())

# Table 9 -- real-life instances of Moser et al. (written only when the results exist)
if os.path.exists(os.path.join(R, "moser_summary.json")):
    MS = json.load(open(os.path.join(R, "moser_summary.json")))
    TM = json.load(open(os.path.join(R, "moser_timing.json")))
    PUB = json.load(open(os.path.join(R, "moser_published.json")))["comparison"] if os.path.exists(os.path.join(R, "moser_published.json")) else {}
    short = {"Balanced": "Balanced", "SPT": "SPT", "ATCS (k1=2, k2=1)": "ATCS (2, 1)", "ATCS (k1=1, k2=2)": "ATCS (1, 2)",
             "EDD": "EDD", "Priority, then due date": "Priority", "Minimum changeover": "Min.\\ changeover"}
    order = ["A", "B", "C", "C-x2", "C-x4", "C-x8", "C-x16", "C-assigned", "C-assigned-x2", "C-assigned-x4",
             "C-assigned-x8", "C-assigned-x16"]
    fmt = lambda x: f"{x:,.1f}".replace(",", "\\,")
    lines = []
    for name in order:
        o = next(x for x in MS if x["instance"] == name)
        pb = PUB[name]
        elig = "1" if name in ("A", "B") or "assigned" in name else "3--13"
        lines.append(f"{name} & {o['n']} & {elig} & {short[o['tournament']['rule']]} & {fmt(o['tournament']['T'])} & "
                     f"{fmt(o['tournament_w8']['T'])} & {fmt(o['best_rule']['T'])} & {fmt(pb['pub_T_days'])} & {pb['gap_best_rule']:.1f} & "
                     f"{fmt(o['best_rule']['Cmax'])} & {fmt(pb['pub_Cmax_days'])} & {TM[name]:.2f} \\\\")
        if name == "C-x16":
            lines.append(r"\midrule")
    open(os.path.join(T, "moser.tex"), "w").write("\n".join(lines) + "\n")
    print(open(os.path.join(T, "moser.tex")).read())

# Table 10 -- contribution of each rule (portfolio analysis, RQ6)
if os.path.exists(os.path.join(R, "portfolio.json")):
    PF = json.load(open(os.path.join(R, "portfolio.json")))
    pct = lambda v: "0.0" if abs(v) < 0.05 else f"${v:+.1f}$"
    lines = []
    for x in PF["leave_one_out"]:
        lines.append(f"{tex(x['rule'])} & {x['won']} & {x['choice_changed']} & {x['rank_reversals']} & "
                     f"{pct(x['weighted_tardiness_change_pct'])} & {pct(x['changeover_minutes_change_pct'])} & "
                     f"{pct(x['quantity_flow_change_pct'])} & {pct(x['forced_services_change_pct'])} \\\\")
    w = PF["winning_rules_only"]
    lines.append(r"\midrule")
    lines.append(f"Only the four rules that won & -- & {PF['N'] - w['same_choice']} & {PF['N'] - w['same_choice']} & "
                 f"{pct(w['wt_change_pct'])} & {pct(w['co_change_pct'])} & {pct(w['flow_change_pct'])} & {pct(w['forced_change_pct'])} \\\\")
    open(os.path.join(T, "portfolio.tex"), "w").write("\n".join(lines) + "\n")
    print("===== portfolio.tex"); print(open(os.path.join(T, "portfolio.tex")).read())

    # Table 11 -- logistic model of departures from the single best rule
    labels = {"lines (2 to 8)": "Lines (2, 4, 8), per level", "orders per line (10 to 30)": "Orders per line (10, 20, 30), per level",
              "tardiness factor (0.3 to 0.9)": "Tardiness factor $\\tau$ (0.3, 0.6, 0.9), per level",
              "due-date range R=0.75": "Due-date range $R=0.75$ (vs.\\ 0.25)", "high setup severity": "High setup severity (vs.\\ low)",
              "partial eligibility": "Partial eligibility (vs.\\ full)"}
    lines = []
    for t in PF["departure_model"]["terms"]:
        if t["term"] == "intercept":
            continue
        p = "$<$0.001" if t["p"] < 0.001 else f"{t['p']:.3f}"
        lines.append(f"{labels[t['term']]} & {t['odds_ratio']:.2f} & [{t['ci_low']:.2f}, {t['ci_high']:.2f}] & {p} \\\\")
    open(os.path.join(T, "departure_model.tex"), "w").write("\n".join(lines) + "\n")
    print("===== departure_model.tex"); print(open(os.path.join(T, "departure_model.tex")).read())
