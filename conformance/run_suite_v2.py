"""Check the Python reference implementation against suite_v2.json (release 1.2.1 rules and the goal signature)."""
import json, os, sys
import heatspan as hs

S = json.load(open(os.path.join(os.path.dirname(__file__), "suite_v2.json")))
RT, AT = S["tolerance_default"]["relative"], 1e-9
fails = []


def close(a, b):
    if b is None:
        return a is None
    return a is not None and abs(a - b) <= max(AT, RT * max(abs(a), abs(b)))


def params(p):
    return hs.DEFAULT.with_(grid_s=p["grid_s"], gap_split_s=p["gap_s"], baseline_c=p["baseline_c"], recovery_s=p["recovery_s"],
                            ref_range_c=p["R0_c"], exponent=p["m"], range_floor_c=p["range_floor_c"],
                            trace_stamp=p["trace_stamp"], coverage_rule=p["coverage_rule"], start_rule=p["start_rule"])


for c in S["zone_cases"]:
    tr = hs.from_zones(c["raw"]["t"], c["raw"]["y"], c["raw"]["zone"], params(c["params"]), origin="none")
    if list(tr.t) != c["expect"]["t"] or list(tr.y) != c["expect"]["y"]:
        fails.append("%s: got t %s y %s expected %s" % (c["id"], list(tr.t), list(tr.y), c["expect"]))

for c in S["signature_cases"]:
    tr = hs.from_arrays(c["trace"]["t"], c["trace"]["y"], params(c["params"]), origin="none")
    wid, a, b = c["window"]
    g = hs.goal_signature(tr, [hs.Window(wid, a, b)]).by_id(wid)
    for k, v in c["expect"].items():
        if not close(getattr(g, k), v):
            fails.append("%s %s: got %r expected %r" % (c["id"], k, getattr(g, k), v))

print("conformance suite v2: %d cases, %d failures" % (len(S["zone_cases"]) + len(S["signature_cases"]), len(fails)))
for f in fails:
    print("  " + f)
sys.exit(1 if fails else 0)
