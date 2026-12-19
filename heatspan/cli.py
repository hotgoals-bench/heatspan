"""Command line: report, compare, validate, params."""
import argparse
import json
import sys

from . import __version__
from .account import account
from .decide import classify_pause, pause_margin, success_margin
from .io import InputError, read_temps, read_windows, validate_bundle
from .params import DEFAULT, METHODS
from .report import console, html_report


def _params(a):
    p = DEFAULT
    kw = {}
    if a.baseline_c is not None:
        kw["baseline_c"] = a.baseline_c
    if a.ea_ev is not None:
        kw["ea_ev"] = a.ea_ev
    if a.thresholds:
        kw["thresholds_c"] = tuple(float(x) for x in a.thresholds.split(","))
    if a.policy:
        kw["alloc_policy"] = a.policy
    return p.with_(**kw) if kw else p


def _load(a, temps, windows):
    p = _params(a)
    tr = read_temps(temps, p)
    ws = read_windows(windows)
    sess = None
    if getattr(a, "session_start", None) is not None and getattr(a, "session_end", None) is not None:
        sess = (a.session_start, a.session_end)
    return tr, ws, account(tr, ws, session=sess)


def _common(sp):
    sp.add_argument("--baseline-c", type=float, help="baseline temperature for exposure in C (required for exposure; "
                    "without it exposure is reported missing and cycling is still computed)")
    sp.add_argument("--session-start", type=float, help="session start (s) for throughput; default first sample")
    sp.add_argument("--session-end", type=float, help="session end (s) for throughput; default last sample")
    sp.add_argument("--ea-ev", type=float, help="activation energy in eV (default %g)" % DEFAULT.ea_ev)
    sp.add_argument("--thresholds", help="comma separated thresholds in C (default 85,92)")
    sp.add_argument("--policy", choices=["level", "duration", "peak", "completion"], help="allocation rule")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="heatspan", description="Thermal accounting for windows of work.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("report", help="account of one session from temps.csv and windows.csv")
    r.add_argument("--temps", required=True)
    r.add_argument("--windows", required=True)
    r.add_argument("--title", default="session")
    r.add_argument("--html")
    r.add_argument("--json")
    r.add_argument("--theme", choices=["dark", "white"], default="dark")
    r.add_argument("--no-color", action="store_true")
    _common(r)
    c = sub.add_parser("compare", help="compare two sessions (for example two pause policies) per successful goal")
    c.add_argument("--a", nargs=2, metavar=("TEMPS", "WINDOWS"), required=True)
    c.add_argument("--b", nargs=2, metavar=("TEMPS", "WINDOWS"), required=True)
    _common(c)
    v = sub.add_parser("validate", help="check a bundle: hashes, parameters, replay")
    v.add_argument("--bundle", required=True)
    sub.add_parser("params", help="print method ids and default parameters")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "params":
            print(json.dumps({"methods": METHODS, "defaults": json.loads(DEFAULT.canonical()), "hash": DEFAULT.hash}, indent=1))
            return 0
        if a.cmd == "validate":
            rep = validate_bundle(a.bundle)
            print(json.dumps(rep, indent=1))
            return 0 if rep["ok"] else 1
        if a.cmd == "report":
            tr, ws, acc = _load(a, a.temps, a.windows)
            console(acc, a.title, color=False if a.no_color else None)
            if a.html:
                print("html: " + html_report(acc, tr, ws, a.html, a.title, a.theme))
            if a.json:
                with open(a.json, "w") as fh:
                    json.dump(acc.to_dict(), fh, indent=1, default=float)
                print("json: " + a.json)
            return 0 if acc.laws_hold else 2
        if a.cmd == "compare":
            _, _, A = _load(a, *a.a)
            _, _, B = _load(a, *a.b)
            for name, acc in (("A", A), ("B", B)):
                print("%s: %d successes · %.2f per hour · exposure per success %s · cycling per success %s" % (
                    name, acc.n_success, acc.goals_per_hour or 0, acc.tesg_session, acc.tcsg_session))
            if not (A.goals_per_hour and B.goals_per_hour):
                print("comparison undefined: a session has no successful goals")
                return 1
            hours = lambda acc: acc.duration_s / 3600.0
            ex = pause_margin(A.exposure / hours(A), A.goals_per_hour, B.exposure / hours(B), B.goals_per_hour)
            cy = pause_margin(A.cycling / hours(A), A.goals_per_hour, B.cycling / hours(B), B.goals_per_hour)
            print("B versus A per successful goal: %s" % classify_pause(ex, cy))
            print("  exposure margin %.4g (B break even hourly exposure %.4g, observed %.4g)" % (ex.margin, ex.break_even_rate_2, B.exposure / hours(B)))
            print("  cycling margin  %.4g (B break even hourly cycling %.4g, observed %.4g)" % (cy.margin, cy.break_even_rate_2, B.cycling / hours(B)))
            print("  retained throughput q = %.3f, retained exposure rate %.3f, retained cycling rate %.3f" % (ex.q, ex.b, cy.b))
            if A.success_rate and B.success_rate:
                n = lambda acc: max(acc.n_judged, 1)
                sm = success_margin(B.cycling_goals_isolated / n(B), B.success_rate, A.cycling_goals_isolated / n(A), A.success_rate)
                print("  correctness test (goal windows): margin %.4g, B break even success rate %s" % (sm.margin, sm.break_even_success_a))
            return 0
    except InputError as e:
        print("input error: %s" % e, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
