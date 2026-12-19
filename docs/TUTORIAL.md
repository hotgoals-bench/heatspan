# HeatSpan tutorial

From a temperature log and a job log to per job thermal costs, cost per successful job and a decision, in about fifteen minutes. Every command below runs on the example files in `examples/`.

## 1. Install
```
python3 -m venv ~/hs && . ~/hs/bin/activate
pip install "git+https://github.com/hotgoals-bench/heatspan.git"
heatspan --version
```
For the examples and tests, clone instead: `git clone https://github.com/hotgoals-bench/heatspan.git && cd heatspan && pip install -e ".[test]"`.

## 2. Prepare two files
`temps.csv`: one row per reading.
```
time_s,temp_c
0,52.00
1,52.01
...
```
Optional columns: `zone` (several sensors; the hottest zone reporting in each second is used) and `valid` (0 drops a reading).

`windows.csv`: one row per piece of work or pause, on the same clock as the temperatures.
```
id,start_s,end_s,kind,success
job1,0,200,goal,1
rest,200,330,pause,
job2,330,600,goal,0
```
`kind`: goal, attempt, call, tool, phase, pause, guard_rest, idle, workload, other. `success`: 1, 0, or empty when no verdict exists. Optional columns: `parent_id`, `priority`.

Time can be in any origin (seconds since boot, Unix seconds); only differences matter. Windows are half open: `[start, end)`.

## 3. First report
```
heatspan report --temps examples/temps.csv --windows examples/windows.csv --baseline-c 50 --html report.html
```
`--baseline-c` is the temperature that counts as zero exposure, usually the loaded idle temperature of the machine. Without it HeatSpan still computes cycling and tells you exposure is missing.

How to read the console report:
- **What the session cost**: duration, successful jobs per hour, total exposure (equivalent seconds at 50 C) and total cycling (equivalent cycles).
- **Per successful goal**: the same totals divided by successful jobs, three ways: the whole session, job windows counted alone, and job windows with their allocated share.
- **Cycling lost by counting goals alone**: the continuous count, the count you get by looking at each job alone, and the shortfall split into reset (recounting at boundaries) and outside goals (swings during the pause).
- **Windows**: the thermal signature of every window: start, peak, rise, exposure, cycling counted alone, allocated cycling, heating rate, coverage, seconds above each threshold.
- **Laws**: every accounting identity, checked. ✓ holds, ✗ fails, – not applicable, ? unevaluable.

Open `report.html` for the trace with every window drawn on it.

## 4. Why job1 has more cycling than it shows alone
In the example, `job1` counted alone has 4.33 equivalent cycles but is allocated 5.19. Ask why:
```python
import heatspan as hs
from heatspan import io
from heatspan.account import explain

p = hs.DEFAULT.with_(baseline_c=50)
trace = io.read_temps("examples/temps.csv", p)
windows = io.read_windows("examples/windows.csv")
e = explain(trace, windows, "job1")
print(e["allocated"], e["counted_alone"], e["cross_boundary_weight"])
for c in e["cycles"][:3]:
    print(c["range_c"], c["n"], c["share_here"], c["legs"], c["other_owners"])
```
Each entry is one swing that gave `job1` weight: its range, whether it is a full or half cycle, the share `job1` received, the times and temperatures of its legs, and which other windows share it. Swings with `crosses_boundary` true are the ones counting alone misses.

## 5. Several sensors
```python
trace = hs.from_zones(times, temps, zones, p, origin="none", expected_zones=["cpu", "gpu", "soc"])
trace.meta["degraded"]        # True for seconds where an expected zone did not report
```
The account reports how many seconds were degraded. A sensor that stops reporting is never carried forward.

## 6. Nested work
Goals contain attempts; attempts contain calls. Give each child a `parent_id` and account each level with its own view:
```python
goal_level = hs.account(trace, windows)                     # goals, pauses, idle own time
attempt_level = hs.account(trace, windows, view=["attempt"])  # attempts own time, goals do not
```
Law A2 checks that each parent equals its children plus the time between them.

## 7. Cost per successful job and throughput
```python
a = hs.account(trace, windows)
a.n_success, a.n_judged, a.goals_per_hour
a.tesg_session, a.tcsg_session                 # per successful job, whole session
a.tcsg_goals_isolated, a.tcsg_goals_allocated  # job windows only
```
Failed jobs stay in the costs. With no successful job, per success values are `None` and `a.reasons` says why.

## 8. Compare two schedules
Record the same task mix under two policies (for example no pause and a 150 s pause) and compare:
```
heatspan compare --a a_temps.csv a_windows.csv --b b_temps.csv b_windows.csv --baseline-c 50
```
The output says whether B is cheaper per successful job on exposure, cycling, both or neither, the throughput B keeps, the hourly rate at which B would break even, and the correctness margin. The rule behind it: B is cheaper per success exactly when its thermal rate falls by a larger fraction than its throughput (docs/SCIENCE.md, Proposition 3).

## 9. A decision under a budget
```python
from heatspan import decide
cands = [decide.Candidate("no pause", q=100, x=120, c=4.0),
         decide.Candidate("150 s",    q=85,  x=110, c=3.6),
         decide.Candidate("500 s",    q=60,  x=140, c=3.5)]
decide.breakpoints(cands)            # feasible and nondominated options at every throughput floor
decide.best_throughput(cands, budget_x=130, budget_c=3.7)
```

## 10. Uncertainty
```python
from heatspan import resample
out = resample.paired_bootstrap({"A": {"t1": 3.1, "t2": 4.0}, "B": {"t1": 2.7, "t2": 3.9}},
                                lambda s: s["B"] - s["A"], draws=10000, seed=1)
out["point"], out["lo"], out["hi"]
```
Draw whole tasks or sessions, never single samples; the same draw is reused across arms.

## 11. Share results others can check
```python
io.write_bundle("bundle", {"s1": (trace, windows)}, p, results={"s1": dict(a.to_dict(), session=None)})
```
```
heatspan validate --bundle bundle
```
The bundle holds the inputs, file hashes, parameters and stored results; `validate` recomputes everything and compares.

## 12. Common messages
| Message | Meaning and fix |
|---|---|
| `missing_baseline` | give `--baseline-c` or `baseline_c=` |
| `coverage_below_min` | a job window has less than 90% observed time; check sensor gaps |
| `zero_successes` | no job succeeded; per success values are undefined |
| `unscored_work` | some jobs have no verdict; they are excluded from success counts |
| law `?` unevaluable | not enough data to check it; never counted as passing |
| `input error: column 'time_s' missing` | rename columns to the names in Section 2 |
