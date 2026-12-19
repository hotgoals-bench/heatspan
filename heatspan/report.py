"""Console and HTML reports of an Account (self contained HTML, no network)."""
import html
import os
import sys
from typing import Optional

import numpy as np

from .account import Account
from .trace import Trace
from .windows import Window


def _f(v, nd=2, unit=""):
    if v is None:
        return "–"
    if isinstance(v, bool):
        return "yes" if v else "no"
    s = ("%.*f" % (nd, v))
    return s + ((" " + unit) if unit else "")


class _C:
    def __init__(self, on):
        self.on = on

    def __call__(self, s, code):
        return "\033[%sm%s\033[0m" % (code, s) if self.on else s


def console(acc: Account, title: str = "session", color: Optional[bool] = None, out=sys.stdout):
    c = _C(out.isatty() if color is None else color)
    hold = acc.laws_hold
    w = out.write
    w(c("── %s · %d goals · %d judged · %d successful · laws %s ──\n" % (
        title, acc.n_goals, acc.n_judged, acc.n_success, "ALL HOLD" if hold else "FAIL"), "1;31" if not hold else "1;36"))
    w(c("What the session cost\n", "1"))
    w("  duration %s s · observed %s s · successful goals per hour %s · success rate %s\n" % (
        _f(acc.duration_s, 1), _f(acc.observed_s, 1), _f(acc.goals_per_hour), _f(acc.success_rate, 3)))
    w("  exposure %s eq s (positive part %s) · cycling %s eq cycles\n" % (
        c(_f(acc.exposure), "31"), _f(acc.exposure_pos), c(_f(acc.cycling, 3), "31")))
    w("  time above " + " · ".join("%s C: %s s" % (k, _f(v, 1)) for k, v in acc.above_s.items()) + "\n")
    w(c("Per successful goal\n", "1"))
    w("  %-34s %14s %14s\n" % ("window", "exposure", "cycling"))
    w("  %-34s %14s %14s\n" % ("whole session", _f(acc.tesg_session), _f(acc.tcsg_session, 3)))
    w("  %-34s %14s %14s\n" % ("goal windows, counted alone", _f(acc.tesg_goals), _f(acc.tcsg_goals_isolated, 3)))
    w("  %-34s %14s %14s\n" % ("goal windows, allocated (%s)" % acc.policy, "", _f(acc.tcsg_goals_allocated, 3)))
    if acc.reasons:
        w(c("  " + " · ".join("%s: %s" % kv for kv in acc.reasons.items()) + "\n", "33"))
    w(c("Cycling lost by counting goals alone\n", "1"))
    short = acc.cycling - acc.cycling_goal_pieces
    pct = (lambda v: "" if acc.cycling <= 0 else " (%.0f%%)" % (100 * v / acc.cycling))
    w("  continuous %s · goals alone %s · shortfall %s%s = reset %s%s + outside goals %s%s\n" % (
        _f(acc.cycling, 3), _f(acc.cycling_goal_pieces, 3), _f(short, 3), pct(short),
        _f(acc.reset, 3), pct(acc.reset), _f(acc.omitted, 3), pct(acc.omitted)))
    if acc.residual_by_kind:
        w("  allocated outside goals: " + " · ".join("%s %s" % (k, _f(v, 3)) for k, v in sorted(acc.residual_by_kind.items())) + "\n")
    w(c("Windows\n", "1"))
    th = list(acc.above_s)
    w("  %-22s %-8s %-6s %6s %6s %6s %9s %8s %8s %8s %7s" % (
        "id", "kind", "ok", "start", "peak", "rise", "exposure", "alone", "alloc", "rate C/s", "cover") +
      "".join(" %7s" % (">" + k) for k in th) + "\n")
    for r in acc.windows:
        ok = {True: c("✓", "32"), False: c("✗", "31"), None: "·"}[r.success]
        w("  %-22s %-8s %-6s %6s %6s %6s %9s %8s %8s %8s %7s" % (
            r.id[:22], r.kind[:8], ok, _f(r.start_c, 1), _f(r.peak_c, 1), _f(r.rise_c, 1), _f(r.exposure, 1),
            _f(r.cycling_isolated, 3), _f(r.cycling_allocated, 3), _f(r.heat_rate_c_s, 3), _f(r.coverage, 2)) +
          "".join(" %7s" % _f(r.above_s.get(k), 0) for k in th) +
          (c("  " + r.reason, "33") if r.reason else "") + "\n")
    w(c("Laws\n", "1"))
    for v in acc.laws:
        mark = {"holds": c("✓", "32"), "fails": c("✗", "31"), "not_applicable": c("–", "2"), "unevaluable": c("?", "33")}[v.status]
        extra = "" if v.left is None else "  (%s vs %s)" % (_f(v.left, 6), _f(v.right, 6))
        w("  %s %s %s%s%s%s\n" % (mark, v.id, v.name, extra, ("  " + v.detail) if v.detail else "",
                                   c("  " + v.status.replace("_", " "), "33") if v.status in ("unevaluable", "not_applicable") else ""))
    w(c("params %s · %s · heatspan %s\n" % (acc.params_hash[:16], acc.policy, acc.version), "2"))


_CSS = """:root{--bg:#0a0c0f;--panel:#12151a;--panel2:#171b21;--line:#262b33;--text:#ecedef;--dim:#8b919b;--red:#ef4b55;
--ok:#3fb950;--amber:#e3a008;--blue:#58a6ff}body.white{--bg:#fff;--panel:#fafafa;--panel2:#f3f4f6;--line:#d0d4da;--text:#111;--dim:#555}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:13px/1.45 Inter,system-ui,sans-serif;padding:28px 32px}
h1{font-size:26px;margin:0 0 4px;text-align:center}.sub{color:var(--dim);font:12px ui-monospace,monospace;text-align:center;margin-bottom:20px}
.box{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-bottom:16px}
h3{margin:0 0 10px;font-size:15px}.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(170px,1fr))}
.k{background:var(--panel2);border:1px solid var(--line);border-radius:10px;padding:10px 12px}.k .l{color:var(--dim);font-size:11px;text-transform:uppercase;letter-spacing:.06em}
.k .v{font:600 20px ui-monospace,monospace;margin-top:4px}.k.hot{border-color:var(--red)}.k.hot .v{color:var(--red)}.k .s{color:var(--dim);font-size:11px}
table{width:100%;border-collapse:collapse;font-size:12px}td,th{padding:5px 7px;border-bottom:1px solid var(--line);text-align:right;font-family:ui-monospace,monospace}
th{color:var(--dim);font-weight:400;font-size:10.5px;text-transform:uppercase}td:first-child,th:first-child,td:nth-child(2),th:nth-child(2){text-align:left}
.ok{color:var(--ok)}.bad{color:var(--red)}.na{color:var(--amber)}.why{color:var(--dim);font-style:italic;font-size:12px;margin-top:6px}
.gate{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:8px}.law{border:1px solid var(--line);border-radius:8px;padding:7px 10px;background:var(--panel2)}
.law.bad{border-color:var(--red)}.law.na{border-color:var(--amber)}.law b{font-family:ui-monospace,monospace;margin-right:6px}
.stack{display:flex;height:22px;border-radius:6px;overflow:hidden;border:1px solid var(--line)}.foot{color:var(--dim);font:10.5px ui-monospace,monospace;margin-top:14px}"""

_KIND_COLOR = {"goal": "#ef4b55", "attempt": "#b5363e", "pause": "#58a6ff", "idle": "#5d636d", "workload": "#c9cdd3",
               "guard_rest": "#e3a008", "other": "#8b919b"}


def _svg(trace: Trace, windows, acc: Account, width=1100, height=260) -> str:
    t, y = trace.t, trace.y
    if len(t) < 2:
        return "<div class='why'>no trace to draw</div>"
    a, b = float(t[0]), float(t[-1])
    base = trace.params.baseline_c
    lo = min(float(y.min()), base if base is not None else float(y.min())) - 2
    hi = max(float(y.max()), max(trace.params.thresholds_c) + 1) + 2
    X = lambda v: 40 + (v - a) / max(b - a, 1e-9) * (width - 50)
    Y = lambda v: 10 + (hi - v) / (hi - lo) * (height - 40)
    parts = ["<svg viewBox='0 0 %d %d' width='100%%' xmlns='http://www.w3.org/2000/svg'>" % (width, height)]
    for w in windows:
        col = _KIND_COLOR.get(w.kind, "#8b919b")
        op = "0.28" if w.kind == "goal" else "0.14"
        if w.kind == "goal" and w.success is False:
            col = "#7d2a2f"
        parts.append("<rect x='%.1f' y='10' width='%.1f' height='%d' fill='%s' opacity='%s'><title>%s · %s</title></rect>" % (
            X(w.start), max(X(w.end) - X(w.start), 0.5), height - 40, col, op, html.escape(w.id), w.kind))
    for th in trace.params.thresholds_c:
        parts.append("<line x1='40' x2='%d' y1='%.1f' y2='%.1f' stroke='#e3a008' stroke-dasharray='4 3' stroke-width='1'/>"
                     "<text x='%d' y='%.1f' fill='#e3a008' font-size='10' text-anchor='end'>%g C</text>" % (
                         width - 10, Y(th), Y(th), width - 12, Y(th) - 3, th))
    if base is not None:
        parts.append("<line x1='40' x2='%d' y1='%.1f' y2='%.1f' stroke='#5d636d' stroke-dasharray='2 3'/>" % (
            width - 10, Y(base), Y(base)))
    for i0, i1 in trace.stretches():
        idx = np.arange(i0, i1 + 1)
        if len(idx) > 4000:
            idx = idx[np.linspace(0, len(idx) - 1, 4000).astype(int)]
        pts = " ".join("%.1f,%.1f" % (X(t[i]), Y(y[i])) for i in idx)
        parts.append("<polyline fill='none' stroke='currentColor' stroke-width='1.2' points='%s'/>" % pts)
    for v in (lo + 2, (lo + hi) / 2, hi - 2):
        parts.append("<text x='34' y='%.1f' fill='#8b919b' font-size='10' text-anchor='end'>%.0f</text>" % (Y(v) + 3, v))
    parts.append("<text x='40' y='%d' fill='#8b919b' font-size='10'>0 s</text><text x='%d' y='%d' fill='#8b919b' "
                 "font-size='10' text-anchor='end'>%.0f s</text>" % (height - 12, width - 10, height - 12, b - a))
    parts.append("</svg>")
    return "".join(parts)


def html_report(acc: Account, trace: Trace, windows, path: str, title: str = "session", theme: str = "dark"):
    e = html.escape
    k = lambda label, v, s="", hot=False: "<div class='k%s'><div class='l'>%s</div><div class='v'>%s</div><div class='s'>%s</div></div>" % (
        " hot" if hot else "", e(label), e(v), e(s))
    short = acc.cycling - acc.cycling_goal_pieces
    pct = (lambda v: "" if acc.cycling <= 0 else "%.0f%% of continuous" % (100 * v / acc.cycling))
    body = []
    body.append("<h1>Where the heat of <em>%s</em> went</h1><div class='sub'>heatspan %s · params %s · %s · every number computed from the trace and windows given</div>" % (
        e(title), acc.version, acc.params_hash[:16], e(acc.policy)))
    body.append("<div class='box'><h3>What this session cost</h3><div class='grid'>%s</div></div>" % "".join([
        k("exposure", _f(acc.exposure) + " eq s", "positive part %s" % _f(acc.exposure_pos), True),
        k("cycling (continuous)", _f(acc.cycling, 3) + " eq cycles", "counted once per stretch", True),
        k("successful goals per hour", _f(acc.goals_per_hour), "%d of %d judged · %d unscored" % (acc.n_success, acc.n_judged, acc.n_unscored)),
        k("exposure per successful goal", _f(acc.tesg_session), "goal windows only %s" % _f(acc.tesg_goals)),
        k("cycling per successful goal", _f(acc.tcsg_session, 3), "goals alone %s · allocated %s" % (_f(acc.tcsg_goals_isolated, 3), _f(acc.tcsg_goals_allocated, 3))),
        k("observed", _f(acc.observed_s, 0) + " s", "of %s s" % _f(acc.duration_s, 0)),
    ] + [k("time above %s C" % t_, _f(v, 0) + " s") for t_, v in acc.above_s.items()]))
    body.append("<div class='box'><h3>Trace and windows</h3>%s<div class='why'>Bands: goals (red; dark red failed), pauses (blue), idle (grey). Dashed: thresholds and baseline.</div></div>" % _svg(trace, windows, acc))
    stack = []
    tot = max(acc.cycling, 1e-12)
    goal_alloc = acc.cycling - sum(acc.residual_by_kind.values())
    for name, v, col in [("goals", goal_alloc, "#ef4b55")] + [(kk, vv, _KIND_COLOR.get(kk, "#8b919b")) for kk, vv in sorted(acc.residual_by_kind.items())]:
        if v > 0:
            stack.append("<span style='width:%.2f%%;background:%s' title='%s %s'></span>" % (100 * v / tot, col, e(name), _f(v, 3)))
    body.append("<div class='box'><h3>Cycling: continuous count and where it was allocated</h3><div class='stack'>%s</div>"
                "<table><tr><th>quantity</th><th></th><th>eq cycles</th><th>share</th></tr>"
                "<tr><td>continuous (session)</td><td></td><td>%s</td><td></td></tr>"
                "<tr><td>counted inside goals alone</td><td></td><td>%s</td><td>%s</td></tr>"
                "<tr><td>shortfall</td><td>reset + outside goals</td><td>%s</td><td>%s</td></tr>"
                "<tr><td>&nbsp;&nbsp;reset (recounting the pieces)</td><td></td><td>%s</td><td>%s</td></tr>"
                "<tr><td>&nbsp;&nbsp;outside goals (counted alone)</td><td></td><td>%s</td><td>%s</td></tr>"
                "%s</table><div class='why'>Allocation rule %s: each temperature level of a swing belongs to the window where the trace first reaches it; shares add up exactly to the continuous count. An accounting rule, not a cause.</div></div>" % (
                    "".join(stack), _f(acc.cycling, 3), _f(acc.cycling_goal_pieces, 3), pct(acc.cycling_goal_pieces),
                    _f(short, 3), pct(short), _f(acc.reset, 3), pct(acc.reset), _f(acc.omitted, 3), pct(acc.omitted),
                    "".join("<tr><td>allocated to %s</td><td></td><td>%s</td><td>%s</td></tr>" % (e(kk), _f(vv, 3), pct(vv)) for kk, vv in sorted(acc.residual_by_kind.items())),
                    e(acc.policy)))
    th = list(acc.above_s)
    rows = "".join("<tr><td>%s</td><td>%s</td><td class='%s'>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>%s<td>%s</td></tr>" % (
        e(r.id), e(r.kind), {True: "ok", False: "bad", None: "na"}[r.success], {True: "success", False: "failure", None: "–"}[r.success],
        _f(r.start_c, 1), _f(r.peak_c, 1), _f(r.rise_c, 1), _f(r.heat_rate_c_s, 3), _f(r.exposure, 1),
        _f(r.cycling_isolated, 3), _f(r.cycling_allocated, 3), _f(r.recovery_fall_c, 1), _f(r.coverage, 2),
        "".join("<td>%s</td>" % _f(r.above_s.get(x), 0) for x in th), e(r.reason)) for r in acc.windows)
    body.append("<div class='box'><h3>Thermal signature of every window</h3><table><tr><th>window</th><th>kind</th><th>outcome</th><th>start C</th><th>peak C</th><th>rise C</th><th>heat rate C/s</th><th>exposure</th><th>cycling alone</th><th>cycling allocated</th><th>recovery fall C</th><th>coverage</th>%s<th>note</th></tr>%s</table></div>" % (
        "".join("<th>s above %s C</th>" % x for x in th), rows))
    laws = "".join("<div class='law %s'><b>%s</b>%s<div class='why'>%s</div></div>" % (
        {True: "", False: "bad", None: "na"}[v.holds], e(v.id), e(v.name),
        e(("%s vs %s " % (_f(v.left, 6), _f(v.right, 6)) if v.left is not None else "") + v.detail + ("" if v.status in ("holds", "fails") else " " + v.status.replace("_", " ")))) for v in acc.laws)
    body.append("<div class='box'><h3>Accounting laws · %s</h3><div class='gate'>%s</div></div>" % ("ALL HOLD" if acc.laws_hold else "FAILED", laws))
    if acc.reasons:
        body.append("<div class='why'>%s</div>" % e(" · ".join("%s: %s" % kv for kv in acc.reasons.items())))
    p = trace.params
    body.append("<div class='foot'>Exposure: Arrhenius weight with Ea %g eV at T0 %.2f K minus the baseline weight at %s C, trapezoid, no integration across gaps over %g s. Cycling: ASTM E1049 rainflow per uninterrupted stretch, half cycles for the residue, weight n (R/%g C)^%g for R &gt;= %g C. Per successful goal: totals divided by successful goals, failed work included. Parameter hash %s.</div>" % (
        p.ea_ev, p.t0_k, "(not given)" if p.baseline_c is None else "%g" % p.baseline_c, p.gap_split_s, p.ref_range_c, p.exponent, p.range_floor_c, acc.params_hash))
    doc = "<!DOCTYPE html><html><head><meta charset='utf-8'><title>%s</title><style>%s</style></head><body class='%s'>%s</body></html>" % (
        e(title), _CSS, "white" if theme == "white" else "", "".join(body))
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(doc)
    return path
