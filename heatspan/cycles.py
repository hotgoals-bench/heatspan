"""Rainflow cycling and its conserving allocation to windows.

Counting (method rainflow.astm_e1049_3pt.v1): turning points per stretch, ASTM E1049 three point stack, full
cycles n = 1, residue half cycles n = 0.5. Weight w = n (R / R0)^m for R >= floor, else 0 (kept for audit).

Allocation by first level crossing (alloc.first_crossing.v1): a half cycle has one leg, a full cycle two; each
leg is clipped to the cycle's extremes. Walking a leg in its direction of travel, each temperature level belongs
to the owner of the sample interval in which the trace first reaches it. A cycle's share in a piece is the level
length first reached there over the total level length of its legs; shares sum to one, so allocated totals plus
the residual equal the continuous total exactly. This is an accounting rule, not a causal attribution.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np

from .trace import Trace
from .windows import GAP, RESIDUAL, Partition


@dataclass(frozen=True)
class Leg:
    i0: int
    i1: int
    lo: float
    hi: float


@dataclass(frozen=True)
class Cycle:
    range_c: float
    n: float
    weight: float           # 0 when below the floor
    legs: Tuple[Leg, ...]
    stretch: int

    @property
    def counted(self) -> bool:
        return self.weight > 0


def turning_points(y: np.ndarray) -> List[int]:
    """Indices of reversals, with the first and last sample; plateaus collapse to their first sample."""
    n = len(y)
    if n == 0:
        return []
    if n == 1:
        return [0]
    k = [0]
    for i in range(1, n - 1):
        if (y[i] - y[k[-1]]) * (y[i + 1] - y[i]) < 0:
            k.append(i)
    k.append(n - 1)
    out = [k[0]]
    for i in k[1:]:
        if y[i] != y[out[-1]]:
            out.append(i)
    return out


def _rainflow_local(y: np.ndarray):
    st, res = [], []
    for i in turning_points(y):
        st.append(i)
        while len(st) >= 3:
            X = abs(y[st[-1]] - y[st[-2]])
            Y = abs(y[st[-2]] - y[st[-3]])
            if X < Y:
                break
            a, b, c = st[-3], st[-2], st[-1]
            lo, hi = sorted((float(y[a]), float(y[b])))
            if len(st) == 3:
                res.append((Y, 0.5, [(a, b, lo, hi)]))
                st.pop(0)
            else:
                res.append((Y, 1.0, [(a, b, lo, hi), (b, c, lo, hi)]))
                last = st.pop()
                st.pop()
                st.pop()
                st.append(last)
    for j in range(len(st) - 1):
        a, b = st[j], st[j + 1]
        lo, hi = sorted((float(y[a]), float(y[b])))
        res.append((abs(y[b] - y[a]), 0.5, [(a, b, lo, hi)]))
    return res


def weight(R: float, n: float, params) -> float:
    if R < params.range_floor_c:
        return 0.0
    return n * (R / params.ref_range_c) ** params.exponent


def rainflow(trace: Trace, i0: int = 0, i1: Optional[int] = None) -> List[Cycle]:
    """Cycles of the samples i0..i1 (inclusive), counted separately on each stretch inside that range."""
    if i1 is None:
        i1 = len(trace.t) - 1
    out = []
    for s, (a, b) in enumerate(trace.stretches()):
        lo, hi = max(a, i0), min(b, i1)
        if hi - lo < 1:
            continue
        ys = trace.y[lo:hi + 1]
        for R, n, legs in _rainflow_local(ys):
            out.append(Cycle(float(R), n, weight(float(R), n, trace.params),
                             tuple(Leg(lo + p, lo + q, l, h) for p, q, l, h in legs), s))
    return out


def total(cycles: List[Cycle]) -> float:
    return float(sum(c.weight for c in cycles))


def _leg_levels(y: np.ndarray, owner: np.ndarray, leg: Leg, acc: Dict[int, float]):
    up = y[leg.i1] >= y[leg.i0]
    reached = y[leg.i0]
    lo, hi = leg.lo, leg.hi
    for k in range(leg.i0, leg.i1):
        nxt = y[k + 1]
        if up:
            gain = max(0.0, min(max(reached, nxt), hi) - max(reached, lo))
            reached = max(reached, nxt)
        else:
            gain = max(0.0, min(reached, hi) - max(min(reached, nxt), lo))
            reached = min(reached, nxt)
        if gain > 0:
            o = int(owner[k])
            acc[o] = acc.get(o, 0.0) + gain
        if (up and reached >= hi) or ((not up) and reached <= lo):
            break


def shares(part: Partition, cycle: Cycle, policy: str = "level") -> Dict[int, float]:
    """Fractions of one cycle per owner (window index or RESIDUAL); they sum to one."""
    t, y, own = part.trace.t, part.trace.y, part.owner
    sh: Dict[int, float] = {}
    if policy == "level":
        for leg in cycle.legs:
            _leg_levels(y, own, leg, sh)
    elif policy == "duration":
        for leg in cycle.legs:
            for k in range(leg.i0, leg.i1):
                o = int(own[k])
                sh[o] = sh.get(o, 0.0) + (t[k + 1] - t[k])
    elif policy == "peak":
        idx = [i for leg in cycle.legs for i in (leg.i0, leg.i1)]
        j = max(idx, key=lambda i: y[i])
        sh = {part.owner_at(t[j]): 1.0}
    elif policy == "completion":
        sh = {part.owner_at(t[cycle.legs[-1].i1]): 1.0}
    else:
        raise ValueError("unknown allocation policy %r" % policy)
    s = sum(sh.values())
    if s <= 0:
        return {part.owner_at(t[cycle.legs[0].i0]): 1.0}
    return {o: v / s for o, v in sh.items()}


@dataclass(frozen=True)
class Allocation:
    policy: str
    total: float                       # continuous cycling of the whole trace
    by_owner: Dict[int, float]         # window index or RESIDUAL -> allocated weight
    per_cycle: Tuple[Tuple[int, Dict[int, float]], ...]   # (cycle index, shares) for counted cycles

    def window(self, idx: int) -> float:
        return self.by_owner.get(idx, 0.0)

    @property
    def residual(self) -> float:
        return self.by_owner.get(RESIDUAL, 0.0)

    @property
    def conservation_error(self) -> float:
        return abs(sum(self.by_owner.values()) - self.total)


def allocate(part: Partition, cycles: Optional[List[Cycle]] = None, policy: str = "level") -> Allocation:
    if cycles is None:
        cycles = rainflow(part.trace)
    by: Dict[int, float] = {}
    per = []
    tot = 0.0
    for ci, c in enumerate(cycles):
        if not c.counted:
            continue
        tot += c.weight
        sh = shares(part, c, policy)
        per.append((ci, sh))
        for o, f in sh.items():
            by[o] = by.get(o, 0.0) + c.weight * f
    return Allocation(policy, tot, by, tuple(per))


def count_pieces(part: Partition) -> Dict[int, float]:
    """Cycling counted independently on every contiguous piece (owner, samples i0..i1 shared at boundaries)."""
    out: Dict[int, float] = {}
    for o, a, b in part.pieces():
        out[o] = out.get(o, 0.0) + total(rainflow(part.trace, a, b))
    return out


def count_window(trace: Trace, a: float, b: float) -> float:
    """Cycling counted inside [a, b] alone (samples in the closed window), the reference isolated count."""
    return total(rainflow(trace.slice_time(a, b)))
