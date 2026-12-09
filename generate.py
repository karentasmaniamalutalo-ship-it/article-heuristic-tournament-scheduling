"""Synthetic instance generator for multi-line food-production scheduling.

Each instance is a weekly planning batch: n orders on m identical lines, with product--line
eligibility, an asymmetric product-to-product changeover matrix, priority levels, day-level due
dates with a fixed cut-off, and a weekly preventive service per line. Due dates follow the
tardiness-factor / range scheme of Potts and Van Wassenhove (1985), as used by Lee and Pinedo
(1997):  d ~ U[C(1 - tau - R/2), C(1 - tau + R/2)], where C estimates the makespan.
No data from any company is used.
"""
from __future__ import annotations

import random

from engine import DAY, Instance, Job

CUTOFF = 720                      # due cut-off: 12 h after the start of the due day
QTY = (60, 480)                   # order quantity in units; one unit takes one minute
MEAN_P = sum(QTY) / 2             # expected processing time, minutes (270)
SEVERITY = {"low": 0.1, "high": 0.5}   # mean changeover as a share of the mean processing time
PRIORITY_MIX = (("urgent", 0.05), ("high", 0.15), ("normal", 0.70), ("low", 0.10))
SERVICE_MINUTES = 240             # weekly preventive service per line


def generate(m: int, jobs_per_line: int, tau: float, R: float, severity: str, eligibility: str,
             seed: int, service: int | None = SERVICE_MINUTES, products: int | None = None,
             n: int | None = None) -> Instance:
    rng = random.Random(seed)
    n = n or m * jobs_per_line
    P = products or max(4, n // 6)
    smean = SEVERITY[severity] * MEAN_P
    setup = [[0 if a == b else max(1, round(rng.uniform(0.5, 1.5) * smean)) for b in range(P)] for a in range(P)]

    if eligibility == "full":
        cap = [set(range(P)) for _ in range(m)]
    else:
        k = max(1, m // 2)                       # each product can be made on about half the lines
        cap = [set() for _ in range(m)]
        for a in range(P):
            for l in rng.sample(range(m), k):
                cap[l].add(a)
        for l in range(m):                       # every line can make something
            if not cap[l]:
                cap[l].add(rng.randrange(P))

    names = [name for name, _ in PRIORITY_MIX]
    shares = [share for _, share in PRIORITY_MIX]
    qty = [rng.randint(*QTY) for _ in range(n)]
    prods = [rng.randrange(P) for _ in range(n)]
    off = [setup[a][b] for a in range(P) for b in range(P) if a != b]
    c_hat = (sum(qty) + n * (sum(off) / len(off))) / m
    jobs = []
    for j in range(n):
        d = rng.uniform(c_hat * (1 - tau - R / 2), c_hat * (1 - tau + R / 2))
        due_day = max(0, int(d // DAY))
        jobs.append(Job(id=j, product=prods[j], qty=qty[j], p=qty[j], due_day=due_day,
                        due=due_day * DAY + CUTOFF, priority=rng.choices(names, shares)[0]))
    meta = dict(m=m, n=n, jobs_per_line=jobs_per_line, products=P, tau=tau, R=R, severity=severity,
                eligibility=eligibility, seed=seed, c_hat=c_hat)
    return Instance(m=m, setup=setup, cap=cap, jobs=jobs, service=service,
                    name=f"m{m}_n{n}_t{tau}_R{R}_{severity}_{eligibility}_s{seed}", meta=meta)
