"""Public benchmarks of NP-hard problems that the article's problem generalises.

Usage: python benchmarks.py cicirello <folder with wt_sds_*.instance> [iterations]
       python benchmarks.py ipsdsdd <folder with the IP-SDS-DD instance files> [iterations]

cicirello -- Cicirello's 120 single-machine instances with sequence-dependent setups (1|s_ij|sum wjTj),
             against the optima of Tanaka and Araki (2013).
ipsdsdd   -- instances of the IP-SDS-DD set (identical parallel machines, sequence-dependent setups,
             due dates); see ipsdsdd.py for the subset and the mapping.

For each instance: the tournament of the seven rules (default weights and the tuned punctuality weight
w1 = 8 of select_weight.py), adaptive ATCS and the 3 x 3 ATCS grid, and the
improvement phase (300 iterations, seeded by the tournament's schedule), exactly as for the 64 instances
with 20 or 30 orders (review_experiments.medium). Every schedule's weighted tardiness is recomputed
straight from the instance file. Writes results/bench_<set>.json; with another number of iterations,
results/bench_<set>_<iterations>.json. All randomness is seeded.
"""
from __future__ import annotations

import glob
import json
import os
import sys
import time
from multiprocessing import Pool

from engine import build, score_candidates, tournament
from improve import adaptive_atcs, atcs_grid, iterated_greedy, lay_out

TUNED = {"tardiness": 8, "changeover": 1, "throughput": 1, "maintenance": 1, "stability": 1}
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
HERE = os.path.dirname(os.path.abspath(__file__))


def sequences(placed, m):
    seqs = {l: [] for l in range(m)}
    for jid, (l, ss, s, e) in sorted(placed.items(), key=lambda kv: (kv[1][0], kv[1][2])):
        seqs[l].append(jid)
    return seqs


def run_methods(inst, seed, check, iterations=300):
    """The tournament, the extra rules and the improvement phase on one instance; check(placed) -> objective."""
    win, res = tournament(inst)
    score_candidates(res, TUNED)                  # the same seven schedules, scored with w1 = 8
    win8 = min(res, key=lambda r: r.score)
    name, rule, (k1, k2, _) = adaptive_atcs(inst)
    extra = {"ATCS (Lee-Pinedo)": build(inst, name, rule).metrics["weighted_tardiness"]}
    for gname, grule in atcs_grid():
        extra[gname] = build(inst, gname, grule).metrics["weighted_tardiness"]
    t = time.perf_counter()
    seqs, key, start = iterated_greedy(inst, win.placed, iterations=iterations, seed=seed)
    ig = lay_out(inst, seqs)
    dt = time.perf_counter() - t
    assert round(key[0]) == ig.metrics["weighted_tardiness"]
    for r in res + [ig]:                       # independent recomputation from the file
        assert check(r.placed) == r.metrics["weighted_tardiness"], (inst.name, r.rule)
    return dict(winner=win.rule, winner_wt=win.metrics["weighted_tardiness"],
                winner_w8=win8.rule, winner_w8_wt=win8.metrics["weighted_tardiness"],
                rules={r.rule: r.metrics["weighted_tardiness"] for r in res}, extra=extra,
                ig_wt=ig.metrics["weighted_tardiness"], ig_seconds=dt, lp=(k1, k2))


# ----------------------------------------------------------------------------- Cicirello
def _cic_one(args):
    path, iterations = args
    import cicirello as C
    inst = C.read(path)
    k = inst.meta["k"]
    out = dict(instance=inst.name, k=k, n=inst.meta["n"], iterations=iterations)
    out.update(run_methods(inst, k, lambda placed: C.objective(path, sequences(placed, 1)[0]), iterations))
    return out


def _name(set_name, iterations):
    return f"bench_{set_name}.json" if iterations == 300 else f"bench_{set_name}_{iterations}.json"


def cicirello(folder, iterations=300):
    import cicirello as C
    files = sorted(glob.glob(os.path.join(folder, "wt_sds_*.instance")),
                   key=lambda f: int(f.rsplit("_", 1)[-1].split(".")[0]))
    assert len(files) == 120, len(files)
    with Pool(2) as pool:
        rows = pool.map(_cic_one, [(f, iterations) for f in files], chunksize=1)
    opt = C.load_optimal(os.path.join(HERE, "benchmarks", "cicirello_optimal.txt"))
    for r in rows:
        r["optimum"] = opt[r["k"]]
        assert min([r["winner_wt"], r["ig_wt"], *r["rules"].values(), *r["extra"].values()]) >= r["optimum"]
    json.dump(rows, open(os.path.join(OUT, _name("cicirello", iterations)), "w"), indent=1)
    print("cicirello:", len(rows))


# ----------------------------------------------------------------------------- IP-SDS-DD
def _ip_one(args):
    path, iterations = args
    import ipsdsdd as P
    inst = P.read(path)
    out = dict(instance=inst.name, iterations=iterations, **{k: v for k, v in inst.meta.items() if k != "sbar"})
    out.update(run_methods(inst, inst.meta["seed"], lambda placed: P.objective(path, placed), iterations))
    return out


def ipsdsdd(folder, iterations=300):
    import ipsdsdd as P
    files = P.subset(folder)
    with Pool(2) as pool:
        rows = pool.map(_ip_one, [(f, iterations) for f in files], chunksize=1)
    json.dump(rows, open(os.path.join(OUT, _name("ipsdsdd", iterations)), "w"))           # 4320 rows: no indent
    print("ipsdsdd:", len(rows))


if __name__ == "__main__":
    what, folder = sys.argv[1], sys.argv[2]
    iterations = int(sys.argv[3]) if len(sys.argv) > 3 else 300
    t = time.time()
    {"cicirello": cicirello, "ipsdsdd": ipsdsdd}[what](folder, iterations)
    print(f"  {what} took {time.time() - t:.0f} s", flush=True)
