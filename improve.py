"""Improvement phase and extra baselines requested in review.

* lee_pinedo_k(): the ATCS look-ahead parameters set from instance statistics, as proposed by Lee and
  Pinedo (1997) for identical parallel machines with sequence-dependent setups:
      mu = n/m, eta = s/p, beta = 0.4 + 10/mu^2 - eta/7, C = (p + beta*s) * mu,
      tau = 1 - mean(d)/C, R = (max d - min d)/C,
      k1 = 1.2 ln(mu) - R, less 0.5 if tau < 0.5 and 0.5 more if eta < 0.5 and mu > 5,
      k2 = tau / (A2 sqrt(eta)), A2 = 1.8 if tau < 0.8 else 2.0.
  No training data are used: every statistic comes from the instance itself.
* iterated_greedy(): an improvement phase seeded by a tournament schedule. Each iteration removes d
  orders at random and re-inserts each one, in random order, at the line and position that gives the
  lowest (weighted tardiness, changeover time) of the partial schedule; a worse result is accepted with
  probability exp(-delta / T), and the best schedule found is kept (Ruiz and Stutzle, 2007). Orders are
  sequenced freely, as in the formal model and the exact optimum; urgent orders are not forced to the
  front. Lines start empty at t = 0 and never wait, so weekly services, which only use idle time, do not
  move orders; the final schedule is laid out again by the engine, which counts displaced services.
"""
from __future__ import annotations

import math
import random

from engine import build, make_atcs

FAR = 10 ** 14


def lee_pinedo_k(inst, jobs=None):
    jobs = list(inst.jobs if jobs is None else jobs)
    n, m = len(jobs), inst.m
    pbar = sum(j.mean_minutes for j in jobs) / n
    sbar = inst.avg_setup or 1.0
    eta = sbar / pbar
    mu = n / m
    beta = 0.4 + 10.0 / mu ** 2 - eta / 7.0
    cmax = (pbar + beta * sbar) * mu
    dues = [j.due for j in jobs if j.due < FAR]
    tau = 1.0 - (sum(dues) / len(dues)) / cmax
    R = (max(dues) - min(dues)) / cmax
    k1 = 1.2 * math.log(mu) - R
    # Lee and Pinedo's two corrections to k1 for loose due dates and for small setups with many jobs per line.
    if tau < 0.5:
        k1 -= 0.5
    if eta < 0.5 and mu > 5:
        k1 -= 0.5
    k2 = tau / ((1.8 if tau < 0.8 else 2.0) * math.sqrt(eta))
    # Guards for loose or degenerate instances (k must be positive); reported with the results.
    return max(k1, 0.2), max(k2, 0.05), dict(mu=mu, eta=eta, tau=tau, R=R, beta=beta, cmax=cmax)


def adaptive_atcs(inst, jobs=None):
    k1, k2, stats = lee_pinedo_k(inst, jobs)
    return f"ATCS (Lee-Pinedo k1={k1:.2f}, k2={k2:.2f})", make_atcs(k1, k2), (k1, k2, stats)


GRID = [(k1, k2) for k1 in (1.0, 2.0, 4.0) for k2 in (0.5, 1.0, 2.0)]


def atcs_grid():
    return [(f"ATCS ({k1:g}, {k2:g})", make_atcs(k1, k2)) for k1, k2 in GRID]


# ----------------------------------------------------------------------------- iterated greedy
class Lines:
    """Fast evaluation of (weighted tardiness, changeover) for per-line sequences from t = 0."""

    def __init__(self, inst):
        self.inst = inst
        self.by = {j.id: j for j in inst.jobs}
        self.m = inst.m
        self.elig = {j.id: [l for l in range(inst.m) if inst.eligible(j, l)] for j in inst.jobs}

    def cost(self, l, seq):
        t, prod, twt, co = 0, None, 0.0, 0
        s, by = self.inst.s, self.by
        for jid in seq:
            j = by[jid]
            c = s(prod, j.product, l)
            t += c + j.minutes(l)
            co += c
            if t > j.due:
                twt += j.w * (t - j.due)
            prod = j.product
        return twt, co

    def best_insertion(self, jid, seqs, costs):
        """(delta key, line, position) of the cheapest insertion of jid."""
        j = self.by[jid]
        s = self.inst.s
        best = None
        for l in self.elig[jid]:
            seq = seqs[l]
            base_twt, base_co = costs[l]
            # prefix states
            t, prod, twt, co = 0, None, 0.0, 0
            pre = [(t, prod, twt, co)]
            for x in seq:
                jx = self.by[x]
                c = s(prod, jx.product, l)
                t += c + jx.minutes(l)
                co += c
                if t > jx.due:
                    twt += jx.w * (t - jx.due)
                prod = jx.product
                pre.append((t, prod, twt, co))
            for k in range(len(seq) + 1):
                t, prod, twt, co = pre[k]
                c = s(prod, j.product, l)
                t += c + j.minutes(l)
                co += c
                if t > j.due:
                    twt += j.w * (t - j.due)
                prod = j.product
                if best is not None and twt - base_twt > best[0][0]:
                    continue                      # tardiness never falls further along the line
                for x in seq[k:]:
                    jx = self.by[x]
                    c = s(prod, jx.product, l)
                    t += c + jx.minutes(l)
                    co += c
                    if t > jx.due:
                        twt += jx.w * (t - jx.due)
                    prod = jx.product
                key = (twt - base_twt, co - base_co)
                if best is None or key < best[0]:
                    best = (key, l, k, (twt, co))
        return best


def sequences_from(placed, m):
    seqs = {l: [] for l in range(m)}
    for jid, (l, ss, s, e) in sorted(placed.items(), key=lambda kv: (kv[1][0], kv[1][2])):
        seqs[l].append(jid)
    return seqs


def total(costs):
    return (sum(c[0] for c in costs.values()), sum(c[1] for c in costs.values()))


def iterated_greedy(inst, seed_placed, iterations=150, d=None, seed=0):
    ev = Lines(inst)
    rng = random.Random(seed)
    n = len(inst.jobs)
    d = d or max(2, min(8, n // 10))
    pbar = sum(j.mean_minutes for j in inst.jobs) / n
    T = 0.5 * pbar
    cur = {l: list(v) for l, v in sequences_from(seed_placed, inst.m).items()}
    cur_cost = {l: ev.cost(l, cur[l]) for l in cur}
    best, best_cost = {l: list(v) for l, v in cur.items()}, dict(cur_cost)
    start_key = total(cur_cost)
    for it in range(iterations):
        seqs = {l: list(v) for l, v in cur.items()}
        ids = [x for v in seqs.values() for x in v]
        removed = rng.sample(ids, min(d, len(ids)))
        for x in removed:
            for l in seqs:
                if x in seqs[l]:
                    seqs[l].remove(x)
                    break
        costs = {l: ev.cost(l, seqs[l]) for l in seqs}
        rng.shuffle(removed)
        for x in removed:
            _, l, k, c = ev.best_insertion(x, seqs, costs)
            seqs[l].insert(k, x)
            costs[l] = c
        new_key, cur_key = total(costs), total(cur_cost)
        if new_key <= cur_key or rng.random() < math.exp(-(new_key[0] - cur_key[0]) / T):
            cur, cur_cost = seqs, costs
            if new_key < total(best_cost):
                best, best_cost = {l: list(v) for l, v in seqs.items()}, dict(costs)
    return best, total(best_cost), start_key


def lay_out(inst, seqs, name="Iterated greedy"):
    """Lay the sequences out with the engine itself (weekly services, criteria and all)."""
    pos = {jid: (i,) for v in seqs.values() for i, jid in enumerate(v)}
    pinned = {jid: l for l, v in seqs.items() for jid in v}
    return build(inst, name, lambda job, c: pos[job.id], pinned=pinned)
