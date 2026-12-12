"""The 1080 test batches with the engine's urgent-order precedence kept in the search (like for like with the rules).

In a static batch the engine's precedence fixes the urgent orders completely: every line that can make an urgent order
takes the waiting urgent orders, in due-date order, before any other job, so each line starts with a prefix of urgent
orders that is the same under every rule. The search here keeps those prefixes as they are and sequences only the other
orders, after them: each line's ready time and last product become the start of its machine (row 0 of a per-machine
setup matrix = ready time + changeover from the last urgent product). The result is laid out again by the engine and
checked against the search's own value.
Usage: python run_batches_urgent.py <time_limit_s> <out.json>
(after run_batches.py, whose results/batches_1s.json gives the unconstrained values for comparison)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import HERE, PKG, BIN, RESULTS  # noqa: E402,F401
import json, subprocess, time
from multiprocessing import Pool
sys.path.insert(0, PKG); sys.path.insert(0, HERE)
from engine import tournament
from improve import lay_out
from generate import generate
from run_experiments import CELLS
from run_generated import ILS

OLD = {r["seed"]: r for r in json.load(open(os.environ.get("UNCON", os.path.join(RESULTS, "batches_1s.json"))))}


def sequences(inst, res):
    seqs = [[] for _ in range(inst.m)]
    for jid, (l, ss, s, e) in sorted(res.placed.items(), key=lambda kv: (kv[1][0], kv[1][2])): seqs[l].append(jid)
    return seqs


def one(args):
    seed, cell, tlim = args
    m, jpl, tau, R, sev, el = cell
    inst = generate(m, jpl, tau, R, sev, el, seed)
    assert [j.id for j in inst.jobs] == list(range(len(inst.jobs)))
    by = {j.id: j for j in inst.jobs}
    win, res = tournament(inst)
    urgent = {j.id for j in inst.jobs if j.priority == "urgent"}
    seqs = sequences(inst, win)
    # the urgent prefixes: identical under every rule, and a prefix on every line
    pre = [[j for j in q if j in urgent] for q in seqs]
    for q, u in zip(seqs, pre): assert q[:len(u)] == u, (seed, "urgent orders not first")
    for r in res:
        assert [[j for j in q if j in urgent] for q in sequences(inst, r)] == pre, (seed, r.rule, "urgent prefix differs between rules")
    # each line's ready time and last product after its urgent prefix, and the urgent orders' (fixed) tardiness
    ready, last, Tu = [0] * m, [None] * m, 0.0
    for k in range(m):
        if pre[k]:
            _, ss, s, e = win.placed[pre[k][-1]]
            ready[k], last[k] = e, by[pre[k][-1]].product
    for j in urgent:
        e = win.placed[j][3]
        if e > by[j].due: Tu += by[j].w * (e - by[j].due)
    rest = [j.id for j in inst.jobs if j.id not in urgent]
    idx = {jid: i for i, jid in enumerate(rest)}
    P = len(inst.setup)
    L = [f"{len(rest)} {m} {P} 0", " ".join(str(by[j].w) for j in rest), " ".join(str(by[j].due) for j in rest),
         " ".join(str(by[j].product + 1) for j in rest)]
    for k in range(m):
        L.append(" ".join(str(by[j].minutes(k)) if inst.eligible(by[j], k) else "-1" for j in rest))
    L.append("0")
    for k in range(m):
        for a in range(P + 1):
            if a == 0:
                row = ["0"] + [str(ready[k] + (0 if last[k] is None or last[k] == b - 1 else inst.setup[last[k]][b - 1])) for b in range(1, P + 1)]
            else:
                row = ["0" if b == 0 or a == b else str(inst.setup[a - 1][b - 1]) for b in range(P + 1)]
            L.append(" ".join(row))
    for k in range(m):
        q = [idx[j] for j in seqs[k][len(pre[k]):]]
        L.append(" ".join(map(str, [len(q)] + q)))
    t = time.perf_counter()
    out = subprocess.run([os.environ.get("ILS_BIN", ILS), str(tlim), str(seed)] + os.environ.get("ILS_ARGS", "4 0.5").split(),
                         input="\n".join(L) + "\n", capture_output=True, text=True, check=True).stdout.split("\n")
    wall = time.perf_counter() - t
    T, C, iters, tb = out[0].split()
    new = {k: pre[k] + [rest[i] for i in list(map(int, out[1 + k].split()))[1:]] for k in range(m)}
    laid = lay_out(inst, new, name="ILS (urgent first)")
    assert abs(laid.metrics["weighted_tardiness"] - round(float(T) + Tu)) <= 1, (seed, laid.metrics["weighted_tardiness"], T, Tu)
    for k in range(m): assert new[k][:len(pre[k])] == pre[k]
    old = OLD[seed]
    assert old["seed_wt"] == win.metrics["weighted_tardiness"]
    return dict(seed=seed, m=m, jobs_per_line=jpl, tau=tau, R=R, severity=sev, eligibility=el, winner=win.rule,
                seed_wt=win.metrics["weighted_tardiness"], n_urgent=len(urgent), urgent_wt=Tu,
                unconstrained_wt=old["ils"]["weighted_tardiness"], old_ig_wt=old["old_ig_wt"],
                ils=laid.metrics, iters=int(iters), t_best=float(tb), wall=wall)


if __name__ == "__main__":
    tlim, outp = float(sys.argv[1]), sys.argv[2]
    jobs = [(1_000_000 + 100 * c + k, cell, tlim) for c, cell in enumerate(CELLS) for k in range(5)]
    if os.environ.get("ONLY"): jobs = jobs[:int(os.environ["ONLY"])]
    with Pool(2) as pool: rows = pool.map(one, jobs, chunksize=4)
    json.dump(rows, open(outp, "w"))
    s0 = sum(r["seed_wt"] for r in rows); s1 = sum(r["ils"]["weighted_tardiness"] for r in rows); s2 = sum(r["unconstrained_wt"] for r in rows)
    print(len(rows), "seed", s0, "urgent-first search", s1, f"({100 * (s1 - s0) / s0:+.1f}% vs seed)", "unconstrained", s2,
          f"({100 * (s2 - s0) / s0:+.1f}%)", "| constrained higher than unconstrained in", sum(r["ils"]["weighted_tardiness"] > r["unconstrained_wt"] for r in rows))
