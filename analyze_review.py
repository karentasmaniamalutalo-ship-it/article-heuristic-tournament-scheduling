"""Analyses added in response to review (re-scores stored candidate values; nothing is re-run).

Reads results/static.json, results/review_static.json, and, when present, review_improve.json,
review_exact.json, review_dynamic.json and review_moser.json. Writes results/review_summary.json.

* Effect sizes for the tuned-weight comparison: wins, losses and ties; per-instance mean relative
  difference; geometric-mean ratio over instances where both values are positive; matched-pairs
  rank-biserial correlation.
* The single best rule chosen three ways on the tuning instances (mean score, total weighted
  tardiness, mean RPD on weighted tardiness).
* Stronger baselines: ATCS with k1, k2 from instance statistics (Lee and Pinedo, 1997), and
  tournaments whose portfolio adds it or replaces the two ATCS rules with a 3 x 3 grid.
* Urgent-first precedence switched off.
* Fixed-reference and lexicographic scoring, with rank reversals under leave-one-rule-out.
* Displaced services against lines still working on the week's last day.
"""
import itertools
import json
import math
import os

import numpy as np
from scipy.stats import wilcoxon

R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
BASE = ["Balanced", "Priority, then due date", "EDD", "SPT", "Minimum changeover", "ATCS (k1=2, k2=1)", "ATCS (k1=1, k2=2)"]
SBR = "ATCS (k1=2, k2=1)"
CRIT = [("tardiness", "weighted_tardiness"), ("changeover", "changeover_minutes"), ("throughput", "quantity_flow"),
        ("maintenance", "forced_services")]


def W(w1):
    # the stability weight counts in the total even though no active plan exists in static runs, as in the system
    return {"tardiness": w1, "changeover": 1, "throughput": 1, "maintenance": 1, "stability": 1}


# ----------------------------------------------------------------------------- scoring
def minmax_scores(cands, names, weights):
    Wt = sum(weights.values())
    out = {}
    spans = {}
    for k, m in CRIT:
        v = [float(cands[x][m]) for x in names]
        spans[k] = (min(v), max(v) - min(v))
    for x in names:
        tot = 0.0
        for k, m in CRIT:
            lo, sp = spans[k]
            share = 0.0 if sp <= 0 else (float(cands[x][m]) - lo) / sp
            tot += round(100 * weights[k] * share / Wt, 1)
        out[x] = round(tot, 1)
    return out


def refs_of(e):
    f = e["refs"]
    return {"weighted_tardiness": f["sum_w"] * f["pbar"], "changeover_minutes": f["n"] * f["sbar"],
            "quantity_flow": f["sum_q"] / 1000.0 * f["c_hat"] / 60.0, "forced_services": f["m"]}


def fixedref_scores(cands, names, weights, refs):
    Wt = sum(weights.values())
    return {x: 100 * sum(weights[k] * cands[x][m] / refs[m] for k, m in CRIT) / Wt for x in names}


def lexi_winner(cands, names, eps=0.0):
    lo = min(cands[x]["weighted_tardiness"] for x in names)
    near = [x for x in names if cands[x]["weighted_tardiness"] <= lo * (1 + eps)]
    return min(near, key=lambda x: (cands[x]["changeover_minutes"], cands[x]["quantity_flow"],
                                    cands[x]["forced_services"], names.index(x)))


def pick(scores, names):
    best = None
    for x in names:
        if best is None or scores[x] < scores[best]:
            best = x
    return best


def chooser(kind, weights=None, refs=None, eps=0.0):
    if kind == "minmax":
        return lambda c, names, e=None: pick(minmax_scores(c, names, weights), names)
    if kind == "fixed":
        return lambda c, names, e=None: pick(fixedref_scores(c, names, weights, refs_of(e)), names)
    return lambda c, names, e=None: lexi_winner(c, names, eps)


# ----------------------------------------------------------------------------- statistics
def compare(a, b):
    """a, b: arrays of a criterion for a method and the reference method (lower is better)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = a - b
    nz = d[d != 0]
    both = (a > 0) & (b > 0)
    rel = np.where(b > 0, (a - b) / np.where(b > 0, b, 1), np.nan)
    out = dict(lower=int((d < 0).sum()), higher=int((d > 0).sum()), ties=int((d == 0).sum()),
               total_change_pct=float(100 * (a.sum() - b.sum()) / b.sum()) if b.sum() else None,
               mean_rel_change_pct=float(100 * np.nanmean(rel)) if np.isfinite(rel).any() else None,
               gm_ratio=float(np.exp(np.mean(np.log(a[both] / b[both])))) if both.any() else None, n_gm=int(both.sum()))
    if len(nz):
        ranks = np.argsort(np.argsort(np.abs(nz))) + 1.0
        # midranks for ties in |d|
        absd = np.abs(nz)
        order = np.argsort(absd)
        ranks = np.empty(len(nz))
        i = 0
        while i < len(nz):
            j = i
            while j + 1 < len(nz) and absd[order[j + 1]] == absd[order[i]]:
                j += 1
            ranks[order[i:j + 1]] = (i + j) / 2 + 1
            i = j + 1
        rpos, rneg = ranks[nz > 0].sum(), ranks[nz < 0].sum()
        out["rank_biserial"] = float((rpos - rneg) / ranks.sum())        # > 0: method higher (worse)
        out["wilcoxon_p"] = float(wilcoxon(nz).pvalue)
    return out


def summarize(rows, choose_fn, ext, names, label):
    """Totals and per-instance comparisons of a chooser's picks against the single best rule."""
    picks = [choose_fn(c(r, ext), names, ext[r["seed"]]) for r in rows]
    res = {"label": label, "same_as_sbr": sum(p == SBR for p in picks)}
    for m in ("weighted_tardiness", "changeover_minutes", "forced_services", "quantity_flow", "late_orders"):
        a = [c(r, ext)[p][m] for r, p in zip(rows, picks)]
        b = [r["rules"][SBR][m] for r in rows]
        res[m] = compare(a, b)
    best = [min(c(r, ext)[x]["weighted_tardiness"] for x in BASE) for r in rows]
    res["best_on_f1_pct"] = 100 * np.mean([c(r, ext)[p]["weighted_tardiness"] <= bb for r, p, bb in zip(rows, picks, best)])
    return res, picks


def c(r, ext):
    """All candidate metrics of an instance: the seven rules and the extra rules."""
    e = ext[r["seed"]]
    out = dict(r["rules"])
    out.update(e["extra"])
    return out


def select_w1(tune, ext, kind, names, grid):
    """The paper's selection rule: smallest w1 on the grid with tuning total weighted tardiness <= the SBR's."""
    sb = sum(r["rules"][SBR]["weighted_tardiness"] for r in tune)
    for w1 in grid:
        ch = chooser(kind, W(w1))
        wt = sum(c(r, ext)[ch(c(r, ext), names, ext[r["seed"]])]["weighted_tardiness"] for r in tune)
        if wt <= sb:
            return w1
    return grid[-1]


def reversals(rows, ext, choose_fn, names):
    """Leave-one-rule-out: changed choices when the removed rule was not the winner."""
    out = {}
    for x in names:
        rest = [y for y in names if y != x]
        n_rev = 0
        for r in rows:
            cc = c(r, ext)
            full = choose_fn(cc, names, ext[r["seed"]])
            if full != x and choose_fn(cc, rest, ext[r["seed"]]) != full:
                n_rev += 1
        out[x] = n_rev
    return out


if __name__ == "__main__":
    S = json.load(open(os.path.join(R, "static.json")))
    E = {e["seed"]: e for e in json.load(open(os.path.join(R, "review_static.json")))}
    test = [r for r in S if r["set"] == "test"]
    tune = [r for r in S if r["set"] == "tuning"]
    out = {}

    # single best rule, chosen three ways on the tuning instances
    tot = {x: sum(r["rules"][x]["weighted_tardiness"] for r in tune) for x in BASE}
    rpd = {x: np.mean([100 * (r["rules"][x]["weighted_tardiness"] - min(r["rules"][y]["weighted_tardiness"] for y in BASE)) /
                       min(r["rules"][y]["weighted_tardiness"] for y in BASE) for r in tune
                       if min(r["rules"][y]["weighted_tardiness"] for y in BASE) > 0]) for x in BASE}
    sco = {x: np.mean([r["rules"][x]["score"] for r in tune]) for x in BASE}
    out["sbr_selection"] = dict(by_score=min(sco, key=sco.get), by_total_wt=min(tot, key=tot.get), by_mean_rpd=min(rpd, key=rpd.get),
                                tuning_total_wt={x: tot[x] for x in BASE})
    ext_names = list(next(iter(E.values()))["extra"])
    tot_ext = {x: sum(c(r, E)[x]["weighted_tardiness"] for r in tune) for x in BASE + ext_names}
    out["tuning_total_wt_all_rules"] = dict(sorted(tot_ext.items(), key=lambda kv: kv[1]))

    # the main comparisons against the single best rule on the test instances
    GRIDW = (1, 2, 4, 8, 16)
    variants = {}
    for label, names in (("T7", BASE), ("T7+LP", BASE + ["ATCS (Lee-Pinedo)"]),
                         ("T14 grid", BASE[:5] + [x for x in ext_names if x.startswith("ATCS (") and "Lee" not in x]),
                         ("T15 grid+LP", BASE[:5] + ext_names)):
        w_sel = select_w1(tune, E, "minmax", names, GRIDW)
        for w1 in sorted({2, w_sel}):
            res, picks = summarize(test, chooser("minmax", W(w1)), E, names, f"{label} min-max w1={w1}")
            res["w1_selected"] = w_sel
            variants[f"{label} w1={w1}"] = res
    # single rules: adaptive ATCS alone, oracle of 7 and of 15 on tardiness
    lp = [c(r, E)["ATCS (Lee-Pinedo)"] for r in test]
    variants["ATCS (Lee-Pinedo) alone"] = {m: compare([x[m] for x in lp], [r["rules"][SBR][m] for r in test])
                                           for m in ("weighted_tardiness", "changeover_minutes", "forced_services")}
    for label, names in (("oracle7", BASE), ("oracle15", BASE[:5] + ext_names + [SBR, "ATCS (k1=1, k2=2)"])):
        a = [min(c(r, E)[x]["weighted_tardiness"] for x in names) for r in test]
        variants[label] = {"weighted_tardiness": compare(a, [r["rules"][SBR]["weighted_tardiness"] for r in test])}
    out["variants"] = variants

    # fixed-reference and lexicographic scoring
    scoring = {}
    GRIDF = (1, 2, 4, 8, 16, 32, 64)
    wf = select_w1(tune, E, "fixed", BASE, GRIDF)
    for w1 in sorted({2, wf}):
        ch = chooser("fixed", W(w1))
        res, picks = summarize(test, ch, E, BASE, f"fixed-reference w1={w1}")
        res["w1_selected"] = wf
        res["reversals"] = reversals(test, E, ch, BASE)
        scoring[f"fixed w1={w1}"] = res
    for eps in (0.0, 0.01, 0.05):
        ch = chooser("lexi", eps=eps)
        res, picks = summarize(test, ch, E, BASE, f"lexicographic eps={eps}")
        res["reversals"] = reversals(test, E, ch, BASE)
        scoring[f"lexi eps={eps}"] = res
    for w1 in (2, 8):
        ch = chooser("minmax", W(w1))
        scoring[f"minmax w1={w1} reversals"] = reversals(test, E, ch, BASE)
    out["scoring"] = scoring

    # urgent-first switched off: who wins, and what happens to tardiness
    no_urg = []
    for r in test:
        cc = E[r["seed"]]["no_urgent_first"]
        sc = minmax_scores(cc, BASE, W(2))
        no_urg.append((pick(sc, BASE), cc))
    wins = {}
    for p, cc in no_urg:
        wins[p] = wins.get(p, 0) + 1
    out["no_urgent_first"] = dict(
        wins=wins,
        priority_rule_wt_change_pct=100 * (sum(cc["Priority, then due date"]["weighted_tardiness"] for _, cc in no_urg) /
                                           sum(r["rules"]["Priority, then due date"]["weighted_tardiness"] for r in test) - 1),
        all_rules_wt_change_pct={x: 100 * (sum(cc[x]["weighted_tardiness"] for _, cc in no_urg) /
                                          sum(r["rules"][x]["weighted_tardiness"] for r in test) - 1) for x in BASE},
        urgent_late_with={x: sum(r["rules"][x]["late_orders"] for r in test) for x in BASE})

    # displaced services and lines still working on the last day of the week
    same, total_inst = 0, 0
    for r in test:
        e = E[r["seed"]]
        for x in BASE:
            total_inst += 1
            same += e["rules"][x]["forced_services"] == e["rules"][x]["lines_last_day"]
    out["services_vs_last_day"] = dict(candidates=total_inst, identical=same)

    # tuned weight: effect sizes (picks from the stored seven candidates)
    picks8 = [pick(minmax_scores(r["rules"], BASE, W(8)), BASE) for r in test]
    picks2 = [pick(minmax_scores(r["rules"], BASE, W(2)), BASE) for r in test]
    eff = {}
    for lab, picks in (("w1=2", picks2), ("w1=8", picks8)):
        eff[lab] = {m: compare([r["rules"][p][m] for r, p in zip(test, picks)], [r["rules"][SBR][m] for r in test])
                    for m in ("weighted_tardiness", "changeover_minutes", "forced_services", "quantity_flow", "late_orders")}
    out["tuned_effects"] = eff

    # RQ1 alternatives to the median RPD: mean RPD and share within 5% of the best
    rq1 = {}
    for x in BASE + ["tournament"]:
        vals = []
        for r, p in zip(test, picks2):
            best = min(r["rules"][y]["weighted_tardiness"] for y in BASE)
            if best > 0:
                v = r["rules"][p if x == "tournament" else x]["weighted_tardiness"]
                vals.append(100 * (v - best) / best)
        vals = np.array(vals)
        rq1[x] = dict(mean_rpd=float(vals.mean()), within5=float(100 * (vals <= 5).mean()), n=len(vals))
    out["rq1_rpd"] = rq1

    # improvement phase
    p = os.path.join(R, "review_improve.json")
    if os.path.exists(p):
        I = {x["seed"]: x for x in json.load(open(p))}
        rows = [r for r in test if r["seed"] in I]
        ig = {m: [I[r["seed"]]["ig"][m] for r in rows] for m in ("weighted_tardiness", "changeover_minutes", "forced_services", "quantity_flow")}
        imp = {}
        for lab, ref in (("vs SBR", [r["rules"][SBR] for r in rows]),
                         ("vs tournament default", [r["rules"][p] for r, p in zip(rows, picks2)]),
                         ("vs tournament w1=8", [r["rules"][p] for r, p in zip(rows, picks8)])):
            imp[lab] = {m: compare(ig[m], [x[m] for x in ref]) for m in ig}
        o7 = [min(r["rules"][x]["weighted_tardiness"] for x in BASE) for r in rows]
        names15 = BASE + ext_names
        o15 = [min(c(r, E)[x]["weighted_tardiness"] for x in names15) for r in rows]
        imp["vs oracle7"] = {"weighted_tardiness": compare(ig["weighted_tardiness"], o7)}
        imp["oracle7 vs SBR"] = {"weighted_tardiness": compare(o7, [r["rules"][SBR]["weighted_tardiness"] for r in rows])}
        imp["oracle15 vs SBR"] = {"weighted_tardiness": compare(o15, [r["rules"][SBR]["weighted_tardiness"] for r in rows])}
        imp["seconds"] = dict(median=float(np.median([I[r["seed"]]["ig_seconds"] for r in rows])),
                              max=float(max(I[r["seed"]]["ig_seconds"] for r in rows)))
        out["improve"] = imp

    json.dump(out, open(os.path.join(R, "review_summary.json"), "w"), indent=1)
    print(json.dumps({k: out[k] for k in ("sbr_selection", "no_urgent_first", "services_vs_last_day")}, indent=1))
