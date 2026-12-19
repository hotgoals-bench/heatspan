"""Check the Python reference implementation against suite_v1.json. Other implementations write their own runner."""
import json, os, sys
import numpy as np
import heatspan as hs
from heatspan.account import pool_totals
from heatspan import decide

S = json.load(open(os.path.join(os.path.dirname(__file__), "suite_v1.json")))
RT, AT = S["tolerance_default"]["relative"], 1e-9
fails = []

def close(a, b):
    if b is None:
        return a is None
    return a is not None and abs(a - b) <= max(AT, RT * max(abs(a), abs(b)))

def check(cid, key, got, exp):
    if not close(got, exp):
        fails.append("%s %s: got %r expected %r" % (cid, key, got, exp))

for c in S["trace_cases"]:
    p = c["params"]
    prm = hs.DEFAULT.with_(ref_range_c=p["R0_c"], exponent=p["m"], range_floor_c=p["range_floor_c"], gap_split_s=p["gap_s"],
                           ea_ev=p["ea_ev"], t0_k=p["t0_k"], baseline_c=p["baseline_c"])
    tr = hs.from_arrays(c["trace"]["t"], c["trace"]["y"], prm, origin="none")
    ws = [hs.Window(i, a, b, kind=k) for i, a, b, k in c["windows"]]
    kinds = sorted({w.kind for w in ws})
    acc = hs.account(tr, ws, view=kinds)
    e = c["expect"]
    if "continuous" in e: check(c["id"], "continuous", acc.cycling, e["continuous"])
    if "independent_all" in e: check(c["id"], "independent_all", acc.cycling_pieces, e["independent_all"])
    if "independent_goals" in e: check(c["id"], "independent_goals", acc.cycling_goal_pieces, e["independent_goals"])
    if "reset" in e: check(c["id"], "reset", acc.reset, e["reset"])
    if "omitted" in e: check(c["id"], "omitted", acc.omitted, e["omitted"])
    for k, v in e.get("allocated", {}).items(): check(c["id"], "allocated " + k, acc.window(k).cycling_allocated, v)
    if "residual" in e: check(c["id"], "residual", acc.residual_by_kind.get("unlabelled", 0.0), e["residual"])
    if "residual_goals_excluded" in e: check(c["id"], "residual_goals_excluded", acc.residual, e["residual_goals_excluded"])
    if "stretches" in e: check(c["id"], "stretches", len(tr.stretches()), e["stretches"])
    if "observed_s" in e: check(c["id"], "observed_s", tr.observed_s, e["observed_s"])
    if "exposure" in e: check(c["id"], "exposure", acc.exposure, e["exposure"])
    if "exposure_positive" in e: check(c["id"], "exposure_positive", acc.exposure_pos, e["exposure_positive"])
    for k, v in e.get("above_s", {}).items(): check(c["id"], "above " + k, acc.windows[0].above_s[k], v)
    for k, v in e.get("first_crossing", {}).items():
        got = acc.windows[0].first_cross[k]
        if got["status"] != v["status"]: fails.append("%s crossing %s status %s != %s" % (c["id"], k, got["status"], v["status"]))
        if "time_s" in v: check(c["id"], "crossing " + k, got["time_s"], v["time_s"])
    if "owned_s_total" in e: check(c["id"], "owned_s_total", sum(w.owned_s for w in acc.windows), e["owned_s_total"])

for c in S["aggregate_cases"]:
    e = c["expect"]
    if c["id"] == "pool_zero_success":
        rows = [dict(duration_s=s["duration_s"], judged=s["judged"], successes=s["successes"], exposure_eq_s=s["exposure"],
                     cycling_eq_cycles=s["cycling"]) for s in c["sessions"]]
        o = pool_totals(rows)
        check(c["id"], "session_0_tesg", o["per_session"][0]["tesg"], e["session_0_tesg"])
        check(c["id"], "pooled_tesg", o["tesg"], e["pooled_tesg"]); check(c["id"], "pooled_tcsg", o["tcsg"], e["pooled_tcsg"])
        check(c["id"], "successes_per_hour", o["successes_per_hour"], e["successes_per_hour"]); check(c["id"], "success_rate", o["success_rate"], e["success_rate"])
    elif c["id"] == "correctness_break_even":
        i = c["inputs"]; m = decide.success_margin(i["c_a"], i["s_a"], i["c_b"], i["s_b"])
        check(c["id"], "per_success_a", m.per_success_a, e["per_success_a"]); check(c["id"], "per_success_b", m.per_success_b, e["per_success_b"])
        check(c["id"], "break_even_s_a", m.break_even_success_a, e["break_even_s_a"]); check(c["id"], "margin", m.margin, e["margin"])
    elif c["id"] == "pause_margin":
        i = c["inputs"]; m = decide.pause_margin(i["r1"], i["q1"], i["r2"], i["q2"])
        check(c["id"], "per_success_1", m.per_success_1, e["per_success_1"]); check(c["id"], "per_success_2", m.per_success_2, e["per_success_2"])
        check(c["id"], "margin", m.margin, e["margin"]); check(c["id"], "q", m.q, e["q"]); check(c["id"], "b", m.b, e["b"])

n = len(S["trace_cases"]) + len(S["aggregate_cases"])
print("conformance suite v1: %d cases, %d failures" % (n, len(fails)))
for f in fails: print("  " + f)
sys.exit(1 if fails else 0)
