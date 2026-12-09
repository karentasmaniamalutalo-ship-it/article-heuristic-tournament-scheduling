"""Exact minimum total priority-weighted tardiness for small instances, by exhaustive search.

Lines are identical apart from eligibility and every line starts empty at t = 0, so the cost of
a set of jobs on a line does not depend on the line. The optimum is therefore the minimum, over
all eligible assignments of jobs to lines, of the sum of each line's optimal single-line cost;
each single-line optimum is found by depth-first branch and bound over job orders and cached by
job set. Tardiness is a regular objective, so schedules without inserted idle time suffice.
Maintenance is not modelled in these instances.
"""
from __future__ import annotations

import itertools


def single_line_optimum(inst, jobs) -> float:
    best = [float("inf")]
    order = sorted(jobs, key=lambda j: (j.due, j.id))

    def dfs(t, prod, remaining, cost):
        if cost >= best[0]:
            return
        if not remaining:
            best[0] = cost
            return
        for i, j in enumerate(remaining):
            end = t + inst.s(prod, j.product) + j.p
            dfs(end, j.product, remaining[:i] + remaining[i + 1:], cost + j.w * max(0, end - j.due))

    dfs(0, None, order, 0.0)
    return best[0]


def optimum(inst) -> float:
    jobs = inst.jobs
    choices = [[l for l in range(inst.m) if j.product in inst.cap[l]] for j in jobs]
    cache = {}

    def cost(mask):
        if mask not in cache:
            cache[mask] = single_line_optimum(inst, [jobs[i] for i in range(len(jobs)) if mask >> i & 1])
        return cache[mask]

    best = float("inf")
    seen = set()
    for assign in itertools.product(*choices):
        masks = [0] * inst.m
        for i, l in enumerate(assign):
            masks[l] |= 1 << i
        key = tuple(sorted(masks)) if all(c == list(range(inst.m)) for c in choices) else tuple(masks)
        if key in seen:
            continue
        seen.add(key)
        total = sum(cost(mk) for mk in masks if mk)
        best = min(best, total)
    return round(best)
