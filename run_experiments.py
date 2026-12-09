"""Run the experiments reported in the article. Usage: python run_experiments.py [static|timing|exact|dynamic|all]

Writes raw results to results/*.json. All randomness is seeded, so every run reproduces the same numbers.
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
from multiprocessing import Pool

from dynamic import _relay, fit_job, fit_urgent, outcome, rebuild, split
from engine import DAY, RULES, Instance, Job, build, check, evaluate, tournament
from exact import optimum
from generate import CUTOFF, QTY, generate

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
M, JPL, TAU, RR, SEV, ELIG = [2, 4, 8], [10, 20, 30], [0.3, 0.6, 0.9], [0.25, 0.75], ["low", "high"], ["full", "partial"]
CELLS = [(m, j, t, r, s, e) for m in M for j in JPL for t in TAU for r in RR for s in SEV for e in ELIG]


def _static_one(args):
    tag, seed, cell = args
    m, jpl, tau, R, sev, el = cell
    inst = generate(m, jpl, tau, R, sev, el, seed)
    win, res = tournament(inst)
    for r in res:
        check(inst, r.placed)
    return dict(inst.meta, set=tag, winner=win.rule, winner_score=win.score,
                rules={r.rule: dict(r.metrics, score=r.score) for r in res})


def static(per_cell=5, tuning_per_cell=1):
    jobs = []
    for c, cell in enumerate(CELLS):
        jobs += [("test", 1_000_000 + 100 * c + k, cell) for k in range(per_cell)]
        jobs += [("tuning", 2_000_000 + 100 * c + k, cell) for k in range(tuning_per_cell)]
    with Pool(2) as pool:
        rows = pool.map(_static_one, jobs, chunksize=8)
    json.dump(rows, open(os.path.join(OUT, "static.json"), "w"))
    print("static:", len(rows), "instances")


def timing(repeats=5):
    rows = []
    for m in M:
        for jpl in JPL:
            for k in range(repeats):
                inst = generate(m, jpl, 0.6, 0.75, "high", "partial", 3_000_000 + 10 * m + jpl + k)
                t = time.perf_counter()
                tournament(inst)
                rows.append(dict(m=m, n=inst.meta["n"], seconds=time.perf_counter() - t))
    json.dump(rows, open(os.path.join(OUT, "timing.json"), "w"))
    print("timing:", len(rows), "runs")


def _exact_one(args):
    m, n, tau, R, sev, seed = args
    inst = generate(m, 0, tau, R, sev, "full", seed, service=None, n=n)
    win, res = tournament(inst)
    t = time.perf_counter()
    opt = optimum(inst)
    return dict(m=m, n=n, tau=tau, R=R, severity=sev, seed=seed, optimum=opt, exact_seconds=time.perf_counter() - t,
                winner=win.rule, rules={r.rule: r.metrics["weighted_tardiness"] for r in res},
                winner_wt=win.metrics["weighted_tardiness"])


def exact(per_combo=3):
    jobs, s = [], 4_000_000
    for (m, n) in [(2, 6), (2, 8), (3, 6), (3, 8), (2, 10)]:
        for tau in [0.6, 0.9]:
            for R in RR:
                for sev in SEV:
                    for k in range(per_combo):
                        s += 1
                        jobs.append((m, n, tau, R, sev, s))
    with Pool(2) as pool:
        rows = pool.map(_exact_one, jobs, chunksize=1)
    json.dump(rows, open(os.path.join(OUT, "exact.json"), "w"))
    print("exact:", len(rows), "instances")


def _with_job(inst, job):
    return Instance(m=inst.m, setup=inst.setup, cap=inst.cap, jobs=inst.jobs + [job], service=inst.service,
                    name=inst.name, meta=inst.meta)


def _dynamic_one(args):
    tau, sev, el, seed = args
    rng = random.Random(seed + 7)
    base = generate(4, 20, tau, 0.75, sev, el, seed, service=None)
    by_id = {j.id: j for j in base.jobs}
    win, _ = tournament(base)
    plan = dict(win.placed)
    t_e = DAY + 720                                       # day 2 of the week, mid-day
    out = dict(tau=tau, severity=sev, eligibility=el, seed=seed, base=evaluate(base, plan))

    # urgent order
    q = rng.randint(*QTY)
    due_day = t_e // DAY + 1
    urgent = Job(id=len(base.jobs), product=rng.randrange(len(base.setup)), qty=q, p=q, due_day=due_day,
                 due=due_day * DAY + CUTOFF, priority="urgent")
    inst_u = _with_job(base, urgent)
    by_u = {j.id: j for j in inst_u.jobs}
    fit = fit_urgent(inst_u, plan, urgent, t_e, by_u)
    reb, _ = rebuild(inst_u, plan, t_e, by_u, extra=[urgent])
    out["urgent"] = {"fit-in": outcome(inst_u, plan, fit, by_u, t_e, focus=urgent),
                     "rebuild": outcome(inst_u, plan, reb, by_u, t_e, focus=urgent)}

    # breakdown on a line that is running at t_e
    parts = split(plan, t_e)
    running_lines = [l for l, (d, r, qd) in parts.items() if r is not None]
    b = rng.choice(running_lines)
    out["broken_line"] = b
    out["breakdown"] = {}
    for D in (240, 720, 2880):
        done, r, queued = parts[b]
        rj = by_id[r[3]]
        paused_end = r[2] + D
        # (A) wait for the repair: the paused job and the line's queue resume after it
        wait = dict(plan)
        wait[rj.id] = (b, r[0], r[1], paused_end)
        wait.update(_relay(base, b, [x[3] for x in queued], paused_end, rj.product, by_id, plan))
        # (B) fit-in reallocation of the line's unstarted jobs onto lines still up
        realloc = {k: v for k, v in plan.items() if k not in {x[3] for x in queued}}
        realloc[rj.id] = (b, r[0], r[1], paused_end)
        left = []
        moving = sorted((by_id[x[3]] for x in queued), key=lambda j: (j.priority != "urgent", j.due_day, j.id))
        for j in moving:
            if not any(j.product in base.cap[l] for l in range(base.m) if l != b):
                left.append(j.id)
                continue
            fitter = fit_urgent if j.priority == "urgent" else fit_job
            realloc = fitter(base, realloc, j, t_e, by_id, offline={b})
        if left:
            realloc.update(_relay(base, b, left, paused_end, rj.product, by_id, {}))
        # (C) full rebuild with the line offline; the paused job's remaining work goes anywhere capable
        remaining = Job(id=rj.id, product=rj.product, qty=rj.qty, p=r[2] - t_e, due_day=rj.due_day, due=rj.due,
                        priority=rj.priority)
        if any(rj.product in base.cap[l] for l in range(base.m) if l != b) and \
                all(any(by_id[x[3]].product in base.cap[l] for l in range(base.m) if l != b) for x in queued):
            reb_b, _ = rebuild(base, plan, t_e, by_id, extra=[remaining], offline={b}, drop={rj.id})
            reb_out = outcome(base, plan, reb_b, by_id, t_e)
        else:
            reb_out = None
        out["breakdown"][D] = {"wait": outcome(base, plan, wait, by_id, t_e),
                               "fit-in": outcome(base, plan, realloc, by_id, t_e),
                               "rebuild": reb_out}
    return out


def dynamic(per_cell=5):
    jobs, s = [], 5_000_000
    for tau in [0.3, 0.6]:
        for sev in SEV:
            for el in ELIG:
                for k in range(per_cell):
                    s += 1
                    jobs.append((tau, sev, el, s))
    with Pool(2) as pool:
        rows = pool.map(_dynamic_one, jobs, chunksize=1)
    json.dump(rows, open(os.path.join(OUT, "dynamic.json"), "w"))
    print("dynamic:", len(rows), "instances")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    for name, fn in [("static", static), ("timing", timing), ("exact", exact), ("dynamic", dynamic)]:
        if what in (name, "all"):
            t = time.time()
            fn()
            print(f"  {name} took {time.time() - t:.0f} s")


def _ties_one(args):
    seed, cell = args
    m, jpl, tau, R, sev, el = cell
    inst = generate(m, jpl, tau, R, sev, el, seed)
    win, _ = tournament(inst)
    rng = random.Random(seed + 13)
    perm = list(range(len(inst.jobs)))
    rng.shuffle(perm)                       # new identifiers: only tie-breaking changes
    jobs2 = [Job(id=perm[j.id], product=j.product, qty=j.qty, p=j.p, due_day=j.due_day, due=j.due, priority=j.priority)
             for j in inst.jobs]
    inst2 = Instance(m=inst.m, setup=inst.setup, cap=inst.cap, jobs=jobs2, service=inst.service, meta=inst.meta)
    win2, res2 = tournament(inst2)
    return dict(winner=win.rule, winner2=win2.rule, wt=win.metrics["weighted_tardiness"], wt2=win2.metrics["weighted_tardiness"],
                co=win.metrics["changeover_minutes"], co2=win2.metrics["changeover_minutes"])


def ties(per_cell=5):
    jobs = [(1_000_000 + 100 * c + k, cell) for c, cell in enumerate(CELLS) for k in range(per_cell)]
    with Pool(2) as pool:
        rows = pool.map(_ties_one, jobs, chunksize=8)
    json.dump(rows, open(os.path.join(OUT, "ties.json"), "w"))
    print("ties:", len(rows), "instances")


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "ties":
    ties()
