"""Start-point ablation: the same search (ils2, same time limit and parameters) from three starts:
  tour   = best weighted-tardiness schedule of the 16 rules (the method),
  atcs   = ATCS (k1=2, k2=1) alone,
  random = random eligible machine and random order (seeded).
Usage: python ablation.py <medium|batches|ip|cicirello> <time_limit_s> <out.json>"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import HERE, PKG, BIN, INPUTS, RESULTS, CICIRELLO_DIR, IPSDSDD_DIR, MOSER_DIR  # noqa: E402,F401
import glob, json, os, random, re, subprocess, sys, time, statistics as st
from multiprocessing import Pool
sys.path.insert(0, HERE); sys.path.insert(0, PKG)
from engine import RULES, build, tournament
from improve import adaptive_atcs, atcs_grid, lay_out
from generate import generate
from run_generated import to_input, ILS
import ipsdsdd as P, cicirello as C

STARTS = ["tour", "atcs", "random"]
ATCS = [x for x in RULES if x[0] == "ATCS (k1=2, k2=1)"][0]


def seqs_of(res, m):
    q = [[] for _ in range(m)]
    for jid, (l, ss, s, e) in sorted(res.placed.items(), key=lambda kv: (kv[1][0], kv[1][2])): q[l].append(jid)
    return q


def starts(inst, seed):
    win, res = tournament(inst)
    cands = list(res)
    name, rule, _ = adaptive_atcs(inst); cands.append(build(inst, name, rule))
    cands += [build(inst, g, r) for g, r in atcs_grid()]
    best = min(cands, key=lambda r: r.metrics["weighted_tardiness"])
    atcs = [r for r in res if r.rule == ATCS[0]][0]
    rnd = random.Random(seed); order = [j.id for j in inst.jobs]; rnd.shuffle(order)
    rq = [[] for _ in range(inst.m)]
    for jid in order:
        j = inst.jobs[jid]; rq[rnd.choice([l for l in range(inst.m) if inst.eligible(j, l)])].append(jid)
    return {"tour": seqs_of(best, inst.m), "atcs": seqs_of(atcs, inst.m), "random": rq}


def ip_input(inst, seqs):
    n, m = len(inst.jobs), inst.m
    L = [f"{n} {m} {n} 0", " ".join(repr(j.w) for j in inst.jobs), " ".join(str(j.due) for j in inst.jobs), " ".join(str(j.product) for j in inst.jobs)]
    for k in range(m): L.append(" ".join(str(j.p) for j in inst.jobs))
    L.append("1")
    for a in range(n + 1): L.append(" ".join(str(inst.setup[a][b]) if b > 0 else "0" for b in range(n + 1)))
    for k in range(m): L.append(" ".join(map(str, [len(seqs[k])] + seqs[k])))
    return "\n".join(L) + "\n"


def search(text, tlim, seed, dsz="4"):
    t = time.perf_counter()
    args = os.environ["ILS_ARGS"].split() if "ILS_ARGS" in os.environ else [dsz, "0.5"]      # e.g. the final search: "8 0 0 400 0"
    out = subprocess.run([os.environ.get("ILS_BIN", ILS), str(tlim), str(seed)] + args, input=text, capture_output=True, text=True, check=True).stdout.split("\n")
    parts = out[0].split()
    return float(parts[0]), float(parts[3]), out, time.perf_counter() - t


def gen_one(args):
    kind, spec, tlim = args
    if kind == "medium":
        inst = generate(spec["m"], 0, spec["tau"], spec["R"], spec["severity"], "full", spec["seed"], service=None, n=spec["n"]); seed = spec["seed"]
    else:
        seed, cell = spec; m, jpl, tau, R, sev, el = cell; inst = generate(m, jpl, tau, R, sev, el, seed)
    out = dict(seed=seed)
    for s, q in starts(inst, seed).items():
        T, tb, res, wall = search(to_input(inst, q), tlim, seed)
        new = {k: list(map(int, res[1 + k].split()))[1:] for k in range(inst.m)}
        wt = lay_out(inst, new).metrics["weighted_tardiness"]
        assert abs(wt - round(T)) <= 1
        out[s] = dict(wt=wt, t_best=tb, wall=wall)
    return out


def ip_one(args):
    path, tlim = args
    inst = P.read(path); seed = inst.meta["seed"] % 1000000007
    out = dict(instance=inst.name)
    for s, q in starts(inst, seed).items():
        T, tb, res, wall = search(ip_input(inst, q), tlim, seed)
        placed = {j: (k, 0, i, 0) for k in range(inst.m) for i, j in enumerate(list(map(int, res[1 + k].split()))[1:])}
        z = P.objective(path, placed); assert abs(z - round(T)) <= 1
        out[s] = dict(wt=z, t_best=tb, wall=wall)
    return out


def cic_one(args):
    k, tlim = args
    path = os.path.join(CICIRELLO_DIR, f"wt_sds_{k}.instance")
    inst = C.read(path)
    head = open(os.path.join(INPUTS, "cicirello", f"{k}.txt")).read().rstrip("\n").split("\n")[:-1]
    out = dict(k=k)
    for s, q in starts(inst, 100 * k).items():
        T, tb, res, wall = search("\n".join(head + [" ".join(map(str, [len(q[0])] + q[0]))]) + "\n", tlim, 100 * k, "6")
        seq = list(map(int, res[1].split()))[1:]
        z = C.objective(path, seq); assert abs(z - T) < 1e-6
        out[s] = dict(wt=z, t_best=tb, wall=wall)
    return out


def summary(rows, label, ref=None):
    print(label, len(rows), "instances", flush=True)
    for s in STARTS:
        tot = sum(r[s]["wt"] for r in rows)
        line = f"  {s:7s} total {tot:>14.0f}"
        if s != "tour":
            b = sum(r[s]["wt"] < r["tour"]["wt"] for r in rows); w = sum(r[s]["wt"] > r["tour"]["wt"] for r in rows)
            line += f" | vs tournament start: {100 * (tot - sum(r['tour']['wt'] for r in rows)) / max(1, sum(r['tour']['wt'] for r in rows)):+.2f}%, better {b}, worse {w}"
        line += f" | mean time to best {st.mean(r[s]['t_best'] for r in rows):.2f}s"
        if ref:
            line += f" | optimal {sum(r[s]['wt'] == ref[r['k']] for r in rows)}"
        print(line, flush=True)


if __name__ == "__main__":
    kind, tlim, outp = sys.argv[1], float(sys.argv[2]), sys.argv[3]
    if kind == "medium":
        specs = json.load(open(os.path.join(PKG, "results", "review_medium.json")))
        with Pool(2) as pool: rows = pool.map(gen_one, [("medium", s, tlim) for s in specs], chunksize=1)
    elif kind == "batches":
        from run_experiments import CELLS
        jobs = [(1_000_000 + 100 * c + k, cell) for c, cell in enumerate(CELLS) for k in range(5)]
        with Pool(2) as pool: rows = pool.map(gen_one, [("batches", j, tlim) for j in jobs], chunksize=4)
    elif kind == "ip":
        files = [f for f in P.subset(IPSDSDD_DIR) if "-n80-" in f and f.endswith("#1.txt")]
        with Pool(2) as pool: rows = pool.map(ip_one, [(f, tlim) for f in files], chunksize=2)
    else:
        with Pool(2) as pool: rows = pool.map(cic_one, [(k, tlim) for k in range(1, 121)], chunksize=1)
    json.dump(rows, open(outp, "w"))
    ref = C.load_optimal(os.path.join(PKG, "benchmarks", "cicirello_optimal.txt")) if kind == "cicirello" else None
    summary(rows, f"{kind} at {tlim}s:", ref)
