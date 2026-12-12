#!/bin/bash
# Cicirello's 120 instances, best of 10 runs of 15 s: runs 0-4 with the filter at the 95th percentile, runs 5-9 at the 99th.
# Results are saved run by run, so an interrupted job resumes. Then merged into results/cicirello_15s_x10.json.
cd "$(dirname "$0")"
FILT=95 python3 run_cicirello.py 15 0 5 8 0 400 ./ils results/cicirello_f95.jsonl
FILT=99 python3 run_cicirello.py 15 5 10 8 0 400 ./ils results/cicirello_f99.jsonl
python3 -c "
import json
rows = [json.loads(l) for f in ('results/cicirello_f95.jsonl', 'results/cicirello_f99.jsonl') for l in open(f) if l.strip()]
assert len({(r['k'], r['run']) for r in rows}) == len(rows) == 1200
json.dump(rows, open('results/cicirello_15s_x10.json', 'w'))
best = {}
for r in rows: best[r['k']] = min(best.get(r['k'], 1e18), r['obj'])
print('optimal (best of 10):', sum(best[r['k']] == r['opt'] for r in rows if r['run'] == 0), 'of 120')
"
