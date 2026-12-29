import json
import os

import numpy as np
import pytest
from hypothesis import given, settings, strategies as st

import heatspan as hs
from heatspan import decide
from heatspan.cycles import count_window, rainflow, total
from heatspan.exposure import accel

HERE = os.path.dirname(__file__)
from heatspan.params import REFERENCE
P0 = REFERENCE.with_(range_floor_c=0.0)          # test profile: no floor


def acct(t, y, wins, p=REFERENCE, **kw):
    tr = hs.from_arrays(t, y, p, origin="none")
    return hs.account(tr, wins, **kw)


# ---------- known answers ----------

@pytest.mark.parametrize("fx", json.load(open(os.path.join(HERE, "conformance_fixtures.json"))), ids=lambda f: f["name"])
def test_conformance_fixtures(fx):
    ws = [hs.Window(k, a, b) for k, a, b in fx["windows"]]
    a = acct(fx["t"], fx["y"], ws)
    assert a.cycling == pytest.approx(fx["expect_total"], abs=1e-12)
    for k, v in fx["expect_alloc"].items():
        assert a.window(k).cycling_allocated == pytest.approx(v, abs=1e-12)
    assert a.residual_by_kind.get("unlabelled", 0.0) == pytest.approx(fx["expect_residual"], abs=1e-12)
    assert all(v.holds is not False for v in a.laws if v.id != "A7")   # A7 flags windows with gaps


def test_monotone_50_60_70():
    ws = [hs.Window("a", 0, 1), hs.Window("b", 1, 2)]
    a = acct([0, 1, 2], [50, 60, 70], ws, P0)
    assert a.cycling == pytest.approx(2.0)                 # 0.5 * (20/10)^2
    assert a.cycling_goal_pieces == pytest.approx(1.0)     # 0.5 + 0.5
    assert a.window("a").cycling_allocated == pytest.approx(1.0)
    assert a.window("b").cycling_allocated == pytest.approx(1.0)
    assert a.reset == pytest.approx(1.0) and a.omitted == pytest.approx(0.0)


@pytest.mark.parametrize("k", [1, 2, 3, 4, 5, 8])
@pytest.mark.parametrize("m", [1.0, 2.0, 3.0])
def test_split_ratio_k_pow_1_minus_m(k, m):
    p = P0.with_(exponent=m)
    t = np.arange(k + 1.0)
    y = 50 + np.linspace(0, 40, k + 1)
    ws = [hs.Window("w%d" % i, i, i + 1) for i in range(k)]
    a = acct(t, y, ws, p)
    assert a.cycling_goal_pieces / a.cycling == pytest.approx(k ** (1 - m))


def test_floor_drops_pieces():
    ws = [hs.Window("a", 0, 1), hs.Window("b", 1, 2)]
    a = acct([0, 1, 2], [50, 54, 58], ws)                  # 8 C counts, 4 C pieces do not
    assert a.cycling == pytest.approx(0.5 * 0.8 ** 2)
    assert a.cycling_goal_pieces == 0.0


def test_constant_baseline_zero_and_below_negative():
    p = REFERENCE
    a = acct(np.arange(11.0), np.full(11, p.baseline_c), [hs.Window("g", 0, 10)])
    assert a.exposure == pytest.approx(0.0, abs=1e-12) and a.cycling == 0.0
    b = acct(np.arange(11.0), np.full(11, 40.0), [hs.Window("g", 0, 10)])
    assert b.exposure < 0 and b.exposure_pos == 0.0
    assert b.exposure == pytest.approx(10 * (accel(40.0, p) - accel(p.baseline_c, p)))


def test_overlapping_calls_cover_six_seconds():
    t = np.arange(0, 7.0)
    a = acct(t, np.full(7, 60.0), [hs.Window("c1", 0, 4, kind="call"), hs.Window("c2", 3, 6, kind="call")], view=["call"])
    owned = sum(w.owned_s for w in a.windows)
    assert owned == pytest.approx(6.0)


def test_gap_splits_and_is_never_assigned():
    t = [0, 1, 2, 10, 11, 12]
    y = [50, 70, 50, 50, 70, 50]
    a = acct(t, y, [hs.Window("g", 0, 12)])
    assert a.observed_s == pytest.approx(4.0)
    assert a.cycling == pytest.approx(4 * 0.5 * 4.0)       # four 20 C half cycles, two per stretch
    assert a.window("g").coverage == pytest.approx(4 / 12)
    assert not a.window("g").reliable


def test_aggregation_identities_synthetic():
    # three goals (2 succeed), one pause; per success = totals / successes, failed work included
    t = np.arange(0, 601.0)
    y = 50 + 20 * np.sin(t / 15.0) ** 2
    ws = [hs.Window("g1", 0, 150, success=True), hs.Window("g2", 150, 300, success=False),
          hs.Window("p", 300, 400, kind="pause"), hs.Window("g3", 400, 600, success=True)]
    a = acct(t, y, ws)
    assert a.n_success == 2 and a.n_judged == 3
    assert a.goals_per_hour == pytest.approx(3600 * 2 / 600)
    assert a.tesg_session == pytest.approx(a.exposure / 2)
    assert a.tcsg_session == pytest.approx(a.cycling / 2)
    assert a.tesg_goals == pytest.approx(sum(a.window(k).exposure for k in ("g1", "g2", "g3")) / 2)
    assert a.exposure == pytest.approx(sum(w.exposure for w in a.windows) + a.exposure_by_kind.get("unlabelled", 0.0))
    assert a.laws_hold


def test_zero_successes_undefined():
    a = acct(np.arange(10.0), np.linspace(50, 70, 10), [hs.Window("g", 0, 9, success=False)])
    assert a.tesg_session is None and a.tcsg_session is None and a.goals_per_hour == 0.0
    assert a.reasons["per_success"] == "zero_successes"


def test_unscored_excluded():
    ws = [hs.Window("g1", 0, 4, success=True), hs.Window("g2", 5, 9, success=None)]
    a = acct(np.arange(10.0), np.linspace(50, 70, 10), ws)
    assert a.n_judged == 1 and a.n_unscored == 1 and "unscored_work" in a.reasons


def test_signature_values():
    t = np.arange(0, 21.0)
    y = np.concatenate([np.linspace(50, 80, 11), np.linspace(79, 60, 10)])
    a = acct(t, y, [hs.Window("g", 0, 10)])
    w = a.window("g")
    assert w.start_c == 50 and w.peak_c == 80 and w.rise_c == 30
    assert w.heat_rate_c_s == pytest.approx(3.0)
    assert w.time_to_peak_s == pytest.approx(10.0)
    assert w.recovery_fall_c == pytest.approx(20.0)


def test_threshold_time_linear():
    a = acct([0, 10], [80, 90], [hs.Window("g", 0, 10)], REFERENCE.with_(gap_split_s=20.0))
    assert a.window("g").above_s["85"] == pytest.approx(5.0)
    assert a.window("g").first_cross["85"] == {"status": "observed", "time_s": pytest.approx(5.0)}
    assert a.window("g").first_cross["92"]["status"] == "no_hit"


def test_hottest_zone_grid():
    t = [0.1, 0.2, 0.6, 1.3, 1.4]
    y = [50, 60, 55, 70, 65]
    z = ["a", "b", "a", "a", "b"]
    tr = hs.from_zones(t, y, z, origin="none")
    assert list(tr.t) == [1.0, 2.0]             # v2: each cell value stamped at the cell end
    assert list(tr.y) == [60.0, 70.0]           # cell 0: last a = 55, last b = 60; cell 1: a 70, b 65
    v1 = hs.from_zones(t, y, z, hs.params.PROFILE_V120, origin="none")
    assert list(v1.t) == [0.0, 1.0] and list(v1.y) == [60.0, 70.0]   # v1 (1.2.0): stamped at the cell start


# ---------- decisions ----------

def test_success_margin_example():
    m = decide.success_margin(6, 0.9, 5, 0.6)
    assert m.per_success_a == pytest.approx(6 / 0.9) and m.per_success_b == pytest.approx(5 / 0.6)
    assert m.break_even_success_a == pytest.approx(0.72) and m.reversal


def test_pause_synthetic_table():
    A = (12000, 400, 100); B = (8400, 210, 60); C = (9350, 306, 85)
    ex = decide.pause_margin(A[0], A[2], B[0], B[2]); cy = decide.pause_margin(A[1], A[2], B[1], B[2])
    assert ex.per_success_2 == pytest.approx(140) and cy.per_success_2 == pytest.approx(3.5)
    assert ex.break_even_rate_2 == pytest.approx(7200)
    assert decide.classify_pause(ex, cy) == "cycling lower only"
    exc = decide.pause_margin(A[0], A[2], C[0], C[2]); cyc = decide.pause_margin(A[1], A[2], C[1], C[2])
    assert decide.classify_pause(exc, cyc) == "both lower"
    cands = [decide.Candidate("A", 100, 120, 4.0), decide.Candidate("B", 60, 140, 3.5), decide.Candidate("C", 85, 110, 3.6)]
    bp = {round(r["floor"]): r for r in decide.breakpoints(cands)[:-1]}
    assert bp[85]["feasible"] == ["A", "C"] and bp[85]["thermal_nondominated"] == ["C"]
    assert bp[100]["feasible"] == ["A"]
    assert sorted(bp[60]["thermal_nondominated"]) == ["B", "C"]
    assert decide.breakpoints(cands)[-1]["empty"]
    assert decide.best_throughput(cands, 1e9, 3.55)["ids"] == ["B"]


def test_baseline_crossover_ties():
    z1, q1, z2, q2 = 20000.0, 100.0, 15000.0, 60.0
    a = decide.baseline_crossover(z1, q1, z2, q2)
    u = lambda z, q: z / q - 3600 * a / q
    assert u(z1, q1) == pytest.approx(u(z2, q2))


# ---------- properties ----------

traces = st.lists(st.floats(30, 100, allow_nan=False), min_size=3, max_size=80)


@settings(max_examples=300, deadline=None)
@given(traces, st.lists(st.integers(1, 79), min_size=0, max_size=8, unique=True))
def test_conservation_and_shares(ys, cuts):
    n = len(ys)
    b = sorted({c for c in cuts if c < n - 1})
    edges = [0] + b + [n - 1]
    ws = [hs.Window("w%d" % i, edges[i], edges[i + 1]) for i in range(len(edges) - 1) if edges[i + 1] > edges[i]]
    a = acct(np.arange(n, dtype=float), ys, ws)
    s = sum(w.cycling_allocated for w in a.windows) + sum(a.residual_by_kind.values())
    assert s == pytest.approx(a.cycling, rel=1e-9, abs=1e-9)
    assert all(w.cycling_allocated >= -1e-12 for w in a.windows)
    assert a.laws_hold


@settings(max_examples=200, deadline=None)
@given(traces, st.integers(1, 78))
def test_merging_adjacent_windows_adds_allocations(ys, cut):
    n = len(ys)
    cut = min(cut, n - 2)
    t = np.arange(n, dtype=float)
    two = acct(t, ys, [hs.Window("a", 0, cut), hs.Window("b", cut, n - 1)])
    one = acct(t, ys, [hs.Window("ab", 0, n - 1)])
    assert two.window("a").cycling_allocated + two.window("b").cycling_allocated == pytest.approx(
        one.window("ab").cycling_allocated, rel=1e-9, abs=1e-9)
    assert two.window("a").exposure + two.window("b").exposure == pytest.approx(one.window("ab").exposure, rel=1e-9, abs=1e-9)


@settings(max_examples=200, deadline=None)
@given(traces, st.floats(-1e6, 1e6, allow_nan=False))
def test_time_shift_invariance(ys, s):
    n = len(ys)
    t = np.arange(n, dtype=float)
    a = acct(t, ys, [hs.Window("g", 0, n - 1, success=True)])
    b = acct(t + s, ys, [hs.Window("g", s, s + n - 1, success=True)])
    assert a.cycling == pytest.approx(b.cycling) and a.exposure == pytest.approx(b.exposure, rel=1e-9, abs=1e-9)


@settings(max_examples=200, deadline=None)
@given(traces)
def test_one_window_gets_everything(ys):
    n = len(ys)
    a = acct(np.arange(n, dtype=float), ys, [hs.Window("g", 0, n - 1)])
    assert a.window("g").cycling_allocated == pytest.approx(a.cycling, rel=1e-12, abs=1e-12)
    assert a.window("g").cycling_isolated == pytest.approx(a.cycling, rel=1e-12, abs=1e-12)


# ---------- io and bundle ----------

def test_csv_and_bundle_roundtrip(tmp_path):
    t = np.arange(0, 301.0)
    y = 55 + 15 * np.sin(t / 20.0) ** 2
    ws = [hs.Window("g1", 0, 100, success=True), hs.Window("p", 100, 200, kind="pause"), hs.Window("g2", 200, 300, success=False)]
    tr = hs.from_arrays(t, y, origin="none")
    from heatspan import io
    a = hs.account(tr, ws)
    io.write_bundle(tmp_path / "b", {"s1": (tr, ws)}, results={"s1": dict(a.to_dict(), session=None)})
    rep = io.validate_bundle(tmp_path / "b")
    assert rep["ok"] and rep["replayed"] == 1, rep
    (tmp_path / "b" / "sessions" / "s1" / "temps.csv").write_text("time_s,temp_c\n0,50\n")
    assert not io.validate_bundle(tmp_path / "b")["ok"]


def test_cli_report(tmp_path, capsys):
    from heatspan.cli import main
    (tmp_path / "t.csv").write_text("time_s,temp_c\n" + "".join("%d,%f\n" % (i, 50 + 30 * np.sin(i / 9) ** 2) for i in range(200)))
    (tmp_path / "w.csv").write_text("id,start_s,end_s,kind,success\ng1,0,90,goal,1\np,90,120,pause,\ng2,120,199,goal,0\n")
    rc = main(["report", "--temps", str(tmp_path / "t.csv"), "--windows", str(tmp_path / "w.csv"),
               "--html", str(tmp_path / "r.html"), "--json", str(tmp_path / "r.json"), "--no-color"])
    assert rc == 0
    assert "<svg" in (tmp_path / "r.html").read_text()
    out = capsys.readouterr().out
    assert "laws ALL HOLD" in out
