"""Cross-check: the deployed system's scheduling code against the standalone engine (engine.py).

Usage:  python cross_check.py PATH/TO/SYSTEM_REPOSITORY [test|tuning|all] [limit]

For each synthetic instance, the system's own backend code (backend/scheduling.py and
backend/maintenance.py, unmodified) is run on a temporary in-memory SQLite database that holds
only that instance (sysdb.py), and engine.py is run on the same instance. Compared, for every
one of the seven rules: each order's line, changeover start, start and finish; each weekly
service booked during placement; and the five measured factors. Then the system's full
generate_schedule() (the "Build plan" action) is run and its scores and winner are compared
with engine.tournament().

The instance is mapped onto the system's calendar, read from the system's own configuration: the
plan starts at the opening of the first shift on a Monday (t = 0), and each order's due date is
its due day, with the system's daily due cut-off. Every line was last serviced in the previous
week, so no service is overdue. No company data is used.

Writes results/system_check.json.
"""
from __future__ import annotations

import copy
import json
import os
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
RESEARCH = os.path.dirname(HERE)
sys.path.insert(0, RESEARCH)
sys.path.insert(0, HERE)

import sysdb                                            # noqa: E402
from engine import DAY, RULE_NAMES, tournament         # noqa: E402
from generate import generate                          # noqa: E402

import engine                                          # noqa: E402

PLAN_START = None      # a Monday at the opening of the system's first shift (set by use_system_calendar)
CUTOFF = None          # the system's due cut-off, in minutes after that opening


def use_system_calendar(config):
    """Take the plan start and the due cut-off from the system's configuration."""
    global PLAN_START, CUTOFF
    PLAN_START = datetime.combine(datetime(2026, 1, 5).date(), config.DAY_START)     # 5 Jan 2026 is a Monday
    CUTOFF = round((datetime.combine(PLAN_START.date(), config.DUE_CUTOFF) - PLAN_START).total_seconds() / 60) % DAY
    engine.WEEK_FROM = config.DAY_START.hour * 60 + config.DAY_START.minute


def minutes(value) -> int:
    t = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    return round((t - PLAN_START).total_seconds() / 60)


def on_system_calendar(inst):
    """The same instance with due times at the system's cut-off."""
    inst = copy.deepcopy(inst)
    for j in inst.jobs:
        j.due = j.due_day * DAY + CUTOFF
    return inst


def load(db, scheduling, inst):
    """A fresh database holding only this synthetic instance. Ids: line l -> l+1, product a -> a+1,
    order j -> j+1, so the system's tie-breaks by id follow the engine's."""
    from backend import config
    c = sysdb.connect(db)
    for k, (name, start, end) in enumerate(config.SHIFTS, 1):
        c.execute("INSERT INTO shifts (id,name,starts_at,ends_at,active) VALUES (?,?,?,?,1)", (k, name, start, end))
    for l in range(inst.m):
        c.execute("INSERT INTO machines (id,name,line_name,status) VALUES (?,?,?,'idle')", (l + 1, f"M{l + 1}", f"Line {l + 1}"))
        for k in range(1, len(config.SHIFTS) + 1):
            c.execute("INSERT INTO machine_shifts (machine_id,shift_id) VALUES (?,?)", (l + 1, k))
        if inst.service:
            c.execute("INSERT INTO maintenance_policies (machine_id,duration_minutes,last_service_at) VALUES (?,?,?)",
                      (l + 1, inst.service, db.iso(PLAN_START - timedelta(days=2))))   # serviced last week
    P = len(inst.setup)
    for a in range(P):
        c.execute("INSERT INTO products (id,sku,name) VALUES (?,?,?)", (a + 1, f"P{a + 1}", f"Product {a + 1}"))
    for l in range(inst.m):
        for a in sorted(inst.cap[l]):
            c.execute("INSERT INTO machine_product_capabilities (machine_id,product_id) VALUES (?,?)", (l + 1, a + 1))
    for a in range(P):
        for b in range(P):
            if a != b:
                c.execute("INSERT INTO changeover_times (from_product_id,to_product_id,minutes) VALUES (?,?,?)",
                          (a + 1, b + 1, inst.setup[a][b]))
    entered = db.iso(PLAN_START - timedelta(days=3))
    for j in inst.jobs:
        c.execute("""INSERT INTO orders (id,reference,customer,product_id,quantity,duration_minutes,due_date,status,
                     created_at,confirmed_at,priority) VALUES (?,?,?,?,?,?,?,'pending',?,?,?)""",
                  (j.id + 1, f"J{j.id:04d}", "Synthetic", j.product + 1, j.qty, j.p,
                   (PLAN_START.date() + timedelta(days=j.due_day)).isoformat(), entered, entered, j.priority))
    scheduling.seed_scheduling_heuristics(c)
    c.commit()
    return c


def system_candidates(db, scheduling, maintenance, inst):
    """Each rule's plan laid by the system's own run_scheduling_candidate(), as generate_schedule() lays it."""
    c = load(db, scheduling, inst)
    machines = scheduling.schedulable_machines(c)
    orders = db.rows(c, """SELECT o.*, p.name product_name, p.colour FROM orders o
        JOIN products p ON p.id=o.product_id WHERE o.status NOT IN ('completed','cancelled') AND o.confirmed_at IS NOT NULL""")
    services = maintenance.service_calendar(c)
    out = {}
    for label, ranker in scheduling.tournament_candidates(c):
        vid = c.execute("INSERT INTO schedule_versions (status,created_at,created_by_role,summary) VALUES ('draft',?,?,?)",
                        (db.iso(db.now()), "planner", "check")).lastrowid
        metrics = scheduling.run_scheduling_candidate(c, machines, orders, vid, ranker, anchor=PLAN_START, services=services)
        placed, setups, svc = {}, {}, []
        for b in db.rows(c, "SELECT machine_id,order_id,to_order_id,block_type,starts_at,ends_at FROM schedule_blocks "
                            "WHERE schedule_version_id=?", (vid,)):
            if b["block_type"] == "production":
                placed[b["order_id"] - 1] = (b["machine_id"] - 1, minutes(b["starts_at"]), minutes(b["ends_at"]))
            elif b["block_type"] == "changeover":
                setups[b["to_order_id"] - 1] = minutes(b["starts_at"])
            elif b["block_type"] == "maintenance":
                svc.append((b["machine_id"] - 1, minutes(b["starts_at"]), minutes(b["ends_at"])))
        out[label] = dict(metrics=metrics,
                          placed={j: (l, setups.get(j, s), s, e) for j, (l, s, e) in placed.items()},
                          services=sorted(svc))
    c.close()
    return out


def system_build(db, scheduling, inst):
    """The system's full 'Build plan' action: every rule, scored, winner chosen."""
    c = load(db, scheduling, inst)
    res = scheduling.generate_schedule(c, "planner", anchor=PLAN_START)
    c.close()
    return {e["label"]: e["score"] for e in res["heuristic_comparison"]}, res["heuristic_used"]


KEYS = ("weighted_tardiness", "changeover_minutes", "quantity_flow", "late_orders", "forced_services")


def compare(db, scheduling, maintenance, inst):
    ri = on_system_calendar(inst)
    win, results = tournament(ri)
    sysc = system_candidates(db, scheduling, maintenance, ri)
    labels = list(sysc)                         # the system's rule order = engine.RULES order
    rep = dict(name=inst.name, n=len(inst.jobs), m=inst.m, rules={})
    for label, r in zip(labels, results):
        s = sysc[label]
        eng_svc = sorted((l, b[0], b[1]) for l, st in r.lines.items() for b in st.blocks if b[2] == "service")
        rep["rules"][r.rule] = dict(
            system_label=label,
            same_schedule=s["placed"] == r.placed,
            jobs_differing=sum(s["placed"].get(j) != r.placed.get(j) for j in r.placed),
            same_services=s["services"] == eng_svc,
            same_metrics=all(float(s["metrics"][k]) == float(r.metrics[k]) for k in KEYS),
            metrics_system={k: s["metrics"][k] for k in KEYS}, metrics_engine={k: r.metrics[k] for k in KEYS})
    scores, chosen = system_build(db, scheduling, ri)
    rep["scores_system"] = [scores[l] for l in labels]
    rep["scores_engine"] = [r.score for r in results]
    rep["same_scores"] = rep["scores_system"] == rep["scores_engine"]
    rep["winner_system"], rep["winner_engine"] = labels[RULE_NAMES.index(win.rule)], win.rule
    rep["same_winner"] = chosen == labels[RULE_NAMES.index(win.rule)]
    return rep


def instances(which):
    from run_experiments import CELLS
    for c, cell in enumerate(CELLS):
        m, jpl, tau, R, sev, el = cell
        if which in ("tuning", "all"):
            yield generate(m, jpl, tau, R, sev, el, 2_000_000 + 100 * c)
        if which in ("test", "all"):
            for k in range(5):
                yield generate(m, jpl, tau, R, sev, el, 1_000_000 + 100 * c + k)


if __name__ == "__main__":
    root = sys.argv[1]
    which = sys.argv[2] if len(sys.argv) > 2 else "tuning"
    limit = int(sys.argv[3]) if len(sys.argv) > 3 else None
    db, scheduling, maintenance = sysdb.load_backend(root)
    from backend import config
    use_system_calendar(config)
    db.set_plant_clock(PLAN_START)
    reps = []
    for i, inst in enumerate(instances(which)):
        if limit is not None and i >= limit:
            break
        reps.append(compare(db, scheduling, maintenance, inst))
        bad = [k for k, v in reps[-1]["rules"].items() if not (v["same_schedule"] and v["same_services"] and v["same_metrics"])]
        print(f"{i:4d} {inst.name:40s} schedules {'all equal' if not bad else 'DIFFER: ' + ', '.join(bad)}"
              f" | scores {'equal' if reps[-1]['same_scores'] else 'DIFFER'} | winner {'equal' if reps[-1]['same_winner'] else 'DIFFER'}",
              flush=True)
    summary = dict(instances=len(reps), rule_runs=sum(len(r["rules"]) for r in reps),
                   schedules_equal=sum(v["same_schedule"] for r in reps for v in r["rules"].values()),
                   services_equal=sum(v["same_services"] for r in reps for v in r["rules"].values()),
                   metrics_equal=sum(v["same_metrics"] for r in reps for v in r["rules"].values()),
                   scores_equal=sum(r["same_scores"] for r in reps), winners_equal=sum(r["same_winner"] for r in reps),
                   orders=sum(r["n"] for r in reps))
    print(json.dumps(summary, indent=1))
    out = os.path.join(RESEARCH, "results", f"system_check_{which}.json")
    json.dump(dict(summary=summary, instances=reps), open(out, "w"), indent=1)
