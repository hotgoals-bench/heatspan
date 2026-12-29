"""Windows of work and the partition of a trace among them.

A Window is a labelled time interval [start, end) in the trace's time base (seconds). Windows may overlap; each
sample interval of the trace belongs to exactly one owner: the highest priority window containing the interval's
midpoint (ties: the window listed first). Intervals owned by no window are residual, labelled "unlabelled".
Gap intervals (longer than gap_split_s) are unobserved and belong to nobody.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

import numpy as np

from .params import DEFAULT, Params
from .trace import Trace

RESIDUAL = -1   # owner code: observed time outside every window
GAP = -2        # owner code: unobserved interval


@dataclass(frozen=True)
class Window:
    id: str
    start: float
    end: float
    kind: str = "goal"
    success: Optional[bool] = None     # goals: True, False, or None when unscored
    parent: Optional[str] = None
    priority: Optional[int] = None     # default comes from params.priorities by kind
    closed: bool = False               # True: [start, end] (reference study convention)
    attrs: Dict = field(default_factory=dict)

    def __post_init__(self):
        if not (np.isfinite(self.start) and np.isfinite(self.end)):
            raise ValueError("window %s has a non finite bound" % self.id)
        if self.end < self.start:
            raise ValueError("window %s ends before it starts" % self.id)

    @property
    def length(self) -> float:
        return self.end - self.start

    def contains(self, x: np.ndarray) -> np.ndarray:
        if self.closed:
            return (x >= self.start) & (x <= self.end)
        return (x >= self.start) & (x < self.end)


def _prio(w: Window, params: Params) -> int:
    if w.priority is not None:
        return int(w.priority)
    return int(params.priorities.get(w.kind, params.priorities.get("other", 10)))


@dataclass(frozen=True)
class Partition:
    """Owner of every sample interval of a trace."""
    trace: Trace
    windows: List[Window]
    owner: np.ndarray            # int per interval: window index, RESIDUAL or GAP

    def owner_at(self, x: float) -> int:
        """Owner of a point in time, by the same rule (used for degenerate cycles)."""
        best, bp = RESIDUAL, None
        for i, w in enumerate(self.windows):
            if w.contains(np.array([x]))[0]:
                p = _prio(w, self.trace.params)
                if bp is None or p > bp:
                    best, bp = i, p
        return best

    def pieces(self):
        """Contiguous runs of observed intervals with one owner: list of (owner, i0, i1) sample indices inclusive."""
        out = []
        o = self.owner
        n = len(o)
        k = 0
        while k < n:
            if o[k] == GAP:
                k += 1
                continue
            j = k
            while j + 1 < n and o[j + 1] == o[k]:
                j += 1
            out.append((int(o[k]), k, j + 1))
            k = j + 1
        return out

    def interval_mask(self, idx: int) -> np.ndarray:
        return self.owner == idx

    def label(self, idx: int) -> str:
        if idx == RESIDUAL:
            return "unlabelled"
        if idx == GAP:
            return "gap"
        return self.windows[idx].id


def partition(trace: Trace, windows: Sequence[Window]) -> Partition:
    windows = list(windows)
    ids = [w.id for w in windows]
    if len(set(ids)) != len(ids):
        raise ValueError("window ids must be unique")
    n = max(len(trace.t) - 1, 0)
    owner = np.full(n, RESIDUAL, dtype=np.int64)
    if n:
        mid = 0.5 * (trace.t[1:] + trace.t[:-1])
        best = np.full(n, np.iinfo(np.int64).min, dtype=np.int64)
        for i, w in enumerate(windows):
            m = w.contains(mid)
            p = _prio(w, trace.params)
            take = m & (p > best)          # strict: earlier window wins ties
            owner[take] = i
            best[take] = p
        owner[~trace.interval_valid] = GAP
    return Partition(trace, windows, owner)


def coverage(part: Partition, w: Window) -> Optional[float]:
    """Share of the window that is observed. None for empty windows.

    v2 (coverage.clip.v2, params.coverage_rule="clip"): every observed sample interval is clipped to [start, end]
    and the clipped seconds are summed, so a window inside one observed interval is fully covered whatever its
    length. v1 (coverage.midpoint.v1, release 1.2.0): whole intervals whose midpoint lies in the window, which reads
    up to about one sample interval low on short windows. Coverage only: exposure, threshold time and cycling keep
    midpoint ownership (partition.midpoint_priority.v1)."""
    if w.length <= 0:
        return None
    tr = part.trace
    t = tr.t
    if len(t) < 2:
        return 0.0
    if tr.params.coverage_rule == "midpoint":
        mid = 0.5 * (t[1:] + t[:-1])
        m = w.contains(mid) & tr.interval_valid
        return float(np.minimum(np.diff(t)[m].sum() / w.length, 1.0))
    lo = np.maximum(t[:-1], w.start)
    hi = np.minimum(t[1:], w.end)
    seen = np.where(tr.interval_valid, np.clip(hi - lo, 0.0, None), 0.0)
    return float(min(seen.sum() / w.length, 1.0))
