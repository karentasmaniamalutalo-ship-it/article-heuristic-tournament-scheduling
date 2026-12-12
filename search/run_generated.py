"""The article's generated instances (120 small with exhaustive optima, 64 with 20 or 30 orders) solved by
the tournament-seeded ILS (ils2). Every result is laid out again by the engine and its weighted tardiness
must equal the search's value. Usage: python gen_runs.py <small|medium> <time_limit_s> <out.json>"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import HERE, PKG, BIN, INPUTS, RESULTS, CICIRELLO_DIR, IPSDSDD_DIR, MOSER_DIR  # noqa: E402,F401
import json, os, subprocess, sys, time
from multiprocessing import Pool
sys.path.insert(0, PKG)
from engine import build, tournament
from improve import adaptive_atcs, atcs_grid, lay_out
from generate import generate

RES = os.path.join(PKG, "results")
ILS = BIN


def to_input(inst, seqs):
    n, m = len(inst.jobs), inst.m
    P = len(inst.setup)
    L = [f"{n} {m} {P} 0", " ".join(str(j.w) for j in inst.jobs), " ".join(str(j.due) for j in inst.jobs),
         " ".join(str(j.product + 1) for j in inst.jobs)]
    for k in range(m):
        L.append(" ".join(str(j.minutes(k)) if inst.eligible(j, k) else "-1" for j in inst.jobs))
    L.append("1")
    for a in range(P + 1):
        L.append(" ".join("0" if a == 0 or b == 0 or a == b else str(inst.setup[a - 1][b - 1]) for b in range(P + 1)))
    for k in range(m):
        L.append(" ".join(map(str, [len(seqs[k])] + seqs[k])))
    return "\n".join(L) + "\n"


def one(args):
    row, tlim = args
    inst = generate(row["m"], 0, row["tau"], row["R"], row["severity"], "full", row["seed"], service=None, n=row["n"])
    assert [j.id for j in inst.jobs] == list(range(len(inst.jobs)))
    win, res = tournament(inst)
    cands = list(res)
    name, rule, _ = adaptive_atcs(inst); cands.append(build(inst, name, rule))
    cands += [build(inst, g, r) for g, r in atcs_grid()]
    best = min(cands, key=lambda r: r.metrics["weighted_tardiness"])
    seqs = [[] for _ in range(inst.m)]
    for jid, (l, ss, s, e) in sorted(best.placed.items(), key=lambda kv: (kv[1][0], kv[1][2])): seqs[l].append(jid)
    t = time.perf_counter()
    out = subprocess.run([os.environ.get("ILS_BIN", ILS), str(tlim), str(row["seed"])] + os.environ.get("ILS_ARGS", "4 0.5").split(), input=to_input(inst, seqs), capture_output=True, text=True, check=True).stdout.split("\n")
    wall = time.perf_counter() - t
    T, C, iters, tb = out[0].split()
    new = {k: list(map(int, out[1 + k].split()))[1:] for k in range(inst.m)}
    laid = lay_out(inst, new)
    wt = laid.metrics["weighted_tardiness"]
    assert abs(wt - round(float(T))) <= 1, (row["seed"], wt, T)      # engine and search agree
    return dict(seed=row["seed"], m=row["m"], n=row["n"], tau=row["tau"], R=row["R"], severity=row["severity"],
                winner_wt=row["winner_wt"], ig_wt=row["ig_wt"], best16=best.metrics["weighted_tardiness"],
                ils_wt=wt, iters=int(iters), t_best=float(tb), wall=wall, optimum=row.get("optimum"))


if __name__ == "__main__":
    which, tlim, out = sys.argv[1], float(sys.argv[2]), sys.argv[3]
    rows = json.load(open(f"{RES}/review_{'exact' if which == 'small' else 'medium'}.json"))
    with Pool(2) as pool: res = pool.map(one, [(r, tlim) for r in rows], chunksize=1)
    json.dump(res, open(out, "w"), indent=1)
    import statistics as st
    if which == "small":
        pos = [r for r in res if r["optimum"] > 0]
        print("small: optimal", sum(r["ils_wt"] == r["optimum"] for r in res), "/", len(res), "| positive-optimum instances optimal",
              sum(r["ils_wt"] == r["optimum"] for r in pos), "/", len(pos), "| below optimum", sum(r["ils_wt"] < r["optimum"] for r in res),
              "| max t_best", round(max(r["t_best"] for r in res), 3))
    else:
        cp = {r["seed"]: r for r in json.load(open(f"{RES}/cpsat_medium.json"))}
        for r in res:
            r["cpsat_ub"] = cp[r["seed"]]["ub"]; r["cpsat_lb"] = cp[r["seed"]]["lb"]
            r["old_best_known"] = min(r["ig_wt"], r["best16"], r["winner_wt"], round(r["cpsat_ub"]))
        json.dump(res, open(out, "w"), indent=1)
        print("medium:", len(res), "max t_best", round(max(r["t_best"] for r in res), 3))
        print("ils vs old best known: lower", sum(r["ils_wt"] < r["old_best_known"] for r in res), "equal", sum(r["ils_wt"] == r["old_best_known"] for r in res), "higher", sum(r["ils_wt"] > r["old_best_known"] for r in res))
        print("ils vs CP-SAT 60 s: lower", sum(r["ils_wt"] < round(r["cpsat_ub"]) for r in res), "higher", sum(r["ils_wt"] > round(r["cpsat_ub"]) for r in res))
        print("proved optimal by CP-SAT lower bound:", sum(r["ils_wt"] <= r["cpsat_lb"] + 0.5 for r in res))
        print("ils vs old improvement phase: lower", sum(r["ils_wt"] < r["ig_wt"] for r in res), "equal", sum(r["ils_wt"] == r["ig_wt"] for r in res), "higher", sum(r["ils_wt"] > r["ig_wt"] for r in res))
