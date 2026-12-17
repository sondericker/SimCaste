"""Fine-mesh check of the mirrored mesh on the ported sub: PPO=6 PYTHONPATH=backend python .../symref_ported.py [fineness].
Each comparison prints as soon as its fine mesh is solved (the whole, unsplit one last: it is the slow one)."""
import os, sys, time, numpy as np
K = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
sys.argv = ["x", "ported_sub", "1"]
exec(open("docs/wip/a1-scripts/symref.py").read().split("ref=go(")[0])
R = {}
def solve(env, k):
    t = time.time(); R[env, k] = go(env, k); print(f"   {time.time() - t:.0f} s", flush=True)
def cmp(a, b, t):
    x, y = R[a], R[b]; f = np.intersect1d(x.freqs, y.freqs)
    ix, iy = np.searchsorted(x.freqs, f), np.searchsorted(y.freqs, f)
    d = np.abs(db(x.H[ix, 0, 0]) - db(y.H[iy, 0, 0])); z = np.abs(x.Za[ix, 0, 0] / y.Za[iy, 0, 0] - 1)
    print(f"## {t}: on-axis max {d.max():.3f} dB at {f[d.argmax()]:.0f} Hz, median {np.median(d):.3f}; "
          f"Za max {z.max():.4f} median {np.median(z):.4f} ({len(f)} frequencies)", flush=True)
solve("on", 1.0); solve("off", 1.0)
cmp(("on", 1.0), ("off", 1.0), "default mirrored vs default ordinary")
for e in ("on", "off"):
    solve(e, K)
    for d in ("on", "off"):
        cmp((d, 1.0), (e, K), f"default {'mirrored' if d == 'on' else 'ordinary'} vs fine {'mirrored' if e == 'on' else 'ordinary'}")
cmp(("on", K), ("off", K), "the two fine meshes")
sys.stdout.flush(); os._exit(0)
