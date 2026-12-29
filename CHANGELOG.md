# Changelog

## 1.2.1 (2026-12-29)

Three rules changed. Each has a new method id; the 1.2.0 rule stays selectable, and `heatspan.PROFILE_V120` selects
all three, with the same canonical form and parameter hash as release 1.2.0 (reproduction of earlier results).

| Rule | 1.2.1 (default) | 1.2.0 (kept) | Parameter |
|---|---|---|---|
| Trace time stamp | `trace.fresh_in_cell_hottest_zone.v2`: cell value stamped at the cell end, (k+1) g | `...v1`: stamped at the cell start, k g | `trace_stamp="end"` / `"start"` |
| Coverage | `coverage.clip.v2`: observed intervals clipped to the window | `coverage.midpoint.v1`: whole intervals by midpoint | `coverage_rule="clip"` / `"midpoint"` |
| Start temperature | `signature.start_at_or_before.v2`: latest trace point at or before the window start | `signature.start_first_inside.v1`: first point inside | `start_rule="at_or_before"` / `"first_inside"` |

Why. v1 stamped each cell's latest reading at the cell start, so a trace point could show a reading taken up to one
grid step after its time; with the first point inside the window as the start, a goal's start temperature could be read
almost two seconds after dispatch (falling 15 C in that time on one reported goal). Coverage by midpoint read up to
about one interval low on short windows (0.78 on a 3.9 s window that was fully sampled).

Unchanged: exposure, threshold time and cycling keep midpoint ownership (`partition.midpoint_priority.v1`); rainflow,
allocation and the account methods are unchanged. Values do change slightly through the new time stamp of the trace.

Added: `heatspan.goal_signature(trace, windows, params)` returning every per goal entry in one call (start, peak,
rise, heating rate, time to peak, end, time at or above each threshold, TEG with its baseline free parts Z and V,
positive part, TCG isolated and allocated, N_C, largest swing, coverage, reliability, recovery fall, recovery exposure).
Peak is the highest point of the reference trace; excursions shorter than a grid cell that end inside it are not in it.

Conformance: `conformance/suite_v2.json` (built by hand in `build_suite_v2.py`, run with `run_suite_v2.py`) adds the
new rules and the signature entries; `suite_v1.json` is unchanged and still passes.
