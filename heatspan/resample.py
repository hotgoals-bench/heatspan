"""Cluster bootstrap with a fixed seed. Totals are recomputed inside every draw; ratios are never resampled."""
from typing import Callable, Dict, Hashable, List, Mapping, Optional, Sequence

import numpy as np


def cluster_bootstrap(clusters: Mapping[Hashable, Sequence], stat: Callable[[List], Dict[str, Optional[float]]],
                      draws: int = 10000, seed: int = 20261219, strata: Optional[Mapping[Hashable, Hashable]] = None,
                      level: float = 0.95) -> Dict:
    """clusters: key -> list of records. stat(records) -> dict of named values (None when undefined).

    Draws whole clusters with replacement, within strata when given. Returns point values, percentile
    intervals, and the number of draws where each value was undefined.
    """
    rng = np.random.default_rng(seed)
    keys = list(clusters)
    groups: Dict[Hashable, List] = {}
    for k in keys:
        groups.setdefault(strata[k] if strata else None, []).append(k)
    point = stat([r for k in keys for r in clusters[k]])
    names = list(point)
    vals = {n: [] for n in names}
    undefined = {n: 0 for n in names}
    for _ in range(draws):
        pick = []
        for g in groups.values():
            pick.extend(g[i] for i in rng.integers(0, len(g), len(g)))
        s = stat([r for k in pick for r in clusters[k]])
        for n in names:
            v = s.get(n)
            if v is None or not np.isfinite(v):
                undefined[n] += 1
            else:
                vals[n].append(v)
    lo, hi = (1 - level) / 2, 1 - (1 - level) / 2
    out = {}
    for n in names:
        a = np.asarray(vals[n])
        out[n] = {"point": point[n], "lo": float(np.quantile(a, lo)) if len(a) else None,
                  "hi": float(np.quantile(a, hi)) if len(a) else None, "undefined_draws": undefined[n],
                  "draws": draws, "clusters": len(keys)}
    return out


def leave_one_out(clusters: Mapping[Hashable, Sequence], stat: Callable[[List], Dict]) -> Dict[Hashable, Dict]:
    keys = list(clusters)
    return {k: stat([r for j in keys if j != k for r in clusters[j]]) for k in keys}


def paired_draws(blocks: Sequence[Hashable], draws: int = 10000, seed: int = 20261219, exhaustive: bool = False):
    """Index draws of matched blocks. The same draw is reused for every arm, so paired structure is preserved.

    exhaustive=True enumerates all len(blocks)^len(blocks) ordered draws with replacement (small cases, tests).
    """
    n = len(blocks)
    if exhaustive:
        import itertools
        for combo in itertools.product(range(n), repeat=n):
            yield list(combo)
        return
    rng = np.random.default_rng(seed)
    for _ in range(draws):
        yield rng.integers(0, n, n).tolist()


def paired_bootstrap(arms: Mapping[str, Mapping[Hashable, float]], contrast: Callable[[Dict[str, float]], Optional[float]],
                     draws: int = 10000, seed: int = 20261219, level: float = 0.95, exhaustive: bool = False) -> Dict:
    """arms: arm name -> {block: total}; every arm must have the same blocks. contrast(sums by arm) -> value.

    Each draw picks blocks once and sums every arm over the same picked blocks. Returns the point value, the
    percentile interval, invalid draws, seed, generator and draw count.
    """
    names = list(arms)
    blocks = sorted(arms[names[0]], key=str)
    for a in names[1:]:
        if set(arms[a]) != set(blocks):
            raise ValueError("arms must share the same blocks for a paired comparison")
    point = contrast({a: sum(arms[a][b] for b in blocks) for a in names})
    vals, invalid, k = [], 0, 0
    for pick in paired_draws(blocks, draws, seed, exhaustive):
        k += 1
        v = contrast({a: sum(arms[a][blocks[i]] for i in pick) for a in names})
        if v is None or not np.isfinite(v):
            invalid += 1
        else:
            vals.append(v)
    arr = np.asarray(vals)
    lo, hi = (1 - level) / 2, 1 - (1 - level) / 2
    return {"point": point, "lo": float(np.quantile(arr, lo)) if len(arr) else None,
            "hi": float(np.quantile(arr, hi)) if len(arr) else None, "values": arr, "invalid_draws": invalid,
            "draws": k, "seed": seed, "generator": "numpy.default_rng(PCG64)", "blocks": len(blocks),
            "method": "paired block bootstrap, percentile"}
