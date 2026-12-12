"""Moser et al.'s 12 real-life instances: tournament seeds (cached) + several independent ILS runs.
Usage: python moser_runs.py <time_limit_s> <n_runs> <out.json>"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import HERE, PKG, BIN, INPUTS, RESULTS, CICIRELLO_DIR, IPSDSDD_DIR, MOSER_DIR  # noqa: E402,F401
import json, os, subprocess, sys, time, statistics as st
from multiprocessing import Pool
sys.path.insert(0, HERE); sys.path.insert(0, PKG)
import moser_io as PM
import moser as MO
from engine import RULES, build, tournament
from improve import adaptive_atcs, atcs_grid

CACHE = os.path.join(INPUTS, "moser"); os.makedirs(CACHE, exist_ok=True)
SUFFIX = os.environ.get("START", "")          # "" = tournament start, "-atcs", "-random"
NAMES = ["C-x16", "C-assigned-x16", "C-x8", "C-assigned-x8", "C-x4", "C-assigned-x4", "C-x2", "C-assigned-x2", "C", "C-assigned", "B", "A"]


def seed(name):
    """Tournament of the 7 rules plus adaptive ATCS and the 3x3 grid; the best (T, Cmax) schedule is the start."""
    f = f"{CACHE}/{name}.txt"
    if os.path.exists(f): return json.load(open(f + ".json"))
    path = f"{PM.FOLDER}/{name}.inst"
    n, m, Mm, due, mats, proc, setup = PM.raw(path)
    inst = MO.read(path); states = MO.initial_states(inst)
    t = time.perf_counter()
    cands = [build(inst, rn, rr, states=states) for rn, rr in RULES]
    t7 = time.perf_counter() - t
    lpname, lprule, _ = adaptive_atcs(inst); cands.append(build(inst, lpname, lprule, states=states))
    cands += [build(inst, g, r, states=states) for g, r in atcs_grid()]
    t16 = time.perf_counter() - t
    (bT, bC), best = min(((MO.objective(inst, c.placed), c) for c in cands), key=lambda x: x[0])
    seqs = [[] for _ in range(m)]
    for jid, (l, ss, s, e) in sorted(best.placed.items(), key=lambda kv: (kv[1][0], kv[1][2])): seqs[l].append(jid)
    assert PM.evaluate(path, seqs) == (bT, bC)
    big = 10 ** 15
    L = [f"{n} {m} {Mm} 1", " ".join("1" for _ in range(n)), " ".join(str(big if x == PM.NO_DUE else x) for x in due), " ".join(map(str, mats))]
    for k in range(m): L.append(" ".join(str(proc[j][k]) for j in range(n)))
    L.append("0")
    for k in range(m):
        for a in range(Mm + 1): L.append(" ".join(map(str, setup[k][a])))
    for k in range(m): L.append(" ".join(map(str, [len(seqs[k])] + seqs[k])))
    open(f, "w").write("\n".join(L) + "\n")
    info = dict(instance=name, n=n, m=m, seed_rule=best.rule, seed_T=bT, seed_C=bC, rules_seconds_7=t7, rules_seconds_16=t16)
    json.dump(info, open(f + ".json", "w")); return info


def run(args):
    name, tlim, r = args
    path = f"{PM.FOLDER}/{name}.inst"
    t0 = time.perf_counter()
    out = subprocess.run([os.environ.get("ILS_BIN", PM.ILS), str(tlim), str(1000 + r)] + os.environ.get("ILS_ARGS", "6 0.5").split(), stdin=open(f"{CACHE}/{name}{SUFFIX}.txt"), capture_output=True, text=True, check=True).stdout.split("\n")
    wall = time.perf_counter() - t0
    T, C, iters, tb = out[0].split()
    m = len([l for l in out[1:] if l.strip()])
    seqs = [list(map(int, l.split()))[1:] for l in out[1:1 + m]]
    eT, eC = PM.evaluate(path, seqs)
    assert abs(eT - float(T)) < 0.5 and abs(eC - float(C)) < 0.5
    return dict(instance=name, run=r, T=eT, C=eC, iters=int(iters), t_best=float(tb), wall=wall, start=SUFFIX or "tournament")


if __name__ == "__main__":
    tlim, nruns, out = float(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    with Pool(2) as pool: infos = pool.map(seed, NAMES, chunksize=1)
    with Pool(2) as pool: runs = pool.map(run, [(nm, tlim, r) for nm in NAMES for r in range(nruns)], chunksize=1)
    rows = []
    for info in infos:
        nm = info["instance"]; rs = [r for r in runs if r["instance"] == nm]; pub = PM.PUB[nm]
        key = lambda r: (r["T"], r["C"])
        best = min(rs, key=key); srt = sorted(rs, key=key); med = srt[len(srt) // 2]
        cmp = lambda r: "BETTER" if key(r) < (pub["best_T"], pub["best_Cmax"]) else ("EQUAL" if key(r) == (pub["best_T"], pub["best_Cmax"]) else "worse")
        rows.append(dict(**info, pub_T=pub["best_T"], pub_C=pub["best_Cmax"], runs=rs, best=best, median=med,
                         best_vs_pub=cmp(best), median_vs_pub=cmp(med), runs_better=sum(cmp(r) == "BETTER" for r in rs),
                         runs_equal=sum(cmp(r) == "EQUAL" for r in rs)))
        g = lambda v, p: 100 * (v - p) / p
        print(f"{nm:16s} pub T {pub['best_T']:>12d} C {pub['best_Cmax']:>9d} | best T {best['T']:>12d} ({g(best['T'], pub['best_T']):+.3f}%) C {best['C']:>9d} {cmp(best):6s} | "
              f"median T {med['T']:>12d} ({g(med['T'], pub['best_T']):+.3f}%) {cmp(med):6s} | better {rows[-1]['runs_better']}/{len(rs)} equal {rows[-1]['runs_equal']}/{len(rs)} | rules {info['rules_seconds_7']:.1f}s | max wall {max(r['wall'] for r in rs):.1f}s", flush=True)
    json.dump(rows, open(out, "w"), indent=1)
