"""Repair policies for disruptions to a confirmed plan.

* Urgent order -- fit-in insertion by the system's rule: on each capable line, first on a line
  not running, otherwise straight after the job running now (behind urgent orders already waiting
  at the front of the queue); only that line's later jobs move, and only later. The order is kept
  on the line where it is on time and finishes soonest. Compared with a full rebuild: the
  tournament re-run over all unstarted work, with stability against the confirmed plan scored.
* Breakdown -- the line goes offline at t_e for D minutes and the job running on it is paused.
  (A) wait: the paused job and the line's queue resume after the repair; (B) fit-in reallocation:
  the line's unstarted jobs are fitted onto capable lines still up, one by one (urgent first, then
  by due date), each inserted in due-date order among the jobs still to come there and kept on the
  line where it is on time, makes fewest other jobs late, moves fewest jobs, and finishes soonest;
  the paused job keeps its line; (C) full rebuild with the line offline.
"""
from __future__ import annotations

from engine import DRIFT, Job, Line, evaluate, moved_against, tournament


def split(placed: dict, t_e: int):
    """Per line: (done, running, queued) lists of (setup_start, start, end, job id), by start."""
    per = {}
    for jid, (l, ss, s, e) in placed.items():
        per.setdefault(l, []).append((ss, s, e, jid))
    out = {}
    for l, items in per.items():
        items.sort()
        done = [x for x in items if x[2] <= t_e]
        running = [x for x in items if x[0] <= t_e < x[2]]
        queued = [x for x in items if x[0] > t_e]
        out[l] = (done, running[0] if running else None, queued)
    return out


def _relay(inst, line, seq, ready, prev_prod, by_id, old):
    """Lay `seq` (job ids) on `line` from `ready`: later, never earlier than before."""
    res = {}
    t, prod = ready, prev_prod
    for jid in seq:
        job = by_id[jid]
        ss = t if jid not in old else max(old[jid][1], t)
        s = ss + inst.s(prod, job.product)
        e = s + job.minutes(line)
        res[jid] = (line, ss, s, e)
        t, prod = e, job.product
    return res


def _line_view(inst, plan, line, t_e, by_id):
    parts = split(plan, t_e).get(line, ([], None, []))
    done, running, queued = parts
    if running:
        ready, prev = running[2], by_id[running[3]].product
    else:
        ready = t_e
        prev = by_id[done[-1][3]].product if done else None
    return done, running, queued, ready, prev


def fit_urgent(inst, plan: dict, job: Job, t_e: int, by_id: dict, offline=()):
    best = None
    for l in range(inst.m):
        if l in offline or job.product not in inst.cap[l]:
            continue
        done, running, queued, ready, prev = _line_view(inst, plan, l, t_e, by_id)
        front = []
        for q in queued:                         # behind urgent orders already waiting at the front
            if by_id[q[3]].priority == "urgent":
                front.append(q)
            else:
                break
        if front:
            ready, prev = front[-1][2], by_id[front[-1][3]].product
        rest = [q[3] for q in queued[len(front):]]
        laid = _relay(inst, l, [job.id] + rest, ready, prev, by_id, plan)
        finish = laid[job.id][3]
        key = (finish > job.due, finish, l)
        if best is None or key < best[0]:
            best = (key, laid)
    new = dict(plan)
    new.update(best[1])
    return new


def fit_job(inst, plan: dict, job: Job, t_e: int, by_id: dict, offline=()):
    """Fit one non-urgent job in due-date order among the jobs still to come on the best line."""
    best = None
    late_before = {jid for jid, (l, ss, s, e) in plan.items() if e > by_id[jid].due}
    for l in range(inst.m):
        if l in offline or job.product not in inst.cap[l]:
            continue
        done, running, queued, ready, prev = _line_view(inst, plan, l, t_e, by_id)
        ids = [q[3] for q in queued]
        pos = next((i for i, jid in enumerate(ids) if (by_id[jid].priority != "urgent"
                                                       and by_id[jid].due_day > job.due_day)), len(ids))
        keep = ids[:pos]
        if keep:
            last = plan[keep[-1]]
            ready2, prev2 = last[3], by_id[keep[-1]].product
        else:
            ready2, prev2 = ready, prev
        laid = _relay(inst, l, [job.id] + ids[pos:], ready2, prev2, by_id, plan)
        finish = laid[job.id][3]
        newly_late = sum(1 for jid, v in laid.items() if jid != job.id and v[3] > by_id[jid].due and jid not in late_before)
        moved = sum(1 for jid, v in laid.items() if jid != job.id and (abs(v[2] - plan[jid][2]) > DRIFT))
        key = (finish > job.due, newly_late, moved, finish, l)
        if best is None or key < best[0]:
            best = (key, laid)
    if best is None:
        return None
    new = dict(plan)
    new.update(best[1])
    return new


def rebuild(inst, plan: dict, t_e: int, by_id: dict, extra=(), offline=(), drop=()):
    """Re-run the tournament over all unstarted work (plus `extra` jobs) from t_e."""
    parts = split(plan, t_e)
    fixed, states, queued_ids = {}, {}, []
    for l in range(inst.m):
        done, running, queued = parts.get(l, ([], None, []))
        for x in done + ([running] if running else []):
            if x[3] not in drop:
                fixed[x[3]] = plan[x[3]]
        if l in offline:
            queued_ids += [q[3] for q in queued]
            continue
        if running:
            states[l] = Line(l, running[2], by_id[running[3]].product)
        else:
            states[l] = Line(l, t_e, by_id[done[-1][3]].product if done else None)
        queued_ids += [q[3] for q in queued]
    jobs = [by_id[j] for j in queued_ids if j not in drop] + list(extra)
    turn = {j.id: ((0, plan[j.id][2], j.id) if j.id in plan and j.id not in drop else (1, j.due_day, j.id))
            for j in jobs if j.priority == "urgent"}
    active = {jid: v for jid, v in plan.items() if jid not in drop}
    winner, results = tournament(inst, jobs=jobs, states=states, urgent_turn=turn, now=t_e,
                                 fixed=fixed, offline=offline, active=active)
    return winner.placed, winner


def outcome(inst, plan_before: dict, plan_after: dict, by_id: dict, t_e: int, focus=None):
    m = evaluate(inst, plan_after)
    unstarted = {jid for jid, (l, ss, s, e) in plan_before.items() if ss > t_e}
    moved, shift = moved_against({k: v for k, v in plan_after.items() if k in unstarted}, plan_before)
    out = {"weighted_tardiness": m["weighted_tardiness"], "late_orders": m["late_orders"],
           "changeover_minutes": m["changeover_minutes"], "moved": moved, "start_shift_h": shift / 60.0,
           "makespan": m["makespan"]}
    if focus is not None:
        e = plan_after[focus.id][3]
        out["focus_lateness"] = max(0, e - focus.due)
    return out
