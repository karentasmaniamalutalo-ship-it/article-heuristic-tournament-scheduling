"""Cicirello's 120 instances, several runs per instance, saved run by run so an interrupted job can resume.
Usage: python cic_resume.py <time_limit_s> <run_from> <run_to_exclusive> <destroy> <temp> <restart_after> <binary> <out.jsonl>
Seeds are 100 * instance + run, as in cic2_runs.py. Options for the binary come from the environment."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import HERE, PKG, BIN, INPUTS, RESULTS, CICIRELLO_DIR, IPSDSDD_DIR, MOSER_DIR  # noqa: E402,F401
import json, os, subprocess, sys, time
from multiprocessing import Pool
sys.path.insert(0, PKG); import cicirello as C
OPT = C.load_optimal(os.path.join(PKG, "benchmarks", "cicirello_optimal.txt"))
tlim, r0, r1, dsz, tf, restart, BIN, OUT = float(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5], sys.argv[6], sys.argv[7], sys.argv[8]
OPTS = {k: os.environ[k] for k in ("BLK", "CAND", "CANDMIN", "SEPBLK", "MS", "FILT", "FILTOR", "PR", "ALT", "LEARN") if k in os.environ}


def run(a):
    k, r = a
    t = time.perf_counter()
    out = subprocess.run([BIN, str(tlim), str(100 * k + r), dsz, tf, "0", restart, "0"], stdin=open(os.path.join(INPUTS, "cicirello", f"{k}.txt")), capture_output=True, text=True, check=True).stdout.split("\n")
    wall = time.perf_counter() - t
    seq = list(map(int, out[1].split()))[1:]
    z = C.objective(os.path.join(CICIRELLO_DIR, f"wt_sds_{k}.instance"), seq)
    assert abs(z - float(out[0].split()[0])) < 1e-6 and sorted(seq) == list(range(60))
    return dict(k=k, run=r, obj=z, opt=OPT[k], iters=int(out[0].split()[2]), t_best=float(out[0].split()[3]), wall=wall, options=OPTS, binary=os.path.basename(BIN))


if __name__ == "__main__":
    done = set()
    if os.path.exists(OUT):
        for line in open(OUT):
            if line.strip(): d = json.loads(line); done.add((d["k"], d["run"]))
    todo = [(k, r) for r in range(r0, r1) for k in range(1, 121) if (k, r) not in done]
    print(f"{len(done)} runs already done, {len(todo)} to go", flush=True)
    with Pool(2) as pool, open(OUT, "a") as f:
        for row in pool.imap_unordered(run, todo, chunksize=1):
            f.write(json.dumps(row) + "\n"); f.flush()
    print("finished", flush=True)
