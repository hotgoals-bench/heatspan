"""Writes suite_v2.json: the rules added in release 1.2.1 (trace stamped at the cell end, start at or before the window
start, coverage by clipping) and the goal signature entries. Every expected value is derived by hand or from a closed
form written here, never by running the library under test. suite_v1.json stays valid unchanged."""
import json, math
KB = 8.617333262e-5
def a(Tc, ea=0.7, t0=323.15): return math.exp(ea / KB * (1 / t0 - 1 / (Tc + 273.15)))
W = lambda n, R, R0=10.0, m=2.0, floor=5.0: 0.0 if R < floor else n * (R / R0) ** m
P = {"grid_s": 1.0, "gap_s": 2.0, "baseline_c": 49.3, "recovery_s": 60.0, "R0_c": 10.0, "m": 2.0, "range_floor_c": 5.0,
     "trace_stamp": "end", "coverage_rule": "clip", "start_rule": "at_or_before"}
Z = []   # zone cases: raw readings -> trace
S = []   # signature cases: trace (already on the grid) + one window -> signature entries
def zone_case(id, what, raw, expect, params=None, derivation=""):
    Z.append({"id": id, "tests": what, "params": dict(P, **(params or {})), "raw": raw, "expect": expect, "derivation": derivation})
def sig_case(id, what, trace, window, expect, params=None, derivation=""):
    S.append({"id": id, "tests": what, "params": dict(P, **(params or {})), "trace": trace, "window": window,
              "expect": expect, "derivation": derivation})

zone_case("stamp_cell_end", "fresh in cell, hottest zone, value stamped at the cell end",
          {"t": [0.1, 0.2, 0.6, 1.3, 1.4], "y": [50, 60, 55, 70, 65], "zone": ["a", "b", "a", "a", "b"]},
          {"t": [1.0, 2.0], "y": [60.0, 70.0]},
          derivation="cell [0,1): latest a 55 (0.6), latest b 60 (0.2), hottest 60 -> t=1; cell [1,2): a 70, b 65 -> t=2")
zone_case("stamp_cell_start_v1", "release 1.2.0 rule kept for reproduction",
          {"t": [0.1, 0.2, 0.6, 1.3, 1.4], "y": [50, 60, 55, 70, 65], "zone": ["a", "b", "a", "a", "b"]},
          {"t": [0.0, 1.0], "y": [60.0, 70.0]}, {"trace_stamp": "start"})
zone_case("short_excursion_not_kept", "a reading early in a cell is replaced by the zone's latest reading",
          {"t": [0.2, 0.5, 0.9], "y": [60, 90, 61], "zone": ["a", "a", "a"]}, {"t": [1.0], "y": [61.0]},
          derivation="only the latest reading of zone a in [0,1) (0.9 s, 61 C) is kept; the 90 C reading is not in the trace")

sig_case("start_at_or_before", "start is the latest point at or before the window start",
         {"t": [0, 1, 2, 3], "y": [70, 66, 62, 58]}, ["g", 1.4, 3.0], {"start_c": 66.0, "peak_c": 66.0, "rise_c": 0.0},
         derivation="last point with t <= 1.4 is t=1 (66 C); points read: t=1,2,3; peak 66")
sig_case("start_first_inside_v1", "release 1.2.0 rule", {"t": [0, 1, 2, 3], "y": [70, 66, 62, 58]}, ["g", 1.4, 3.0],
         {"start_c": 62.0, "peak_c": 62.0}, {"start_rule": "first_inside"})
sig_case("start_in_gap", "a window starting inside a gap starts at its first point",
         {"t": [0, 1, 2, 10, 11, 12], "y": [60, 61, 62, 70, 71, 72]}, ["g", 5.0, 12.0], {"start_c": 70.0, "peak_c": 72.0})
sig_case("coverage_short_window", "a 1.2 s window inside fully sampled time is fully covered",
         {"t": list(range(11)), "y": [60] * 11}, ["g", 3.3, 4.5], {"coverage": 1.0})
sig_case("coverage_short_window_v1", "release 1.2.0 midpoint rule on the same window",
         {"t": list(range(11)), "y": [60] * 11}, ["g", 3.3, 4.5], {"coverage": 1.0 / 1.2}, {"coverage_rule": "midpoint"},
         derivation="only the interval [3,4] has its midpoint (3.5) in [3.3, 4.5): 1 s / 1.2 s")
sig_case("coverage_gap", "observed seconds clipped to the window, gap excluded",
         {"t": [0, 1, 2, 6, 7, 8], "y": [60] * 6}, ["g", 1.5, 7.5], {"coverage": 2.0 / 6.0},
         derivation="[1.5,2] 0.5 s + gap 2..6 unobserved + [6,7.5] 1.5 s = 2 s of 6 s")
sig_case("z_v_constant", "TEG = Z - a(Tb) V on a constant trace",
         {"t": list(range(11)), "y": [70] * 11}, ["g", 0, 10],
         {"z": 10 * a(70), "v_s": 10.0, "teg": 10 * (a(70) - a(49.3))})
sig_case("cycles_nested", "N_C and the largest swing on the window's own points",
         {"t": [0, 1, 2, 3, 4], "y": [50, 80, 60, 70, 50]}, ["g", 0, 4],
         {"n_cycles": 2.0, "largest_swing_c": 30.0, "tcg_isolated": W(1, 10) + 2 * W(.5, 30)},
         derivation="full 60-70 (n 1), half 50->80 and half 80->50 (n 0.5 each)")
sig_case("recovery_constant", "recovery exposure over [end, end + recovery_s)",
         {"t": list(range(100)), "y": [70] * 100}, ["g", 10, 20],
         {"recovery_v_s": 60.0, "recovery_exposure": 60 * (a(70) - a(49.3)), "recovery_fall_c": 0.0})

json.dump({"suite": "heatspan conformance", "version": 2, "release": "1.2.1", "extends": "suite_v1.json",
           "units": {"time": "s", "temperature": "C", "exposure": "equivalent s at T0", "cycling": "equivalent cycles"},
           "tolerance_default": {"relative": 1e-9, "absolute": 1e-12},
           "definitions": {
               "trace_stamp": "end: each grid cell [k g, (k+1) g) takes the hottest zone's latest reading in the cell, stamped at (k+1) g; start: stamped at k g (1.2.0)",
               "start_rule": "at_or_before: the latest trace point at or before the window start when that start lies in an observed interval or on a point, else the first point inside; first_inside: the first point inside (1.2.0)",
               "coverage_rule": "clip: observed seconds of every observed interval clipped to the window, over the window length (at most 1); midpoint: whole intervals whose midpoint lies in the window (1.2.0)",
               "signature_points": "start point plus every point inside the closed window: peak, rise, heating rate and time to peak read these",
               "z_v": "z = sum over observed intervals with midpoint in the window of dt (a(T_k) + a(T_k+1)) / 2; v = sum of their dt; teg = z - a(Tb) v",
               "n_cycles": "sum of n over counted cycles (weight > 0) on the window's own points",
               "recovery": "intervals with midpoint in [end, end + recovery_s): exposure and observed seconds; fall = last window point minus the lowest point in (end, end + recovery_s]"},
           "zone_cases": Z, "signature_cases": S}, open("suite_v2.json", "w"), indent=1)
print(len(Z), "zone cases,", len(S), "signature cases")
