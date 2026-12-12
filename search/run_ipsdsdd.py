"""IP-SDS-DD (4320 EXT00 instances): tournament-seeded ILS (ils2), start = best weighted-tardiness schedule of
the 16 rules; every result recomputed from the instance file. Usage: python ip_runs.py <time_limit_s> <out.json>"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import HERE, PKG, BIN, INPUTS, RESULTS, CICIRELLO_DIR, IPSDSDD_DIR, MOSER_DIR  # noqa: E402,F401
import json, os, subprocess, sys, time
from multiprocessing import Pool
sys.path.insert(0, PKG)
import ipsdsdd as P
from engine import build, tournament
from improve import adaptive_atcs, atcs_grid

ILS = BIN
OLD = {r["instance"]: r for r in json.load(open(os.path.join(PKG, "results", "bench_ipsdsdd.json")))}


def one(args):
    path, tlim = args
    inst = P.read(path)
    n, m = len(inst.jobs), inst.m
    win, res = tournament(inst)
    cands = list(res)
    name, rule, _ = adaptive_atcs(inst); cands.append(build(inst, name, rule))
    cands += [build(inst, g, r) for g, r in atcs_grid()]
    best = min(cands, key=lambda r: r.metrics["weighted_tardiness"])
    seqs = [[] for _ in range(m)]
    for jid, (l, ss, s, e) in sorted(best.placed.items(), key=lambda kv: (kv[1][0], kv[1][2])): seqs[l].append(jid)
    L = [f"{n} {m} {n} 0", " ".join(repr(j.w) for j in inst.jobs), " ".join(str(j.due) for j in inst.jobs),
         " ".join(str(j.product) for j in inst.jobs)]
    for k in range(m): L.append(" ".join(str(j.p) for j in inst.jobs))
    L.append("1")
    for a in range(n + 1): L.append(" ".join(str(inst.setup[a][b]) if b > 0 else "0" for b in range(n + 1)))
    for k in range(m): L.append(" ".join(map(str, [len(seqs[k])] + seqs[k])))
    t = time.perf_counter()
    out = subprocess.run([os.environ.get("ILS_BIN", ILS), str(tlim), str(inst.meta["seed"] % 1000000007)] + os.environ.get("ILS_ARGS", "4 0.5").split(), input="\n".join(L) + "\n", capture_output=True, text=True, check=True).stdout.split("\n")
    wall = time.perf_counter() - t
    T = float(out[0].split()[0]); tb = float(out[0].split()[3])
    new = [list(map(int, out[1 + k].split()))[1:] for k in range(m)]
    placed = {}
    for k, q in enumerate(new):
        for i, j in enumerate(q): placed[j] = (k, 0, i, 0)           # objective() orders by start; i stands in for it
    z = P.objective(path, placed)
    assert abs(z - round(T)) <= 1, (path, z, T)
    o = OLD[inst.name]
    return dict(instance=inst.name, n=n, m=m, weights=inst.meta["weights"], tf=inst.meta["tf"], rdd=inst.meta["rdd"],
                winner_wt=win.metrics["weighted_tardiness"], best16=best.metrics["weighted_tardiness"],
                lp=o["extra"]["ATCS (Lee-Pinedo)"], old_ig=o["ig_wt"], ils=z, t_best=tb, wall=wall)


if __name__ == "__main__":
    tlim, outp = float(sys.argv[1]), sys.argv[2]
    files = P.subset(IPSDSDD_DIR)
    with Pool(2) as pool: rows = pool.map(one, [(f, tlim) for f in files], chunksize=8)
    json.dump(rows, open(outp, "w"))
    import statistics as st
    def old_best(r): return min(r["old_ig"], r["best16"], r["winner_wt"], r["lp"])
    pos = [r for r in rows if old_best(r) > 0]
    print(len(rows), "instances | vs old best found: lower", sum(r["ils"] < old_best(r) for r in rows), "equal", sum(r["ils"] == old_best(r) for r in rows), "higher", sum(r["ils"] > old_best(r) for r in rows))
    print("vs Lee-Pinedo ATCS: lower", sum(r["ils"] < r["lp"] for r in rows), "equal", sum(r["ils"] == r["lp"] for r in rows), "higher", sum(r["ils"] > r["lp"] for r in rows),
          f"| total WT vs LP {100 * (sum(r['ils'] for r in rows) - sum(r['lp'] for r in rows)) / sum(r['lp'] for r in rows):+.1f}%",
          f"| vs old improvement phase {100 * (sum(r['ils'] for r in rows) - sum(r['old_ig'] for r in rows)) / sum(r['old_ig'] for r in rows):+.1f}%")
    print("median gap of old improvement phase to new best", f"{st.median(100 * (r['old_ig'] - r['ils']) / r['ils'] for r in rows if r['ils'] > 0):.2f}%",
          "| median gap of LP to new best", f"{st.median(100 * (r['lp'] - r['ils']) / r['ils'] for r in rows if r['ils'] > 0):.2f}%", "| max t_best", round(max(r["t_best"] for r in rows), 2))
