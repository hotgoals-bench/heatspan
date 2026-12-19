"""Parameter sets and method ids.

A parameter set is frozen. Its canonical JSON form is hashed (SHA256); the hash travels with every result.
Changing a definition means a new method id; old ids stay available for reproduction.
"""
import hashlib
import json
from dataclasses import asdict, dataclass, field, replace
from typing import Dict, Optional, Tuple

KB_EV_PER_K = 8.617333262e-5

METHODS = {
    "trace": "trace.fresh_in_cell_hottest_zone.v1",
    "exposure": "exposure.arrhenius.v1",
    "threshold": "threshold.linear.v1",
    "rainflow": "rainflow.astm_e1049_3pt.v1",
    "partition": "partition.midpoint_priority.v1",
    "alloc": "alloc.first_crossing.v1",
    "account": "account.ratio_of_totals.v1",
}

DEFAULT_PRIORITY = {
    "goal": 100, "attempt": 90, "call": 80, "tool": 75, "phase": 70, "pause": 60,
    "guard_rest": 55, "idle": 50, "workload": 30, "other": 10,
}


@dataclass(frozen=True)
class Params:
    """All numerical choices of one analysis. Defaults are the reference profile, except the baseline, which must be given."""
    # trace
    grid_s: float = 1.0
    gap_split_s: float = 2.0
    valid_min_c: float = 1.0
    valid_max_c: float = 150.0
    # exposure (Arrhenius acceleration relative to T0, minus the baseline weight)
    ea_ev: float = 0.7
    t0_k: float = 323.15
    baseline_c: Optional[float] = None   # required for exposure; None gives exposure = missing_baseline
    # thresholds
    thresholds_c: Tuple[float, ...] = (85.0, 92.0)
    # signature
    heat_rate_window_s: float = 5.0
    recovery_s: float = 60.0
    # rainflow weights
    range_floor_c: float = 5.0
    ref_range_c: float = 10.0
    exponent: float = 2.0
    # allocation
    alloc_policy: str = "level"
    # coverage required for a window value to be reported as reliable
    min_coverage: float = 0.9
    # tolerances for laws
    rel_tol: float = 1e-9
    abs_tol: float = 1e-9
    priorities: Dict[str, int] = field(default_factory=lambda: dict(DEFAULT_PRIORITY))

    def canonical(self) -> str:
        d = asdict(self)
        d["thresholds_c"] = list(d["thresholds_c"])
        d["methods"] = METHODS
        return json.dumps(d, sort_keys=True, separators=(",", ":"))

    @property
    def hash(self) -> str:
        return hashlib.sha256(self.canonical().encode()).hexdigest()

    @property
    def short_hash(self) -> str:
        return self.hash[:16]

    def with_(self, **kw) -> "Params":
        return replace(self, **kw)

    def __hash__(self):
        return hash(self.hash)


DEFAULT = Params()

# Reference profile: baseline 49.3 C, everything else default.
REFERENCE = Params(baseline_c=49.3)
