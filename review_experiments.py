"""Experiments added in response to review. Usage: python review_experiments.py [static|exact|medium|improve|dynamic|moser|all]

static   -- every static instance (test and tuning): the seven rules again (with the number of lines still
            working on the last day of the week), the seven rules without urgent-first precedence, ATCS with
            k1, k2 set from instance statistics (Lee and Pinedo, 1997), and a 3 x 3 grid of ATCS settings.
exact    -- the 120 small instances: the same extra rules and the improvement phase, against the optimum.
medium   -- the 64 instances with 20 or 30 orders of cpsat.py: the same methods, to compare with CP-SAT.
improve  -- the 1080 test instances: the improvement phase seeded by the tournament's schedule.
dynamic  -- the 40 disruption scenarios: repair times on a grid (break-even of waiting vs. rebuilding),
            match-up rescheduling, and four urgent orders at once.
moser    -- the real-life instances: adaptive ATCS and the ATCS grid.

Writes results/review_*.json. All randomness is seeded.
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
from multiprocessing import Pool

from dynamic import _relay, fit_job, fit_urgent, outcome, rebuild, split
from engine import DAY, RULES, Instance, Job, build, evaluate, tournament
from exact import optimum
from generate import CUTOFF, QTY, generate
from improve import adaptive_atcs, atcs_grid, iterated_greedy, lay_out
from run_experiments import CELLS

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
WEEK_LAST_DAY = 6 * DAY


def lines_on_last_day(res, m):
    """Lines that start work at or after the opening of the week's last day (no idle time left for a service)."""
    return sum(1 for l in range(m) if any(ss >= WEEK_LAST_DAY for (ll, ss, s, e) in res.placed.values() if ll == l))


def _metrics(r, m=None):
    out = dict(r.metrics)
    if m is not None:
        out["lines_last_day"] = lines_on_last_day(r, m)
    return out


# ----------------------------------------------------------------------------- static
def _static_one(args):
    tag, seed, cell = args
    m, jpl, tau, R, sev, el = cell
    inst = generate(m, jpl, tau, R, sev, el, seed)
    base = {name: _metrics(build(inst, name, rule), m) for name, rule in RULES}
    nourg = {name: _metrics(build(inst, name, rule, urgent_turn={})) for name, rule in RULES}
    name, rule, (k1, k2, stats) = adaptive_atcs(inst)
    extra = {"ATCS (Lee-Pinedo)": _metrics(build(inst, name, rule), m)}
    for gname, grule in atcs_grid():
        extra[gname] = _metrics(build(inst, gname, grule), m)
    refs = dict(n=len(inst.jobs), m=m, sum_w=sum(j.w for j in inst.jobs), pbar=sum(j.p for j in inst.jobs) / len(inst.jobs),
                sbar=inst.avg_setup, sum_q=sum(j.qty for j in inst.jobs), c_hat=inst.meta["c_hat"])
    return dict(inst.meta, set=tag, rules=base, no_urgent_first=nourg, extra=extra, lp=dict(k1=k1, k2=k2, **stats), refs=refs)


def static():
    jobs = []
    for c, cell in enumerate(CELLS):
        jobs += [("test", 1_000_000 + 100 * c + k, cell) for k in range(5)]
        jobs += [("tuning", 2_000_000 + 100 * c + k, cell) for k in range(1)]
    with Pool(2) as pool:
        rows = pool.map(_static_one, jobs, chunksize=8)
    json.dump(rows, open(os.path.join(OUT, "review_static.json"), "w"))
    print("static:", len(rows))


# ----------------------------------------------------------------------------- exact
def _exact_one(args):
    m, n, tau, R, sev, seed = args
    inst = generate(m, 0, tau, R, sev, "full", seed, service=None, n=n)
    win, res = tournament(inst)
    name, rule, (k1, k2, _) = adaptive_atcs(inst)
    extra = {"ATCS (Lee-Pinedo)": build(inst, name, rule).metrics["weighted_tardiness"]}
    for gname, grule in atcs_grid():
        extra[gname] = build(inst, gname, grule).metrics["weighted_tardiness"]
    t = time.perf_counter()
    seqs, key, start = iterated_greedy(inst, win.placed, iterations=300, seed=seed)
    ig = lay_out(inst, seqs)
    dt = time.perf_counter() - t
    assert round(key[0]) == ig.metrics["weighted_tardiness"]
    return dict(m=m, n=n, tau=tau, R=R, severity=sev, seed=seed, optimum=optimum(inst), winner=win.rule,
                winner_wt=win.metrics["weighted_tardiness"], rules={r.rule: r.metrics["weighted_tardiness"] for r in res},
                extra=extra, ig_wt=ig.metrics["weighted_tardiness"], ig_seconds=dt, lp=(k1, k2))


def _medium_one(args):
    m, n, tau, R, sev, seed = args
    inst = generate(m, 0, tau, R, sev, "full", seed, service=None, n=n)
    win, res = tournament(inst)
    name, rule, (k1, k2, _) = adaptive_atcs(inst)
    extra = {"ATCS (Lee-Pinedo)": build(inst, name, rule).metrics["weighted_tardiness"]}
    for gname, grule in atcs_grid():
        extra[gname] = build(inst, gname, grule).metrics["weighted_tardiness"]
    t = time.perf_counter()
    seqs, key, start = iterated_greedy(inst, win.placed, iterations=300, seed=seed)
    ig = lay_out(inst, seqs)
    dt = time.perf_counter() - t
    assert round(key[0]) == ig.metrics["weighted_tardiness"]
    return dict(m=m, n=n, tau=tau, R=R, severity=sev, seed=seed, winner=win.rule,
                winner_wt=win.metrics["weighted_tardiness"], rules={r.rule: r.metrics["weighted_tardiness"] for r in res},
                extra=extra, ig_wt=ig.metrics["weighted_tardiness"], ig_seconds=dt, lp=(k1, k2))


def medium():
    """The 64 instances with 20 or 30 orders of cpsat.py: the same methods as exact(), without an optimum."""
    from cpsat import medium_set
    with Pool(2) as pool:
        rows = pool.map(_medium_one, medium_set(), chunksize=1)
    json.dump(rows, open(os.path.join(OUT, "review_medium.json"), "w"))
    print("medium:", len(rows))


def exact():
    jobs, s = [], 4_000_000
    for (m, n) in [(2, 6), (2, 8), (3, 6), (3, 8), (2, 10)]:
        for tau in [0.6, 0.9]:
            for R in [0.25, 0.75]:
                for sev in ["low", "high"]:
                    for k in range(3):
                        s += 1
                        jobs.append((m, n, tau, R, sev, s))
    with Pool(2) as pool:
        rows = pool.map(_exact_one, jobs, chunksize=1)
    json.dump(rows, open(os.path.join(OUT, "review_exact.json"), "w"))
    print("exact:", len(rows))


# ----------------------------------------------------------------------------- improvement phase
def _improve_one(args):
    seed, cell = args
    m, jpl, tau, R, sev, el = cell
    inst = generate(m, jpl, tau, R, sev, el, seed)
    win, res = tournament(inst)
    t = time.perf_counter()
    seqs, key, start = iterated_greedy(inst, win.placed, iterations=300, seed=seed)
    ig = lay_out(inst, seqs)
    dt = time.perf_counter() - t
    assert round(key[0]) == ig.metrics["weighted_tardiness"], (key, ig.metrics)
    return dict(inst.meta, winner=win.rule, seed_metrics=win.metrics, ig=_metrics(ig, m), ig_seconds=dt)


def improve():
    jobs = [(1_000_000 + 100 * c + k, cell) for c, cell in enumerate(CELLS) for k in range(5)]
    with Pool(2) as pool:
        rows = pool.map(_improve_one, jobs, chunksize=4)
    json.dump(rows, open(os.path.join(OUT, "review_improve.json"), "w"))
    print("improve:", len(rows))


# ----------------------------------------------------------------------------- dynamic
def _with_jobs(inst, jobs):
    return Instance(m=inst.m, setup=inst.setup, cap=inst.cap, jobs=inst.jobs + list(jobs), service=inst.service,
                    name=inst.name, meta=inst.meta)


def match_up_breakdown(base, plan, b, t_e, D, parts, by_id):
    """Match-up: the broken line's jobs planned to start during the repair are fitted onto lines still up;
    its later jobs stay on it and resume, in their planned order, after the paused job (never earlier)."""
    done, r, queued = parts[b]
    rj = by_id[r[3]]
    paused_end = r[2] + D
    back = t_e + D
    window = [x for x in queued if x[0] < back]
    later = [x[3] for x in queued if x[0] >= back]
    new = {k: v for k, v in plan.items() if k not in {x[3] for x in queued}}
    new[rj.id] = (b, r[0], r[1], paused_end)
    stay = []
    for j in sorted((by_id[x[3]] for x in window), key=lambda j: (j.priority != "urgent", j.due_day, j.id)):
        if not any(j.product in base.cap[l] for l in range(base.m) if l != b):
            stay.append(j.id)
            continue
        new = (fit_urgent if j.priority == "urgent" else fit_job)(base, new, j, t_e, by_id, offline={b})
    new.update(_relay(base, b, stay + later, paused_end, rj.product, by_id, plan))
    return new


def match_up_urgent(inst, plan, urgent_jobs, t_e, by_id, window=DAY):
    """Match-up: the work planned to start within `window` of the event, plus the urgent orders, is
    re-planned by the tournament; every later job keeps its line and order and resumes after it."""
    parts = split(plan, t_e)
    horizon = t_e + window
    in_window = [x[3] for l, (d, r, q) in parts.items() for x in q if x[0] < horizon]
    turn = {j.id: (1, j.due_day, j.id) for j in urgent_jobs}
    jobs = [by_id[j] for j in in_window] + list(urgent_jobs)
    fixed = {k: v for k, v in plan.items() if v[1] <= t_e}
    from engine import Line
    states = {}
    for l in range(inst.m):
        d, r, q = parts.get(l, ([], None, []))
        states[l] = Line(l, r[2], by_id[r[3]].product) if r else Line(l, t_e, by_id[d[-1][3]].product if d else None)
    win, _ = tournament(inst, jobs=jobs, states=states, urgent_turn=turn, now=t_e, fixed=fixed,
                        active={k: v for k, v in plan.items()})
    new = dict(win.placed)
    for l in range(inst.m):
        d, r, q = parts.get(l, ([], None, []))
        later = [x[3] for x in q if x[0] >= horizon]
        if not later:
            continue
        mine = [v for k, v in new.items() if v[0] == l]
        ready = max([v[3] for v in mine], default=t_e)
        prev = None
        if mine:
            last = max(((v[3], k) for k, v in new.items() if v[0] == l))
            prev = by_id[last[1]].product
        new.update(_relay(inst, l, later, ready, prev, by_id, plan))
    return new


def _dynamic_one(args):
    tau, sev, el, seed = args
    rng = random.Random(seed + 7)
    base = generate(4, 20, tau, 0.75, sev, el, seed, service=None)
    by_id = {j.id: j for j in base.jobs}
    win, _ = tournament(base)
    plan = dict(win.placed)
    t_e = DAY + 720
    out = dict(tau=tau, severity=sev, eligibility=el, seed=seed, base=evaluate(base, plan))

    # the single urgent order of the original study (same random draw), now also with match-up
    q = rng.randint(*QTY)
    due_day = t_e // DAY + 1
    urgent = Job(id=len(base.jobs), product=rng.randrange(len(base.setup)), qty=q, p=q, due_day=due_day,
                 due=due_day * DAY + CUTOFF, priority="urgent")
    inst_u = _with_jobs(base, [urgent])
    by_u = {j.id: j for j in inst_u.jobs}
    mu = match_up_urgent(inst_u, plan, [urgent], t_e, by_u)
    out["urgent1_matchup"] = outcome(inst_u, plan, mu, by_u, t_e, focus=urgent)

    # the breakdown of the original study, with the repair time on a grid
    parts = split(plan, t_e)
    running_lines = [l for l, (d, r, qd) in parts.items() if r is not None]
    b = rng.choice(running_lines)
    done, r, queued = parts[b]
    rj = by_id[r[3]]
    remaining = Job(id=rj.id, product=rj.product, qty=rj.qty, p=r[2] - t_e, due_day=rj.due_day, due=rj.due,
                    priority=rj.priority)
    can_move = any(rj.product in base.cap[l] for l in range(base.m) if l != b) and \
        all(any(by_id[x[3]].product in base.cap[l] for l in range(base.m) if l != b) for x in queued)
    reb = None
    if can_move:
        reb_b, _ = rebuild(base, plan, t_e, by_id, extra=[remaining], offline={b}, drop={rj.id})
        reb = outcome(base, plan, reb_b, by_id, t_e)
    out["broken_line"], out["rebuild"], out["grid"] = b, reb, {}
    for hours in (2, 4, 6, 8, 10, 12, 16, 20, 24, 30, 36, 42, 48, 60, 72):
        D = hours * 60
        wait = dict(plan)
        wait[rj.id] = (b, r[0], r[1], r[2] + D)
        wait.update(_relay(base, b, [x[3] for x in queued], r[2] + D, rj.product, by_id, plan))
        entry = {"wait": outcome(base, plan, wait, by_id, t_e)}
        if hours in (4, 12, 48):
            entry["match-up"] = outcome(base, plan, match_up_breakdown(base, plan, b, t_e, D, parts, by_id), by_id, t_e)
        out["grid"][hours] = entry

    # eight urgent orders at once (a stress test): fit-in (right-shift insertion), match-up, full rebuild
    rng2 = random.Random(seed + 11)
    urg = []
    for k in range(8):
        qk = rng2.randint(240, 480)
        urg.append(Job(id=len(base.jobs) + k, product=rng2.randrange(len(base.setup)), qty=qk, p=qk, due_day=due_day,
                       due=due_day * DAY + CUTOFF, priority="urgent"))
    inst8 = _with_jobs(base, urg)
    by8 = {j.id: j for j in inst8.jobs}
    fit = dict(plan)
    for j in urg:
        fit = fit_urgent(inst8, fit, j, t_e, by8)
    reb8, _ = rebuild(inst8, plan, t_e, by8, extra=urg)
    mu8 = match_up_urgent(inst8, plan, urg, t_e, by8)
    def late_urgent(p):
        return dict(late=sum(p[j.id][3] > j.due for j in urg), lateness_h=sum(max(0, p[j.id][3] - j.due) for j in urg) / 60)
    out["urgent8"] = {}
    for name, p in (("fit-in", fit), ("match-up", mu8), ("rebuild", reb8)):
        o = outcome(inst8, plan, p, by8, t_e)
        o.update(late_urgent(p))
        out["urgent8"][name] = o
    return out


def dynamic():
    jobs, s = [], 5_000_000
    for tau in [0.3, 0.6]:
        for sev in ["low", "high"]:
            for el in ["full", "partial"]:
                for k in range(5):
                    s += 1
                    jobs.append((tau, sev, el, s))
    with Pool(2) as pool:
        rows = pool.map(_dynamic_one, jobs, chunksize=1)
    json.dump(rows, open(os.path.join(OUT, "review_dynamic.json"), "w"))
    print("dynamic:", len(rows))


# ----------------------------------------------------------------------------- real-life instances
def _moser_one(path):
    from moser import initial_states, objective, read
    inst = read(path)
    out = dict(instance=inst.name, n=inst.meta["n"], m=inst.m)
    name, rule, (k1, k2, stats) = adaptive_atcs(inst)
    rules = [("ATCS (Lee-Pinedo)", rule)] + atcs_grid()
    out["lp"] = dict(k1=k1, k2=k2, **{k: v for k, v in stats.items()})
    res = {}
    t = time.perf_counter()
    for rname, rr in rules:
        r = build(inst, rname, rr, states=initial_states(inst))
        tard, cmax = objective(inst, r.placed)
        res[rname] = dict(total_tardiness=tard, makespan=cmax, changeover=r.metrics["changeover_minutes"])
    out["rules"], out["seconds"] = res, time.perf_counter() - t
    return out


def moser(folder="real-life"):
    import glob
    files = sorted(glob.glob(os.path.join(folder, "*.inst")), key=os.path.getsize, reverse=True)
    with Pool(2) as pool:
        rows = pool.map(_moser_one, files, chunksize=1)
    json.dump(rows, open(os.path.join(OUT, "review_moser.json"), "w"), indent=1)
    print("moser:", len(rows))


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    for name, fn in [("static", static), ("exact", exact), ("medium", medium), ("improve", improve), ("dynamic", dynamic), ("moser", moser)]:
        if what in (name, "all"):
            t = time.time()
            if name == "moser" and len(sys.argv) > 2:
                fn(sys.argv[2])                  # folder with the real-life .inst files
            else:
                fn()
            print(f"  {name} took {time.time() - t:.0f} s", flush=True)
