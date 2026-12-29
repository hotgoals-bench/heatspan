"""The goal signature: one public call that gives every per goal thermal value, for any caller.

goal_signature(trace, windows, params) -> SignatureSet. A paper pipeline and a benchmark site that both call it on
the same trace, windows and parameters get identical numbers (the account below is shared, nothing is recomputed
another way).

Entries of one window (kind "goal" by default):
  start_c          latest trace point at or before the window start (signature.start_at_or_before.v2), see
                   account.start_index; with trace v2 that is the latest reading at or before the start on the grid
  peak_c           highest point of the reference trace over the start point and the window's own points. The trace
                   keeps one value per grid cell (the hottest zone's latest reading in it), so an excursion shorter than
                   a cell that ends inside the cell is not in the trace and not in the peak
  rise_c           peak_c - start_c
  heat_rate_c_s    largest rise over any heat_rate_window_s, divided by that window
  time_to_peak_s   from the window start to the peak (0 when the peak is the start point)
  end_c            last point inside the window
  above_s          seconds at or above each threshold, linear between points (threshold.linear.v1), midpoint ownership
  teg              exposure, equivalent seconds at T0: intervals whose midpoint lies in the window (exposure.arrhenius.v1)
  z, v_s           baseline free parts: z = sum of a(T) dt, v_s = observed seconds of the same intervals, so that
                   teg = z - a(Tb) v_s exactly; teg at another baseline Tb' is z - a(Tb') v_s
  teg_pos          positive part of the exposure integrand
  tcg_isolated     rainflow weight counted on the window's own points
  tcg_allocated    share of the continuous session count (alloc.first_crossing.v1, the account's view)
  n_cycles         N_C: counted cycles (weight > 0) on the window's own points, half cycles as 0.5
  largest_swing_c  largest range among those counted cycles (None without one)
  coverage         observed share of the window (coverage.clip.v2)
  reliable, reason coverage at least params.min_coverage and at least one point
  recovery_fall_c  last window point minus the lowest point in (end, end + recovery_s]
  recovery_exposure, recovery_v_s
                   exposure and observed seconds of the intervals whose midpoint lies in [end, end + recovery_s)
"""
from dataclasses import asdict, dataclass, field, replace
from typing import Dict, Iterable, List, Optional, Sequence

import numpy as np

from . import __version__
from .account import DEFAULT_VIEW, Account, account
from .cycles import rainflow
from .exposure import accel
from .params import Params
from .trace import Trace
from .windows import Window

# parameters fixed when a trace is built; a different value needs the trace built again
BUILD_FIELDS = ("grid_s", "trace_stamp", "valid_min_c", "valid_max_c")


@dataclass
class GoalSignature:
    id: str
    kind: str
    start_s: float
    end_s: float
    length_s: float
    success: Optional[bool]
    start_c: Optional[float]
    peak_c: Optional[float]
    rise_c: Optional[float]
    heat_rate_c_s: Optional[float]
    time_to_peak_s: Optional[float]
    end_c: Optional[float]
    above_s: Dict[str, float]
    teg: Optional[float]
    teg_pos: Optional[float]
    z: float
    v_s: float
    tcg_isolated: float
    tcg_allocated: float
    n_cycles: float
    largest_swing_c: Optional[float]
    coverage: Optional[float]
    reliable: bool
    reason: str
    recovery_fall_c: Optional[float]
    recovery_exposure: Optional[float]
    recovery_v_s: float


@dataclass
class SignatureSet:
    rows: List[GoalSignature]
    params_hash: str
    methods: Dict[str, str]
    version: str
    account: Account = field(repr=False)

    def by_id(self, wid: str) -> GoalSignature:
        for r in self.rows:
            if r.id == wid:
                return r
        raise KeyError(wid)

    def to_dicts(self) -> List[Dict]:
        return [asdict(r) for r in self.rows]


def _interval_parts(trace: Trace, a: float, b: float, closed: bool):
    """(z, v, exposure) over the observed intervals whose midpoint lies in [a, b) (or [a, b] when closed)."""
    t, y = trace.t, trace.y
    if len(t) < 2:
        return 0.0, 0.0, (0.0 if trace.params.baseline_c is not None else None)
    mid = 0.5 * (t[1:] + t[:-1])
    m = (mid >= a) & ((mid <= b) if closed else (mid < b)) & trace.interval_valid
    av = accel(y, trace.params)
    dt = np.diff(t)
    z = float((dt * (av[1:] + av[:-1]) / 2)[m].sum())
    v = float(dt[m].sum())
    x = None if trace.params.baseline_c is None else z - float(accel(trace.params.baseline_c, trace.params)) * v
    return z, v, x


def goal_signature(trace: Trace, windows: Sequence[Window], params: Optional[Params] = None, *,
                   view: Iterable[str] = DEFAULT_VIEW, policy: Optional[str] = None, session: Optional[tuple] = None,
                   kinds: Sequence[str] = ("goal",)) -> SignatureSet:
    """Signature of every window whose kind is in kinds. params: None uses the trace's own; parameters that shape
    the trace itself (BUILD_FIELDS) must match the trace's, anything else (baseline, thresholds, windows of the
    rate and recovery, rainflow weights, coverage and start rules) may differ."""
    if params is not None and params != trace.params:
        bad = [f for f in BUILD_FIELDS if getattr(params, f) != getattr(trace.params, f)]
        if bad:
            raise ValueError("params differ from the trace's in %s: build the trace again with these params" % bad)
        trace = replace(trace, params=params)
    p = trace.params
    acc = account(trace, windows, session=session, policy=policy, view=view)
    rows = []
    for w in windows:
        if w.kind not in kinds:
            continue
        r = acc.window(w.id)
        z, v, _ = _interval_parts(trace, w.start, w.end, w.closed)
        cyc = [c for c in rainflow(trace.slice_time(w.start, w.end)) if c.counted] if r.peak_c is not None else []
        rz, rv, rx = _interval_parts(trace, w.end, w.end + p.recovery_s, False)
        rows.append(GoalSignature(
            id=w.id, kind=w.kind, start_s=w.start, end_s=w.end, length_s=w.length, success=w.success,
            start_c=r.start_c, peak_c=r.peak_c,
            rise_c=r.rise_c, heat_rate_c_s=r.heat_rate_c_s, time_to_peak_s=r.time_to_peak_s, end_c=r.end_c,
            above_s=dict(r.above_s), teg=r.exposure, teg_pos=r.exposure_pos, z=z, v_s=v,
            tcg_isolated=r.cycling_isolated, tcg_allocated=r.cycling_allocated,
            n_cycles=float(sum(c.n for c in cyc)), largest_swing_c=max((c.range_c for c in cyc), default=None),
            coverage=r.coverage, reliable=r.reliable, reason=r.reason,
            recovery_fall_c=r.recovery_fall_c, recovery_exposure=rx if rv > 0 else None, recovery_v_s=rv))
    return SignatureSet(rows=rows, params_hash=p.hash, methods=p.methods, version=__version__, account=acc)
