<p align="center"><img src="assets/heatspan_logo.png" alt="HeatSpan" width="560"></p>

Thermal accounting for windows of work. Give it a temperature log and a list of what ran when (jobs, requests, attempts, pauses); it tells you what heat each window cost, shares continuous heating and cooling swings among windows without losing or double counting any, and reports cost per successful unit of work and throughput. Every result is checked against accounting laws and carries the method ids and a parameter hash.

Python 3.9+, numpy only.

## Install and test
```
pip install heatspan-1.0.0.tar.gz          # or: pip install -e .   from the source folder
pip install pytest hypothesis && pytest -q tests
```

## Without code
```
temps.csv    time_s,temp_c[,zone][,valid]
windows.csv  id,start_s,end_s,kind[,success][,parent_id][,priority]

heatspan report   --temps temps.csv --windows windows.csv --html report.html --json account.json
heatspan compare  --a temps_a.csv windows_a.csv --b temps_b.csv windows_b.csv
heatspan validate --bundle path/to/bundle
heatspan params
```
`kind` is one of goal, attempt, call, tool, phase, pause, guard_rest, idle, workload, other. `success` is 1, 0 or empty (unscored). With a `zone` column the hottest valid zone in each grid cell is used.

## In code
```python
import heatspan as hs
trace = tl.from_arrays(times_s, temps_c, origin="none")
windows = [tl.Window("job1", 0, 120, kind="goal", success=True),
           tl.Window("rest", 120, 300, kind="pause"),
           tl.Window("job2", 300, 410, kind="goal", success=False)]
acct = tl.account(trace, windows)
acct.tesg_session, acct.tcsg_session, acct.goals_per_hour, acct.window("job1").cycling_allocated, acct.laws
```

## What it computes
| Quantity | Definition |
|---|---|
| Thermal signature per window (TSG) | start, peak, end, rise, largest heating rate over 5 s, time to peak, time above each threshold, first crossing time, recovery fall in the 60 s after the window, coverage |
| Exposure (TEG) | integral of a(T) minus a(Tb), with a(T) = exp(Ea/kB (1/T0 - 1/T)), Ea 0.7 eV, T0 50 C, trapezoid, never across a gap; equivalent seconds; signed and positive part |
| Cycling (TCG) | ASTM E1049 three point rainflow per uninterrupted stretch, residue as half cycles, weight n (R/10 C)^2 for ranges of 5 C or more |
| Continuous session cycling | the trace counted once per stretch |
| Counted alone | each window counted on its own samples (what a per window tool would report) |
| Allocated cycling | each swing's weight shared among windows by first level crossing; shares sum to one per swing, so allocated plus residual equals the continuous count exactly |
| Reset and omitted | continuous minus goals alone = (continuous minus all pieces counted alone) + (pieces outside goals counted alone) |
| Per successful goal (TESG, TCSG) | totals including failed work divided by successful goals; session, goal windows alone and allocated variants; undefined at zero successes; unscored goals excluded and reported |
| Throughput | successful goals per hour of wall time |
| Decisions | correctness margin and break even success rate; pause margin, retained throughput and thermal rate, classification; baseline crossover; observed breakpoints, feasible and nondominated sets; best throughput under budgets |
| Uncertainty | cluster bootstrap with fixed seed recomputing totals in every draw; leave one cluster out |

## Laws checked on every account
A1 exposure adds up over the partition · A2 a window tiled by its children has their exposure · A3 each swing's shares sum to one · A4 allocated plus residual equals continuous · A5 continuous minus goals equals reset plus omitted · A6 samples in range, peak at least start and end · A7 goal coverage at least the minimum · A8 ratios of totals, undefined at zero successes · A9 method ids and parameter hash recorded.

## Rules for windows
Each sample interval belongs to the highest priority window containing its midpoint (goal over attempt over call over tool over phase over pause over guard rest over idle over workload over other; ties to the window listed first). Intervals in no window are "unlabelled". Gaps longer than 2 s are unobserved and belong to nobody.

## Validation
Reproduces a reference analysis exactly (104 sessions, 830 goals; every allocation policy and the counted alone values agree to within 5e-16 relative). Rainflow counts agree with an independent implementation. Property tests check conservation, merge additivity and time shift invariance on random traces.

## Limits
These are thermal indicators. They do not estimate device lifetime, and an allocation is an accounting rule, not a cause.
