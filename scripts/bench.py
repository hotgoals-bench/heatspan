"""Compute benchmark: 4 h session at 1 s with 7 zones; 500 sessions of 30 min; nested stress case."""
import time, tracemalloc, platform, statistics
import numpy as np
import heatspan as hs
from heatspan.params import REFERENCE

def timeit(fn, reps=7):
    ts = []
    for _ in range(reps):
        t0 = time.perf_counter(); fn(); ts.append(time.perf_counter() - t0)
    ts.sort()
    return statistics.median(ts), ts[int(0.95 * (len(ts) - 1))]

rng = np.random.default_rng(1)
n = 4 * 3600
t = np.arange(n, dtype=float)
base = 60 + 15 * np.sin(t / 300) + np.cumsum(rng.normal(0, 0.3, n)) * 0.05
long_t = np.repeat(t, 7) + np.tile(np.linspace(0, 0.9, 7), n)
long_y = np.repeat(base, 7) + rng.normal(0, 1.0, 7 * n)
long_z = np.tile(np.arange(7), n)
ws = []
k = 0
while k < n - 200:
    L = int(rng.integers(30, 300)); ws.append(hs.Window("g%d" % k, k, k + L, success=bool(rng.random() < .8))); k += L
    P = int(rng.integers(0, 120))
    if P:
        ws.append(hs.Window("p%d" % k, k, k + P, kind="pause")); k += P

build = lambda: hs.from_zones(long_t, long_y, long_z, REFERENCE, origin="none")
tr = build()
acc = lambda: hs.account(tr, ws)
print("platform", platform.machine(), platform.python_version(), "numpy", np.__version__)
print("4 h, 7 zones: build trace median %.3f s p95 %.3f s" % timeit(build, 5))
print("4 h, %d windows: account median %.3f s p95 %.3f s" % ((len(ws),) + timeit(acc, 5)))
tracemalloc.start(); acc(); print("peak memory account %.1f MB" % (tracemalloc.get_traced_memory()[1] / 1e6)); tracemalloc.stop()

sessions = []
for s in range(500):
    m = 1800; tt = np.arange(m, dtype=float); yy = 60 + 15 * np.sin(tt / (60 + s % 50)) + rng.normal(0, .5, m)
    w = [hs.Window("g%d" % i, i * 120, i * 120 + 90, success=True) for i in range(15)]
    sessions.append((hs.from_arrays(tt, yy, REFERENCE, origin="none"), w))
t0 = time.perf_counter()
for trs, w in sessions:
    hs.account(trs, w)
print("500 sessions x 30 min: %.1f s total" % (time.perf_counter() - t0))

m = 3600; tt = np.arange(m, dtype=float); yy = 60 + 20 * np.sin(tt / 40)
nest = []
for g in range(20):
    a = g * 180; nest.append(hs.Window("G%d" % g, a, a + 170, success=True))
    for at in range(3):
        b = a + at * 55; nest.append(hs.Window("A%d_%d" % (g, at), b, b + 50, kind="attempt", parent="G%d" % g))
        for c in range(4):
            nest.append(hs.Window("C%d_%d_%d" % (g, at, c), b + c * 12, b + c * 12 + 10, kind="call", parent="A%d_%d" % (g, at)))
trn = hs.from_arrays(tt, yy, REFERENCE, origin="none")
for v in (["goal"], ["attempt"], ["call"]):
    print("nested %d windows, view %s: median %.3f s" % ((len(nest), v[0]) + (timeit(lambda: hs.account(trn, nest, view=v), 3)[0],)))
