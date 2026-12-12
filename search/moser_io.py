"""Tournament-seeded ILS (ils2) on Moser et al.'s 12 real-life instances, against the best published
result of their 120 simulated-annealing runs. Usage: python pilot_moser.py <time_limit_s> <out.json> [names,...]"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import HERE, PKG, BIN, INPUTS, RESULTS, CICIRELLO_DIR, IPSDSDD_DIR, MOSER_DIR  # noqa: E402,F401
import json, subprocess, sys, time
from multiprocessing import Pool
sys.path.insert(0, PKG)
from engine import RULES, build, tournament
from improve import adaptive_atcs, atcs_grid
import moser as MO

FOLDER = MOSER_DIR
ILS = BIN
PUB = json.load(open(os.path.join(PKG, "results", "moser_published.json")))["published"]
NO_DUE = MO.NO_DUE


def raw(path):
    L = [l.strip() for l in open(path)]
    get = lambda key: int(next(l for l in L if l.startswith(key)).split(":")[1])
    m, Mm, n = get("Machines"), get("Materials"), get("Jobs")
    i = L.index("Due Dates:") + 1; due = [int(x) for x in L[i].split()]
    i = L.index("Materials:", i) + 1; mats = [int(x) for x in L[i].split()]
    i = L.index("Processing Times:") + 1; proc = [[int(x) for x in L[i + j].split()] for j in range(n)]
    setup = []
    for k in range(m):
        i = L.index(f"Machine {k}:") + 1; setup.append([[int(x) for x in L[i + a].split()] for a in range(Mm + 1)])
    return n, m, Mm, due, mats, proc, setup


def evaluate(path, seqs):
    """(total tardiness, makespan incl. clearing) of machine sequences, straight from the file."""
    n, m, Mm, due, mats, proc, setup = raw(path)
    seen = sorted(j for q in seqs for j in q); assert seen == list(range(n))
    T, cmax = 0, 0
    for k, q in enumerate(seqs):
        t, prev = 0, 0
        for j in q:
            assert proc[j][k] >= 0, "ineligible"
            t += setup[k][prev][mats[j]] + proc[j][k]
            if due[j] != NO_DUE and t > due[j]: T += t - due[j]
            prev = mats[j]
        if q: cmax = max(cmax, t + setup[k][prev][0])
    return T, cmax


def one(args):
    name, tlim = args
    path = f"{FOLDER}/{name}.inst"
    n, m, Mm, due, mats, proc, setup = raw(path)
    inst = MO.read(path); states = MO.initial_states(inst)
    cands = [build(inst, rn, rr, states=states) for rn, rr in RULES]
    lpname, lprule, _ = adaptive_atcs(inst); cands.append(build(inst, lpname, lprule, states=states))
    cands += [build(inst, g, r, states=states) for g, r in atcs_grid()]
    objs = [(MO.objective(inst, c.placed), c) for c in cands]
    (bT, bC), best = min(objs, key=lambda x: x[0])
    seqs = [[] for _ in range(m)]
    for jid, (l, ss, s, e) in sorted(best.placed.items(), key=lambda kv: (kv[1][0], kv[1][2])): seqs[l].append(jid)
    assert evaluate(path, seqs) == (bT, bC), (name, evaluate(path, seqs), (bT, bC))
    big = 10 ** 15
    lines = [f"{n} {m} {Mm} 1", " ".join("1" for _ in range(n)), " ".join(str(big if x == NO_DUE else x) for x in due),
             " ".join(map(str, mats))]
    for k in range(m): lines.append(" ".join(str(proc[j][k]) for j in range(n)))
    lines.append("0")
    for k in range(m):
        for a in range(Mm + 1): lines.append(" ".join(map(str, setup[k][a])))
    for k in range(m): lines.append(" ".join(map(str, [len(seqs[k])] + seqs[k])))
    t = time.time()
    out = subprocess.run([ILS, str(tlim), "1", "6", "0.5"], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True).stdout.split("\n")
    wall = time.time() - t
    T, C, iters, tb = out[0].split()
    res = [list(map(int, out[1 + k].split()))[1:] for k in range(m)]
    eT, eC = evaluate(path, res)
    assert abs(eT - float(T)) < 0.5 and abs(eC - float(C)) < 0.5, (name, eT, eC, T, C)
    pub = PUB[name]
    return dict(instance=name, n=n, m=m, seed_rule=best.rule, seed_T=bT, seed_C=bC, ils_T=eT, ils_C=eC,
                pub_T=pub["best_T"], pub_C=pub["best_Cmax"], iters=int(iters), t_best=float(tb), wall=wall)


if __name__ == "__main__":
    tlim, out = float(sys.argv[1]), sys.argv[2]
    names = sys.argv[3].split(",") if len(sys.argv) > 3 else list(PUB)
    with Pool(2) as pool: rows = pool.map(one, [(nm, tlim) for nm in names], chunksize=1)
    json.dump(rows, open(out, "w"), indent=1)
    for r in rows:
        verdict = "BETTER" if (r["ils_T"], r["ils_C"]) < (r["pub_T"], r["pub_C"]) else ("EQUAL" if (r["ils_T"], r["ils_C"]) == (r["pub_T"], r["pub_C"]) else "worse")
        gT = 100 * (r["ils_T"] - r["pub_T"]) / r["pub_T"]; gC = 100 * (r["ils_C"] - r["pub_C"]) / r["pub_C"]
        print(f"{r['instance']:16s} n={r['n']:5d} m={r['m']:2d} seed T {r['seed_T']:>12d} | ILS T {r['ils_T']:>12d} C {r['ils_C']:>10d} | pub T {r['pub_T']:>12d} C {r['pub_C']:>10d} | dT {gT:+7.3f}% dC {gC:+6.2f}% {verdict} it={r['iters']} tb={r['t_best']:.1f}")
