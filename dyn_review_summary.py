"""Summary of the review's disruption experiments (results/review_dynamic.json with results/dynamic.json)."""
import json, os, numpy as np
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
D = json.load(open(os.path.join(R, "review_dynamic.json")))
old = {r["seed"]: r for r in json.load(open(os.path.join(R, "dynamic.json")))}
MIN = {"4": "240", "12": "720", "48": "2880"}


def inc(x, r):
    b = r["base"]["weighted_tardiness"]
    return 100 * (x["weighted_tardiness"] - b) / b if b > 0 else None


def med(v):
    v = [x for x in v if x is not None]
    return float(np.median(v))


out = {"n": len(D), "base_positive": sum(r["base"]["weighted_tardiness"] > 0 for r in D)}
bd = {}
for h in ("4", "12", "48"):
    pol = {"wait (right-shift)": [r["grid"][h]["wait"] for r in D],
           "fit-in reallocation": [old[r["seed"]]["breakdown"][MIN[h]]["fit-in"] for r in D],
           "match-up": [r["grid"][h]["match-up"] for r in D],
           "rebuild without the line": [r["rebuild"] for r in D]}
    best = {k: 0 for k in pol}
    for i in range(len(D)):
        lo = min(pol[k][i]["weighted_tardiness"] for k in pol)
        for k in pol:
            best[k] += pol[k][i]["weighted_tardiness"] == lo
    bd[h] = {k: dict(wt_increase=med([inc(x, r) for x, r in zip(v, D)]), moved=med([x["moved"] for x in v]),
                     shift_h=med([x["start_shift_h"] for x in v]), best=best[k]) for k, v in pol.items()}
out["breakdown"] = bd
# break-even repair time at which waiting becomes worse than a rebuild (linear interpolation on the grid)
be = []
for r in D:
    rb = r["rebuild"]["weighted_tardiness"]
    prev = None
    for h in sorted(int(x) for x in r["grid"]):
        w = r["grid"][str(h)]["wait"]["weighted_tardiness"]
        if w > rb:
            be.append(h if prev is None else prev[0] + (rb - prev[1]) * (h - prev[0]) / (w - prev[1]))
            break
        prev = (h, w)
    else:
        be.append(None)
vals = [x for x in be if x is not None]
out["break_even_h"] = dict(median=float(np.median(vals)), q1=float(np.percentile(vals, 25)), q3=float(np.percentile(vals, 75)),
                           min=float(min(vals)), max=float(max(vals)), beyond_grid=sum(x is None for x in be))
by = {}
for r, x in zip(D, be):
    by.setdefault(f"tau={r['tau']}, {r['severity']} setups", []).append(x)
out["break_even_by_cell"] = {k: float(np.median([y for y in v if y is not None])) for k, v in by.items()}
# the broken line's remaining queue (hours of work) and the break-even
q = []
for r in D:
    o = old[r["seed"]]
    q.append(o.get("broken_line"))
# urgent orders
u1 = {"fit-in": [old[r["seed"]]["urgent"]["fit-in"] for r in D], "match-up": [r["urgent1_matchup"] for r in D],
      "rebuild": [old[r["seed"]]["urgent"]["rebuild"] for r in D]}
best = {k: 0 for k in u1}
for i in range(len(D)):
    lo = min(u1[k][i]["weighted_tardiness"] for k in u1)
    for k in u1:
        best[k] += u1[k][i]["weighted_tardiness"] == lo
out["urgent1"] = {k: dict(wt_increase=med([inc(x, r) for x, r in zip(v, D)]), moved=med([x["moved"] for x in v]),
                          shift_h=med([x["start_shift_h"] for x in v]), late=sum(x["focus_lateness"] > 0 for x in v), best=best[k])
                  for k, v in u1.items()}
u8 = {k: [r["urgent8"][k] for r in D] for k in ("fit-in", "match-up", "rebuild")}
best = {k: 0 for k in u8}
for i in range(len(D)):
    lo = min(u8[k][i]["weighted_tardiness"] for k in u8)
    for k in u8:
        best[k] += u8[k][i]["weighted_tardiness"] == lo
out["urgent8"] = {k: dict(wt_increase=med([inc(x, r) for x, r in zip(v, D)]), moved=med([x["moved"] for x in v]),
                          shift_h=med([x["start_shift_h"] for x in v]), urgent_late=sum(x["late"] for x in v), best=best[k])
                  for k, v in u8.items()}
json.dump(out, open(os.path.join(R, "review_dynamic_summary.json"), "w"), indent=1)
print(json.dumps(out, indent=1))
