"""Temperature traces.

A Trace holds one temperature series on a monotone time axis (seconds), split into stretches wherever two
consecutive samples are further apart than params.gap_split_s. Nothing is ever computed across a stretch break:
the time between stretches is unobserved, and unobserved time is never assigned to anyone.
"""
from dataclasses import dataclass, field
from typing import Dict, Optional, Sequence

import numpy as np

from .params import DEFAULT, Params


class TraceError(ValueError):
    pass


@dataclass(frozen=True)
class Trace:
    t: np.ndarray                      # seconds, strictly increasing
    y: np.ndarray                      # degrees C
    zone: Optional[np.ndarray] = None  # zone that supplied each sample (when built from several zones)
    origin_s: float = 0.0              # absolute time of t = 0 (for display and joins)
    params: Params = DEFAULT
    meta: Dict = field(default_factory=dict)

    def __post_init__(self):
        t = np.array(self.t, dtype=float, copy=True)      # owned copies: callers cannot mutate through aliases
        y = np.array(self.y, dtype=float, copy=True)
        if t.ndim != 1 or y.shape != t.shape:
            raise TraceError("t and y must be one dimensional arrays of equal length")
        if len(t) and not np.all(np.isfinite(t)):
            raise TraceError("time contains non finite values")
        if len(t) > 1 and np.any(np.diff(t) <= 0):
            raise TraceError("time must be strictly increasing")
        if len(y) and not np.all(np.isfinite(y)):
            raise TraceError("temperature contains non finite values; drop invalid samples first")
        t.setflags(write=False)
        y.setflags(write=False)
        object.__setattr__(self, "t", t)
        object.__setattr__(self, "y", y)

    def __len__(self):
        return len(self.t)

    @property
    def dt(self) -> np.ndarray:
        return np.diff(self.t)

    @property
    def interval_valid(self) -> np.ndarray:
        """True for sample intervals that are observed (not a gap)."""
        return self.dt <= self.params.gap_split_s

    def stretches(self):
        """List of (i0, i1) inclusive sample index ranges of uninterrupted recording."""
        if len(self.t) == 0:
            return []
        cut = np.where(~self.interval_valid)[0]
        starts = np.concatenate(([0], cut + 1))
        ends = np.concatenate((cut, [len(self.t) - 1]))
        return list(zip(starts.tolist(), ends.tolist()))

    @property
    def observed_s(self) -> float:
        d = self.dt
        return float(d[d <= self.params.gap_split_s].sum())

    def slice_time(self, a: float, b: float) -> "Trace":
        """Samples with a <= t <= b (closed), as used by window counting."""
        m = (self.t >= a) & (self.t <= b)
        z = self.zone[m] if self.zone is not None else None
        return Trace(self.t[m], self.y[m], z, self.origin_s, self.params, {})


def from_arrays(t: Sequence[float], y: Sequence[float], params: Params = DEFAULT,
                valid: Optional[Sequence[bool]] = None, origin: str = "first") -> Trace:
    """Build a trace from one series. Invalid or out of range samples are dropped; duplicates keep the last.

    origin: "first" makes t start at 0 (absolute start kept in origin_s); "none" keeps the given times.
    """
    t = np.asarray(t, dtype=float)
    y = np.asarray(y, dtype=float)
    ok = np.isfinite(t) & np.isfinite(y) & (y >= params.valid_min_c) & (y <= params.valid_max_c)
    if valid is not None:
        ok &= np.asarray(valid, dtype=bool)
    t, y = t[ok], y[ok]
    o = np.argsort(t, kind="stable")
    t, y = t[o], y[o]
    if len(t) > 1:
        keep = np.concatenate((t[1:] != t[:-1], [True]))
        t, y = t[keep], y[keep]
    o0 = float(t[0]) if (origin == "first" and len(t)) else 0.0
    return Trace(t - o0, y, None, o0, params)


def from_zones(t: Sequence[float], y: Sequence[float], zone: Sequence, params: Params = DEFAULT,
               valid: Optional[Sequence[bool]] = None, origin: str = "first",
               expected_zones: Optional[Sequence] = None) -> Trace:
    """Hottest valid zone on a grid (method trace.fresh_in_cell_hottest_zone.v2; v1 with params.trace_stamp="start").

    Long format input: one row per (time, zone, value). Fresh in cell: each grid cell [k g, (k+1) g) (left closed,
    right open) takes, over the zones with a valid reading inside that cell, the maximum of each zone's latest
    reading in the cell. A zone that stops reporting is never carried forward. Cells without readings are left out,
    so a run of empty cells longer than gap_split_s becomes a stretch break. Ties go to the lowest zone label.
    meta["missing_zones"][i] lists expected zones without a reading in cell i; meta["degraded"][i] is True when
    any expected zone is missing (the hottest available reading may then miss the hottest point).

    Time stamp. v2 (default, trace_stamp="end") stamps the cell value at the cell end, (k+1) g: the value is a
    reading taken before that time, so every trace point is the latest reading at or before its own time, and a
    trace never shows a temperature before it was read. v1 (trace_stamp="start", release 1.2.0) stamped it at the
    cell start, k g, so a point could show a reading taken up to one grid step after its time stamp.

    What the trace keeps. One value per cell: the hottest zone's latest reading in that cell. Readings earlier in a
    cell, including a short excursion that ends inside the cell, are not in the trace, so the trace peak (its
    highest point) can be lower than the highest raw reading. Values derived from the trace (peak, start, exposure,
    cycling) describe this reference trace, not the raw readings.
    """
    t = np.asarray(t, dtype=float)
    y = np.asarray(y, dtype=float)
    z = np.asarray(zone)
    ok = np.isfinite(t) & np.isfinite(y) & (y >= params.valid_min_c) & (y <= params.valid_max_c)
    if valid is not None:
        ok &= np.asarray(valid, dtype=bool)
    t, y, z = t[ok], y[ok], z[ok]
    if len(t) == 0:
        return Trace(np.empty(0), np.empty(0), None, 0.0, params)
    g = params.grid_s
    t0 = float(np.floor(t.min() / g) * g)
    cell = np.floor((t - t0) / g + 1e-12).astype(np.int64)
    zl, zi = np.unique(z, return_inverse=True)
    # last reading per (cell, zone): sort by cell, zone, time and keep the last of each group
    o = np.lexsort((t, zi, cell))
    c_s, z_s, y_s = cell[o], zi[o], y[o]
    last = np.concatenate(((c_s[1:] != c_s[:-1]) | (z_s[1:] != z_s[:-1]), [True]))
    c_l, z_l, y_l = c_s[last], z_s[last], y_s[last]
    # hottest per cell; ties to the lowest zone index (lexsort keeps zone order inside a cell)
    o2 = np.lexsort((z_l, -y_l, c_l))
    c2, z2, y2 = c_l[o2], z_l[o2], y_l[o2]
    first = np.concatenate(([True], c2[1:] != c2[:-1]))
    cells, ymax, zmax = c2[first], y2[first], z2[first]
    if params.trace_stamp not in ("end", "start"):
        raise TraceError("trace_stamp must be 'end' or 'start'")
    tt = (cells + (1 if params.trace_stamp == "end" else 0)).astype(float) * g
    exp = list(expected_zones) if expected_zones is not None else list(zl)
    present = {}
    for c, zz in zip(c_l, z_l):
        present.setdefault(int(c), set()).add(zl[zz])
    missing = [sorted(set(exp) - present[int(c)]) for c in cells]
    meta = {"zones_expected": [str(x) for x in exp], "missing_zones": missing,
            "degraded": np.array([bool(m) for m in missing]), "grid_origin_s": t0}
    return Trace(tt + (t0 if origin == "none" else 0.0), ymax, zl[zmax], 0.0 if origin == "none" else t0, params, meta)


def with_boundaries(trace: Trace, times) -> Trace:
    """Method partition.interpolated_edges.v1: insert a linearly interpolated node at every boundary time that falls
    strictly inside an observed sample interval, so window edges split intervals exactly instead of by midpoint.
    Inserted nodes lie on the line between samples, so they never create a turning point: continuous cycling is
    unchanged exactly; whole trace exposure changes only by trapezoid refinement of a convex weight (relative change
    of order 1e-6 at 1 s sampling). Ownership near edges becomes exact. Boundaries inside gaps are not bridged."""
    t, y = trace.t, trace.y
    if len(t) < 2:
        return trace
    b = np.unique(np.asarray([x for x in times if t[0] < x < t[-1]], dtype=float))
    b = b[~np.isin(b, t)]
    if len(b) == 0:
        return trace
    k = np.searchsorted(t, b) - 1                     # interval index holding each boundary
    keep = (t[k + 1] - t[k]) <= trace.params.gap_split_s
    b, k = b[keep], k[keep]
    yb = y[k] + (y[k + 1] - y[k]) * (b - t[k]) / (t[k + 1] - t[k])
    tt = np.concatenate([t, b]); yy = np.concatenate([y, yb])
    o = np.argsort(tt, kind="stable")
    tt, yy = tt[o], yy[o]
    # an inserted node can split a valid interval into two shorter ones, never create a gap
    return Trace(tt, yy, None, trace.origin_s, trace.params, {"inserted_boundaries": int(len(b))})
