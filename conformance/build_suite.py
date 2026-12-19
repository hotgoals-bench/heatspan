"""Writes suite_v1.json. Every expected value is derived by hand or from a closed form written here, never by
running the library under test."""
import json, math
KB = 8.617333262e-5
def a(Tc, ea=0.7, t0=323.15): return math.exp(ea / KB * (1 / t0 - 1 / (Tc + 273.15)))
W = lambda n, R, R0=10.0, m=2.0, floor=5.0: 0.0 if R < floor else n * (R / R0) ** m
P = {"R0_c": 10.0, "m": 2.0, "range_floor_c": 5.0, "gap_s": 2.0, "ea_ev": 0.7, "t0_k": 323.15, "baseline_c": 49.3,
     "residue": "half cycles", "ownership": "interval midpoint, half open windows, highest priority then first listed"}
C = []
def case(id, what, trace, windows, expect, params=None, derivation=""):
    C.append({"id": id, "tests": what, "params": dict(P, **(params or {})), "trace": trace, "windows": windows,
              "expect": expect, "derivation": derivation})
case("constant", "no change gives no cycles", {"t": [0, 1, 2, 3], "y": [50] * 4}, [["g", 0, 3, "goal"]],
     {"continuous": 0, "allocated": {"g": 0}, "residual": 0})
case("rise_split_10_20", "one 30 C half cycle split 10:20 by levels",
     {"t": [0, 1, 2], "y": [50, 60, 80]}, [["g1", 0, 1, "goal"], ["g2", 1, 2, "goal"]],
     {"continuous": W(.5, 30), "allocated": {"g1": W(.5, 30) / 3, "g2": 2 * W(.5, 30) / 3}, "residual": 0,
      "independent_all": W(.5, 10) + W(.5, 20), "independent_goals": W(.5, 10) + W(.5, 20)},
     derivation="0.5*(30/10)^2 = 4.5; levels 50..60 first crossed in g1, 60..80 in g2")
case("split_rise_floor0", "reset loss of splitting a monotone leg (no floor)",
     {"t": [0, 1, 2], "y": [50, 60, 70]}, [["goal1", 0, 1, "goal"], ["goal2", 1, 2, "goal"]],
     {"continuous": 2, "independent_all": 1, "independent_goals": 1, "reset": 1, "omitted": 0,
      "allocated": {"goal1": 1, "goal2": 1}, "residual": 0}, {"range_floor_c": 0.0})
case("rise_with_pause", "omitted interval: the second piece is a pause",
     {"t": [0, 1, 2], "y": [50, 60, 70]}, [["goal1", 0, 1, "goal"], ["pause", 1, 2, "pause"]],
     {"continuous": 2, "independent_all": 1, "independent_goals": 0.5, "reset": 1, "omitted": 0.5,
      "allocated": {"goal1": 1, "pause": 1}, "residual_goals_excluded": 1}, {"range_floor_c": 0.0})
case("floor_after_split", "pieces below the floor vanish when counted alone",
     {"t": [0, 1, 2], "y": [50, 54, 58]}, [["goal1", 0, 1, "goal"], ["goal2", 1, 2, "goal"]],
     {"continuous": 0.32, "independent_all": 0, "independent_goals": 0, "reset": 0.32, "omitted": 0,
      "allocated": {"goal1": 0.16, "goal2": 0.16}, "residual": 0})
case("nested_cycle", "full cycle nested in a falling leg; clipped return leg",
     {"t": [0, 1, 2, 3, 4], "y": [50, 80, 60, 70, 50]}, [["A", 0, 2, "goal"], ["B", 2, 4, "goal"]],
     {"continuous": W(1, 10) + 2 * W(.5, 30), "allocated": {"A": 4.5 + 3.0, "B": 1.0 + 1.5}, "residual": 0},
     derivation="full cycle 60-70 (weight 1) lies in B; half 50->80 (4.5) in A; residue half 80->50 (4.5): levels 80..60 first in A (2/3), 60..50 in B (1/3)")
case("cross_gap", "a gap splits the trace; nothing is bridged",
     {"t": [0, 1, 8, 9], "y": [50, 60, 90, 80]}, [["g", 0, 9, "goal"]],
     {"continuous": 1.0, "allocated": {"g": 1.0}, "residual": 0, "stretches": 2})
case("gap_rule_boundary", "separation of exactly gap_s is observed; above is a gap",
     {"t": [0, 2, 4], "y": [50, 70, 50]}, [["g", 0, 4, "goal"]], {"stretches": 1, "observed_s": 4})
case("residual_outside_goals", "a swing in unlabelled time stays in the residual",
     {"t": [0, 1, 2, 3, 4], "y": [50, 50, 70, 50, 50]}, [["g", 0, 1, "goal"]],
     {"continuous": 2 * W(.5, 20), "allocated": {"g": 0}, "residual": 2 * W(.5, 20)})
case("exposure_constant", "constant temperature: exposure = duration x (a(T) - a(Tb))",
     {"t": [0, 10], "y": [70, 70]}, [["g", 0, 10, "goal"]], {"exposure": 10 * (a(70) - a(49.3))},
     {"gap_s": 20.0}, derivation="Arrhenius weight a(T)=exp(Ea/kB (1/T0 - 1/(T+273.15))), trapezoid")
case("exposure_at_baseline", "trace at the baseline gives zero exposure",
     {"t": [0, 1, 2], "y": [49.3, 49.3, 49.3]}, [["g", 0, 2, "goal"]], {"exposure": 0.0})
case("exposure_positive_part", "clip at nodes, then trapezoid",
     {"t": [0, 1], "y": [39.3, 59.3]}, [["g", 0, 1, "goal"]],
     {"exposure": 0.5 * ((a(39.3) - a(49.3)) + (a(59.3) - a(49.3))), "exposure_positive": 0.5 * (a(59.3) - a(49.3))})
case("threshold_linear", "time above 85 C and first crossing, linear between samples",
     {"t": [0, 10], "y": [80, 90]}, [["g", 0, 10, "goal"]],
     {"above_s": {"85": 5.0}, "first_crossing": {"85": {"status": "observed", "time_s": 5.0}, "92": {"status": "no_hit"}}},
     {"gap_s": 20.0})
case("overlap_union", "overlapping windows cover their union once",
     {"t": [0, 1, 2, 3, 4, 5, 6], "y": [60] * 7}, [["c1", 0, 4, "call"], ["c2", 3, 6, "call"]], {"owned_s_total": 6.0})
PER = [{"id": "pool_zero_success", "tests": "ratio of totals with a zero success session",
        "sessions": [{"duration_s": 600, "judged": 2, "successes": 0, "exposure": 30, "cycling": 2},
                     {"duration_s": 1200, "judged": 3, "successes": 2, "exposure": 60, "cycling": 4}],
        "expect": {"session_0_tesg": None, "pooled_tesg": 45, "pooled_tcsg": 3, "successes_per_hour": 4, "success_rate": 0.4}},
       {"id": "correctness_break_even", "tests": "Proposition 2 margin and break even success rate",
        "inputs": {"c_a": 6, "s_a": 0.9, "c_b": 5, "s_b": 0.6},
        "expect": {"per_success_a": 6 / 0.9, "per_success_b": 5 / 0.6, "break_even_s_a": 0.72, "margin": 5 * 0.9 - 6 * 0.6}},
       {"id": "pause_margin", "tests": "Proposition 3 margin, retained fractions",
        "inputs": {"r1": 120, "q1": 12, "r2": 75, "q2": 6},
        "expect": {"per_success_1": 10, "per_success_2": 12.5, "margin": 120 * 6 - 75 * 12, "q": 0.5, "b": 0.625}}]
PROPS = [
    {"id": "conservation", "statement": "sum of allocated cycling over all owners (residual included) equals continuous cycling", "tolerance": "1e-9 relative"},
    {"id": "shares_sum_to_one", "statement": "each counted cycle's shares over owners sum to 1", "tolerance": "1e-12 absolute"},
    {"id": "nonnegative", "statement": "every allocation is >= 0", "tolerance": "-1e-12"},
    {"id": "merge_additivity", "statement": "merging two adjacent windows gives the sum of their allocations and exposures", "tolerance": "1e-9 relative"},
    {"id": "identity", "statement": "a single window covering the whole trace receives all cycling and equals its independent count", "tolerance": "1e-12 relative"},
    {"id": "time_shift", "statement": "shifting all times and windows by a constant changes nothing", "tolerance": "1e-9 relative"},
    {"id": "decomposition", "statement": "continuous - goals alone = (continuous - all pieces alone) + (pieces outside goals alone)", "tolerance": "1e-9 relative"},
    {"id": "no_bridge", "statement": "no cycle and no exposure spans a gap longer than gap_s", "tolerance": "exact"},
    {"id": "split_ratio", "statement": "splitting a monotone half cycle into k equal pieces above the floor multiplies its weight by k^(1-m)", "tolerance": "1e-12 relative"}]
json.dump({"suite": "heatspan conformance", "version": 1, "units": {"time": "s", "temperature": "C", "exposure": "equivalent s at T0", "cycling": "equivalent cycles"},
           "tolerance_default": {"relative": 1e-9, "absolute": 1e-12}, "trace_cases": C, "aggregate_cases": PER, "properties": PROPS},
          open("suite_v1.json", "w"), indent=1)
print(len(C), "trace cases,", len(PER), "aggregate cases,", len(PROPS), "properties")
