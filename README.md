# Heuristic tournament for multi-line production scheduling

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25025588.svg)](https://doi.org/10.5281/zenodo.25025588)

Research code and results for the article *A Heuristic Tournament of Dispatching Rules for Interactive, Dynamic Scheduling of Multi-Line Food Production* by Karen Tasmania Malu Talo, Nikhil Lal, Vaibhavi Kapadia, Sachinandan Sen and Ravneil Nand (The University of the South Pacific). If you use this code, please cite the article; to cite the code itself, use **Cite this repository** on GitHub (from `CITATION.cff`).

This folder reproduces every number in Sections VI–VII of the article, including the experiments added in revision (see *Additional experiments* below). It contains no company data: all instances are generated from fixed random seeds.

## Files

| File | What it does |
|---|---|
| `engine.py` | The system's scheduling engine as a standalone module (no database): the seven ranking rules, greedy list scheduling (Algorithm 1), the weekly-service check and choice of slot, the five criteria, and the normalised score with the system's rounding and tie-breaking |
| `system_check/` | The check that `engine.py` gives the same results as the deployed system's own code (see below) |
| `generate.py` | Synthetic instance generator (Table 4) |
| `exact.py` | Exhaustive search for the optimal weighted tardiness on small instances (RQ3) |
| `dynamic.py` | Repair policies: fit-in insertion, fit-in reallocation, full rebuild (RQ4) |
| `run_experiments.py` | Runs the experiments and writes raw results to `results/` |
| `analyze.py`, `analyze_paired.py`, `analyze_weights.py` | Summaries, statistical tests, paired comparisons, weight sensitivity |
| `analyze_portfolio.py` | Portfolio and trade-off analysis (RQ6): conflict between criteria, Pareto structure, the deciding criterion, each rule's contribution, smaller portfolios, and a logistic model of departures from the single best rule |
| `select_weight.py` | Selects the punctuality weight on the tuning batches only, checks the choice by resampling, and tests it on the test batches |
| `make_tables.py`, `make_figure_wins.py` | Table rows and Figure 5 used in the article |
| `moser.py`, `run_moser.py`, `time_moser.py`, `analyze_moser.py`, `compare_published.py` | Reader, runs, summary and comparison with the published best solutions for the real-life instances of Moser et al. (Table 12) |
| `improve.py` | ATCS with k1, k2 set from instance statistics (Lee and Pinedo, 1997), the 3 x 3 ATCS grid, and the earlier iterated-greedy improvement phase |
| `search/` | The improvement phase of the article: the tournament-seeded iterated local search in C++ (`search/ils.cpp`), its run and analysis scripts, and its results (see `search/README.md`) |
| `review_experiments.py` | Runs the additional experiments: stronger baselines and urgent-first switched off (static), the improvement phase (static and small instances), repair times on a grid, match-up rescheduling and eight urgent orders (disruptions), and adaptive ATCS on the real-life instances |
| `cpsat.py`, `analyze_cpsat.py` | CP-SAT model of the small-instance problem (needs `ortools`): it re-proves the exhaustive optima of the 120 small instances and gives best solutions and lower bounds for 64 instances with 20 or 30 orders, compared with the heuristics in `analyze_cpsat.py` |
| `cicirello.py`, `ipsdsdd.py`, `benchmarks.py`, `analyze_bench.py` | Readers, runs and summary for two public benchmarks of the problem's NP-hard core: Cicirello's 120 single-machine instances, against their optima, and the 4320 IP-SDS-DD instances without external jobs (identical parallel machines) |
| `benchmarks/cicirello_optimal.txt` | Optimal values of Cicirello's instances (Tanaka and Araki, 2013) |
| `analyze_review.py`, `dyn_review_summary.py`, `review_tables.py` | Effect sizes, the single best rule chosen three ways, larger portfolios, fixed-reference and lexicographic scores with rank reversals, the improvement phase against selection, displaced services against lines working on the week's last day, the disruption summary, and the rows of Tables 5 and 6 |
| `results/` | Raw and summarised results from the runs reported in the article |

## Running it

Needs Python 3.10 or later with `numpy`, `scipy` and `matplotlib`.

```
python run_experiments.py all      # static, timing, exact, dynamic (about 3 minutes on 2 cores)
python run_experiments.py ties     # tie-breaking check
python analyze.py                  # writes results/summary.json and single_best_rule.json
python analyze_paired.py           # writes results/paired.json
python analyze_weights.py          # writes results/weights.json
python select_weight.py            # writes results/weight_selection.json (tuned punctuality weight)
python analyze_portfolio.py        # writes results/portfolio.json (RQ6)
python make_tables.py              # writes results/tables/*.tex
python make_figure_wins.py         # writes ../figures/fig_wins.pdf
```

Run times depend on the machine; every other result is deterministic.

## Additional experiments

```
python review_experiments.py static    # results/review_static.json   (about 1.5 minutes on 2 cores)
python review_experiments.py exact     # results/review_exact.json    (about 1 minute)
python review_experiments.py medium    # results/review_medium.json   (64 instances with 20 or 30 orders)
python review_experiments.py improve   # results/review_improve.json  (about 5 minutes)
python review_experiments.py dynamic   # results/review_dynamic.json
python review_experiments.py moser path/to/real-life   # results/review_moser.json (about 2.5 minutes)
python analyze_review.py               # results/review_summary.json
python dyn_review_summary.py           # results/review_dynamic_summary.json
python review_tables.py                # prints the rows of Table 5
```

### CP-SAT bounds

Needs `pip install ortools` (the runs in the article used OR-Tools 9.15 on a 2-core Google Colab machine).

```
python cpsat.py small 60 8         # results/cpsat_small.json: the 120 small instances, 60 s and 8 workers each
python cpsat.py retry 600 8        # optional, not used in the article: the small instances not proved optimal, with 600 s
python cpsat.py medium 60 8        # results/cpsat_medium.json: 64 instances with 20 or 30 orders
python review_experiments.py medium   # results/review_medium.json: the heuristics on the same 64 instances
python analyze_cpsat.py            # results/cpsat_summary.json
```

CP-SAT searches with several threads, so its bounds and times can differ slightly between runs and machines; every schedule it returns is re-timed and checked.

These methods are research additions built on `engine.py`; they are not part of the deployed system. The improvement phase sequences orders freely, as the formal model and the exact optimum do, except on the 1080 test batches, where it is also run with the engine's precedence of urgent orders (`search/run_batches_urgent.py`) so that it is compared with the rules like for like; its final schedule is laid out again by the engine, so its criteria are computed exactly as for the tournament. The fixed-reference score divides each criterion by a reference computed from the instance before scheduling (see the article, Section VI-D); because each candidate's score then depends only on its own schedule, removing a rule cannot change the order of the others, which `analyze_review.py` confirms by leave-one-rule-out.

## Same engine as the deployed system

`engine.py` runs the system's scheduling logic without its database and user interface, so that thousands of instances can be solved quickly and with no company data. `system_check/` confirms that it is the same engine:

```
python system_check/cross_check.py PATH/TO/SYSTEM_REPOSITORY all     # results/system_check_all.json
python system_check/service_slot_check.py PATH/TO/SYSTEM_REPOSITORY  # results/system_check_service_slots.json
```

`cross_check.py` runs the deployed system's own code (`backend/scheduling.py` and `backend/maintenance.py`, unmodified) on a temporary in-memory SQLite database that holds one synthetic instance at a time (`sysdb.py` supplies the database; the system's queries are written for SQLite and the MySQL driver is not used). For each of the 1296 static instances it compares, for all seven rules, every order's line, changeover, start and finish, the weekly services, and the five criteria, and then runs the system's full plan-building action and compares the scores and the winner. The plan start, the due cut-off and the calendar are read from the system's own configuration. Result: identical in every instance. No line is ever idle in these instances, so `service_slot_check.py` also compares the choice of an idle slot for a service directly, on 2000 random layouts with idle time: identical in every case. Running the check needs the system's code, which is not public.

Not covered by the check: the overtime window (used only when a planner sets an end date) and overdue services, which the experiments do not use, and the repair policies in `dynamic.py`, which follow the system's code for urgent orders and offline lines but were not run against it. For public benchmark instances `engine.py` also accepts line-dependent processing times (a list per line in `Job.p`), order-level eligibility (`Job.lines`), line-dependent setup matrices (`Instance.setup_by_line`) and a starting state per line, which the system does not need. A line's choice is cached and recomputed only when that line was used or its chosen job was taken, which gives exactly the same schedules as recomputing every step.

## Improvement phase

The improvement phase of the article is the iterated local search in `search/` (C++, one thread). Build it with `g++ -O3 -march=native -std=c++17 -o search/ils search/ils.cpp`; `search/README.md` gives the commands that reproduce its results on every instance set, and `search/results/` holds them. The earlier iterated greedy (`improve.py`, results in `results/review_improve.json` and `results/bench_*.json`) is kept for comparison.

## Public benchmark instances

Download `real-life.zip` from the instances of Moser et al. (2022), https://doi.org/10.5281/zenodo.4118241, unzip it, and run:

```
python run_moser.py path/to/real-life      # writes results/moser.json
python time_moser.py path/to/real-life     # single-process run times, results/moser_timing.json
python analyze_moser.py                    # writes results/moser_summary.json
python compare_published.py path/to/real-life.xlsx   # best published runs, results/moser_published.json (needs openpyxl)
python make_tables.py                      # also writes results/tables/moser.tex
```

`real-life.xlsx` comes from the authors' results record, https://doi.org/10.5281/zenodo.4284100; its sheet `Tardiness - Makespan` lists every simulated-annealing run, and the comparison takes the best run per instance.

### NP-hard special cases

Two further sets drop eligibility, maintenance and the calendar, leaving the problem's NP-hard core.

- **Cicirello (2003)**, 1|s_ij|sum w_j T_j: 120 instances of 60 jobs, MIT license. Get them with `git clone https://github.com/cicirello/scheduling-benchmarks` (folder `wtsds`). The optimal values in `benchmarks/cicirello_optimal.txt` were copied from the "CicirelloSolution" sheet on Shunji Tanaka's web page (Tanaka and Araki, Computers & Operations Research 40(1):344-352, 2013, doi:10.1016/j.cor.2012.07.004), after checking that each listed optimal sequence gives its value on the instance file.
- **IP-SDS-DD (Gahm, 2025)**, identical parallel machines with sequence-dependent setups and due dates, CC BY 4.0, https://doi.org/10.17632/h5489y3tgv.1. Download the archive, unzip it and the 27 subset archives whose names contain `EXT00` (no external jobs: P|s_ij|sum w_j T_j, 4320 instances) into one folder. No solutions are published, so gaps are to the best value any method found.

```
python benchmarks.py cicirello path/to/scheduling-benchmarks/wtsds         # results/bench_cicirello.json
python benchmarks.py cicirello path/to/scheduling-benchmarks/wtsds 3000    # longer improvement phase, results/bench_cicirello_3000.json
python benchmarks.py ipsdsdd path/to/EXT00-folder                          # results/bench_ipsdsdd.json
python analyze_bench.py                                                    # results/bench_summary.json
```

In both readers each job is its own product, product 0 is a machine's state before its first job (so the first job pays its initial setup), times are read as minutes, due times are compared directly (the due-date rules compare due times instead of days), and the weights are kept. Every schedule's weighted tardiness is recomputed straight from the instance file. The instance files are not included here.

`moser.py` reads the instance files. Times stay in seconds; each material becomes a product; the per-machine setup matrices (index 0 is the dummy job: initial setups and clearing times) become `Instance.setup_by_line`; machines with a processing time of -1 are not eligible; orders without a due date are never late; every order has weight 1. The instance files are not included here: download them from Zenodo.

## Changes

- **v1.1.1 (December 2026):** adds the improvement phase on the 1080 test batches with the engine's precedence of urgent orders kept (`search/run_batches_urgent.py`, `search/analyze_urgent.py`, `search/results/batches_urgent_1s.json` and `urgent_summary.json`), and renames the label "Best of 16" to "Best of 15" in the analysis scripts and summaries: the 16 candidates of the larger portfolios hold 15 distinct rules, because the ATCS grid repeats the seven's two ATCS settings. The minimum was always taken over all 16, so no value changed.
- **v1.1.0 (December 2026):** adds the improvement phase of the revised article, a tournament-seeded iterated local search in C++ with move evaluation in O(log n) time (`search/`), with its run scripts and results on the small and medium instances, the 1080 test batches, Moser's real-life instances, Cicirello's instances and the IP-SDS-DD instances, and a check of whether the start matters. No earlier result changed; the earlier iterated greedy is kept for comparison.
- **v1.0.3 (December 2026):** adds the two public benchmarks of the problem's NP-hard core (`cicirello.py`, `ipsdsdd.py`, `benchmarks.py`, `analyze_bench.py`, `benchmarks/cicirello_optimal.txt`, and `results/bench_*.json`). No earlier result changed.
- **v1.0.2 (December 2026):** adds the CP-SAT runs (`cpsat.py`, `analyze_cpsat.py`, the `medium` experiment in `review_experiments.py`, and `results/cpsat_small.json`, `cpsat_medium.json`, `cpsat_summary.json` and `review_medium.json`), and lets `review_experiments.py moser` take the folder of the real-life instances as an argument. No earlier result changed.
- **v1.0.1 (December 2026):** the adaptive ATCS in `improve.py` now applies Lee and Pinedo's two corrections to k1 (subtract 0.5 if the due-date tightness estimate is below 0.5, and 0.5 more if the setup severity is below 0.5 with more than five orders per line), which v1.0.0 left out. Its results were recomputed: `results/review_static.json`, `review_exact.json`, `review_moser.json` and `review_summary.json`. No other result changed.
