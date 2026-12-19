"""Decision tests between measured configurations (no fitting, no interpolation).

Proposition 1 (boundary): with goal window cost g and session correction d per successful goal, A's apparent
advantage inside goals reverses exactly when d_A - d_B > g_B - g_A > 0.
Proposition 2 (correctness): with mean cost per judged execution c and success rate S, A cycles more per
execution but less per success exactly when 1 < c_A / c_B < S_A / S_B; signed margin M = c_B S_A - c_A S_B.
Proposition 3 (pause): with hourly rates r and throughputs Q, policy 2 costs less per success exactly when
M_Y = r_1 Q_2 - r_2 Q_1 > 0; equivalently b < q with b = r2 / r1 and q = Q2 / Q1.
"""
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence


@dataclass
class SuccessMargin:
    margin: float                   # c_B S_A - c_A S_B; positive: A cheaper per success
    per_success_a: Optional[float]
    per_success_b: Optional[float]
    break_even_success_a: Optional[float]   # S_A at which the two tie, others fixed
    more_per_execution: Optional[bool]       # c_A > c_B
    reversal: Optional[bool]                 # both inequalities hold


def success_margin(c_a: float, s_a: float, c_b: float, s_b: float) -> SuccessMargin:
    m = c_b * s_a - c_a * s_b
    ua = c_a / s_a if s_a > 0 else None
    ub = c_b / s_b if s_b > 0 else None
    be = (c_a * s_b / c_b) if c_b > 0 else None
    more = (c_a > c_b) if (c_a > 0 and c_b > 0) else None
    rev = (more and m > 0) if more is not None else None
    return SuccessMargin(m, ua, ub, be, more, rev)


@dataclass
class PauseMargin:
    margin: float                   # r1 Q2 - r2 Q1; positive: policy 2 cheaper per success
    q: Optional[float]              # retained throughput Q2 / Q1
    b: Optional[float]              # retained thermal rate r2 / r1
    per_success_1: Optional[float]
    per_success_2: Optional[float]
    break_even_rate_2: Optional[float]   # r1 Q2 / Q1


def pause_margin(r1: float, q1: float, r2: float, q2: float) -> PauseMargin:
    return PauseMargin(r1 * q2 - r2 * q1,
                       q2 / q1 if q1 > 0 else None, r2 / r1 if r1 > 0 else None,
                       r1 / q1 if q1 > 0 else None, r2 / q2 if q2 > 0 else None,
                       r1 * q2 / q1 if q1 > 0 else None)


def classify_pause(exposure: PauseMargin, cycling: PauseMargin, tol: float = 0.0) -> str:
    """both lower, exposure lower only, cycling lower only, neither lower, tie, or undefined."""
    if exposure.q is None or cycling.q is None:
        return "undefined"
    ex, cy = exposure.margin, cycling.margin
    if abs(ex) <= tol and abs(cy) <= tol:
        return "tie"
    if ex > tol and cy > tol:
        return "both lower"
    if ex > tol:
        return "exposure lower only"
    if cy > tol:
        return "cycling lower only"
    return "neither lower"


def boundary_reversal(g_a: float, d_a: float, g_b: float, d_b: float) -> Dict[str, float]:
    """Does the session correction reverse a ranking made inside goal windows?"""
    margin = g_b - g_a
    corr = d_a - d_b
    return {"goal_margin": margin, "correction_difference": corr,
            "reverses": bool(margin > 0 and corr > margin) or bool(margin < 0 and corr < margin)}


def baseline_crossover(z1: float, q1: float, z2: float, q2: float) -> Optional[float]:
    """Constant baseline weight a* at which two policies tie on signed exposure per success.

    z: unsubtracted weighted seconds per hour; q: successes per hour. None when throughputs are equal.
    """
    den = 3600.0 * (1.0 / q2 - 1.0 / q1) if (q1 > 0 and q2 > 0) else 0.0
    if den == 0:
        return None
    return (z2 / q2 - z1 / q1) / den


@dataclass
class Candidate:
    id: str
    q: float                    # successful goals per hour
    x: Optional[float]          # exposure per successful goal
    c: Optional[float]          # cycling per successful goal
    ok: bool = True             # meets other declared constraints
    reason: str = ""


def dominates(a: Candidate, b: Candidate) -> bool:
    fa = (-a.q, a.x, a.c)
    fb = (-b.q, b.x, b.c)
    if None in fa or None in fb:
        return False
    return all(x <= y for x, y in zip(fa, fb)) and any(x < y for x, y in zip(fa, fb))


def frontier(cands: Sequence[Candidate]) -> List[str]:
    """Ids not dominated on (throughput up, exposure down, cycling down). Ties are all kept."""
    ok = [c for c in cands if c.ok and c.x is not None and c.c is not None]
    return [a.id for a in ok if not any(dominates(b, a) for b in ok if b is not a)]


def breakpoints(cands: Sequence[Candidate]) -> List[Dict]:
    """For every distinct observed throughput floor (and the region above the maximum): feasible ids, the
    thermal nondominated set among them, and the exposure and cycling minimisers. Exhausts all choices."""
    ok = [c for c in cands if c.ok and c.x is not None and c.c is not None]
    floors = sorted({c.q for c in ok})
    out = []
    for f in floors + ([max(floors) + 1e-9] if floors else []):
        feas = [c for c in ok if c.q >= f]
        nd = [a.id for a in feas
              if not any((b.x <= a.x and b.c <= a.c and (b.x < a.x or b.c < a.c)) for b in feas if b is not a)]
        out.append({"floor": f, "feasible": [c.id for c in feas], "thermal_nondominated": nd,
                    "min_exposure": [c.id for c in feas if feas and c.x == min(d.x for d in feas)],
                    "min_cycling": [c.id for c in feas if feas and c.c == min(d.c for d in feas)],
                    "empty": not feas})
    return out


def best_throughput(cands: Iterable[Candidate], budget_x: float, budget_c: float) -> Dict:
    feas = [c for c in cands if c.ok and c.x is not None and c.c is not None and c.x <= budget_x and c.c <= budget_c]
    if not feas:
        return {"q": None, "ids": [], "reason": "no measured option meets both budgets"}
    q = max(c.q for c in feas)
    return {"q": q, "ids": [c.id for c in feas if c.q == q], "reason": ""}
