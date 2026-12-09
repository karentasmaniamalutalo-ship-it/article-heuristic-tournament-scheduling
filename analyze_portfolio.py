"""Portfolio and trade-off analysis of the tournament on the 1080 test instances (RQ6).

Uses only the stored candidate metrics in results/static.json; nothing is re-run.

1. Conflict between criteria: within each instance, Kendall's tau between the seven
   candidates' weighted tardiness and changeover time, and whether any one candidate is best
   on every criterion at once.
2. Pareto structure: how many of the seven candidates are non-dominated, how often the single
   best rule's schedule is dominated by another candidate, and, when the tournament departs
   from that rule, how often its choice dominates the rule's schedule outright, and how much
   weighted lateness it accepted per minute of changeover saved.
3. The deciding criterion: which explanation the system's explain_choice() logic gives
   (a named criterion, "the balance of all factors", or a near tie), and how often the winner
   gives something up against the runner-up.
4. Each rule's contribution: the tournament re-scored without that rule (re-normalised over
   the remaining six). A changed choice when the removed rule was not the winner is a rank
   reversal caused by the relative normalisation.
5. Smaller portfolios: for every subset of rules, how often its tournament makes the same
   choice as the full portfolio, and its total weighted tardiness and changeover time.
6. A logistic model of when the tournament departs from the single best rule, on the design
   factors of the instances (odds ratios with Wald 95% confidence intervals).

Writes results/portfolio.json.
"""
import itertools
import json
import math
import os

import numpy as np
from scipy.stats import kendalltau, norm

from engine import RULE_NAMES

R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
FACTORS = (("tardiness", "weighted_tardiness"), ("changeover", "changeover_minutes"),
           ("throughput", "quantity_flow"), ("maintenance", "forced_services"),
           ("stability", "moved_from_active"))
DEFAULT = {"tardiness": 2.0, "changeover": 1.0, "throughput": 1.0, "maintenance": 1.0, "stability": 1.0}
CRITERIA = [m for _, m in FACTORS[:4]]            # stability is constant (no active plan) in static runs


def score(r, rules, weights=DEFAULT):
    """Scores and per-factor points of the candidates in `rules`, as the system computes them
    (normalised over these candidates only, each factor's points rounded to 0.1)."""
    active = [(k, m) for k, m in FACTORS if weights.get(k, 0) > 0]
    W = sum(weights[k] for k, _ in active)
    spans = {}
    for k, m in active:
        v = [float(r["rules"][x].get(m) or 0) for x in rules]
        spans[k] = (min(v), max(v) - min(v))
    out = {}
    for x in rules:
        pts = {}
        for k, m in active:
            lo, sp = spans[k]
            share = 0.0 if sp <= 0 else (float(r["rules"][x].get(m) or 0) - lo) / sp
            pts[k] = round(100 * weights[k] * share / W, 1)
        out[x] = (round(sum(pts.values()), 1), pts, {k: spans[k][1] > 0 for k, _ in active})
    return out


def winner(r, rules, weights=DEFAULT):
    s = score(r, rules, weights)
    best = None
    for x in rules:                                # first of equal scores wins, in rule order
        if best is None or s[x][0] < s[best][0]:
            best = x
    return best


def explanation(r):
    """The kind of sentence the system's explain_choice() writes for this instance."""
    s = score(r, RULE_NAMES)
    ranked = sorted(RULE_NAMES, key=lambda x: s[x][0])            # stable: rule order breaks ties
    w, ru = ranked[0], ranked[1]
    spread = s[ru][0] - s[w][0]
    if spread < 1.0:
        return ("near tie, free choice" if s[ranked[-1]][0] - s[w][0] < 5.0 else "near tie"), None, False
    gaps = sorted(((s[ru][1][k] - s[w][1][k], k) for k in s[w][1] if s[ru][2][k]), reverse=True)
    if not gaps or gaps[0][0] <= 0:
        return "balance of all factors", None, False
    gives_up = any(s[w][1][k] > s[ru][1][k] for k in s[w][1] if s[ru][2][k])
    return "named", gaps[0][1], gives_up


def dominates(a, b):
    return all(x <= y for x, y in zip(a, b)) and any(x < y for x, y in zip(a, b))


def vec(r, x):
    return [float(r["rules"][x][m]) for m in CRITERIA]


def logistic(X, y, names):
    """Maximum-likelihood logistic regression (Newton-Raphson), Wald 95% intervals."""
    X = np.column_stack([np.ones(len(X)), X])
    b = np.zeros(X.shape[1])
    for _ in range(50):
        p = 1 / (1 + np.exp(-X @ b))
        H = X.T @ (X * (p * (1 - p))[:, None])
        step = np.linalg.solve(H, X.T @ (y - p))
        b += step
        if np.max(np.abs(step)) < 1e-10:
            break
    se = np.sqrt(np.diag(np.linalg.inv(H)))
    z = b / se
    return [dict(term=n, odds_ratio=float(math.exp(bi)), ci_low=float(math.exp(bi - 1.96 * s)),
                 ci_high=float(math.exp(bi + 1.96 * s)), p=float(2 * norm.sf(abs(zi))))
            for n, bi, s, zi in zip(["intercept"] + names, b, se, z)]


if __name__ == "__main__":
    rows = [r for r in json.load(open(os.path.join(R, "static.json"))) if r["set"] == "test"]
    sbr = json.load(open(os.path.join(R, "single_best_rule.json")))
    N = len(rows)
    assert all(winner(r, RULE_NAMES) == r["winner"] for r in rows), "re-scoring must reproduce the stored winners"
    res = dict(N=N, single_best_rule=sbr)

    # 1. conflict
    taus = []
    for r in rows:
        a = [r["rules"][x]["weighted_tardiness"] for x in RULE_NAMES]
        b = [r["rules"][x]["changeover_minutes"] for x in RULE_NAMES]
        if len(set(a)) > 1 and len(set(b)) > 1:
            taus.append(kendalltau(a, b).statistic)
    no_ideal = 0
    for r in rows:
        best_sets = []
        for m in CRITERIA:
            v = {x: r["rules"][x][m] for x in RULE_NAMES}
            if len(set(v.values())) > 1:
                best_sets.append({x for x in RULE_NAMES if v[x] == min(v.values())})
        no_ideal += bool(best_sets) and not set.intersection(*best_sets)
    res["conflict"] = dict(instances_with_tau=len(taus), median_tau_wt_co=float(np.median(taus)),
                           q1=float(np.percentile(taus, 25)), q3=float(np.percentile(taus, 75)),
                           share_negative=float(np.mean(np.array(taus) < 0)),
                           no_candidate_best_on_all=int(no_ideal))

    # 2. Pareto structure
    nd_counts, sbr_dominated, tour_dominated, dep, dep_dominating, sbr_dominated_kept = [], 0, 0, 0, 0, 0
    for r in rows:
        vs = {x: vec(r, x) for x in RULE_NAMES}
        nd = [x for x in RULE_NAMES if not any(dominates(vs[y], vs[x]) for y in RULE_NAMES if y != x)]
        nd_counts.append(len({tuple(vs[x]) for x in nd}))           # distinct non-dominated schedules
        dom = any(dominates(vs[y], vs[sbr]) for y in RULE_NAMES if y != sbr)
        sbr_dominated += dom
        sbr_dominated_kept += dom and r["winner"] == sbr
        tour_dominated += any(dominates(vs[y], vs[r["winner"]]) for y in RULE_NAMES if y != r["winner"])
        if r["winner"] != sbr:
            dep += 1
            dep_dominating += dominates(vs[r["winner"]], vs[sbr])
    res["pareto"] = dict(median_nondominated=float(np.median(nd_counts)),
                         share_two_or_more=float(np.mean(np.array(nd_counts) >= 2)),
                         distribution={str(k): int(v) for k, v in zip(*np.unique(nd_counts, return_counts=True))},
                         sbr_dominated=int(sbr_dominated), sbr_dominated_but_chosen=int(sbr_dominated_kept),
                         tournament_dominated=int(tour_dominated),
                         departures=int(dep), departures_dominating_sbr=int(dep_dominating))

    # 2b. the exchange the tournament made when it departed from the single best rule:
    # priority-weighted minutes of lateness added per minute of changeover saved
    ratios, saved = [], 0
    for r in rows:
        if r["winner"] == sbr:
            continue
        dco = r["rules"][sbr]["changeover_minutes"] - r["rules"][r["winner"]]["changeover_minutes"]
        dwt = r["rules"][r["winner"]]["weighted_tardiness"] - r["rules"][sbr]["weighted_tardiness"]
        if dco > 0:
            saved += 1
            ratios.append(dwt / dco)
    res["exchange"] = dict(departures_saving_changeover=saved, median=float(np.median(ratios)),
                           q1=float(np.percentile(ratios, 25)), q3=float(np.percentile(ratios, 75)))

    # 3. deciding criterion
    kinds, named, gives = {}, {}, 0
    for r in rows:
        kind, factor, gave = explanation(r)
        kinds[kind] = kinds.get(kind, 0) + 1
        if factor:
            named[factor] = named.get(factor, 0) + 1
            gives += gave
    res["explanation"] = dict(kinds=kinds, named_factor=named, named_and_gives_something_up=int(gives))

    # 4. leave one rule out
    full = [r["winner"] for r in rows]
    tot = lambda ws, m: sum(r["rules"][w][m] for r, w in zip(rows, ws))
    base = {m: tot(full, m) for m in CRITERIA}
    loo = []
    for x in RULE_NAMES:
        sub = [y for y in RULE_NAMES if y != x]
        ws = [winner(r, sub) for r in rows]
        changed = sum(a != b for a, b in zip(ws, full))
        was_winner = sum(f == x for f in full)
        reversal = sum(a != b and f != x for a, b, f in zip(ws, full, full))
        loo.append(dict(rule=x, won=was_winner, choice_changed=changed, rank_reversals=reversal,
                        **{f"{m}_change_pct": 100 * (tot(ws, m) - base[m]) / base[m] if base[m] else 0.0 for m in CRITERIA}))
    res["leave_one_out"] = loo

    # 5. smaller portfolios
    best_by_size = {}
    for k in range(1, len(RULE_NAMES) + 1):
        cands = []
        for sub in itertools.combinations(RULE_NAMES, k):
            ws = [winner(r, list(sub)) for r in rows]
            cands.append(dict(rules=list(sub), same_choice=sum(a == b for a, b in zip(ws, full)),
                              wt_change_pct=100 * (tot(ws, "weighted_tardiness") - base["weighted_tardiness"]) / base["weighted_tardiness"],
                              co_change_pct=100 * (tot(ws, "changeover_minutes") - base["changeover_minutes"]) / base["changeover_minutes"],
                              forced_change_pct=100 * (tot(ws, "forced_services") - base["forced_services"]) / base["forced_services"]))
        best_by_size[str(k)] = max(cands, key=lambda c: c["same_choice"])
    res["smallest_portfolios"] = best_by_size
    winners_only = [x for x in RULE_NAMES if any(f == x for f in full)]
    ws = [winner(r, winners_only) for r in rows]
    res["winning_rules_only"] = dict(rules=winners_only, same_choice=sum(a == b for a, b in zip(ws, full)),
                                     wt_change_pct=100 * (tot(ws, "weighted_tardiness") - base["weighted_tardiness"]) / base["weighted_tardiness"],
                                     co_change_pct=100 * (tot(ws, "changeover_minutes") - base["changeover_minutes"]) / base["changeover_minutes"],
                                     flow_change_pct=100 * (tot(ws, "quantity_flow") - base["quantity_flow"]) / base["quantity_flow"],
                                     forced_change_pct=100 * (tot(ws, "forced_services") - base["forced_services"]) / base["forced_services"])

    # 6. logistic model of departures from the single best rule
    y = np.array([r["winner"] != sbr for r in rows], float)
    def lv(v, levels):
        return (levels.index(v) - (len(levels) - 1) / 2) / ((len(levels) - 1) / 2) if len(levels) > 1 else 0.0
    X = np.array([[lv(r["m"], [2, 4, 8]), lv(r["jobs_per_line"], [10, 20, 30]), lv(r["tau"], [0.3, 0.6, 0.9]),
                   float(r["R"] == 0.75), float(r["severity"] == "high"), float(r["eligibility"] == "partial")]
                  for r in rows])
    names = ["lines (2 to 8)", "orders per line (10 to 30)", "tardiness factor (0.3 to 0.9)",
             "due-date range R=0.75", "high setup severity", "partial eligibility"]
    res["departure_model"] = dict(note="ordinal factors coded -1, 0, 1 from lowest to highest level, so their odds ratios "
                                       "are per one-level step; binary factors coded 0/1",
                                  departures=int(y.sum()), terms=logistic(X, y, names))
    print(json.dumps(res, indent=1))
    json.dump(res, open(os.path.join(R, "portfolio.json"), "w"), indent=1)
