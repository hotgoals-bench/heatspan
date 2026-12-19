"""Exposure and threshold time.

Arrhenius weight a(T) = exp(Ea/kB (1/T0 - 1/(T + 273.15))). Each observed sample interval contributes
dt (a(T_k) - a(Tb) + a(T_k+1) - a(Tb)) / 2 (trapezoid); the interval belongs to its owner, so exposure adds up
exactly over any partition. Gap intervals contribute nothing. Units: equivalent seconds at T0.
Threshold time: time with T >= theta, linear between samples, per interval, same ownership.
"""
from typing import Dict, Optional, Tuple

import numpy as np

from .params import KB_EV_PER_K
from .trace import Trace
from .windows import GAP, Partition


def accel(temp_c, params) -> np.ndarray:
    k = np.asarray(temp_c, dtype=float) + 273.15
    return np.exp(params.ea_ev / KB_EV_PER_K * (1.0 / params.t0_k - 1.0 / k))


def interval_exposure(trace: Trace) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    """(signed, positive part) exposure of every sample interval; gaps give 0. (None, None) without a baseline.

    Positive part: the integrand a(T) - a(Tb) is clipped at zero at each node, then integrated by trapezoid.
    """
    p = trace.params
    if p.baseline_c is None:
        return None, None
    if len(trace.t) < 2:
        return np.zeros(0), np.zeros(0)
    v = accel(trace.y, p) - accel(p.baseline_c, p)
    dt = trace.dt
    signed = dt * (v[1:] + v[:-1]) / 2
    vp = np.clip(v, 0, None)
    pos = dt * (vp[1:] + vp[:-1]) / 2
    bad = ~trace.interval_valid
    signed[bad] = 0.0
    pos[bad] = 0.0
    return signed, pos


def interval_above(trace: Trace, theta: float) -> np.ndarray:
    """Seconds with T >= theta in each interval, linear between samples; gaps give 0."""
    if len(trace.t) < 2:
        return np.zeros(0)
    y0, y1, dt = trace.y[:-1], trace.y[1:], trace.dt
    a0, a1 = y0 >= theta, y1 >= theta
    out = np.where(a0 & a1, dt, 0.0)
    cross = a0 ^ a1
    if np.any(cross):
        frac = (theta - y0[cross]) / (y1[cross] - y0[cross])   # where the line meets theta
        up = a1[cross]
        part = np.where(up, (1 - frac), frac) * dt[cross]
        out[cross] = part
    out[~trace.interval_valid] = 0.0
    return out


def first_crossing(trace: Trace, theta: float, a: float, b: float) -> Dict:
    """First observed time with T >= theta inside [a, b], linear between samples.

    status: "at_start" (observed at or above theta at dispatch), "observed" (time in s from a), "no_hit" (fully
    observed, never reached), "no_hit_partial" (never reached in what was observed, but part of the window is
    unobserved), "left_unknown" (reached, but the window start is unobserved, so an earlier hit cannot be excluded),
    "no_data". A single crossing is not a sustained stop; guard stops are tracked separately.
    """
    t, y = trace.t, trace.y
    g = trace.params.gap_split_s
    m = (t >= a) & (t <= b)
    idx = np.where(m)[0]
    if len(idx) == 0:
        return {"status": "no_data", "time_s": None}
    start_seen = (t[idx[0]] - a) <= g
    end_seen = (b - t[idx[-1]]) <= g
    holes = np.any(np.diff(t[idx]) > g) if len(idx) > 1 else False
    if y[idx[0]] >= theta:
        return {"status": "at_start" if start_seen else "left_unknown", "time_s": float(t[idx[0]] - a)}
    for j in idx[:-1]:
        if t[j + 1] - t[j] > g:
            continue
        if y[j] < theta <= y[j + 1]:
            f = (theta - y[j]) / (y[j + 1] - y[j])
            x = t[j] + f * (t[j + 1] - t[j])
            return {"status": "observed" if start_seen else "left_unknown", "time_s": float(x - a)}
    full = start_seen and end_seen and not holes
    return {"status": "no_hit" if full else "no_hit_partial", "time_s": None}


def by_owner(part: Partition, per_interval: np.ndarray) -> Dict[int, float]:
    out: Dict[int, float] = {}
    for o in np.unique(part.owner):
        if o == GAP:
            continue
        out[int(o)] = float(per_interval[part.owner == o].sum())
    return out
