# Improvement phase: tournament-seeded iterated local search

This folder holds the improvement phase of the article (Section IV-E): an iterated local search, written in C++, that starts from the
tournament's schedule and minimizes total weighted tardiness (on Moser's instances, total tardiness and then makespan). It is a
research addition and is not part of the deployed planning system.

## Build

```
g++ -O3 -march=native -std=c++17 -o ils ils.cpp
```

The run scripts look for the program at `search/ils` (or `ILS_BIN`). The input and output formats and every option are described at
the top of `ils.cpp`.

## The search in brief

* **Local search.** Randomized variable neighbourhood descent over moves within a line (move one order, swap two, move a block
  of 2 to 15 orders, each length its own neighbourhood) and between lines (move an order to another eligible line, swap orders of
  two lines, move a run of orders of one product). First improvement, neighbourhoods in random order.
* **Fast evaluation.** A move within a line is evaluated in O(log n): for each suffix of the current sequence the slacks of its
  orders are kept sorted with prefix sums of the weights, so the weighted tardiness of a run of orders that all finish delta later
  is found by binary search. Only the orders whose predecessor changes are timed explicitly. `CHECK=2` recomputes every
  evaluated move from scratch and stops on any difference (used to test the code; no difference was found).
* **Perturbation and restarts.** Remove 8 random orders and reinsert each at its best line and position; accept only
  improvements; after 400 iterations without improvement, restart from a randomized insertion schedule and keep the best.
* **Filter for order-specific changeovers** (`FILT`, after Subramanian and Farias, 2017). When every order has its own setup row
  (Cicirello, IP-SDS-DD), a move is evaluated only if the change in total setup time it causes is at most the 95th (or 99th)
  percentile of the changes made by improving moves during the first 300 iterations. With product classes it is not used.

The setting of the article is the default of `paths.py`: `BLK=15 SEPBLK=1 MS=1 FILT=95`, arguments `8 0 0 400 0`
(destroy 8, temperature 0, no iteration limit, restart after 400, destroy-and-rebuild perturbation). The other options in
`ils.cpp` are variants that were tested and not used.

## Data

Public instances are read from `data/` in the package, or from the folders given by environment variables:

| Set | Variable | Contents |
|---|---|---|
| Cicirello | `CICIRELLO_DIR` | `wt_sds_1.instance` ... `wt_sds_120.instance` |
| IP-SDS-DD | `IPSDSDD_DIR` | the EXT00 instance files of the 27 zip files (4320 instances) |
| Moser et al. | `MOSER_DIR` | `A.inst`, `B.inst`, `C*.inst` (the `real-life` folder) |

## Reproducing the results

Each script prints a summary and writes its results; all results of the article are in `results/`. Run times are wall-clock
times with two runs in parallel on two cores of an Intel Xeon processor at 2.30 GHz.

| Article | Command | Result file |
|---|---|---|
| Small instances, 1 s (Table 7) | `python run_generated.py small 1 results/small_1s.json` | `small_1s.json` |
| 20 or 30 orders, 10 s (Table 7) | `python run_generated.py medium 10 results/medium_10s.json` | `medium_10s.json` |
| 1080 test batches, 1 s, urgent orders free (Table 6) | `python run_batches.py 1 results/batches_1s.json` | `batches_1s.json` |
| 1080 test batches, 1 s, urgent orders first as in the engine (Table 6) | `python run_batches_urgent.py 1 results/batches_urgent_1s.json`, then `python analyze_urgent.py` | `batches_urgent_1s.json`, `urgent_summary.json` |
| Moser, 5 runs of 60 s (Table 12) | `python run_moser.py 60 5 results/moser_60s_x5.json` | `moser_60s_x5.json` |
| Moser, 5 runs of 30 s | `python run_moser.py 30 5 results/moser_30s_x5.json` | `moser_30s_x5.json` |
| Cicirello, 10 runs of 15 s (Table 13) | `python make_cicirello_inputs.py`, then `bash run_cicirello_final.sh` | `cicirello_15s_x10.json` |
| IP-SDS-DD, 1 s (Table 13) | `python run_ipsdsdd.py 1 results/ipsdsdd_1s.json` | `ipsdsdd_1s.json` |
| Start-point check | `python run_ablation.py medium 1 results/ablation_medium.json`, and likewise `ip 1`, `cicirello 5` and `batches 1`; for Moser, `python make_moser_starts.py`, then `START=-atcs` or `START=-random` with `python run_moser.py 30 3 ...` | `ablation_*.json` (one run per start; Moser three runs of 30 s) |
| Numbers of the article | `python analyze_search.py`, `python analyze_bench_search.py` | `search_summary.json`, `bench_search_summary.json` |

Every schedule returned by the search is evaluated again from the instance files by the package's own code (the engine, or the
readers `cicirello.py`, `ipsdsdd.py`, and `moser.py`) before it is recorded.
