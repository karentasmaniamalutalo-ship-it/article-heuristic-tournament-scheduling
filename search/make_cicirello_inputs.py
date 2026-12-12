"""Inputs of the search for Cicirello's 120 instances: the instance data and the starting sequence, the best schedule on
weighted tardiness among the 15 rules (the seven rules, adaptive ATCS, and the 3 x 3 ATCS grid, which repeats the
seven's two ATCS settings, so 16 candidates hold 15 distinct rules).
Usage: python make_cicirello_inputs.py   (writes inputs/cicirello/<k>.txt)"""
import os
from multiprocessing import Pool
from paths import PKG, CICIRELLO_DIR, INPUTS
import sys; sys.path.insert(0, PKG)
import cicirello as C
from engine import build, tournament
from improve import adaptive_atcs, atcs_grid

OUT = os.path.join(INPUTS, "cicirello"); os.makedirs(OUT, exist_ok=True)


def one(k):
    path = os.path.join(CICIRELLO_DIR, f"wt_sds_{k}.instance")
    n, p, w, d, S = C.parse(path); inst = C.read(path)
    win, res = tournament(inst); cands = list(res)
    name, rule, _ = adaptive_atcs(inst); cands.append(build(inst, name, rule))
    cands += [build(inst, g, r) for g, r in atcs_grid()]
    b = min(cands, key=lambda r: r.metrics["weighted_tardiness"])
    seq = [j for j, _ in sorted(b.placed.items(), key=lambda kv: kv[1][2])]
    # n machines classes lex; weights; due dates; class of each job (its own); processing times; shared matrix;
    # (n+1) x (n+1) setups: row 0 = before the first job, column 0 = after the last job (no clearing); sequence
    L = [f"{n} 1 {n} 0", " ".join(map(str, w)), " ".join(map(str, d)), " ".join(str(j + 1) for j in range(n)),
         " ".join(map(str, p)), "1"]
    L.append(" ".join(["0"] + [str(S[(-1, j)]) for j in range(n)]))
    for i in range(n): L.append(" ".join(["0"] + [str(S[(i, j)]) if i != j else "0" for j in range(n)]))
    L.append(" ".join(map(str, [n] + seq)))
    open(os.path.join(OUT, f"{k}.txt"), "w").write("\n".join(L) + "\n")
    return k


if __name__ == "__main__":
    with Pool(2) as pool: done = pool.map(one, range(1, 121))
    print(len(done), "inputs written to", OUT)
