"""Reader for the IP-SDS-DD instances (identical parallel machines, sequence-dependent setup times, due dates).

Instances: Gahm et al., "Instances for identical parallel machine scheduling with sequence-dependent setup times,
due dates, and internal and external jobs", Mendeley Data, 2025, doi:10.17632/h5489y3tgv.1 (CC BY 4.0).
The archive holds 108 subsets (n = 20, 40, 80 jobs on m = 2 to 16 machines; 0, 25, 50 or 75 % external jobs;
no weights or weights of low or high variability), each a zip of 160 text files.

Format of a file: an <instance specification> block (name, n, m, external job setting, generator settings),
a <job data> block with one line per job, "id;p_j;w_j;d_j;dd_j(EXT00);dd_j(EXT25);dd_j(EXT50);dd_j(EXT75)",
where a delivery date of -1 marks an internal job, and an n x n <sequence dependent setup times> block from
job (row) to job (column), whose diagonal holds the initial setup times.

Only the EXT00 subsets are used: all jobs are internal, so the problem is P|s_ij|sum w_j T_j with initial
setups, the problem of Lee and Pinedo (1997) and the article's problem on identical lines without
eligibility, maintenance or calendar. Mapping onto the engine as in cicirello.py: every job is its own
product, product 0 is the state before a machine's first job, times are read as minutes, due times are
compared directly, and weights are kept as given.
"""
from __future__ import annotations

import glob
import os
import zlib

from cicirello import SetupFromStart, WeightedJob


def _kv(line):
    for sep in ("=", ";", ":"):
        if sep in line:
            k, v = line.split(sep, 1)
            return k.strip(), v.strip()
    return line.strip(), ""


def parse(path: str):
    L = [l.strip() for l in open(path)]
    i0, i1 = L.index("<instance specification>"), L.index("</instance specification>")
    spec = dict(_kv(l) for l in L[i0 + 1:i1])
    n, m = int(spec["n"]), int(spec["m"])
    ext = spec["external job type setting"]
    j0 = next(i for i, l in enumerate(L) if l.startswith("<job data"))
    j1 = L.index("</job data>")
    col = {"EXT00": 4, "EXT25": 5, "EXT50": 6, "EXT75": 7}[ext]
    p, w, d, external = [], [], [], []
    for l in L[j0 + 1:j1]:
        f = l.split(";")
        assert int(f[0]) == len(p) + 1, (path, l)
        p.append(int(f[1]))
        w.append(float(f[2]))
        d.append(int(f[3]))
        external.append(float(f[col]) >= 0)
    s0 = next(i for i, l in enumerate(L) if l.startswith("<sequence dependent setup times"))
    S = [[int(x) for x in L[s0 + 1 + r].split(";")] for r in range(n)]
    assert len(p) == n and all(len(r) == n for r in S) and L[s0 + 1 + n].startswith("</sequence")
    return spec, n, m, p, w, d, external, S


def read(path: str):
    spec, n, m, p, w, d, external, S = parse(path)
    assert not any(external), "only instances without external jobs (EXT00) are supported"
    setup = [[0] * (n + 1) for _ in range(n + 1)]
    for a in range(n):
        setup[0][a + 1] = S[a][a]                    # initial setup on the diagonal
        for b in range(n):
            if a != b:
                setup[a + 1][b + 1] = S[a][b]
    jobs = [WeightedJob(id=j, product=j + 1, qty=1000, p=p[j], due_day=d[j], due=d[j], weight=w[j]) for j in range(n)]
    sbar = sum(S[a][b] for a in range(n) for b in range(n) if a != b) / (n * (n - 1))
    name = spec["name"]
    meta = dict(n=n, m=m, weights=next(t for t in name.split("-") if t in ("woW", "WVL", "WVH")), ptv=spec["processing time (name, lb, ub)"].split(",")[0].strip(),
                ssf=float(spec["setup time severity"]), sdf=float(spec["setup time diversity"]),
                tf=float(spec["tardiness factor"]), rdd=float(spec["due date range"]),
                rep=int(spec["instance number"]), seed=zlib.crc32(name.encode()), sbar=sbar)
    return SetupFromStart(m=m, setup=setup, cap=[set(range(1, n + 1)) for _ in range(m)], jobs=jobs,
                          service=None, name=name, meta=meta)


def objective(path: str, placed: dict) -> int:
    """Total weighted tardiness of a schedule, recomputed from the file: each machine runs its jobs in
    order of start from time 0 without waiting (independent check of the engine)."""
    spec, n, m, p, w, d, external, S = parse(path)
    seqs = {}
    for jid, (l, ss, s, e) in sorted(placed.items(), key=lambda kv: (kv[1][0], kv[1][2])):
        seqs.setdefault(l, []).append(jid)
    z = 0.0
    for seq in seqs.values():
        t, prev = 0, None
        for j in seq:
            t += (S[j][j] if prev is None else S[prev][j]) + p[j]
            z += w[j] * max(0, t - d[j])
            prev = j
    return round(z)


def subset(folder: str) -> list:
    """All EXT00 instance files under folder, in name order."""
    files = sorted(glob.glob(os.path.join(folder, "**", "IP-SDS-DD-EXT00-*.txt"), recursive=True))
    assert files, f"no EXT00 instance files under {folder}"
    return files
