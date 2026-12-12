"""Alternative starts for Moser's instances, for the start-point check: ATCS (k1=2, k2=1) alone, and a random schedule.
Run run_moser.py once first (it writes the tournament starts); then this script; then run_moser.py with START=-atcs or
START=-random."""
import os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import HERE, PKG  # noqa: E402
sys.path.insert(0, PKG)
import moser_io as PM, moser as MO
from engine import RULES, build
from run_moser import NAMES, CACHE
from multiprocessing import Pool
def one(name):
    path = f"{PM.FOLDER}/{name}.inst"
    n, m, Mm, due, mats, proc, setup = PM.raw(path)
    head = open(f"{CACHE}/{name}.txt").read().rstrip("\n").split("\n")[:-m]
    inst = MO.read(path); states = MO.initial_states(inst)
    rn, rr = [x for x in RULES if x[0] == "ATCS (k1=2, k2=1)"][0]
    a = build(inst, rn, rr, states=states)
    seqs = [[] for _ in range(m)]
    for jid, (l, ss, s, e) in sorted(a.placed.items(), key=lambda kv: (kv[1][0], kv[1][2])): seqs[l].append(jid)
    open(f"{CACHE}/{name}-atcs.txt", "w").write("\n".join(head + [" ".join(map(str, [len(q)] + q)) for q in seqs]) + "\n")
    rnd = random.Random(12345); rs = [[] for _ in range(m)]
    order = list(range(n)); rnd.shuffle(order)
    for j in order: rs[rnd.choice([k for k in range(m) if proc[j][k] >= 0])].append(j)
    open(f"{CACHE}/{name}-random.txt", "w").write("\n".join(head + [" ".join(map(str, [len(q)] + q)) for q in rs]) + "\n")
    return name, PM.evaluate(path, seqs), PM.evaluate(path, rs)
if __name__ == "__main__":
    with Pool(2) as pool:
        for r in pool.map(one, NAMES): print(r)
