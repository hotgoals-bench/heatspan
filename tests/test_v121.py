"""Release 1.2.1: trace stamped at the cell end, start at or before dispatch, coverage by clipping, goal_signature."""
import math

import numpy as np
import pytest

import heatspan as hs
from heatspan.exposure import accel
from heatspan.params import PROFILE_V120

REF = hs.Params(baseline_c=49.3)


def falling(params, t_end=20.0, dt=0.05, phase=0.037):
    """Raw readings every 50 ms on two zones, the hotter one falling 1 C per second (zone b 10 C cooler)."""
    t = np.arange(phase, t_end, dt)
    y = 80.0 - t
    tt = np.concatenate([t, t]); yy = np.concatenate([y, y - 10.0]); zz = ["a"] * len(t) + ["b"] * len(t)
    return t, y, hs.from_zones(tt, yy, zz, params, origin="none")


# ---------- trace v2 and the start at dispatch ----------

def test_falling_temperature_start_equals_latest_reading_at_or_before_dispatch():
    t, y, tr = falling(REF)
    dispatch = 10.0                                    # on a grid point
    g = hs.goal_signature(tr, [hs.Window("g", dispatch, 15.0)]).by_id("g")
    latest = y[t <= dispatch][-1]                      # raw reading at 9.987
    assert g.start_c == pytest.approx(latest, abs=1e-12)
    assert g.peak_c >= g.start_c                       # A6: peak includes the start point


def test_start_never_reads_after_dispatch():
    t, y, tr = falling(REF)
    for dispatch in (10.0, 10.26, 10.5, 10.99):
        s = hs.goal_signature(tr, [hs.Window("g", dispatch, 15.0)]).by_id("g").start_c
        # the start is a reading taken at or before dispatch (latest one on the grid), so on a falling trace it is
        # at least the reading at dispatch and at most one grid step older
        assert s >= y[t <= dispatch][-1] - 1e-12
        assert s <= y[t <= dispatch - 1.0][-1] + 1e-12


def test_v1_profile_reproduces_120_start_after_dispatch():
    t, y, tr = falling(PROFILE_V120.with_(baseline_c=49.3))
    s = hs.goal_signature(tr, [hs.Window("g", 10.0, 15.0)]).by_id("g").start_c
    assert s == pytest.approx(y[t < 11.0][-1], abs=1e-12)    # 1.2.0: the reading at 10.987, after dispatch


def test_goal_2936_shape():
    """The reported case: a 7 C fall inside the dispatch cell. v2 start is the cell before dispatch (73.2 C)."""
    raw_t = np.array([1268.037 + 0.05 * k for k in range(20)] + [1269.037 + 0.05 * k for k in range(20)]
                     + [1270.038 + 0.05 * k for k in range(20)])
    raw_y = np.array([72.4 + 0.04 * k for k in range(20)] + [73.3, 73.3, 73.4, 73.5, 73.5, 73.6, 72.8, 71.9, 71.1,
                                                              70.3, 69.5, 68.8, 68.1, 68.4, 68.8, 68.3, 67.7, 67.2, 66.6, 66.0]
                     + list(np.linspace(65.6, 58.6, 20)))
    tr = hs.from_zones(raw_t, raw_y, ["z1"] * len(raw_t), REF, origin="none")
    s = hs.goal_signature(tr, [hs.Window("g", 1269.259, 1290.0)]).by_id("g").start_c
    assert s == pytest.approx(raw_y[19], abs=1e-12)            # reading at 1268.987, the latest at or before 1269.0
    v1 = hs.from_zones(raw_t, raw_y, ["z1"] * len(raw_t), PROFILE_V120.with_(baseline_c=49.3), origin="none")
    # 1.2.0: first point inside is the 1270.0 stamp, holding the reading of 1270.987 (58.6 C, the site value in the
    # parity report), almost 2 s after dispatch
    assert hs.goal_signature(v1, [hs.Window("g", 1269.259, 1290.0)]).by_id("g").start_c == pytest.approx(58.6)


def test_start_in_a_gap_falls_back_to_first_inside():
    tr = hs.from_arrays([0, 1, 2, 10, 11, 12], [60, 61, 62, 70, 71, 72], REF, origin="none")
    g = hs.goal_signature(tr, [hs.Window("g", 5.0, 12.0)]).by_id("g")
    assert g.start_c == 70.0


# ---------- coverage by clipping ----------

def test_short_window_full_sampling_coverage_one():
    tr = hs.from_arrays(np.arange(0, 11.0), np.full(11, 60.0), REF, origin="none")
    w = hs.Window("g", 3.3, 4.5)                                # 1.2 s inside fully sampled time
    assert hs.goal_signature(tr, [w]).by_id("g").coverage == pytest.approx(1.0, abs=1e-12)
    v1 = hs.from_arrays(np.arange(0, 11.0), np.full(11, 60.0), PROFILE_V120.with_(baseline_c=49.3), origin="none")
    assert hs.goal_signature(v1, [w]).by_id("g").coverage == pytest.approx(1.0 / 1.2)   # 1.2.0 midpoint rule


def test_coverage_counts_gaps_exactly():
    tr = hs.from_arrays([0, 1, 2, 6, 7, 8], [60] * 6, REF, origin="none")    # gap 2..6
    c = hs.goal_signature(tr, [hs.Window("g", 1.5, 7.5)]).by_id("g").coverage
    assert c == pytest.approx((0.5 + 1.5) / 6.0, abs=1e-12)


# ---------- the goal signature ----------

def test_teg_equals_z_minus_baseline_weight_times_v():
    rng = np.random.default_rng(3)
    tr = hs.from_arrays(np.arange(0, 60.0), 50 + 30 * rng.random(60), REF, origin="none")
    g = hs.goal_signature(tr, [hs.Window("g", 7.2, 41.6)]).by_id("g")
    assert g.teg == pytest.approx(g.z - float(accel(49.3, REF)) * g.v_s, rel=1e-12, abs=1e-12)
    other = hs.goal_signature(tr, [hs.Window("g", 7.2, 41.6)], REF.with_(baseline_c=43.6)).by_id("g")
    assert other.teg == pytest.approx(g.z - float(accel(43.6, REF)) * g.v_s, rel=1e-12, abs=1e-12)


def test_signature_matches_account_values():
    rng = np.random.default_rng(7)
    tr = hs.from_arrays(np.arange(0, 120.0), 50 + 35 * rng.random(120), REF, origin="none")
    ws = [hs.Window("g1", 2.5, 40.0, success=True), hs.Window("g2", 40.0, 90.0, success=False),
          hs.Window("p", 90.0, 100.0, kind="pause")]
    sig = hs.goal_signature(tr, ws)
    acc = hs.account(tr, ws)
    assert [r.id for r in sig.rows] == ["g1", "g2"]
    for r in sig.rows:
        a = acc.window(r.id)
        for k, v in (("start_c", a.start_c), ("peak_c", a.peak_c), ("teg", a.exposure), ("coverage", a.coverage),
                     ("tcg_isolated", a.cycling_isolated), ("tcg_allocated", a.cycling_allocated),
                     ("recovery_fall_c", a.recovery_fall_c)):
            assert getattr(r, k) == v
    assert sig.methods["trace"].endswith(".v2") and sig.methods["coverage"] == "coverage.clip.v2"
    assert all(v.status != "fails" for v in sig.account.laws)


def test_cycles_and_largest_swing():
    tr = hs.from_arrays([0, 1, 2, 3, 4], [50, 80, 60, 70, 50], REF, origin="none")
    g = hs.goal_signature(tr, [hs.Window("g", 0, 4)]).by_id("g")
    assert g.n_cycles == 2.0                    # full 60-70 (1) + half 50->80 + half 80->50
    assert g.largest_swing_c == 30.0
    assert g.tcg_isolated == pytest.approx(1 * (10 / 10) ** 2 + 2 * 0.5 * (30 / 10) ** 2)


def test_recovery_exposure_constant_after_the_goal():
    tr = hs.from_arrays(np.arange(0, 200.0), np.full(200, 70.0), REF, origin="none")
    g = hs.goal_signature(tr, [hs.Window("g", 10, 20)]).by_id("g")
    rs = REF.recovery_s
    assert g.recovery_v_s == pytest.approx(rs)
    assert g.recovery_exposure == pytest.approx(rs * (float(accel(70.0, REF)) - float(accel(49.3, REF))), rel=1e-12)


def test_params_that_shape_the_trace_must_match():
    tr = hs.from_arrays(np.arange(0, 10.0), np.full(10, 60.0), REF, origin="none")
    with pytest.raises(ValueError):
        hs.goal_signature(tr, [hs.Window("g", 0, 5)], REF.with_(grid_s=0.5))


# ---------- reproduction of 1.2.0 ----------

def test_profile_v120_keeps_the_120_hash():
    assert PROFILE_V120.with_(baseline_c=49.3).hash.startswith("490f284b445c447c")
    assert PROFILE_V120.hash.startswith("0981e2c0ec3a8eb7")
    assert hs.Params(baseline_c=49.3).hash != PROFILE_V120.with_(baseline_c=49.3).hash


def test_unknown_rule_rejected():
    with pytest.raises(ValueError):
        hs.Params(coverage_rule="nearest")
