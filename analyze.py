"""Summarise the raw results into the numbers reported in the article (prints JSON)."""
from __future__ import annotations

import json
import os
import random
import statistics as st
from collections import Counter, defaultdict

import numpy as np
from scipy import stats

from engine import RULE_NAMES

R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
load = lambda n: json.load(open(os.path.join(R, n)))


def rpd(f, best):
    return 100.0 * (f - best) / best


def boot_median_ci(x, B=5000, seed=1):
    rng = np.random.default_rng(seed)
    x = np.asarray(x)
    meds = np.median(rng.choice(x, size=(B, len(x)), replace=True), axis=1)
    return float(np.percentile(meds, 2.5)), float(np.percentile(meds, 97.5))


def static_summary():
    rows = load("static.json")
    tune = [r for r in rows if r["set"] == "tuning"]
    test = [r for r in rows if r["set"] == "test"]
    mean_score = {k: st.mean(r["rules"][k]["score"] for r in tune) for k in RULE_NAMES}
    sbr = min(RULE_NAMES, key=lambda k: mean_score[k])
    methods = ["Tournament", "Single best rule"] + RULE_NAMES
    crit = {"f1": "weighted_tardiness", "f2": "changeover_minutes", "f3": "quantity_flow"}
    per = defaultdict(lambda: defaultdict(list))
    tardy = defaultdict(list)
    f4 = defaultdict(list)
    best_f1 = defaultdict(int)
    score = defaultdict(list)
    regret_score = []
    for r in test:
        vals = {k: r["rules"][k] for k in RULE_NAMES}
        vals["Tournament"] = r["rules"][r["winner"]]
        vals["Single best rule"] = r["rules"][sbr]
        for c, key in crit.items():
            best = min(r["rules"][k][key] for k in RULE_NAMES)
            for mth in methods:
                if best > 0:
                    per[c][mth].append(rpd(vals[mth][key], best))
            # random rule: expectation over the seven rules
            if best > 0:
                per[c]["Random rule"].append(st.mean(rpd(r["rules"][k][key], best) for k in RULE_NAMES))
        b1 = min(r["rules"][k]["weighted_tardiness"] for k in RULE_NAMES)
        for mth in methods:
            tardy[mth].append(vals[mth]["late_orders"])
            f4[mth].append(vals[mth]["forced_services"])
            score[mth].append(vals[mth]["score"])
            if vals[mth]["weighted_tardiness"] == b1:
                best_f1[mth] += 1
        tardy["Random rule"].append(st.mean(r["rules"][k]["late_orders"] for k in RULE_NAMES))
        f4["Random rule"].append(st.mean(r["rules"][k]["forced_services"] for k in RULE_NAMES))
        score["Random rule"].append(st.mean(r["rules"][k]["score"] for k in RULE_NAMES))
        best_f1["Random rule"] += sum(r["rules"][k]["weighted_tardiness"] == b1 for k in RULE_NAMES) / 7
    N = len(test)
    table = {}
    for mth in methods + ["Random rule"]:
        table[mth] = {c: st.median(per[c][mth]) for c in crit}
        table[mth].update(tardy=st.mean(tardy[mth]), f4=st.mean(f4[mth]), best_f1=100 * best_f1[mth] / N,
                          score=st.mean(score[mth]), n_f1=len(per["f1"][mth]))
    # tests on f1 RPD (instances with best > 0): Friedman over the 7 rules + tournament
    idx = [i for i, r in enumerate(test) if min(r["rules"][k]["weighted_tardiness"] for k in RULE_NAMES) > 0]
    f1 = {m: per["f1"][m] for m in ["Tournament"] + RULE_NAMES}
    fr = stats.friedmanchisquare(*[f1[m] for m in ["Tournament"] + RULE_NAMES])
    # Wilcoxon: tournament vs each rule and vs single best rule on f1 RPD and on the score; Holm
    tests = {}
    for crit_name, series in (("f1", per["f1"]), ("score", score)):
        ps = []
        for m in RULE_NAMES:
            w = stats.wilcoxon(series["Tournament"], series[m], zero_method="wilcox")
            ps.append((m, w.pvalue))
        ps.sort(key=lambda x: x[1])
        k = len(ps)
        holm, running = {}, 0.0
        for i, (m, p) in enumerate(ps):
            running = max(running, min(1.0, (k - i) * p))
            holm[m] = running
        tests[crit_name] = holm
    ci_t = boot_median_ci(per["f1"]["Tournament"])
    ci_s = boot_median_ci(per["f1"]["Single best rule"])
    wins = Counter(r["winner"] for r in test)
    # wins by factor
    by = {}
    for fac in ("tau", "severity", "m", "jobs_per_line", "eligibility", "R"):
        d = defaultdict(Counter)
        for r in test:
            d[r[fac]][r["winner"]] += 1
        by[fac] = {str(k): dict(v) for k, v in d.items()}
    # tournament improvement over single best rule on f1 (paired, per instance, relative)
    impr = []
    for r in test:
        a, b = r["rules"][r["winner"]]["weighted_tardiness"], r["rules"][sbr]["weighted_tardiness"]
        if b > 0:
            impr.append(100 * (b - a) / b)
    # how often the tournament equals the f1-oracle / the score-oracle (by definition always the score min)
    same_as_sbr = sum(r["winner"] == sbr for r in test)
    f1_oracle = sum(r["rules"][r["winner"]]["weighted_tardiness"] == min(r["rules"][k]["weighted_tardiness"] for k in RULE_NAMES) for r in test)
    f1_zero = sum(min(r["rules"][k]["weighted_tardiness"] for k in RULE_NAMES) == 0 for r in test)
    return dict(N=N, tuning=len(tune), single_best_rule=sbr, tuning_mean_score=mean_score, table=table,
                friedman=dict(stat=fr.statistic, p=fr.pvalue, n=len(idx)), holm=tests,
                ci_f1_median=dict(tournament=ci_t, single_best=ci_s), wins=dict(wins), wins_by=by,
                impr_over_sbr=dict(median=st.median(impr), mean=st.mean(impr), n=len(impr),
                                   better=sum(x > 0 for x in impr), worse=sum(x < 0 for x in impr),
                                   equal=sum(x == 0 for x in impr)),
                same_as_sbr=same_as_sbr, f1_oracle_hits=f1_oracle, f1_best_zero=f1_zero)


def timing_summary():
    rows = load("timing.json")
    out = defaultdict(list)
    for r in rows:
        out[(r["m"], r["n"])].append(r["seconds"])
    return {f"m={m},n={n}": dict(median=st.median(v), max=max(v)) for (m, n), v in sorted(out.items())}


def exact_summary():
    rows = load("exact.json")
    from analyze_helpers import sbr_name
    sbr = sbr_name()
    out = {}
    groups = defaultdict(list)
    for r in rows:
        groups[(r["m"], r["n"])].append(r)
    allrows = []
    for (m, n), rs in sorted(groups.items()):
        g = {}
        for label, get in (("Tournament", lambda r: r["winner_wt"]), ("Best rule (f1 oracle)", lambda r: min(r["rules"].values())),
                           ("Single best rule", lambda r: r["rules"][sbr])):
            gaps = [rpd(get(r), r["optimum"]) for r in rs if r["optimum"] > 0]
            opt_hits = sum(get(r) == r["optimum"] for r in rs)
            g[label] = dict(median_gap=st.median(gaps) if gaps else None, mean_gap=st.mean(gaps) if gaps else None,
                            optimal=opt_hits, n=len(rs), n_pos=len(gaps))
        g["exact_seconds_max"] = max(r["exact_seconds"] for r in rs)
        g["opt_zero"] = sum(r["optimum"] == 0 for r in rs)
        out[f"m={m},n={n}"] = g
        allrows += rs
    tot = {}
    for label, get in (("Tournament", lambda r: r["winner_wt"]), ("Best rule (f1 oracle)", lambda r: min(r["rules"].values())),
                       ("Single best rule", lambda r: r["rules"][sbr])):
        gaps = [rpd(get(r), r["optimum"]) for r in allrows if r["optimum"] > 0]
        tot[label] = dict(median_gap=st.median(gaps), optimal=sum(get(r) == r["optimum"] for r in allrows), n=len(allrows))
    out["all"] = tot
    return out


def dynamic_summary():
    rows = load("dynamic.json")
    res = {}
    for pol in ("fit-in", "rebuild"):
        u = [r["urgent"][pol] for r in rows]
        res[f"urgent/{pol}"] = dict(
            wt_increase_pct=st.median(100 * (x["weighted_tardiness"] - r["base"]["weighted_tardiness"]) / r["base"]["weighted_tardiness"]
                                      for x, r in zip(u, rows) if r["base"]["weighted_tardiness"] > 0),
            wt=st.median(x["weighted_tardiness"] for x in u), moved=st.median(x["moved"] for x in u),
            moved_mean=st.mean(x["moved"] for x in u), shift_h=st.median(x["start_shift_h"] for x in u),
            urgent_on_time=sum(x["focus_lateness"] == 0 for x in u), n=len(u),
            urgent_late_median_min=st.median(x["focus_lateness"] for x in u))
    # paired comparison urgent fit-in vs rebuild on total weighted tardiness
    a = [r["urgent"]["fit-in"]["weighted_tardiness"] for r in rows]
    b = [r["urgent"]["rebuild"]["weighted_tardiness"] for r in rows]
    res["urgent/fit-in_better_wt"] = sum(x < y for x, y in zip(a, b))
    res["urgent/rebuild_better_wt"] = sum(x > y for x, y in zip(a, b))
    res["urgent/wilcoxon_wt_p"] = stats.wilcoxon(a, b).pvalue
    for D in ("240", "720", "2880"):
        for pol in ("wait", "fit-in", "rebuild"):
            xs = [(r["breakdown"][D][pol], r) for r in rows if r["breakdown"][D][pol] is not None]
            res[f"breakdown{D}/{pol}"] = dict(
                wt_increase_pct=st.median(100 * (x["weighted_tardiness"] - r["base"]["weighted_tardiness"]) / r["base"]["weighted_tardiness"]
                                          for x, r in xs if r["base"]["weighted_tardiness"] > 0),
                moved=st.median(x["moved"] for x, _ in xs), shift_h=st.median(x["start_shift_h"] for x, _ in xs), n=len(xs))
        w = {pol: [r["breakdown"][D][pol] for r in rows] for pol in ("wait", "fit-in", "rebuild")}
        res[f"breakdown{D}/best_counts"] = Counter(
            min((p for p in ("wait", "fit-in", "rebuild") if w[p][i] is not None), key=lambda p: w[p][i]["weighted_tardiness"])
            for i in range(len(rows)))
    res["n"] = len(rows)
    res["base_wt_median"] = st.median(r["base"]["weighted_tardiness"] for r in rows)
    return res


if __name__ == "__main__":
    s = static_summary()
    json.dump(s["single_best_rule"], open(os.path.join(R, "single_best_rule.json"), "w"))
    out = dict(static=s, timing=timing_summary(), exact=exact_summary(), dynamic=dynamic_summary())
    json.dump(out, open(os.path.join(R, "summary.json"), "w"), indent=1, default=str)
    print(json.dumps(out, indent=1, default=str))
