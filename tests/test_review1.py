"""Known answers from the 46.20 review (review-1) and the review's boundary and audit requirements."""
import json
import os

import numpy as np
import pytest
import rainflow as rf_independent      # independent implementation (PyPI rainflow), used only as a cross check

import heatspan as hs
from heatspan import decide, resample
from heatspan.account import explain, pool_totals
from heatspan.cycles import rainflow
from heatspan.params import REFERENCE

KA = {c["id"]: c for c in json.load(open(os.path.join(os.path.dirname(__file__), "known_answers_review1.json")))["cases"]}


def nodes_account(case, kinds=None):
    t = [n[0] for n in case["nodes"]]
    y = [n[1] for n in case["nodes"]]
    ws = [hs.Window(pid, a, b, kind=(kinds or {}).get(pid, "goal")) for pid, a, b in case["pieces"]]
    return hs.account(hs.from_arrays(t, y, REFERENCE, origin="none"), ws)


def test_stale_zone_fresh_in_cell():
    c = KA["stale-zone"]
    t = [s[0] for s in c["samples_time_zone_temp"]]
    z = [s[1] for s in c["samples_time_zone_temp"]]
    y = [s[2] for s in c["samples_time_zone_temp"]]
    tr = hs.from_zones(t, y, z, origin="none", expected_zones=["cpu", "gpu"])
    assert list(tr.y) == c["expect"]["hottest"]
    assert tr.meta["missing_zones"][1] == c["expect"]["second_cell_missing_zones"]
    assert bool(tr.meta["degraded"][1]) is c["expect"]["second_cell_degraded"]
    assert not tr.meta["degraded"][0]


@pytest.mark.parametrize("cid,kinds", [("split-rise", None), ("same-rise-with-pause", {"pause": "pause"}),
                                       ("floor-after-split", None)])
def test_node_accounting(cid, kinds):
    c = KA[cid]
    e = c["expect"]
    a = nodes_account(c, kinds)
    assert a.cycling == pytest.approx(e["continuous"])
    assert a.cycling_pieces == pytest.approx(e["independent_all"])
    assert a.cycling_goal_pieces == pytest.approx(e["independent_goals"])
    assert a.reset == pytest.approx(e["reset"]) and a.omitted == pytest.approx(e["omitted"])
    goals = [w for w in a.windows if w.kind == "goal"]
    assert [w.cycling_allocated for w in goals] == pytest.approx(e["allocated_goals"])
    assert a.residual == pytest.approx(e["residual"])
    assert a.laws_hold


def test_no_bridge():
    c = KA["no-bridge"]
    pts = [p for s in c["valid_stretches"] for p in s]
    tr = hs.from_arrays([p[0] for p in pts], [p[1] for p in pts], REFERENCE, origin="none")
    cyc = [x for x in rainflow(tr) if x.counted]
    assert sum(x.weight for x in cyc) == pytest.approx(c["expect"]["continuous"])
    assert sorted(x.weight for x in cyc) == pytest.approx(c["expect"]["weighted_half_cycle_contributions"])
    assert len(tr.stretches()) == 2          # the gap is never bridged; its cost is unknown


def test_failed_session_pooling():
    c = KA["failed-session"]
    rows = [dict(zip(c["columns"], r)) for r in c["sessions"]]
    out = pool_totals(rows)
    e = c["expect"]
    assert out["per_session"][0]["tesg"] is None and out["per_session"][0]["reason"] == e["first_session_reason"]
    assert out["tesg"] == pytest.approx(e["pooled_TESG"]) and out["tcsg"] == pytest.approx(e["pooled_TCSG"])
    assert out["successes_per_hour"] == pytest.approx(e["successes_per_hour"])
    assert out["success_rate"] == pytest.approx(e["success_rate"])


def test_paired_draw_exhaustive():
    c = KA["paired-draw"]
    A = {r[0]: r[1] for r in c["rows"]}
    B = {r[0]: r[2] for r in c["rows"]}
    out = resample.paired_bootstrap({"A": A, "B": B}, lambda s: (s["B"] - s["A"]) / 3, exhaustive=True)
    assert out["draws"] == c["expect"]["all_ordered_draws_with_replacement"]
    assert np.allclose(out["values"], c["expect"]["mean_paired_B_minus_A_every_draw"])
    assert out["lo"] == pytest.approx(2) and out["hi"] == pytest.approx(2)


def test_rate_tradeoff():
    c = KA["rate-tradeoff"]
    A, B, e = c["A"], c["B"], c["expect"]
    ex = decide.pause_margin(A[0], A[2], B[0], B[2])
    cy = decide.pause_margin(A[1], A[2], B[1], B[2])
    assert ex.per_success_1 == pytest.approx(e["TESG_A"]) and ex.per_success_2 == pytest.approx(e["TESG_B"])
    assert cy.per_success_1 == pytest.approx(e["TCSG_A"]) and cy.per_success_2 == pytest.approx(e["TCSG_B"])
    assert (ex.margin > 0) is e["B_improves_exposure_per_success"]
    assert (cy.margin == 0) is e["cycling_per_success_tied"]
    assert decide.classify_pause(ex, cy) == "neither lower"


# ---------- review requirements ----------

def test_gap_rule_exactly_two_seconds():
    a = hs.from_arrays([0, 2, 4], [50, 70, 50], REFERENCE, origin="none")
    assert len(a.stretches()) == 1                      # separation of exactly 2 s is observed
    b = hs.from_arrays([0, 2.000001, 4], [50, 70, 50], REFERENCE, origin="none")
    assert len(b.stretches()) == 2                      # just above 2 s is a gap (gap = sample separation)


def test_whole_versus_chunked_input_same_stretch():
    t = np.arange(0, 200.0)
    y = 60 + 15 * np.sin(t / 7.0)
    whole = rainflow(hs.from_arrays(t, y, REFERENCE, origin="none"))
    chunks = np.concatenate([t[:70], t[70:140], t[140:]]), np.concatenate([y[:70], y[70:140], y[140:]])
    joined = rainflow(hs.from_arrays(*chunks, REFERENCE, origin="none"))
    assert [(c.range_c, c.n) for c in whole] == [(c.range_c, c.n) for c in joined]


def test_missing_baseline_exposure_missing_cycling_kept():
    a = hs.account(hs.from_arrays([0, 1, 2], [50, 70, 50], origin="none"), [hs.Window("g", 0, 2)])
    assert a.exposure is None and a.window("g").exposure is None and "exposure" in a.reasons
    assert a.cycling == pytest.approx(2 * 0.5 * 4)
    assert next(v for v in a.laws if v.id == "A1").status == "unevaluable"


def test_empty_trace_is_unevaluable_not_passing():
    a = hs.account(hs.from_arrays([], [], REFERENCE, origin="none"), [hs.Window("g", 0, 10, success=True)])
    st = {v.id: v.status for v in a.laws}
    assert st["A1"] == "unevaluable" and st["A4"] == "unevaluable" and st["A3"] == "unevaluable"


def test_positive_part_straddling_baseline():
    p = REFERENCE
    a = hs.account(hs.from_arrays([0, 1], [p.baseline_c - 10, p.baseline_c + 10], p, origin="none"), [hs.Window("g", 0, 1)])
    from heatspan.exposure import accel
    hi = accel(p.baseline_c + 10, p) - accel(p.baseline_c, p)
    assert a.exposure_pos == pytest.approx(hi / 2)       # clip at nodes, then trapezoid (documented)
    assert a.exposure < a.exposure_pos


def test_hierarchy_views_and_waits():
    t = np.arange(0, 101.0)
    y = 55 + 20 * np.sin(t / 6.0) ** 2
    ws = [hs.Window("g", 0, 100, success=True),
          hs.Window("a1", 0, 40, kind="attempt", parent="g"), hs.Window("a2", 60, 100, kind="attempt", parent="g")]
    tr = hs.from_arrays(t, y, REFERENCE, origin="none")
    goal_view = hs.account(tr, ws)
    att_view = hs.account(tr, ws, view=["attempt"])
    assert goal_view.window("g").cycling_allocated == pytest.approx(goal_view.cycling)
    assert goal_view.window("a1").cycling_allocated == 0 and not goal_view.window("a1").owns_time
    a2 = next(v for v in goal_view.laws if v.id == "A2")
    assert a2.status == "holds"                          # parent = attempts + the wait between them
    s = att_view.window("a1").cycling_allocated + att_view.window("a2").cycling_allocated + att_view.residual_by_kind.get("unlabelled", 0.0)
    assert att_view.residual_by_kind["attempt"] == pytest.approx(att_view.window("a1").cycling_allocated + att_view.window("a2").cycling_allocated)
    assert s == pytest.approx(att_view.cycling)


def test_explain_finds_cross_boundary_cycle():
    t = [0, 1, 2, 3]
    y = [50, 60, 80, 60]
    ws = [hs.Window("g1", 0, 1), hs.Window("g2", 1, 3)]
    tr = hs.from_arrays(t, y, REFERENCE, origin="none")
    ex = explain(tr, ws, "g1")
    assert ex["allocated"] == pytest.approx(hs.account(tr, ws).window("g1").cycling_allocated)
    assert ex["cross_boundary_weight"] > 0 and ex["cycles"][0]["crosses_boundary"]
    assert ex["cycles"][0]["other_owners"]


@pytest.mark.parametrize("seed", range(40))
def test_rainflow_matches_independent_implementation(seed):
    rng = np.random.default_rng(seed)
    w = np.cumsum(rng.normal(0, 3, 300))
    y = np.round(40 + 80 * (w - w.min()) / (w.max() - w.min()), 2)      # keep inside the valid range
    ours = sorted((round(c.range_c, 6), c.n) for c in rainflow(hs.from_arrays(np.arange(300.0), y, REFERENCE, origin="none")))
    theirs = sorted((round(r, 6), n) for r, mean, n, i0, i1 in rf_independent.extract_cycles(y))
    from collections import Counter
    def agg(lst):
        c = Counter()
        for r, n in lst:
            c[r] += n
        return c
    assert agg(ours) == agg(theirs)


def test_interpolated_edges_keep_totals_and_split_exactly():
    t = np.arange(0, 50.0)
    y = 60 + 12 * np.sin(t / 4.0)
    ws = [hs.Window("a", 0, 17.3), hs.Window("b", 17.3, 31.6), hs.Window("c", 31.6, 49)]
    tr = hs.from_arrays(t, y, REFERENCE, origin="none")
    tr2 = hs.trace.with_boundaries(tr, [x for w in ws for x in (w.start, w.end)])
    a, b = hs.account(tr, ws), hs.account(tr2, ws)
    assert b.cycling == pytest.approx(a.cycling) and b.exposure == pytest.approx(a.exposure, rel=1e-4)
    assert b.window("a").owned_s == pytest.approx(17.3) and b.window("b").owned_s == pytest.approx(31.6 - 17.3)
    assert b.laws_hold
