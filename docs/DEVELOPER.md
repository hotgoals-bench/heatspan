# HeatSpan developer guide

## Principles
1. One implementation per definition. Every published number comes from this code.
2. Pure functions over immutable inputs; no global state; randomness only with an explicit seed.
3. Missing is never zero: a value that cannot be computed is `None` with a reason.
4. Identities are checked, not assumed (laws A1 to A9).
5. A change of definition is a new method id; old ids stay callable.
6. Expected test values are derived by hand or from closed forms, never by running the code under test.

## Layout
| Module | Role |
|---|---|
| `params.py` | `Params` (frozen), `METHODS` registry, priorities, canonical JSON and SHA256 hash, `REFERENCE` profile |
| `trace.py` | `Trace`, `from_arrays`, `from_zones` (fresh in cell hottest zone, stamped at the cell end), `with_boundaries` (interpolated edges) |
| `signature.py` | `goal_signature`: every per goal entry in one call (start, peak, rise, heating rate, threshold time, TEG with Z and V, TCG isolated and allocated, N_C, largest swing, coverage, recovery) |
| `windows.py` | `Window`, `partition` (midpoint priority ownership), `coverage` (clipped, v2), owner codes `RESIDUAL`, `GAP` |
| `exposure.py` | Arrhenius weight, interval exposure (signed, positive), threshold time, first crossing with status |
| `cycles.py` | turning points, ASTM E1049 rainflow, weights, legs, allocation policies (level, duration, peak, completion), counts per piece and per window |
| `account.py` | `account` (one view), `WindowValues`, `Account`, laws, `explain`, `pool`, `pool_totals` |
| `decide.py` | Propositions 2 and 3, boundary reversal, baseline crossover, dominance, breakpoints, budgets |
| `resample.py` | cluster bootstrap, leave one out, paired block bootstrap |
| `io.py` | CSV readers and writers, bundles, validation |
| `report.py` | console and HTML reports |
| `cli.py` | `heatspan report | compare | validate | params` |

## Data flow
```
samples -> Trace (stretches) -> partition(view) -> exposure per interval -> sums per owner
                                               -> rainflow per stretch -> allocation per owner
                                               -> counts per piece and per window
        -> Account (windows, totals, per success, decomposition) -> laws -> report / bundle
```

## Invariants you must keep
- `Trace` copies and freezes its arrays; never mutate them.
- Every observed interval has exactly one owner; gaps have none.
- Rainflow never crosses a stretch break.
- Allocation shares of every counted cycle sum to one.
- `account` never adds parent and child totals; views select the owners.
- Per success values are `None` when successes are zero.

## Adding an allocation policy
1. Add a branch in `cycles.shares` that returns nonnegative fractions per owner summing to one.
2. Register a method id in `params.METHODS` documentation and accept the name in `cli._common`.
3. Add hand derived cases to `tests/` and, if it becomes part of the standard, to `conformance/suite_v1.json` through `build_suite.py`.
4. Run the property tests; conservation and merge additivity must hold.

## Adding a metric to the signature
Compute it in `account._signature` from the window's own readings, add a field to `WindowValues` with a default, document it in `docs/SCIENCE.md`, add a known answer test.

## Changing a definition
Never edit a definition in place. Add a new method id (for example `exposure.arrhenius.v2`), keep v1 selectable, update `METHODS`, and record the change in the changelog. The parameter hash changes automatically.

## Tests
```
pip install -e ".[test]"
pytest -q tests                      # unit, known answers, properties, CLI, bundles
python3 conformance/run_suite.py     # language independent reference cases
python3 scripts/bench.py             # performance on this machine
```
- `tests/test_core.py`: reference fixtures, monotone split ratio, floors, gaps, exposure, signature, decisions, property tests (hypothesis), CSV and bundle round trips.
- `tests/test_review1.py`: review known answers, zones, gap rule, chunking, baseline, crossing statuses, hierarchy, unevaluable laws, `explain`, paired bootstrap, independent rainflow cross check, interpolated edges.

## Conformance for other languages
`conformance/README.md` defines the case format, the definitions an implementation must follow and the tolerances. An implementation in another language conforms when it passes all cases and the nine properties on random inputs.

## Tested platforms
| Platform | Python | numpy | Tests | Conformance |
|---|---|---|---|---|
| GB10 accelerator system, Linux aarch64 | 3.12.3 | 2.5.5 | 101 passed | 17 of 17 |
| Second GB10 system, Linux aarch64 | 3.12.3 | 2.5.5 | 101 passed | 17 of 17 |
| x86 laptop, Linux x86_64 | 3.13.7 | 2.5.5 | 101 passed | 17 of 17 |
| Apple silicon, macOS arm64 | 3.14.6 | 2.5.5 | 101 passed | 17 of 17 |
Also installed and imported with numpy 1.26.4 on Python 3.12.

## Release checklist
1. All tests, conformance and bench pass on the platforms above.
2. Version bumped in `pyproject.toml` and `heatspan/__init__.py`; changelog updated.
3. No machine paths, personal names or private data in code, tests, examples or generated reports.
4. Tag `vX.Y.Z` on main and push the tag.
