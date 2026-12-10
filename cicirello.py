"""Reader for Cicirello's benchmark of single-machine weighted tardiness with sequence-dependent setups.

Instances: V.A. Cicirello, "Weighted tardiness scheduling with sequence-dependent setups: A benchmark
library", 2003; 120 instances of 60 jobs (MIT license), https://github.com/cicirello/scheduling-benchmarks
(folder wtsds, files wt_sds_<k>.instance). Optimal values and sequences: S. Tanaka and M. Araki (2013),
Computers & Operations Research 40(1):344-352, from the "CicirelloSolution" sheet on Tanaka's web page;
copied into benchmarks/cicirello_optimal.txt (instance:value) after every sequence was checked to give its value.

Format: generator parameters, then 60 process times, 60 integer weights (0..10), 60 due dates, and setup
times "i j s" for i = -1 (initial setup before the first job) or a job, and j a job.

Mapping onto the engine: one line; every job is its own product, product 0 is the state before the first
job, so the first job pays its initial setup and setup[i+1][j+1] is the changeover from job i to job j.
Times are read as minutes. The benchmark gives due times, not due dates, so the rules that compare due
dates by day (Balanced, Priority then due date, EDD) compare the due times themselves. Each job keeps its own weight, so weighted tardiness is Cicirello's objective. There is no maintenance, and
every job has the nominal quantity 1000.
"""
from __future__ import annotations

from dataclasses import dataclass

from engine import Instance, Job


@dataclass
class WeightedJob(Job):
    """A job whose tardiness weight is given directly instead of by a priority class."""
    weight: float = 1.0

    @property
    def w(self) -> float:
        return self.weight


class SetupFromStart(Instance):
    """An instance whose lines start in the state of product 0, so the first job pays an initial setup."""

    def s(self, a, b, line=None) -> int:
        if b is None or a == b:
            return 0
        mx = self.setup if self.setup_by_line is None else self.setup_by_line[line]
        return mx[0 if a is None else a][b]

    @property
    def avg_setup(self) -> float:
        return self.meta["sbar"]


def parse(path: str):
    L = [l.strip() for l in open(path)]
    n = int(next(l for l in L if l.startswith("Problem Size")).split(":")[1])

    def sec(name):
        i = L.index(name)
        return [int(x) for x in L[i + 1:i + 1 + n]]

    p, w, d = sec("Process Times:"), sec("Weights:"), sec("Duedates:")
    S = {}
    for l in L[L.index("Setup Times:") + 1:]:
        f = l.split()
        if len(f) == 3 and all(x.lstrip("-").isdigit() for x in f):
            S[(int(f[0]), int(f[1]))] = int(f[2])
    assert len(S) == n * n, (path, len(S))
    return n, p, w, d, S


def read(path: str) -> Instance:
    n, p, w, d, S = parse(path)
    setup = [[0] * (n + 1) for _ in range(n + 1)]
    for (i, j), v in S.items():
        setup[i + 1][j + 1] = v
    jobs = [WeightedJob(id=j, product=j + 1, qty=1000, p=p[j], due_day=d[j], due=d[j], weight=w[j])
            for j in range(n)]
    sbar = sum(v for (i, j), v in S.items() if i >= 0) / (n * (n - 1))
    k = int(path.rsplit("_", 1)[-1].split(".")[0])
    return SetupFromStart(m=1, setup=setup, cap=[set(range(1, n + 1))], jobs=jobs, service=None,
                          name=f"wt_sds_{k}", meta=dict(k=k, n=n, m=1, sbar=sbar))


def objective(path: str, seq) -> int:
    """Cicirello's objective for a job sequence, computed straight from the file (independent check)."""
    n, p, w, d, S = parse(path)
    t, prev, z = 0, -1, 0
    for j in seq:
        t += S[(prev, j)] + p[j]
        z += w[j] * max(0, t - d[j])
        prev = j
    return z


def load_optimal(path: str) -> dict:
    return {int(a): int(b) for a, b in (x.split(":") for x in open(path).read().split())}
