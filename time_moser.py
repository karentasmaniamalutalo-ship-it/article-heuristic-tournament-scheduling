"""Single-process run time of one tournament per real-life instance -> results/moser_timing.json"""
import glob, json, os, sys, time
from engine import tournament
from moser import initial_states, read
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", "moser_timing.json")
rows = {}
for f in sorted(glob.glob(os.path.join(sys.argv[1], "*.inst"))):
    inst = read(f)
    t = time.perf_counter()
    tournament(inst, states=initial_states(inst))
    rows[inst.name] = time.perf_counter() - t
json.dump(rows, open(OUT, "w"), indent=1)
print(json.dumps({k: round(v, 3) for k, v in rows.items()}, indent=0))
