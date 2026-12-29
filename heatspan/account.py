"""The account of one session: every window's thermal values, the session totals, cost per successful goal,
throughput, the cycling decomposition and the laws that must hold.

Views. Windows can be nested (session > goal > attempt > phase > call). One account uses one view: the window kinds
that own time in its partition. Windows of other kinds are still measured (their own samples) but own nothing, so a
child never erases its parent and parent and child totals are never added. Account the attempt level with a second
call whose view includes "attempt".
"""
from dataclasses import asdict, dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence

import numpy as np

from . import __version__
from .cycles import allocate, count_pieces, count_window, rainflow
from .exposure import first_crossing, interval_above, interval_exposure
from .params import METHODS, Params
from .trace import Trace
from .windows import GAP, RESIDUAL, Partition, Window, coverage, partition

DEFAULT_VIEW = ("goal", "pause", "guard_rest", "idle", "tool", "workload", "other")

HOLDS, FAILS, NOT_APPLICABLE, UNEVALUABLE = "holds", "fails", "not_applicable", "unevaluable"


@dataclass
class Verdict:
    id: str
    name: str
    status: str                    # holds, fails, not_applicable, unevaluable
    left: Optional[float] = None
    right: Optional[float] = None
    detail: str = ""

    @property
    def holds(self) -> Optional[bool]:
        return {HOLDS: True, FAILS: False}.get(self.status)


@dataclass
class WindowValues:
    id: str
    kind: str
    start: float
    end: float
    success: Optional[bool]
    owns_time: bool                 # True when its kind is in the account's view
    coverage: Optional[float]
    reliable: bool
    start_c: Optional[float]
    end_c: Optional[float]
    peak_c: Optional[float]
    exposure: Optional[float]       # signed, equivalent seconds (intervals with midpoint inside); None without baseline
    exposure_pos: Optional[float]
    above_s: Dict[str, float]
    first_cross: Dict[str, Dict]
    cycling_isolated: float         # counted on the window's own samples (both ends included)
    cycling_owned_pieces: float     # counted independently on the pieces this window owns in the view
    cycling_allocated: float        # share of the continuous session count (policy in Account)
    owned_s: float                  # observed seconds owned in the partition
    rise_c: Optional[float] = None
    heat_rate_c_s: Optional[float] = None
    time_to_peak_s: Optional[float] = None
    recovery_fall_c: Optional[float] = None
    reason: str = ""


@dataclass
class Account:
    params_hash: str
    methods: Dict[str, str]
    version: str
    policy: str
    view: List[str]
    session_start: float
    session_end: float
    duration_s: float
    observed_s: float
    n_goals: int
    n_judged: int
    n_success: int
    n_unscored: int
    exposure: Optional[float]
    exposure_pos: Optional[float]
    above_s: Dict[str, float]
    cycling: float                  # C: continuous, counted once per stretch
    cycling_pieces: float           # P: independently on every observed piece of the view's partition
    cycling_goal_pieces: float      # G: independently on goal pieces only
    cycling_goals_isolated: float   # goal windows counted on their own samples
    cycling_goals_allocated: float  # A
    reset: float                    # C - P
    omitted: float                  # P - G
    residual_by_kind: Dict[str, float]   # R by owner kind (unlabelled = observed time in no window)
    exposure_by_kind: Dict[str, float]
    goals_per_hour: Optional[float]
    success_rate: Optional[float]
    tesg_session: Optional[float]
    tesg_goals: Optional[float]
    tcsg_session: Optional[float]
    tcsg_goals_isolated: Optional[float]
    tcsg_goals_allocated: Optional[float]
    windows: List[WindowValues]
    laws: List[Verdict]
    reasons: Dict[str, str] = field(default_factory=dict)
    zone_degraded_s: Optional[float] = None

    def window(self, wid: str) -> WindowValues:
        for w in self.windows:
            if w.id == wid:
                return w
        raise KeyError(wid)

    @property
    def residual(self) -> float:
        return float(sum(self.residual_by_kind.values()))

    @property
    def laws_hold(self) -> bool:
        return all(v.status != FAILS for v in self.laws)

    def to_dict(self) -> dict:
        return asdict(self)


def _ratio(num, den):
    return None if (num is None or den in (0, None)) else num / den


def _close(a, b, p: Params):
    s = max(abs(a), abs(b), 1.0)
    return abs(a - b) <= max(p.abs_tol, p.rel_tol * s)


def start_index(trace: Trace, w: Window) -> Optional[int]:
    """Index of the trace point that gives a window its start temperature, or None without readings.

    v2 (signature.start_at_or_before.v2): the latest trace point at or before the window start, when the start lies
    in an observed interval (or on a point); with trace.fresh_in_cell_hottest_zone.v2 that point is the latest
    reading at or before the start on the grid. A start inside a gap, or before the first point, falls back to the
    first point inside the window. v1 (signature.start_first_inside.v1, release 1.2.0): the first point inside."""
    t = trace.t
    inside = np.where((t >= w.start) & (t <= w.end))[0]
    first = int(inside[0]) if len(inside) else None
    if trace.params.start_rule == "first_inside":
        return first
    j = int(np.searchsorted(t, w.start, side="right")) - 1
    if j >= 0 and (t[j] == w.start or (j + 1 < len(t) and t[j + 1] - t[j] <= trace.params.gap_split_s)):
        return j
    return first


def signature_mask(trace: Trace, w: Window) -> np.ndarray:
    """Points the signature reads: the start point and every point inside the closed window."""
    sm = (trace.t >= w.start) & (trace.t <= w.end)
    j = start_index(trace, w)
    if j is not None:
        sm = sm.copy()
        sm[j] = True
    return sm


def _signature(trace: Trace, w: Window, sm) -> Dict:
    p = trace.params
    t, y = trace.t[sm], trace.y[sm]
    if len(y) == 0:
        return {}
    k = int(np.argmax(y))
    rate = None
    win = p.heat_rate_window_s
    if t[-1] - t[0] >= win:
        j = np.searchsorted(t, t + win, side="right") - 1
        ok = (t[j] - t >= win - 0.5 * p.grid_s)
        if ok.any():
            rate = float(np.max((y[j] - y)[ok]) / win)
    after = (trace.t > w.end) & (trace.t <= w.end + p.recovery_s)
    rec = float(y[-1] - trace.y[after].min()) if after.any() else None
    return dict(rise_c=float(y.max() - y[0]), heat_rate_c_s=rate, time_to_peak_s=max(0.0, float(t[k] - w.start)),
                recovery_fall_c=rec)


def account(trace: Trace, windows: Sequence[Window], session: Optional[tuple] = None,
            policy: Optional[str] = None, view: Iterable[str] = DEFAULT_VIEW) -> Account:
    """Account of one session.

    session: (start, end) wall interval for throughput. Default: first to last sample (documented inference).
    view: window kinds that own time in the partition. Goals ("goal") are the success units.
    """
    p = trace.params
    policy = policy or p.alloc_policy
    view = list(view)
    windows = list(windows)
    owning = [w for w in windows if w.kind in view]
    own_idx = {id(w): i for i, w in enumerate(owning)}
    part = partition(trace, owning)
    t, y = trace.t, trace.y
    mid = 0.5 * (t[1:] + t[:-1]) if len(t) > 1 else np.zeros(0)
    ex_s, ex_p = interval_exposure(trace)
    has_ex = ex_s is not None
    above = {("%g" % th): interval_above(trace, th) for th in p.thresholds_c}
    cycles = rainflow(trace)
    alloc = allocate(part, cycles, policy)
    pieces = count_pieces(part)
    valid_iv = trace.interval_valid if len(t) > 1 else np.zeros(0, bool)
    dts = np.diff(t) if len(t) > 1 else np.zeros(0)

    rows: List[WindowValues] = []
    for w in windows:
        oi = own_idx.get(id(w))
        m = w.contains(mid) & valid_iv
        cov = coverage(part, w)
        sm = (t >= w.start) & (t <= w.end)          # the window's own readings, both ends included
        ss = signature_mask(trace, w)               # plus the start point (start rule in params.start_rule)
        ys = y[ss]
        reason = ""
        if not sm.any():
            reason = "no_valid_samples"
        elif cov is not None and cov < p.min_coverage:
            reason = "coverage_below_min"
        rows.append(WindowValues(
            id=w.id, kind=w.kind, start=w.start, end=w.end, success=w.success, owns_time=oi is not None,
            coverage=cov, reliable=(reason == ""),
            start_c=float(ys[0]) if len(ys) else None, end_c=float(ys[-1]) if len(ys) else None,
            peak_c=float(ys.max()) if len(ys) else None,
            exposure=float(ex_s[m].sum()) if has_ex else None, exposure_pos=float(ex_p[m].sum()) if has_ex else None,
            above_s={k: float(v[m].sum()) for k, v in above.items()},
            first_cross={("%g" % th): first_crossing(trace, th, w.start, w.end) for th in p.thresholds_c},
            cycling_isolated=count_window(trace, w.start, w.end) if sm.sum() > 1 else 0.0,
            cycling_owned_pieces=pieces.get(oi, 0.0) if oi is not None else 0.0,
            cycling_allocated=alloc.window(oi) if oi is not None else 0.0,
            owned_s=float(dts[part.owner == oi].sum()) if (oi is not None and len(t) > 1) else 0.0,
            reason=reason, **_signature(trace, w, ss)))

    goals = [w for w in windows if w.kind == "goal"]
    goal_own = {own_idx[id(w)] for w in goals if id(w) in own_idx}
    n_succ = sum(1 for w in goals if w.success is True)
    n_judged = sum(1 for w in goals if w.success is not None)
    n_unscored = len(goals) - n_judged
    a, b = session if session else ((float(t[0]), float(t[-1])) if len(t) else (0.0, 0.0))
    D = b - a

    c_all = alloc.total
    c_pieces = float(sum(pieces.values()))
    c_goal_pieces = float(sum(v for o, v in pieces.items() if o in goal_own))
    c_goal_alloc = float(sum(alloc.window(o) for o in goal_own))
    goal_rows = [r for r in rows if r.kind == "goal"]
    c_goals_iso = float(sum(r.cycling_isolated for r in goal_rows))

    def kind_of(o):
        return "unlabelled" if o == RESIDUAL else owning[o].kind
    res_kind: Dict[str, float] = {}
    for o, v in alloc.by_owner.items():
        if o in goal_own:
            continue
        res_kind[kind_of(o)] = res_kind.get(kind_of(o), 0.0) + v
    ex_kind: Dict[str, float] = {}
    if has_ex and len(t) > 1:
        for o in np.unique(part.owner):
            if o == GAP:
                continue
            k = kind_of(int(o))
            ex_kind[k] = ex_kind.get(k, 0.0) + float(ex_s[part.owner == o].sum())

    x_tot = float(ex_s.sum()) if has_ex else None
    xp_tot = float(ex_p.sum()) if has_ex else None
    goal_exp = float(sum(r.exposure for r in goal_rows)) if has_ex else None
    reasons = {}
    if not has_ex:
        reasons["exposure"] = "missing_baseline: give params.baseline_c (C) to compute exposure; cycling is unaffected"
    if n_succ == 0:
        reasons["per_success"] = "zero_successes" if n_judged else "no_judged_goals"
    if n_unscored:
        reasons["unscored_work"] = ("%d goal(s) without a verdict are excluded from N and J; judged only session "
                                    "comparisons need a declared compatible cohort" % n_unscored)
    deg = trace.meta.get("degraded") if trace.meta else None
    deg_s = None
    if deg is not None and len(deg) == len(t) and len(t) > 1:
        deg_s = float(dts[(deg[:-1] | deg[1:]) & valid_iv].sum())
        if deg_s > 0:
            reasons["zones"] = "%.0f s with an expected zone missing: the hottest available reading may miss the hottest point" % deg_s

    acc = Account(
        params_hash=p.hash, methods=p.methods, version=__version__, policy=policy, view=view,
        session_start=a, session_end=b, duration_s=D, observed_s=trace.observed_s,
        n_goals=len(goals), n_judged=n_judged, n_success=n_succ, n_unscored=n_unscored,
        exposure=x_tot, exposure_pos=xp_tot, above_s={k: float(v.sum()) for k, v in above.items()},
        cycling=c_all, cycling_pieces=c_pieces, cycling_goal_pieces=c_goal_pieces,
        cycling_goals_isolated=c_goals_iso, cycling_goals_allocated=c_goal_alloc,
        reset=c_all - c_pieces, omitted=c_pieces - c_goal_pieces,
        residual_by_kind=res_kind, exposure_by_kind=ex_kind,
        goals_per_hour=(3600.0 * n_succ / D) if D > 0 else None,
        success_rate=_ratio(n_succ, n_judged),
        tesg_session=_ratio(x_tot, n_succ), tesg_goals=_ratio(goal_exp, n_succ),
        tcsg_session=_ratio(c_all, n_succ), tcsg_goals_isolated=_ratio(c_goals_iso, n_succ),
        tcsg_goals_allocated=_ratio(c_goal_alloc, n_succ),
        windows=rows, laws=[], reasons=reasons, zone_degraded_s=deg_s)
    acc.laws = laws(acc, trace, part, windows, alloc, ex_s)
    return acc


def laws(acc: Account, trace: Trace, part: Partition, windows: List[Window], alloc, ex_s) -> List[Verdict]:
    p = trace.params
    out = []
    has_trace = len(trace.t) > 1 and trace.observed_s > 0
    # A1: exposure adds up over the partition (all owners, residual included)
    if ex_s is None:
        out.append(Verdict("A1", "exposure adds up over the partition", UNEVALUABLE, detail="missing_baseline"))
    elif not has_trace:
        out.append(Verdict("A1", "exposure adds up over the partition", UNEVALUABLE, detail="no observed trace"))
    else:
        owned = float(sum(ex_s[part.owner == o].sum() for o in np.unique(part.owner) if o != GAP))
        out.append(Verdict("A1", "exposure adds up over the partition", HOLDS if _close(owned, acc.exposure, p) else FAILS,
                           owned, acc.exposure))
    # A2: a parent equals its children plus its own time outside every child (waits between attempts etc.)
    if ex_s is None or not has_trace:
        out.append(Verdict("A2", "parent = children + time between them", UNEVALUABLE))
    else:
        mid = 0.5 * (trace.t[1:] + trace.t[:-1])
        ok = trace.interval_valid
        kids: Dict[str, List[Window]] = {}
        for w in windows:
            if w.parent:
                kids.setdefault(w.parent, []).append(w)
        bad, checked = [], 0
        for w in windows:
            ch = kids.get(w.id)
            if not ch:
                continue
            checked += 1
            inp = w.contains(mid) & ok
            covered = np.zeros_like(inp)
            child_sum = 0.0
            for c in ch:
                cm = c.contains(mid) & ok & inp & ~covered     # each interval once, even if children overlap
                child_sum += float(ex_s[cm].sum())
                covered |= cm
            waits = float(ex_s[inp & ~covered].sum())
            if not _close(child_sum + waits, float(ex_s[inp].sum()), p):
                bad.append(w.id)
        out.append(Verdict("A2", "parent = children + time between them",
                           NOT_APPLICABLE if checked == 0 else (FAILS if bad else HOLDS), detail=",".join(bad)))
    if not has_trace:
        for i, n in (("A3", "each cycle's shares sum to one"), ("A4", "allocated plus residual equals the continuous count"),
                     ("A5", "continuous minus goals equals reset plus omitted")):
            out.append(Verdict(i, n, UNEVALUABLE, detail="no observed trace"))
    else:
        worst = max([abs(sum(sh.values()) - 1.0) for _, sh in alloc.per_cycle] or [0.0])
        out.append(Verdict("A3", "each cycle's shares sum to one", HOLDS if worst <= 1e-12 else FAILS, worst, 0.0))
        s = float(sum(alloc.by_owner.values()))
        out.append(Verdict("A4", "allocated plus residual equals the continuous count",
                           HOLDS if _close(s, alloc.total, p) else FAILS, s, alloc.total))
        lhs = acc.cycling - acc.cycling_goal_pieces
        out.append(Verdict("A5", "continuous minus goals equals reset plus omitted",
                           HOLDS if _close(lhs, acc.reset + acc.omitted, p) else FAILS, lhs, acc.reset + acc.omitted))
    y = trace.y
    if len(y) == 0:
        out.append(Verdict("A6", "samples inside the valid range; peak at least start and end", UNEVALUABLE))
    else:
        sane = bool(y.min() >= p.valid_min_c and y.max() <= p.valid_max_c)
        sane &= all(w.peak_c is None or (w.peak_c >= w.start_c and w.peak_c >= w.end_c) for w in acc.windows)
        out.append(Verdict("A6", "samples inside the valid range; peak at least start and end", HOLDS if sane else FAILS))
    low = [w.id for w in acc.windows if w.kind == "goal" and (w.coverage or 0) < p.min_coverage]
    out.append(Verdict("A7", "goal coverage at least %.2f" % p.min_coverage,
                       NOT_APPLICABLE if acc.n_goals == 0 else (FAILS if low else HOLDS), detail=",".join(low)))
    zero_ok = acc.n_success > 0 or all(v is None for v in (acc.tesg_session, acc.tcsg_session))
    out.append(Verdict("A8", "per success values are ratios of totals; undefined at zero successes", HOLDS if zero_ok else FAILS))
    out.append(Verdict("A9", "method ids and parameter hash recorded", HOLDS if (acc.params_hash and acc.methods) else FAILS))
    return out


# ---------------------------------------------------------------- explanation

def explain(trace: Trace, windows: Sequence[Window], window_id: str, policy: Optional[str] = None,
            view: Iterable[str] = DEFAULT_VIEW, top: int = 20) -> Dict:
    """Why a window has the cycling it has: every cycle that gave it weight, with level ranges, the time intervals
    where its levels were first crossed, the weight and the share, plus its independent count and coverage."""
    from .cycles import shares as cycle_shares
    p = trace.params
    view = list(view)
    owning = [w for w in windows if w.kind in view]
    target = [w for w in windows if w.id == window_id]
    if not target:
        raise KeyError(window_id)
    w = target[0]
    part = partition(trace, owning)
    idx = next((i for i, o in enumerate(owning) if o.id == window_id), None)
    cycles = rainflow(trace)
    items = []
    if idx is not None:
        for ci, c in enumerate(cycles):
            if not c.counted:
                continue
            sh = cycle_shares(part, c, policy or p.alloc_policy)
            f = sh.get(idx, 0.0)
            if f <= 0:
                continue
            legs = [{"from_s": float(trace.t[l.i0]), "to_s": float(trace.t[l.i1]), "lo_c": l.lo, "hi_c": l.hi,
                     "from_c": float(trace.y[l.i0]), "to_c": float(trace.y[l.i1])} for l in c.legs]
            others = {part.label(o): round(float(v), 6) for o, v in sh.items() if o != idx}
            items.append({"cycle": ci, "stretch": c.stretch, "range_c": c.range_c, "n": c.n, "weight": c.weight,
                          "share_here": f, "weight_here": c.weight * f, "legs": legs, "other_owners": others,
                          "crosses_boundary": bool(others)})
    items.sort(key=lambda d: -d["weight_here"])
    total_here = float(sum(d["weight_here"] for d in items))
    return {"window": window_id, "kind": w.kind, "owns_time": idx is not None,
            "allocated": total_here, "counted_alone": count_window(trace, w.start, w.end),
            "coverage": coverage(part, w), "cycles": items[:top], "n_cycles": len(items),
            "cross_boundary_weight": float(sum(d["weight_here"] for d in items if d["crosses_boundary"])),
            "params_hash": p.hash, "methods": p.methods,
            "note": "" if idx is not None else "kind %r is not in the view %s, so it owns no time; use view=" % (w.kind, view)}


# ---------------------------------------------------------------- pooling

def pool(accounts: Sequence[Account]) -> Dict:
    """Pooled cohort values: sums of numerators over sums of denominators, zero success sessions included."""
    N = sum(a.n_success for a in accounts)
    J = sum(a.n_judged for a in accounts)
    D = sum(a.duration_s for a in accounts)
    exs = [a.exposure for a in accounts]
    X = None if any(e is None for e in exs) else float(sum(exs))
    C = float(sum(a.cycling for a in accounts))
    return {"sessions": len(accounts), "successes": N, "judged": J, "duration_s": D,
            "successes_per_hour": 3600.0 * N / D if D > 0 else None, "success_rate": _ratio(N, J),
            "tesg": _ratio(X, N), "tcsg": _ratio(C, N), "exposure": X, "cycling": C,
            "per_session_undefined": [i for i, a in enumerate(accounts) if a.n_success == 0]}


def pool_totals(rows: Sequence[Dict]) -> Dict:
    """Same pooling from plain totals: rows with duration_s, judged, successes, exposure_eq_s, cycling_eq_cycles."""
    N = sum(r["successes"] for r in rows)
    J = sum(r["judged"] for r in rows)
    D = sum(r["duration_s"] for r in rows)
    X = sum(r["exposure_eq_s"] for r in rows)
    C = sum(r["cycling_eq_cycles"] for r in rows)
    per = [{"tesg": _ratio(r["exposure_eq_s"], r["successes"]), "tcsg": _ratio(r["cycling_eq_cycles"], r["successes"]),
            "reason": "zero_successes" if r["successes"] == 0 else ""} for r in rows]
    return {"tesg": _ratio(X, N), "tcsg": _ratio(C, N), "successes_per_hour": 3600.0 * N / D if D > 0 else None,
            "success_rate": _ratio(N, J), "per_session": per}
