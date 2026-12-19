# HeatSpan conformance suite, version 1

Language independent reference cases for anyone implementing the method in another language (Rust, C++, Julia, R, ...). An implementation conforms when it reproduces every case within the tolerances and satisfies every property on random inputs.

## Files
| File | Content |
|---|---|
| `suite_v1.json` | 14 trace cases, 3 aggregate cases, 9 properties, units, default tolerances |
| `build_suite.py` | writes the JSON; every expected value is derived by hand or from a closed form in this file, never by running HeatSpan |
| `run_suite.py` | runner for the Python reference implementation (`python3 conformance/run_suite.py`) |

## Case format
```
{"id", "tests", "params": {R0_c, m, range_floor_c, gap_s, ea_ev, t0_k, baseline_c, residue, ownership},
 "trace": {"t": [s], "y": [C]}, "windows": [[id, start_s, end_s, kind]], "expect": {...}, "derivation"}
```
Expected keys: `continuous` (cycling counted once per stretch), `independent_all` (every piece counted alone), `independent_goals` (goal pieces counted alone), `reset`, `omitted`, `allocated` (per window), `residual` (observed time in no window), `residual_goals_excluded` (everything not owned by a goal), `stretches`, `observed_s`, `exposure`, `exposure_positive`, `above_s`, `first_crossing`, `owned_s_total`.

## Definitions an implementation must follow
1. Stretches: consecutive samples further apart than `gap_s` break the trace; nothing is counted or integrated across a break. A separation equal to `gap_s` is observed.
2. Ownership: each sample interval belongs to the highest priority window containing its midpoint, ties to the window listed first; windows are half open [start, end).
3. Rainflow: turning points per stretch (plateaus collapse to their first sample), ASTM E1049 three point counting, residue counted as half cycles; weight n (R / R0)^m for R >= floor, else 0.
4. Allocation (first level crossing): one leg for a half cycle, two for a full cycle, each clipped to the cycle's extremes; walking a leg in its direction of travel, each temperature level belongs to the owner of the interval where it is first reached; share = level length / (legs x range).
5. Exposure: a(T) = exp(Ea/kB (1/T0 - 1/(T + 273.15))), kB = 8.617333262e-5 eV/K, integrand a(T) - a(Tb), trapezoid per observed interval, positive part clipped at nodes before integration.
6. Threshold time: linear between samples per interval; first crossing statuses at_start, observed, no_hit, no_hit_partial, left_unknown, no_data.
7. Per success values: ratios of totals including failed work; undefined when successes are zero.

## Tolerances
Default relative 1e-9, absolute 1e-12 (1e-9 near zero). Statuses, counts and identifiers must match exactly.

## Properties (check on random traces and partitions)
conservation, shares sum to one, nonnegative, merge additivity, identity, time shift invariance, decomposition identity, no bridge across gaps, split ratio k^(1-m). Statements and tolerances are in `suite_v1.json`.
