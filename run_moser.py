"""Run the tournament and every single rule on the real-life instances of Moser et al. (2022).

Usage: python run_moser.py <folder with the .inst files>   -> results/moser.json
"""
import glob, json, os, sys, time
from multiprocessing import Pool
from engine import tournament
from moser import initial_states, objective, read

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", "moser.json")


def one(path):
    inst = read(path)
    t = time.perf_counter()
    win, res = tournament(inst, states=initial_states(inst))
    dt = time.perf_counter() - t
    rules = {}
    for r in res:
        tard, cmax = objective(inst, r.placed)
        rules[r.rule] = dict(r.metrics, score=r.score, total_tardiness=tard, makespan=cmax)
    return dict(instance=inst.name, m=inst.m, n=inst.meta["n"], seconds=dt, winner=win.rule, rules=rules)


if __name__ == "__main__":
    files = sorted(glob.glob(os.path.join(sys.argv[1], "*.inst")), key=os.path.getsize, reverse=True)
    with Pool(2) as pool:
        rows = pool.map(one, files, chunksize=1)
    rows.sort(key=lambda r: (r["instance"].split("-")[0], r["n"], r["instance"]))
    json.dump(rows, open(OUT, "w"), indent=1)
    for r in rows:
        print(f"{r['instance']:18s} n={r['n']:5d} {r['seconds']:7.2f}s winner={r['winner']}")
