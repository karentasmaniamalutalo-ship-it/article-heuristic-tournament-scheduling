"""The article's 1080 test batches (weekly maintenance, full or partial eligibility): the tournament-seeded ILS
(ils2) from the tournament's winner, laid out again by the engine (services placed by the engine).
Usage: python batch_runs.py <time_limit_s> <out.json>"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import HERE, PKG, BIN, INPUTS, RESULTS, CICIRELLO_DIR, IPSDSDD_DIR, MOSER_DIR  # noqa: E402,F401
import json, os, subprocess, sys, time
from multiprocessing import Pool
sys.path.insert(0, PKG); sys.path.insert(0, HERE)
from engine import tournament
from improve import lay_out
from generate import generate
from run_experiments import CELLS
from run_generated import to_input, ILS

OLD = {r["seed"]: r for r in json.load(open(os.path.join(PKG, "results", "review_improve.json")))}


def one(args):
    seed, cell, tlim = args
    m, jpl, tau, R, sev, el = cell
    inst = generate(m, jpl, tau, R, sev, el, seed)
    assert [j.id for j in inst.jobs] == list(range(len(inst.jobs)))
    win, res = tournament(inst)
    seqs = [[] for _ in range(m)]
    for jid, (l, ss, s, e) in sorted(win.placed.items(), key=lambda kv: (kv[1][0], kv[1][2])): seqs[l].append(jid)
    t = time.perf_counter()
    out = subprocess.run([os.environ.get("ILS_BIN", ILS), str(tlim), str(seed)] + os.environ.get("ILS_ARGS", "4 0.5").split(), input=to_input(inst, seqs), capture_output=True, text=True, check=True).stdout.split("\n")
    wall = time.perf_counter() - t
    T, C, iters, tb = out[0].split()
    new = {k: list(map(int, out[1 + k].split()))[1:] for k in range(m)}
    laid = lay_out(inst, new, name="ILS")
    assert abs(laid.metrics["weighted_tardiness"] - round(float(T))) <= 1, (seed, laid.metrics["weighted_tardiness"], T)
    old = OLD[seed]
    assert old["seed_metrics"]["weighted_tardiness"] == win.metrics["weighted_tardiness"]
    return dict(seed=seed, m=m, jobs_per_line=jpl, tau=tau, R=R, severity=sev, eligibility=el, winner=win.rule,
                seed_wt=win.metrics["weighted_tardiness"], old_ig_wt=old["ig"]["weighted_tardiness"],
                ils=laid.metrics, iters=int(iters), t_best=float(tb), wall=wall)


if __name__ == "__main__":
    tlim, outp = float(sys.argv[1]), sys.argv[2]
    jobs = [(1_000_000 + 100 * c + k, cell, tlim) for c, cell in enumerate(CELLS) for k in range(5)]
    with Pool(2) as pool: rows = pool.map(one, jobs, chunksize=4)
    json.dump(rows, open(outp, "w"))
    tot_old = sum(r["old_ig_wt"] for r in rows); tot_new = sum(r["ils"]["weighted_tardiness"] for r in rows)
    print(len(rows), "total WT old improvement phase", tot_old, "new", tot_new, f"({100 * (tot_new - tot_old) / tot_old:+.1f}%)",
          "| lower", sum(r["ils"]["weighted_tardiness"] < r["old_ig_wt"] for r in rows), "higher", sum(r["ils"]["weighted_tardiness"] > r["old_ig_wt"] for r in rows),
          "| max t_best", round(max(r["t_best"] for r in rows), 2))
