<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/heatspan_logo_dark.png">
    <img src="assets/heatspan_logo.png" alt="HeatSpan" width="560">
  </picture>
</p>

**HeatSpan measures what heat each piece of work cost, when the heat does not respect the boundaries between them.**

A machine runs jobs one after another: requests, test cases, agent goals, batch steps. Its temperature rises and falls continuously. A heating swing often starts in one job and ends in the next, or happens during a pause. Counting each job's temperature on its own loses those swings; counting the whole log once gives no per job view. HeatSpan does both and reconciles them: every swing is counted once over the whole log and shared among the jobs it spans, so the per job values add up exactly to the total, and whatever falls outside jobs is reported, not hidden.

On real accelerator sessions, counting each job's cycling on its own missed a median of about 46% of the session's cycling, and changed which configurations appeared to meet a cycling budget, even though it did not change their ranking.

Python 3.9+, numpy only. 101 tests, a language independent conformance suite, and checked accounting laws on every result.

## Install
```
pip install "git+https://github.com/hotgoals-bench/heatspan.git@v1.2.1"
```
From a downloaded archive or a clone:
```
pip install ./heatspan                       # or, for development: pip install -e ".[test]"
pytest -q tests && python3 conformance/run_suite.py
```

## Quick start without code
Two CSV files:
```
temps.csv     time_s,temp_c[,zone][,valid]
windows.csv   id,start_s,end_s,kind[,success][,parent_id][,priority]
```
`kind` is one of goal, attempt, call, tool, phase, pause, guard_rest, idle, workload, other. `success` is 1, 0 or empty (unscored). With a `zone` column, the hottest zone that reported inside each one second cell is used, and cells where an expected zone is missing are flagged.

```
heatspan report --temps examples/temps.csv --windows examples/windows.csv --baseline-c 50 --html report.html
```
```
── example · 2 goals · 2 judged · 1 successful · laws ALL HOLD ──
What the session cost
  duration 600.0 s · observed 600.0 s · successful goals per hour 6.00 · success rate 0.500
  exposure 1293.36 eq s (positive part 1293.36) · cycling 12.680 eq cycles
Per successful goal
  window                                   exposure        cycling
  whole session                             1293.36         12.680
  goal windows, counted alone               1189.12          9.169
  goal windows, allocated (level)                           10.026
Cycling lost by counting goals alone
  continuous 12.680 · goals alone 9.169 · shortfall 3.511 (28%) = reset 1.714 (14%) + outside goals 1.797 (14%)
  allocated outside goals: pause 2.654
Windows
  id      kind   ok  start  peak  rise  exposure  alone  alloc  rate C/s  cover
  job1    goal   ✓   52.0   80.0  28.0     696.4  4.329  5.186     0.338   1.00
  rest    pause  ·   71.0   71.0   0.0     104.2  1.797  2.654     0.000   1.00
  job2    goal   ✗   52.0   74.0  22.0     492.7  4.840  4.840     0.288   1.00
Laws  ✓ A1 ✓ A3 ✓ A4 ✓ A5 ✓ A6 ✓ A7 ✓ A8 ✓ A9   (A2 not applicable)
```
The HTML report adds the trace with every window drawn on it, the cycling reconciliation, the signature of every window and the laws.

Other commands:
```
heatspan compare  --a temps_a.csv windows_a.csv --b temps_b.csv windows_b.csv --baseline-c 50
heatspan validate --bundle path/to/bundle
heatspan params
```

## In code
```python
import heatspan as hs

params = hs.DEFAULT.with_(baseline_c=50.0)
trace = hs.from_arrays(times_s, temps_c, params, origin="none")
windows = [hs.Window("job1", 0, 200, kind="goal", success=True),
           hs.Window("rest", 200, 330, kind="pause"),
           hs.Window("job2", 330, 600, kind="goal", success=False)]

acct = hs.account(trace, windows)
acct.tcsg_session, acct.tesg_session, acct.goals_per_hour     # cost per successful job, throughput
acct.window("job1").cycling_allocated                       # job1's share of the continuous count
acct.cycling - acct.cycling_goal_pieces                      # what counting jobs alone missed

from heatspan.account import explain
explain(trace, windows, "job1")                              # every swing that gave job1 weight, with levels and times
```
Several zones: `hs.from_zones(times, temps, zones, params, expected_zones=[...])`. Nested work: `hs.account(trace, windows, view=["attempt"])` accounts the attempt level without erasing the goal level.

## What it computes
| Quantity | Definition |
|---|---|
| Thermal signature (TSG) | per window: start (latest reading at or before the start), peak of the reference trace, end, rise, largest heating rate over 5 s, time to peak, time above each threshold, first crossing with status, recovery fall and recovery exposure in the 60 s after the window, coverage (observed time clipped to the window). One call gives all of it: `heatspan.goal_signature(trace, windows, params)`, with TEG split into baseline free parts Z and V, TCG isolated and allocated, the number of counted cycles and the largest swing |
| Exposure (TEG) | integral of a(T) minus a(Tb) over observed time, a(T) = exp(Ea/kB (1/T0 - 1/T)), Ea 0.7 eV, T0 50 C, baseline Tb required; equivalent seconds; signed and positive part |
| Cycling (TCG) | ASTM E1049 rainflow per uninterrupted stretch, residue as half cycles, weight n (R / 10 C)^2 for ranges of at least 5 C; equivalent cycles |
| Continuous cycling | the whole log counted once per stretch |
| Counted alone | each window counted on its own readings: what a per job tool reports |
| Allocated | each swing shared by first level crossing: every temperature level of a swing belongs to the window where the trace first reaches it; shares sum to one per swing |
| Shortfall | continuous minus jobs counted alone = reset (recounting the pieces) + swings outside jobs |
| Per successful job (TESG, TCSG) | totals including failed work divided by successful jobs; for the whole session, for job windows alone and allocated; undefined at zero successes |
| Throughput | successful jobs per hour of wall time |
| Decisions | correctness margin and break even success rate; pause margin with retained throughput and thermal rate; baseline crossover; feasible and nondominated sets at every observed throughput floor; best throughput under budgets |
| Uncertainty | cluster bootstrap and paired block bootstrap with fixed seed, totals recomputed in every draw; leave one cluster out |

## Laws checked on every result
| | |
|---|---|
| A1 | exposure adds up over the partition |
| A2 | a parent window equals its children plus the time between them |
| A3 | each swing's shares sum to one |
| A4 | allocated plus residual equals the continuous count |
| A5 | continuous minus jobs alone equals reset plus outside |
| A6 | samples in the valid range; peak at least start and end |
| A7 | job coverage at least the declared minimum |
| A8 | per success values are ratios of totals; undefined at zero successes |
| A9 | method ids and parameter hash recorded |

Each law reports holds, fails, not applicable or unevaluable. A missing trace is unevaluable; it never passes as zero equals zero.

## Rules that decide the numbers
- A gap is a sample separation longer than 2 s. Nothing is counted, integrated or allocated across a gap; its cost is unknown.
- Each sample interval belongs to the highest priority window containing its midpoint (goal over attempt over call over tool over phase over pause over guard rest over idle over workload over other; ties to the window listed first). Intervals in no window are "unlabelled".
- `heatspan.trace.with_boundaries` inserts interpolated nodes at window edges for exact splitting; continuous cycling is unchanged by it.
- Every number carries its method ids and a SHA256 hash of all parameters. A change of definition gets a new method id.

## Validation
- Reproduces a reference analysis of 104 sessions and 830 jobs exactly (every allocation policy and every independent count, 0 mismatches over 4,462 values, largest relative difference 5e-16).
- Rainflow ranges and counts agree with an independent implementation on random traces.
- Property tests on random traces: conservation, merge additivity, time shift invariance, one window gets everything.
- `conformance/`: 17 reference cases with hand derived answers, 9 properties and tolerances, for implementations in any language.

| Platform | Python | numpy | Tests | Conformance | 4 h account |
|---|---|---|---|---|---|
| GB10 accelerator system, Linux aarch64 | 3.12.3 | 2.5.5 | 101 passed | 17 of 17 | 0.090 s |
| second GB10 system, Linux aarch64 | 3.12.3 | 2.5.5 | 101 passed | 17 of 17 | 0.088 s |
| x86 laptop, Linux x86_64 | 3.13.7 | 2.5.5 | 101 passed | 17 of 17 | 0.115 s |
| Apple silicon, macOS arm64 | 3.14.6 | 2.5.5 | 101 passed | 17 of 17 | 0.075 s |

All four on the same commit; also installed and used with numpy 1.26.4.

## Documentation
- [docs/TUTORIAL.md](docs/TUTORIAL.md): from two CSV files to per job costs, explanations, comparisons and decisions
- [docs/SCIENCE.md](docs/SCIENCE.md): every definition, the identities and their proofs, decision tests, limits
- [docs/DEVELOPER.md](docs/DEVELOPER.md): architecture, invariants, extending, testing, releasing
- [conformance/README.md](conformance/README.md): reference cases for implementations in other languages

## Performance (one core)
A 4 hour log at 1 s with 7 zones builds in 0.04 to 0.05 s and accounts 134 windows in 0.08 to 0.12 s; 500 half hour sessions take 4 to 6 s; peak memory about 5 MB (table above). Run `python3 scripts/bench.py` on your machine.

## Portable bundles
`heatspan.io.write_bundle` writes sessions as CSV with a manifest of file hashes, parameters, library and environment versions; `heatspan validate --bundle` checks the hashes and replays the stored results.

## Limits
These are thermal indicators. They do not estimate device lifetime. An allocation is an accounting rule, not a cause: it says how a swing's weight is shared, not which job would have avoided it. The hottest available reading can miss the hottest point when a sensor zone is missing; such time is flagged.
