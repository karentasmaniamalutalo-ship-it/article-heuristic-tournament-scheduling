"""Function-level check of the weekly-service slot search, on layouts with idle time.

Usage:  python service_slot_check.py PATH/TO/SYSTEM_REPOSITORY [cases]

In the static experiments no line is ever idle (every order is released at the start), so a
service that falls due can never go into idle time and the slot search is not exercised by
cross_check.py. This script exercises it directly: random lines with gaps, changeovers and
other lines' services are written into a temporary database, and the system's
maintenance.find_service_slot() is compared with engine._find_service_slot() on the same
window. Writes results/system_check_service_slots.json.
"""
from __future__ import annotations

import json
import os
import random
import sys
from datetime import timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
RESEARCH = os.path.dirname(HERE)
sys.path.insert(0, RESEARCH)
sys.path.insert(0, HERE)

import sysdb                                   # noqa: E402
from engine import DAY, Line, _find_service_slot  # noqa: E402
import cross_check                            # noqa: E402


def random_case(rng):
    m = rng.randint(2, 4)
    layout = {}
    for l in range(m):
        t, blocks = rng.randint(0, 600), []
        while t < 7 * DAY:
            if rng.random() < 0.5:                                   # a changeover in front of a job
                co = rng.randint(10, 120)
                blocks.append((t, t + co, "setup"))
                t += co
            p = rng.randint(60, 600)
            blocks.append((t, t + p, "job"))
            t += p + (rng.choice([0, 0, rng.randint(30, 900)]))      # sometimes idle time after it
        layout[l] = blocks
    services = []                                                    # other lines' services already booked
    for l in range(1, m):
        if rng.random() < 0.7:
            s = rng.randint(0, 6 * DAY)
            services.append((l, s, s + rng.choice((90, 240))))
    duration = rng.choice((90, 120, 240))
    latest = rng.randint(DAY, 7 * DAY)
    earliest = rng.choice((0, rng.randint(0, latest - 60)))
    return m, layout, services, duration, earliest, latest


def run(root, cases=2000, seed=11):
    db, scheduling, maintenance = sysdb.load_backend(root)
    from backend import config
    cross_check.use_system_calendar(config)
    PLAN_START, minutes = cross_check.PLAN_START, cross_check.minutes
    db.set_plant_clock(PLAN_START)
    rng = random.Random(seed)
    results = dict(cases=0, equal=0, found=0, clashing_choice=0, beside_choice=0, mismatches=[])
    for case in range(cases):
        m, layout, services, duration, earliest, latest = random_case(rng)
        c = sysdb.connect(db)
        for l in range(m):
            c.execute("INSERT INTO machines (id,name,line_name,status) VALUES (?,?,?,'idle')", (l + 1, f"M{l + 1}", f"Line {l + 1}"))
        vid = c.execute("INSERT INTO schedule_versions (status,created_at,created_by_role,summary) VALUES ('draft',?,?,?)",
                        (db.iso(PLAN_START), "planner", "check")).lastrowid
        at = lambda x: PLAN_START + timedelta(minutes=x)
        kind = {"setup": "changeover", "job": "production"}
        for l, blocks in layout.items():
            for s, e, k in blocks:
                scheduling.add_block(c, l + 1, kind[k], at(s), at(e), k, "", "#000", schedule_version_id=vid)
        for l, s, e in services:
            scheduling.add_block(c, l + 1, "maintenance", at(s), at(e), "Maintenance", "", "#000", schedule_version_id=vid)
        got = maintenance.find_service_slot(c, vid, 1, duration, at(earliest), at(latest))
        c.close()
        line = Line(0, blocks=[(s, e, k, None) for s, e, k in layout[0]])
        mine = _find_service_slot(line, duration, earliest, latest, [(s, e) for _, s, e in services])
        theirs = None if got is None else (minutes(got["starts_at"]), minutes(got["ends_at"]))
        results["cases"] += 1
        results["found"] += theirs is not None
        if theirs is not None:
            results["clashing_choice"] += "another line's service" in got["where"]
            results["beside_choice"] += "idle time between runs" not in got["where"]
        if theirs == mine:
            results["equal"] += 1
        elif len(results["mismatches"]) < 20:
            results["mismatches"].append(dict(case=case, system=theirs, engine=mine))
    return results


if __name__ == "__main__":
    res = run(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2000)
    print(json.dumps({k: v for k, v in res.items() if k != "mismatches"}, indent=1), res["mismatches"][:5])
    json.dump(res, open(os.path.join(RESEARCH, "results", "system_check_service_slots.json"), "w"), indent=1)
