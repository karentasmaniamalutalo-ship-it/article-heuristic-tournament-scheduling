"""CP-SAT optimum or lower bound for minimum total priority-weighted tardiness.

Usage: python cpsat.py [small|medium|retry] [seconds per instance] [workers]

small  -- the 120 small instances of review_experiments.py (exact), to check the model: CP-SAT should
          prove the same optimum as the exhaustive search in exact.py.
medium -- 64 instances with 20 or 30 orders on two or three lines, generated in the same way (full
          eligibility, no maintenance), for which exhaustive search is out of reach.
retry  -- the small instances that the first run did not prove optimal, again with a longer time limit;
          their rows in results/cpsat_small.json are replaced (first_try keeps the earlier result).

The model is the problem solved by exact.py: identical lines, every line empty at t = 0, no
changeover before a line's first order, sequence-dependent changeovers between products, each order
run once without splitting, minimize the sum of w_j * max(0, C_j - d_j). Each line's sequence is a
circuit through a dummy node; an arc i -> j on line k forces S_j >= S_i + p_i + s(i, j). Optional
intervals with no-overlap per line and a cumulative over all lines are redundant constraints that
help the bound. Machines are identical, so order j may only use lines 0..j (symmetry breaking).
Priority weights 4, 2, 1 and 0.5 are doubled to make the objective integral.

Every solution is re-timed from its sequences (each order starting as soon as its line is free and
changed over), and that value is reported as the upper bound. Requires ortools (pip install ortools).
Writes results/cpsat_<set>.json and prints one line per instance as it goes.
"""
from __future__ import annotations

import json
import os
import sys
import time

from generate import generate

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def small_set():
    out, s = [], 4_000_000                      # the same seeds and order as review_experiments.exact()
    for (m, n) in [(2, 6), (2, 8), (3, 6), (3, 8), (2, 10)]:
        for tau in [0.6, 0.9]:
            for R in [0.25, 0.75]:
                for sev in ["low", "high"]:
                    for _ in range(3):
                        s += 1
                        out.append((m, n, tau, R, sev, s))
    return out


def medium_set():
    out, s = [], 5_000_000
    for (m, n) in [(2, 20), (2, 30), (3, 20), (3, 30)]:
        for tau in [0.6, 0.9]:
            for R in [0.25, 0.75]:
                for sev in ["low", "high"]:
                    for _ in range(2):
                        s += 1
                        out.append((m, n, tau, R, sev, s))
    return out


def make(args):
    m, n, tau, R, sev, seed = args
    return generate(m, 0, tau, R, sev, "full", seed, service=None, n=n)


def retime(inst, seqs) -> float:
    """Weighted tardiness of the given line sequences, each order starting as early as possible."""
    total = 0.0
    for seq in seqs:
        t, prod = 0, None
        for j in seq:
            t += inst.s(prod, j.product) + j.p
            prod = j.product
            total += j.w * max(0, t - j.due)
    return total


def solve(inst, seconds=60.0, workers=8, seed=0):
    from ortools.sat.python import cp_model      # imported here so the instance sets load without ortools

    jobs, m, n = inst.jobs, inst.m, len(inst.jobs)
    assert all(inst.eligible(j, l) for j in jobs for l in range(m)), "the model assumes full eligibility"
    s = inst.s
    w2 = [round(2 * j.w) for j in jobs]
    max_in = [max([s(a.product, j.product) for a in jobs] + [0]) for j in jobs]
    H = sum(j.p for j in jobs) + sum(max_in)

    md = cp_model.CpModel()
    S = [md.new_int_var(0, H, f"S{j.id}") for j in jobs]
    T = [md.new_int_var(0, H, f"T{j.id}") for j in jobs]
    for i, j in enumerate(jobs):
        md.add(T[i] >= S[i] + j.p - j.due)
    x = [[md.new_bool_var(f"x{i}_{k}") for k in range(m)] for i in range(n)]
    for i in range(n):
        md.add_exactly_one(x[i])
        for k in range(i + 1, m):               # symmetry breaking for identical lines
            md.add(x[i][k] == 0)

    whole = [md.new_fixed_size_interval_var(S[i], jobs[i].p, f"I{i}") for i in range(n)]
    md.add_cumulative(whole, [1] * n, m)
    for k in range(m):
        opt = [md.new_optional_fixed_size_interval_var(S[i], jobs[i].p, x[i][k], f"I{i}_{k}") for i in range(n)]
        md.add_no_overlap(opt)
        empty = md.new_bool_var(f"empty{k}")
        md.add(sum(x[i][k] for i in range(n)) == 0).only_enforce_if(empty)
        md.add(sum(x[i][k] for i in range(n)) >= 1).only_enforce_if(~empty)
        arcs = [(0, 0, empty)]
        for i in range(n):
            arcs.append((i + 1, i + 1, ~x[i][k]))
            first = md.new_bool_var(f"f{i}_{k}")
            last = md.new_bool_var(f"l{i}_{k}")
            arcs += [(0, i + 1, first), (i + 1, 0, last)]
            for j in range(n):
                if i == j:
                    continue
                y = md.new_bool_var(f"y{i}_{j}_{k}")
                arcs.append((i + 1, j + 1, y))
                md.add(S[j] >= S[i] + jobs[i].p + s(jobs[i].product, jobs[j].product)).only_enforce_if(y)
        md.add_circuit(arcs)
    md.minimize(sum(w2[i] * T[i] for i in range(n)))

    sv = cp_model.CpSolver()
    sv.parameters.max_time_in_seconds = seconds
    sv.parameters.num_workers = workers
    sv.parameters.random_seed = seed
    t0 = time.perf_counter()
    status = sv.solve(md)
    wall = time.perf_counter() - t0
    res = dict(status=sv.status_name(status), seconds=round(wall, 2), lb=sv.best_objective_bound / 2)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        seqs = []
        for k in range(m):
            on = sorted((i for i in range(n) if sv.value(x[i][k])), key=lambda i: sv.value(S[i]))
            seqs.append([jobs[i] for i in on])
        assert sorted(j.id for q in seqs for j in q) == [j.id for j in jobs]
        ub = retime(inst, seqs)
        assert ub <= sv.objective_value / 2 + 1e-9, (ub, sv.objective_value / 2)
        res.update(ub=ub, model_ub=sv.objective_value / 2, seqs=[[j.id for j in q] for q in seqs])
    return res


def retry(seconds, workers):
    path = os.path.join(OUT, "cpsat_small.json")
    rows = json.load(open(path))
    cases = {a[5]: a for a in small_set()}
    for i, r in enumerate(rows):
        if r["status"] == "OPTIMAL":
            continue
        new = {k: r[k] for k in ("m", "n", "tau", "R", "severity", "seed")}
        new.update(time_limit=seconds, workers=workers)
        new.update(solve(make(cases[r["seed"]]), seconds, workers))
        new["first_try"] = {k: v for k, v in r.items() if k != "seqs"}
        if "exhaustive_optimum" in r:
            new["exhaustive_optimum"] = r["exhaustive_optimum"]
            new["agrees"] = new["status"] == "OPTIMAL" and round(new["ub"]) == r["exhaustive_optimum"]
        rows[i] = new
        print(json.dumps({k: v for k, v in new.items() if k not in ("seqs", "first_try")}), flush=True)
        json.dump(rows, open(path, "w"))
    print("done retry;", sum(r["status"] == "OPTIMAL" for r in rows), "of", len(rows), "proved optimal;",
          sum(r.get("agrees", False) for r in rows), "agree with exhaustive search")


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "small"
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    if which == "retry":
        return retry(seconds, workers)
    cases = small_set() if which == "small" else medium_set()
    known = {}
    if which == "small" and os.path.exists(os.path.join(OUT, "review_exact.json")):
        known = {r["seed"]: r["optimum"] for r in json.load(open(os.path.join(OUT, "review_exact.json")))}
    rows = []
    path = os.path.join(OUT, f"cpsat_{which}.json")
    for args in cases:
        m, n, tau, R, sev, seed = args
        r = dict(m=m, n=n, tau=tau, R=R, severity=sev, seed=seed, time_limit=seconds, workers=workers)
        r.update(solve(make(args), seconds, workers))
        if seed in known:
            r["exhaustive_optimum"] = known[seed]
            r["agrees"] = r["status"] == "OPTIMAL" and round(r["ub"]) == known[seed]
        rows.append(r)
        print(json.dumps({k: v for k, v in r.items() if k != "seqs"}), flush=True)
        os.makedirs(OUT, exist_ok=True)
        json.dump(rows, open(path, "w"))
    print("done", which, len(rows), "instances;",
          sum(r["status"] == "OPTIMAL" for r in rows), "proved optimal",
          (f"; agrees with exhaustive search in {sum(r.get('agrees', False) for r in rows)}" if known else ""))


if __name__ == "__main__":
    main()
