"""Research version of the scheduling engine (no database).

This module re-implements, in plain Python, the sequencing logic of the production planning
system described in the article, so that it can be run on synthetic and public benchmark
instances. It mirrors:

* the seven default ranking rules (Balanced, Priority then due date, EDD, SPT, Minimum
  changeover, and ATCS with (k1, k2) = (2, 1) and (1, 2));
* greedy list scheduling: the line that falls free first takes its next job -- a job already
  begun on it, else a waiting urgent order in its turn, else the job the rule ranks best among
  the jobs it is eligible for;
* sequence-dependent changeovers placed straight in front of the job (none for a line's first
  job or for the same product), on a continuous calendar (three shifts every day);
* the weekly-service check: a line about to start work on or after the opening of the week's
  last day, with no service yet that week, gets one in idle time already given that week if a
  slot exists; otherwise the service is displaced to the next week and counted. Among the idle
  slots, the system prefers one that does not coincide with another line's service (one crew),
  then one next to a changeover or at the edge of a production day, then the earliest;
* the five scoring factors, min--max normalised across the candidates, weighted, rounded and
  summed exactly as the system does, with ties going to the earlier candidate.

Times are integer minutes from the planning start t = 0, the opening of the first shift on a
Monday; production days run 24 hours from that opening, every day, as on the system's calendar of
three shifts. Weeks for the service check are calendar weeks from Monday 00:00, as in the system:
WEEK_FROM is the time from Monday 00:00 to t = 0. It only matters for a check that falls before
the first shift opens on a Monday, which no instance in the experiments reaches, and
system_check/cross_check.py sets it from the system's own shift calendar.

Checked against the deployed system's own code: system_check/cross_check.py.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

DAY = 1440
WEEK = 7 * DAY
LAST_DAY_OF_WEEK = 6          # services must be found before the opening of the 7th day
DRIFT = 5                     # a start that moves by more than this many minutes counts as moved
WEEK_FROM = 0                 # minutes from Monday 00:00 to t = 0 (see the module docstring)
PRIORITY_WEIGHTS = {"urgent": 4.0, "high": 2.0, "normal": 1.0, "low": 0.5}
PRIORITY_BAND_SHIFT = {"urgent": 2, "high": 1, "normal": 0, "low": -1}
DEFAULT_WEIGHTS = {"tardiness": 2.0, "changeover": 1.0, "throughput": 1.0, "maintenance": 1.0, "stability": 1.0}
FACTORS = (("tardiness", "weighted_tardiness"), ("changeover", "changeover_minutes"),
           ("throughput", "quantity_flow"), ("maintenance", "forced_services"),
           ("stability", "moved_from_active"))


@dataclass
class Job:
    id: int
    product: int
    qty: int
    p: object                 # minutes (int), or a list of minutes per line (unrelated machines)
    due_day: int              # due date as a day index (the system works with dates)
    due: int                  # due time in minutes: the due day's cut-off
    priority: str = "normal"
    lines: object = None      # optional set of eligible lines for this job (job-level eligibility)

    def minutes(self, line: int) -> int:
        return self.p if isinstance(self.p, int) else self.p[line]

    @property
    def w(self) -> float:
        return PRIORITY_WEIGHTS[self.priority]

    @property
    def mean_minutes(self) -> float:
        return float(self.p) if isinstance(self.p, int) else sum(self.p) / len(self.p)


@dataclass
class Instance:
    m: int
    setup: list               # setup[a][b] minutes, product a -> b
    cap: list                 # cap[line] = set of products the line can make
    jobs: list
    service: int | None = 240 # weekly service minutes per line; None = no maintenance modelled
    name: str = ""
    meta: dict = field(default_factory=dict)
    setup_by_line: list | None = None   # optional setup[line][a][b] (machine-dependent changeovers)

    def s(self, a, b, line=None) -> int:
        if a is None or b is None or a == b:
            return 0
        if self.setup_by_line is not None:
            return self.setup_by_line[line][a][b]
        return self.setup[a][b]

    def eligible(self, job, line) -> bool:
        return (line in job.lines) if job.lines is not None else (job.product in self.cap[line])

    @property
    def avg_setup(self) -> float:
        mats = self.setup_by_line if self.setup_by_line is not None else [self.setup]
        vals = [mx[a][b] for mx in mats for a in range(len(mx)) for b in range(len(mx)) if a != b]
        return sum(vals) / len(vals) if vals else 1.0


class Line:
    __slots__ = ("line", "free_at", "product", "blocks", "service_weeks")

    def __init__(self, line: int, free_at: int = 0, product=None, blocks=None):
        self.line = line
        self.free_at = free_at
        self.product = product
        self.blocks = list(blocks or [])   # (start, end, kind, job_id)
        self.service_weeks = set()


# ----------------------------------------------------------------------------- ranking rules
class Ctx:
    __slots__ = ("inst", "product", "t", "line", "earliest_due_day", "avg_p", "avg_s")


def rank_balanced(job, c):
    tr = c.inst.s(c.product, job.product, c.line)
    slack = job.due_day - c.earliest_due_day
    band = 0 if slack <= 0 else 1 if slack <= 1 else 2 if slack <= 3 else 3
    band = max(0, band - PRIORITY_BAND_SHIFT[job.priority])
    staying = 0 if tr == 0 else 1
    return (band, -job.w, staying, tr, slack, job.id)


def rank_priority_then_due(job, c):
    return (-job.w, job.due_day, job.id)


def rank_edd(job, c):
    return (job.due_day, job.id)


def rank_spt(job, c):
    return (job.minutes(c.line), job.id)


def rank_min_changeover(job, c):
    return (c.inst.s(c.product, job.product, c.line), job.due_day, job.id)


def make_atcs(k1: float, k2: float):
    def rank(job, c):
        minutes = job.minutes(c.line)
        tr = c.inst.s(c.product, job.product, c.line)
        slack = max(0.0, (job.due - c.t) - minutes)
        index = job.w * (1.0 / minutes) * math.exp(-slack / (k1 * c.avg_p)) * math.exp(-tr / (k2 * c.avg_s))
        return (-index, job.id)
    return rank


RULES = [
    ("Balanced", rank_balanced),
    ("Priority, then due date", rank_priority_then_due),
    ("EDD", rank_edd),
    ("SPT", rank_spt),
    ("Minimum changeover", rank_min_changeover),
    ("ATCS (k1=2, k2=1)", make_atcs(2.0, 1.0)),
    ("ATCS (k1=1, k2=2)", make_atcs(1.0, 2.0)),
]
RULE_NAMES = [name for name, _ in RULES]


# ----------------------------------------------------------------------------- maintenance
def _find_service_slot(line: Line, duration: int, earliest: int, latest: int, crew: list):
    """The idle stretch of `duration` on the line within [earliest, latest], inside one production
    day, chosen as the system chooses it: each gap offers the position straight after what
    precedes it and straight before what follows; a position that does not coincide with another
    line's service (one crew) comes first, then one next to a changeover or at the edge of the
    production day, then the earliest. None if the line has no such idle stretch."""
    if latest - earliest < duration:
        return None
    blocks = sorted((b for b in line.blocks if b[1] > earliest and b[0] < latest), key=lambda b: b[0])
    others = [(cs, ce) for cs, ce in crew if ce > earliest and cs < latest]
    setups = [(b[0], b[1]) for b in blocks if b[2] == "setup"]
    candidates = []
    day = earliest // DAY
    while day * DAY < latest:
        opening, closing = day * DAY, (day + 1) * DAY
        low, high = max(earliest, opening), min(latest, closing)
        if high - low >= duration:
            gaps, cursor = [], low
            for b in blocks:
                s, e = b[0], b[1]
                if e <= low or s >= high:
                    continue
                if s - cursor >= duration:
                    gaps.append((cursor, s))
                cursor = max(cursor, e)
            if high - cursor >= duration:
                gaps.append((cursor, high))
            for gs, ge in gaps:
                for start in dict.fromkeys((gs, ge - duration)):
                    end = start + duration
                    clash = any(cs < end and ce > start for cs, ce in others)
                    beside = (any(se == start for _, se in setups) or any(ss == end for ss, _ in setups)
                              or start == opening or end == closing)
                    candidates.append((clash, not beside, start, end))
        day += 1
    if not candidates:
        return None
    best = min(candidates, key=lambda c: (c[0], c[1], c[2]))
    return (best[2], best[3])


def _service_check(inst: Instance, line: Line, begins: int, now: int, crew: list) -> int:
    week = (begins + WEEK_FROM) // WEEK          # the calendar week (Monday 00:00) it begins in
    if week in line.service_weeks:
        return 0
    if begins < week * WEEK + LAST_DAY_OF_WEEK * DAY:
        return 0
    line.service_weeks.add(week)
    slot = _find_service_slot(line, inst.service, max(now, week * WEEK), begins, crew)
    if slot:
        line.blocks.append((slot[0], slot[1], "service", None))
        crew.append(slot)
        return 0
    return 1


# ----------------------------------------------------------------------------- list scheduling
@dataclass
class Result:
    rule: str
    placed: dict              # job id -> (line, setup_start, start, end)
    lines: dict               # line id -> Line
    metrics: dict
    score: float = 0.0
    breakdown: dict = field(default_factory=dict)


def build(inst: Instance, rule_name: str, rule, jobs=None, states=None, pinned=None, urgent_turn=None,
          now: int = 0, fixed=None, offline=()) -> Result:
    """Greedy list scheduling of `jobs` (default: all) with one ranking rule.

    states: line id -> Line, the lines' state at the start (default: all lines free at `now`).
    pinned: job id -> line, jobs already begun on a line (resumed there first).
    urgent_turn: job id -> sort key, the order in which urgent jobs are taken.
    fixed: job id -> (line, setup_start, start, end), work already done or running (kept as is).
    offline: lines that take no work.
    """
    jobs = list(inst.jobs if jobs is None else jobs)
    pinned = dict(pinned or {})
    if states is None:
        states = {l: Line(l, now) for l in range(inst.m)}
    states = {l: Line(st.line, st.free_at, st.product, st.blocks) for l, st in states.items() if l not in offline}
    pinned = {j: l for j, l in pinned.items() if l in states}
    if urgent_turn is None:
        urgent_turn = {j.id: (1, j.due_day, j.id) for j in jobs if j.priority == "urgent" and j.id not in pinned}
    outstanding = {j.id: j for j in jobs}
    crew = [(b[0], b[1]) for st in states.values() for b in st.blocks if b[2] == "service"]
    ctx = Ctx()
    ctx.inst = inst
    ctx.earliest_due_day = min(j.due_day for j in jobs) if jobs else 0
    ctx.avg_p = (sum(j.mean_minutes for j in jobs) / len(jobs)) if jobs else 1.0
    ctx.avg_s = inst.avg_setup or 1.0
    placed = dict(fixed or {})
    forced = 0
    total_co = 0
    order = sorted(states)
    elig = {l: [j for j in jobs if (pinned[j.id] == l if j.id in pinned else inst.eligible(j, l))] for l in order}
    # Each line's choice depends only on its own state and on which jobs are left, so it is cached
    # and recomputed only when that line was just used or the job it chose was taken by another line.
    # This gives exactly the same schedule as recomputing every line at every step.
    cache = {}
    while outstanding:
        best = None
        for l in order:
            st = states[l]
            if l not in cache:
                eligible = [j for j in elig[l] if j.id in outstanding]
                elig[l] = eligible
                if not eligible:
                    cache[l] = None
                    continue
                ctx.product, ctx.t, ctx.line = st.product, st.free_at, l
                resumed = [j for j in eligible if pinned.get(j.id) == l]
                urgent = [j for j in eligible if j.id in urgent_turn]
                if resumed:
                    job = min(resumed, key=lambda j: rule(j, ctx))
                    cand = (st.free_at, 0, rule(job, ctx))
                elif urgent:
                    job = min(urgent, key=lambda j: urgent_turn[j.id])
                    cand = (st.free_at, 1, urgent_turn[job.id])
                else:
                    job = min(eligible, key=lambda j: rule(j, ctx))
                    cand = (st.free_at, 2, rule(job, ctx))
                cache[l] = (cand, job)
            if cache[l] is None:
                continue
            cand, job = cache[l]
            if best is None or cand < best[0]:
                best = (cand, l, job)
        if best is None:
            raise ValueError("No available line can run the remaining jobs.")
        _, l, job = best
        for k in list(cache):
            if k == l or (cache[k] is not None and cache[k][1].id == job.id):
                del cache[k]
        st = states[l]
        co = inst.s(st.product, job.product, l)
        if inst.service:
            forced += _service_check(inst, st, st.free_at, now, crew)
        setup_start = st.free_at
        start = setup_start + co
        end = start + job.minutes(l)
        if co:
            st.blocks.append((setup_start, start, "setup", job.id))
            total_co += co
        st.blocks.append((start, end, "job", job.id))
        st.free_at, st.product = end, job.product
        placed[job.id] = (l, setup_start, start, end)
        del outstanding[job.id]
    metrics = evaluate(inst, placed, total_co=total_co, forced=forced)
    return Result(rule_name, placed, states, metrics)


def evaluate(inst: Instance, placed: dict, total_co=None, forced=0, t0: int = 0) -> dict:
    tard = 0.0
    late = 0
    flow = 0.0
    # Summed in order-number order, as the system sums them: flow time is a float, so the order of
    # the sum can move its rounding to 0.1.
    unknown = set(placed) - {j.id for j in inst.jobs}
    if unknown:
        raise KeyError(f"placed jobs not in the instance: {sorted(unknown)[:5]}")
    for job in sorted(inst.jobs, key=lambda j: j.id):
        if job.id not in placed:
            continue
        l, ss, s, e = placed[job.id]
        if e > job.due:
            tard += job.w * (e - job.due)
            late += 1
        flow += (job.qty / 1000.0) * max(0.0, (e - t0) / 60.0)
    if total_co is None:
        total_co = sum(s - ss for (l, ss, s, e) in placed.values())
    return {"weighted_tardiness": round(tard), "late_orders": late, "changeover_minutes": total_co,
            "quantity_flow": round(flow, 1), "forced_services": forced, "moved_from_active": 0,
            "makespan": max((e for (_, _, _, e) in placed.values()), default=0)}


def moved_against(placed: dict, active: dict, jobs=None) -> tuple[int, int]:
    """(jobs moved, total absolute start shift in minutes) relative to an active plan."""
    moved, shift = 0, 0
    for jid, (l, ss, s, e) in placed.items():
        if jobs is not None and jid not in jobs:
            continue
        if jid not in active:
            continue
        al, ass, a_s, ae = active[jid]
        shift += abs(s - a_s)
        if l != al or abs(s - a_s) > DRIFT:
            moved += 1
    return moved, shift


# ----------------------------------------------------------------------------- scoring
def score_candidates(results: list, weights: dict = DEFAULT_WEIGHTS) -> None:
    active = [(k, metric) for k, metric in FACTORS if float(weights.get(k, 0.0)) > 0]
    total_weight = sum(float(weights[k]) for k, _ in active) or 1.0
    spans = {}
    for k, metric in active:
        vals = [float(r.metrics.get(metric) or 0) for r in results]
        lo, hi = min(vals), max(vals)
        spans[k] = (lo, hi - lo)
    for r in results:
        total = 0.0
        bd = {}
        for k, metric in active:
            w = float(weights[k])
            raw = float(r.metrics.get(metric) or 0)
            lo, span = spans[k]
            share = 0.0 if span <= 0 else (raw - lo) / span
            pts = round(100.0 * w * share / total_weight, 1)
            total += pts
            bd[k] = pts
        r.score = round(total, 1)
        r.breakdown = bd


def tournament(inst: Instance, rules=RULES, weights=DEFAULT_WEIGHTS, active=None, **kw):
    """Run every rule, score the candidates together, return (winner, all results)."""
    results = []
    for name, rule in rules:
        r = build(inst, name, rule, **kw)
        if active is not None:
            r.metrics["moved_from_active"], r.metrics["start_shift"] = moved_against(r.placed, active)
        results.append(r)
    score_candidates(results, weights)
    winner = min(results, key=lambda r: r.score)
    return winner, results


# ----------------------------------------------------------------------------- feasibility check
def check(inst: Instance, placed: dict, jobs=None, offline_windows=None) -> None:
    """Raise if a schedule breaks a hard constraint (used in the tests)."""
    by_id = {j.id: j for j in inst.jobs}
    ids = [j.id for j in (jobs if jobs is not None else inst.jobs)]
    assert set(ids) <= set(placed), "not every job is scheduled"
    per_line = {}
    for jid, (l, ss, s, e) in placed.items():
        job = by_id[jid]
        assert inst.eligible(job, l), f"job {jid} on ineligible line {l}"
        assert e - s == job.minutes(l), f"job {jid} has the wrong duration"
        per_line.setdefault(l, []).append((ss, s, e, job.product, jid))
    for l, items in per_line.items():
        items.sort()
        prev_end, prev_prod = None, None
        for ss, s, e, prod, jid in items:
            if prev_end is not None:
                assert ss >= prev_end, f"overlap on line {l} at job {jid}"
                assert s - ss >= inst.s(prev_prod, prod, l), f"changeover too short before job {jid}"
            prev_end, prev_prod = e, prod
