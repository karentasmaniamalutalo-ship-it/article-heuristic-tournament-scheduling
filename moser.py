"""Reader for the instance files of Moser, Musliu, Schaerf and Winter (2022), Zenodo 10.5281/zenodo.4118241.

Format: header counts; due dates (seconds; 2^63-1 = no due date); one material per job (1..M);
processing times per job and machine (-1 = not eligible); per machine, an (M+1) x (M+1) setup matrix
whose index 0 is the dummy job (row 0: initial setups before a machine's first job; column 0:
clearing times after its last job). Times are kept in seconds. Every job gets the normal priority
(weight 1), so weighted tardiness equals total tardiness, and a nominal quantity of 1000 units, so the
flow criterion equals total completion time up to a constant factor.
"""
from __future__ import annotations

from engine import Instance, Job, Line

NO_DUE = 9223372036854775807
DAY_S = 86400
FAR = 10 ** 15


def read(path: str) -> Instance:
    lines = [l.strip() for l in open(path)]
    get = lambda key: int(next(l for l in lines if l.startswith(key)).split(":")[1])
    m, M, n = get("Machines"), get("Materials"), get("Jobs")
    i_due = lines.index("Due Dates:") + 1
    due = [int(x) for x in lines[i_due].split()]
    i_mat = lines.index("Materials:", i_due) + 1
    mats = [int(x) for x in lines[i_mat].split()]
    i_p = lines.index("Processing Times:") + 1
    proc = [[int(x) for x in lines[i_p + j].split()] for j in range(n)]
    setup = []
    for k in range(m):
        i_s = lines.index(f"Machine {k}:") + 1
        setup.append([[int(x) for x in lines[i_s + a].split()] for a in range(M + 1)])
    assert len(due) == n and len(mats) == n and all(len(r) == m for r in proc)
    jobs = []
    for j in range(n):
        ok = {l for l in range(m) if proc[j][l] >= 0}
        mean_p = round(sum(proc[j][l] for l in ok) / len(ok))
        d = FAR if due[j] == NO_DUE else due[j]
        jobs.append(Job(id=j, product=mats[j], qty=1000, p=[proc[j][l] if l in ok else mean_p for l in range(m)],
                        due_day=d // DAY_S, due=d, priority="normal", lines=ok))
    name = path.rsplit("/", 1)[-1].replace(".inst", "")
    return Instance(m=m, setup=[], cap=[set() for _ in range(m)], jobs=jobs, service=None, name=name,
                    meta=dict(m=m, n=n, materials=M, no_due=sum(x == NO_DUE for x in due)), setup_by_line=setup)


def initial_states(inst: Instance) -> dict:
    """Every machine starts in the dummy state 0, so its first job pays the initial setup."""
    return {l: Line(l, 0, 0) for l in range(inst.m)}


def objective(inst: Instance, placed: dict) -> tuple[int, int]:
    """Moser et al.'s lexicographic objective: (total tardiness, makespan including clearing times)."""
    by_id = {j.id: j for j in inst.jobs}
    tard = sum(max(0, e - by_id[jid].due) for jid, (l, ss, s, e) in placed.items())
    last = {}
    for jid, (l, ss, s, e) in placed.items():
        if l not in last or e > last[l][0]:
            last[l] = (e, by_id[jid].product)
    cmax = max(e + inst.setup_by_line[l][prod][0] for l, (e, prod) in last.items())
    return tard, cmax
