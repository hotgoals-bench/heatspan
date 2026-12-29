"""Plain inputs (CSV) and the portable bundle.

temps.csv    time_s,temp_c[,zone][,valid]       one or more zones; the hottest valid zone per grid cell is used
windows.csv  id,start_s,end_s,kind[,success][,parent_id][,priority]
success: 1/0/true/false/yes/no, empty means unscored.

Bundle (format 1): a directory with manifest.json (hashes of every file, parameters, library version), temps.csv,
windows.csv per session under sessions/<id>/, and optional results.json for replay checks.
"""
import csv
import hashlib
import json
import os
from typing import Dict, List, Optional, Tuple

import numpy as np

from . import __version__
from .params import DEFAULT, METHODS, Params
from .trace import Trace, from_arrays, from_zones
from .windows import Window

BUNDLE_FORMAT = 1
_TRUE = {"1", "true", "yes", "y", "t", "pass", "success"}
_FALSE = {"0", "false", "no", "n", "f", "fail", "failure"}


class InputError(ValueError):
    pass


def _rows(path) -> Tuple[List[str], List[Dict[str, str]]]:
    with open(path, newline="") as fh:
        r = csv.DictReader(fh)
        if not r.fieldnames:
            raise InputError("%s has no header row" % path)
        cols = [c.strip() for c in r.fieldnames]
        rows = [{k.strip(): (v or "").strip() for k, v in row.items() if k} for row in r]
    return cols, rows


def read_temps(path, params: Params = DEFAULT, origin: str = "none") -> Trace:
    cols, rows = _rows(path)
    for need in ("time_s", "temp_c"):
        if need not in cols:
            raise InputError("%s: column %r missing (found %s)" % (path, need, ", ".join(cols)))
    try:
        t = np.array([float(r["time_s"]) for r in rows])
        y = np.array([float(r["temp_c"]) if r["temp_c"] != "" else np.nan for r in rows])
    except ValueError as e:
        raise InputError("%s: non numeric value (%s)" % (path, e))
    valid = None
    if "valid" in cols:
        valid = np.array([r["valid"].lower() not in _FALSE for r in rows])
    if "zone" in cols:
        z = np.array([r["zone"] for r in rows])
        return from_zones(t, y, z, params, valid, origin="first" if origin == "first" else "none")
    return from_arrays(t, y, params, valid, origin=origin)


def _bool(v: str, path: str, line: int) -> Optional[bool]:
    v = v.lower()
    if v == "":
        return None
    if v in _TRUE:
        return True
    if v in _FALSE:
        return False
    raise InputError("%s line %d: success value %r not understood" % (path, line, v))


def read_windows(path) -> List[Window]:
    cols, rows = _rows(path)
    for need in ("id", "start_s", "end_s"):
        if need not in cols:
            raise InputError("%s: column %r missing (found %s)" % (path, need, ", ".join(cols)))
    out = []
    for i, r in enumerate(rows, start=2):
        try:
            out.append(Window(
                id=r["id"], start=float(r["start_s"]), end=float(r["end_s"]),
                kind=r.get("kind") or "goal",
                success=_bool(r.get("success", ""), path, i),
                parent=r.get("parent_id") or None,
                priority=int(r["priority"]) if r.get("priority") else None))
        except ValueError as e:
            raise InputError("%s line %d: %s" % (path, i, e))
    return out


def write_temps(path, trace: Trace):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["time_s", "temp_c"])
        for a, b in zip(trace.t, trace.y):   # trace time base, same as the windows
            w.writerow([repr(float(a)), repr(float(b))])


def write_windows(path, windows: List[Window]):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "start_s", "end_s", "kind", "success", "parent_id", "priority"])
        for x in windows:
            w.writerow([x.id, repr(float(x.start)), repr(float(x.end)), x.kind,
                        "" if x.success is None else int(x.success), x.parent or "",
                        "" if x.priority is None else x.priority])


def _sha(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def write_bundle(directory, sessions: Dict[str, Tuple[Trace, List[Window]]], params: Params = DEFAULT,
                 meta: Optional[Dict] = None, results: Optional[Dict] = None):
    """sessions: id -> (trace, windows). Results (optional): id -> account dict, kept for replay."""
    os.makedirs(directory, exist_ok=True)
    files = {}
    for sid, (tr, ws) in sessions.items():
        d = os.path.join(directory, "sessions", str(sid))
        os.makedirs(d, exist_ok=True)
        write_temps(os.path.join(d, "temps.csv"), tr)
        write_windows(os.path.join(d, "windows.csv"), ws)
        for f in ("temps.csv", "windows.csv"):
            rel = os.path.join("sessions", str(sid), f)
            files[rel] = _sha(os.path.join(directory, rel))
    if results is not None:
        rp = os.path.join(directory, "results.json")
        with open(rp, "w") as fh:
            json.dump(results, fh, indent=1, sort_keys=True, default=float)
        files["results.json"] = _sha(rp)
    import platform
    norm = hashlib.sha256()
    for rel in sorted(files):
        if rel.startswith("sessions/"):
            norm.update(rel.encode()); norm.update(files[rel].encode())
    man = {"format": BUNDLE_FORMAT, "library": "heatspan", "library_version": __version__,
           "inputs_hash": norm.hexdigest(),
           "environment": {"python": platform.python_version(), "numpy": np.__version__, "machine": platform.machine()},
           "params": json.loads(params.canonical()), "params_hash": params.hash, "methods": params.methods,
           "sessions": sorted(str(s) for s in sessions), "files": files, "meta": meta or {}}
    with open(os.path.join(directory, "manifest.json"), "w") as fh:
        json.dump(man, fh, indent=1, sort_keys=True)
    return man


def params_from_manifest(man: Dict) -> Params:
    d = dict(man["params"])
    d.pop("methods", None)
    d["thresholds_c"] = tuple(d["thresholds_c"])
    return Params(**d)


def read_bundle(directory):
    with open(os.path.join(directory, "manifest.json")) as fh:
        man = json.load(fh)
    if man.get("format") != BUNDLE_FORMAT:
        raise InputError("bundle format %r not supported (expected %d)" % (man.get("format"), BUNDLE_FORMAT))
    p = params_from_manifest(man)
    sessions = {}
    for sid in man["sessions"]:
        d = os.path.join(directory, "sessions", sid)
        sessions[sid] = (read_temps(os.path.join(d, "temps.csv"), p), read_windows(os.path.join(d, "windows.csv")))
    results = None
    rp = os.path.join(directory, "results.json")
    if os.path.exists(rp):
        with open(rp) as fh:
            results = json.load(fh)
    return man, p, sessions, results


def validate_bundle(directory, rel_tol: float = 1e-9) -> Dict:
    """Check hashes, parameters and, when reference results are present, replay every session."""
    from .account import account
    report = {"ok": True, "problems": [], "replayed": 0}
    try:
        man, p, sessions, results = read_bundle(directory)
    except (OSError, InputError, KeyError, ValueError) as e:
        return {"ok": False, "problems": ["cannot read bundle: %s" % e], "replayed": 0}
    for rel, h in man["files"].items():
        path = os.path.join(directory, rel)
        if not os.path.exists(path):
            report["problems"].append("missing file %s" % rel)
        elif _sha(path) != h:
            report["problems"].append("hash mismatch %s" % rel)
    if p.hash != man["params_hash"]:
        report["problems"].append("parameter hash does not match the parameters")
    if results:
        keys = ("exposure", "cycling", "cycling_pieces", "cycling_goal_pieces", "tesg_session", "tcsg_session",
                "goals_per_hour")
        for sid, (tr, ws) in sessions.items():
            ref = results.get(sid)
            if ref is None:
                continue
            got = account(tr, ws, session=tuple(ref["session"]) if ref.get("session") else None).to_dict()
            report["replayed"] += 1
            for k in keys:
                a, b = got.get(k), ref.get(k)
                if a is None and b is None:
                    continue
                if a is None or b is None or abs(a - b) > rel_tol * max(abs(a), abs(b), 1.0):
                    report["problems"].append("session %s: %s replay %r != reference %r" % (sid, k, a, b))
    report["ok"] = not report["problems"]
    return report
