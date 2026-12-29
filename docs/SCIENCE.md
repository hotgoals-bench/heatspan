# HeatSpan: the science and the mathematics

This document defines every quantity HeatSpan computes, states the identities it relies on and proves them. Section numbers are referenced from the code and the tests.

## 1. The problem

A machine executes units of work (jobs, requests, agent goals, attempts, tool calls) one after another, sometimes with pauses between them. Its temperature $T(t)$ is a continuous signal; the units of work are labelled intervals on the same clock. Two questions follow.

1. How much thermal stress did each unit of work carry?
2. How much did the whole schedule carry, per successful unit of work?

Thermal stress is described by two indicators widely used in reliability engineering: time weighted by an Arrhenius acceleration (exposure) and temperature swings counted by rainflow (cycling). Exposure is additive over time, so any partition of the trace splits it exactly. Cycling is not: a rainflow count depends on which turning points it is allowed to pair, so counting each window alone and adding the results does not give the count of the whole trace. A swing that starts in one window and closes in another is broken into smaller swings that are each weighted less, or fall below the counting floor, or lie in a pause that no window owns. HeatSpan counts every swing once on the continuous trace and then shares it among the windows it spans, so per window values add up exactly to the session total.

## 2. Trace and observation

**Samples.** A trace is a sequence $(t_k, T_k)$, $k = 0 \ldots n-1$, with strictly increasing $t_k$ in seconds and $T_k$ in degrees Celsius. Samples outside the valid range $[T_{\min}, T_{\max}]$ (default 1 to 150 C) are dropped.

**Gaps and stretches.** Interval $k$ is $[t_k, t_{k+1}]$ with length $\Delta_k = t_{k+1} - t_k$. It is observed when $\Delta_k \le g$ (default $g = 2$ s) and a gap otherwise. A stretch is a maximal run of observed intervals. Nothing is integrated, counted or allocated across a gap: the thermal activity inside a gap is unknown and is never imputed. A separation exactly equal to $g$ is observed.

**Several zones** (method `trace.fresh_in_cell_hottest_zone.v2`). With readings from zones $z$ at irregular times, time is cut into cells $[c\,h, (c+1)\,h)$ (left closed, right open; $h$ = 1 s by default). In each cell, each zone contributes its latest reading inside that cell; the cell value is the maximum over contributing zones (ties to the lowest zone label), stamped at the cell end $(c+1)\,h$. Every trace point is therefore the latest reading at or before its own time, and the trace never shows a temperature before it was read. A zone that stops reporting is never carried forward into later cells. Cells with no reading are absent, so a run of empty cells longer than $g$ becomes a gap. A cell where an expected zone did not report is flagged as degraded: the hottest available reading may miss the hottest point. The trace keeps one value per cell, so an excursion shorter than a cell that ends inside it is not in the trace; peak and every other value describe this reference trace, not the raw readings. Release 1.2.0 stamped the value at the cell start $c\,h$ (`v1`, still available with `trace_stamp="start"`), which showed a reading up to one cell after its time stamp.

**Coverage** of a window $W$ (method `coverage.clip.v2`) is the observed duration of every observed interval clipped to $W$, divided by $|W|$ (at most 1). A window that lies inside one observed interval is fully covered, whatever its length. Release 1.2.0 counted whole intervals whose midpoint lies in $W$ (`coverage.midpoint.v1`, `coverage_rule="midpoint"`), which reads up to about $h/|W|$ low on short windows. Coverage is the only quantity that clips: exposure, threshold time and cycling keep midpoint ownership.

**Start temperature** (method `signature.start_at_or_before.v2`) is the latest trace point at or before the window start, when the start lies in an observed interval or on a point; a window that starts inside a gap starts at its first point inside. With the v2 trace this is the latest reading at or before the start on the grid, at most one cell older than the start. Peak, rise, heating rate and time to peak read the start point and the window's own points, so the peak is never below the start. Release 1.2.0 used the first point inside the window (`signature.start_first_inside.v1`).

## 3. Windows, views and ownership

A window is a half open interval $[a, b)$ with an identifier, a kind (goal, attempt, call, tool, phase, pause, guard rest, idle, workload, other), an optional success verdict and an optional parent.

**Ownership** (method `partition.midpoint_priority.v1`). Every observed sample interval $k$ belongs to exactly one owner: the window of highest priority whose interval contains the midpoint $m_k = (t_k + t_{k+1})/2$, ties to the window listed first; intervals contained in no window belong to the residual owner "unlabelled". Default priorities: goal 100, attempt 90, call 80, tool 75, phase 70, pause 60, guard rest 55, idle 50, workload 30, other 10.

**Views.** An account uses one view: the set of kinds allowed to own time. Windows of other kinds are still measured on their own readings but own nothing. Accounting goals and attempts therefore takes two accounts with two views. A child never erases its parent, and parent and child totals are never added.

**Interpolated edges** (method `partition.interpolated_edges.v1`, function `trace.with_boundaries`). A window edge $e$ inside an observed interval $[t_k, t_{k+1}]$ is turned into a node $(e, T_k + (T_{k+1} - T_k)(e - t_k)/\Delta_k)$. Ownership then splits exactly at the edge. Because the new node lies on the segment between its neighbours, it is never a turning point (Section 5), so continuous cycling is unchanged; exposure changes only by trapezoid refinement of a convex integrand, a relative change of order $10^{-6}$ at 1 s sampling.

## 4. Exposure

**Acceleration.** With activation energy $E_a$ (default 0.7 eV), Boltzmann constant $k_B = 8.617333262\times10^{-5}$ eV/K and reference $T_0$ (default 323.15 K):
$$a(T) = \exp\!\left[\frac{E_a}{k_B}\left(\frac{1}{T_0} - \frac{1}{T + 273.15}\right)\right].$$
$a(T)$ is the factor by which a thermally activated process at $T$ runs faster than at $T_0$; one second at $T$ counts as $a(T)$ equivalent seconds at $T_0$.

**Baseline.** A baseline temperature $T_b$ must be given. Without it, exposure is reported missing (`missing_baseline`); cycling is unaffected.

**Signed exposure** of a set $B$ of intervals:
$$X(B) = \sum_{k \in B,\ \text{observed}} \Delta_k\,\frac{\big(a(T_k) - a(T_b)\big) + \big(a(T_{k+1}) - a(T_b)\big)}{2}.$$
**Positive part:** the integrand is clipped at zero at each node, then integrated by the same trapezoid. Negative signed exposure means time spent below the baseline; it does not undo any physical ageing.

**Additivity.** Because every observed interval has exactly one owner, $X$ of the whole trace equals the sum of $X$ over owners (law A1). Exposure of a window is computed over the intervals whose midpoint lies in it, so a window tiled by its children equals the sum of its children plus the time between them (law A2).

**Threshold time** $H_\theta(B)$: per interval, the time with $T \ge \theta$ under linear interpolation between the two samples; summed over $B$. **First crossing** $\tau_\theta$: the earliest time in $[a, b]$ with $T \ge \theta$, linear between samples, reported with a status: at start (observed at or above $\theta$ at dispatch), observed, no hit (fully observed, never reached), no hit partial (never reached but part of the window unobserved), left unknown (reached, but the window start is unobserved), no data.

## 5. Cycling

**Turning points.** Within a stretch, sample $i$ is a turning point when $(T_i - T_{\text{last kept}})(T_{i+1} - T_i) < 0$; the first and last samples are kept; consecutive equal values collapse to the first.

**Rainflow** (method `rainflow.astm_e1049_3pt.v1`). ASTM E1049 three point counting on the turning points of each stretch: with the last three points on the stack, let $X$ be the most recent range and $Y$ the previous one; while $X \ge Y$, if $Y$ contains the first point of the stack, record $Y$ as a half cycle and drop the first point, otherwise record $Y$ as a full cycle and drop its two points. Ranges left on the stack at the end are half cycles (the residue). Each cycle $c$ has range $R_c$, multiplicity $n_c \in \{0.5, 1\}$ and legs: one leg for a half cycle, two for a full cycle.

**Weight.** With reference range $R_0$ (default 10 C), exponent $m$ (default 2) and floor $R_{\min}$ (default 5 C):
$$w_c = n_c\,(R_c/R_0)^m\ \text{if } R_c \ge R_{\min},\ \text{else } 0.$$
$m = 2$ is a Coffin Manson type assumption; the library treats it as a parameter.

**Continuous cycling** $C$ is $\sum_c w_c$ over the cycles of every stretch of the whole trace. **Counted alone**: $C(W)$ is the same count on the readings of window $W$ only.

## 6. Why counting alone loses cycling

**Monotone split.** Split one monotone half cycle of range $R$ into $k$ equal pieces, each above the floor. Each piece is a half cycle of range $R/k$:
$$\frac{\sum_{\text{pieces}} w}{w} = \frac{k\cdot\tfrac12 (R/(kR_0))^m}{\tfrac12 (R/R_0)^m} = k^{1-m}.$$
For $m > 1$ splitting always reduces the weight; with $m = 2$, two pieces keep half. If the pieces fall below the floor while the whole range does not, they vanish entirely. Real traces also change which turning points are paired, so the difference is measured, not predicted.

**Decomposition** (law A5). Take one partition of the observed trace into pieces (runs of intervals with one owner). Let $C$ be continuous cycling, $P$ the sum of every piece counted alone, and $G$ the sum of the goal pieces counted alone. Then, identically,
$$C - G = (C - P) + (P - G).$$
$C - P$ is the **reset** term: what is lost by restarting the count at every boundary. $P - G$ is the **outside** term: cycling that happens in pieces no goal owns (pauses, idle, unlabelled time). The identity holds by construction only when all three terms use the same partition; reported shares of a sum of sessions are ratios of summed numerators, and medians of the two terms need not add to the median of the total.

## 7. Conserving allocation by first level crossing

**Construction** (method `alloc.first_crossing.v1`). For each counted cycle $c$ with extremes $u_c^- < u_c^+$ and legs $\ell \in L_c$ (one or two), clip each leg to $[u_c^-, u_c^+]$. Walk a leg in its direction of travel; for each temperature level $u$ in $[u_c^-, u_c^+]$ let $t_{c\ell}(u)$ be the first time the leg reaches $u$. The share of owner $B$ is
$$a_{cB} = \frac{1}{|L_c|\,R_c}\sum_{\ell \in L_c}\int_{u_c^-}^{u_c^+} \mathbf 1\{t_{c\ell}(u) \in B\}\,du,$$
and the allocated cycling of $B$ is $C^*(B) = \sum_c w_c\,a_{cB}$. A level reached inside a nested reversal is not counted again on the outer leg.

**Proposition 1 (conservation).** For any partition of the observed trace into owners, $a_{cB} \ge 0$, $\sum_B a_{cB} = 1$ for every counted cycle, and therefore
$$\sum_{\text{goals } i} C^*(G_i) + C_{\text{res}} = C,$$
where $C_{\text{res}}$ is the allocation to owners that are not goals.

*Proof.* Each clipped leg traverses the full range $[u_c^-, u_c^+]$, so every level in it has exactly one first crossing time on that leg. That time lies in exactly one observed interval, hence in exactly one owner. Summing the indicator over owners gives 1 for almost every level; integrating over the range gives $R_c$ per leg and $|L_c| R_c$ over the legs, so the shares sum to one. Multiplying by $w_c$ and summing over cycles exchanges finite sums. $\square$

**Merge additivity.** If two adjacent owners are merged while the cycles are held fixed, the level lengths add, the denominator $|L_c| R_c$ does not change, and the merged allocation is the sum of the two. **Identity:** a single window covering the whole trace receives $C$, and its independent count is $C$.

Conservation does not make the allocation unique or causal. Other conserving rules exist (by duration, by the owner of the peak, by the owner of the completion); HeatSpan implements them for comparison. An allocation says how a swing's weight is shared; it does not say which window would have avoided it.

## 8. Cost per successful unit of work

For a session with wall duration $D$ (seconds), judged goals $J$, successful goals $N$, exposure $X$ and continuous cycling $C$:
$$Q = \frac{3600\,N}{D},\qquad S = \frac{N}{J},\qquad \text{TESG} = \frac{X}{N},\qquad \text{TCSG} = \frac{C}{N}.$$
Failed work stays in the numerators. Goals without a verdict are excluded from $N$ and $J$ and reported. With $N = 0$, throughput is zero and per success costs are undefined (never zero). Over several sessions, numerators and denominators are summed before dividing; sessions with no success still contribute their costs.

Goal window versions use $\sum_i X(G_i)$ and $\sum_i C(G_i)$ (counted alone) or $\sum_i C^*(G_i)$ (allocated) in place of $X$ and $C$. Hourly rates follow from $r = Y/D$ and $u = Y/N = r/Q$: a lower hourly rate can coexist with a higher cost per success.

For a fixed set of judged executions with mean cost per execution $\bar c$ (failures included), $\text{TCSG}_{\text{goals}} = \bar c / S$.

## 9. Decision tests

**Proposition 2 (correctness).** With positive success rates, configuration A, which costs more per execution than B ($\bar c_A > \bar c_B > 0$), costs less per success exactly when
$$1 < \frac{\bar c_A}{\bar c_B} < \frac{S_A}{S_B}.$$
*Proof.* $\bar c_A / S_A < \bar c_B / S_B \iff M = \bar c_B S_A - \bar c_A S_B > 0$ (multiply by $S_A S_B > 0$). Dividing $M > 0$ by $\bar c_B S_B$ gives the upper inequality. $\square$ The break even success rate of A is $\bar c_A S_B / \bar c_B$. `decide.success_margin` returns $M$, both costs, the break even rate and whether a reversal occurs.

**Proposition 3 (pauses).** For two schedules with positive throughputs $Q_1, Q_2$ and hourly thermal rates $r_1, r_2$,
$$u_1 - u_2 = \frac{r_1 Q_2 - r_2 Q_1}{Q_1 Q_2},$$
so schedule 2 costs less per success exactly when $M_Y = r_1 Q_2 - r_2 Q_1 > 0$. With retained throughput $q = Q_2/Q_1$ and retained rate $b = r_2/r_1$, $u_2/u_1 = b/q$: a pause that keeps 70% of throughput must keep less than 70% of the thermal rate to improve cost per success. Both exposure and cycling improve exactly when $\max(b_X, b_C) < q$. `decide.pause_margin` and `decide.classify_pause` implement this.

**Boundary reversal.** With goal window cost per success $g$ and session correction $d$ (so $u = g + d$), A's advantage inside goals ($g_A < g_B$) reverses exactly when $d_A - d_B > g_B - g_A > 0$. A large correction shared equally cannot reverse an order.

**Baseline crossover.** With unsubtracted weighted seconds per hour $z$ and a constant baseline weight $\alpha$, signed exposure per success is $u = z/Q - 3600\alpha/Q$. Two schedules with different throughputs tie at
$$\alpha^* = \frac{z_2/Q_2 - z_1/Q_1}{3600\,(1/Q_2 - 1/Q_1)}.$$
A preference that holds only on one side of $\alpha^*$ depends on the baseline and must be reported as such.

**Finite frontier.** Among measured configurations with throughput $Q$, exposure per success $x$ and cycling per success $c$, a configuration dominates another when it is at least as good on all three ($-Q, x, c$) and better on one. Under a throughput floor, the feasible set is constant between consecutive observed throughputs, so evaluating the floors at every observed value and just above the maximum exhausts every possible choice. `decide.breakpoints` returns the feasible, nondominated and minimising sets at each floor; `decide.best_throughput` the maximisers under exposure and cycling budgets.

## 10. Uncertainty

`resample.cluster_bootstrap` draws whole clusters (tasks, sessions or blocks) with replacement, optionally within strata, recomputes every total in each draw and reports percentile intervals and the number of draws where a value was undefined. `resample.paired_bootstrap` draws matched blocks once and reuses the same draw for every arm, preserving pairing; it can enumerate every draw exactly for small designs. Bootstrap frequencies describe stability, not the probability that a configuration is truly best.

## 11. Laws checked on every account

| Law | Statement | Section |
|---|---|---|
| A1 | exposure adds up over the partition | 4 |
| A2 | a parent equals its children plus the time between them | 4 |
| A3 | each cycle's shares sum to one | 7 |
| A4 | allocated plus residual equals continuous cycling | 7 |
| A5 | continuous minus goals equals reset plus outside | 6 |
| A6 | samples within the valid range; peak at least start and end | 2 |
| A7 | goal coverage at least the declared minimum | 2 |
| A8 | per success values are ratios of totals; undefined at zero successes | 8 |
| A9 | method ids and parameter hash recorded | |

Each law returns holds, fails, not applicable or unevaluable. A law that cannot be evaluated (no trace, no baseline) never passes.

## 12. Provenance

Every account carries the method ids and the SHA256 hash of the complete canonical parameter set. Changing any definition creates a new method id; old ids remain callable so earlier results can be reproduced. Bundles record file hashes, the parameters, a hash of the normalised inputs, and the library, Python and numpy versions.

## 13. Limits

Exposure and cycling are indicators. They do not estimate device lifetime; doing so requires device specific failure models and their calibration. The Arrhenius and power law forms, the activation energy, the exponent and the floor are assumptions exposed as parameters. The hottest available reading can miss the hottest point. Allocation is an accounting rule, not a counterfactual. Results near window edges depend on timestamp accuracy; `with_boundaries` and shifted boundaries quantify that sensitivity.

## References
- ASTM E1049, Standard Practices for Cycle Counting in Fatigue Analysis.
- Arrhenius acceleration and activation energies for semiconductor failure mechanisms: JEDEC JEP122.
- Residue handling in rainflow counting across blocks: Marsh et al., International Journal of Fatigue, 2016.
