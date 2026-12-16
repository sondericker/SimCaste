"""Extra frequency points around sharp resonances.

A sweep has a fixed number of points per octave (24 = 3 % apart), but a lightly damped box resonance can be
narrower than that: Q = 100 at 700 Hz is 7 Hz wide, a third of the spacing. On the regular grid it shows as a
one-point spike (or dip) whose height depends on where the grid happens to fall. These helpers find such
under-resolved features and suggest a few extra frequencies around each one:

* the 3D FEM solver solves them (a handful of extra solves, capped: pipeline.run);
* the transient solver gets them for free from its resonance continuation (fdtd/engine.run, refine=True).

Detection (any output that shows it):
* the cone load Za of each driver, a complex curve that a resonance bends into a loop (the Kennelly circle): where
  its second divided difference in log f, times the local spacing squared, exceeds CURVE of the largest |Za|
  within three points. For one
  resonance of half-width g that is 2 (spacing / g)^2 at the peak, so it flags resonances with fewer than about four
  points across their half-power band, also when the peak falls between two points and neither shows it;
* the on-axis level: a point more than STEP_DB above or below both neighbours.
Extra points: SIDE per side, evenly in log f between the feature and each neighbour.
"""
from __future__ import annotations

import numpy as np

CURVE = 0.5           # relative curvature of the cone load (see above)
STEP_DB = 3.0         # on-axis level: a point this far above or below both neighbours
SIDE = 3              # extra points between the feature and each neighbour


def sharp_features(freqs, Za=None, H=None, limit: int | None = None) -> list[int]:
    """Indices of under-resolved resonances. Za (nf, nw, nw) cone loads, H (nf, nobs, nsrc) far field (row 0 =
    on-axis); either may be None. limit: keep only the sharpest that many (by how far past the threshold)."""
    f = np.asarray(freqs, float)
    n = len(f)
    hits = {}
    if n < 3:
        return []
    if Za is not None and np.size(Za):
        Za = np.asarray(Za)
        x = np.log(f)
        dx = np.diff(x)
        half = 0.5 * (x[2:] - x[:-2])
        for r in range(Za.shape[1]):
            z = Za[:, r, r]
            slope = np.diff(z) / dx
            curv = np.abs(np.diff(slope) / half) * half ** 2           # second difference over the local spacing
            az = np.abs(z)                                               # scale: the load nearby (a small
            ref = np.maximum([az[max(0, i - 3):i + 4].max() for i in range(1, n - 1)], 1e-30)  # value is no peak)
            score = curv / (CURVE * ref)
            for i in np.nonzero(score > 1)[0]:
                hits[int(i) + 1] = max(hits.get(int(i) + 1, 0.0), float(score[i]))
    if H is not None and np.size(H):
        H = np.asarray(H)
        for j in range(H.shape[2]):
            d = 20 * np.log10(np.abs(H[:, 0, j]) + 1e-30)
            for i in range(1, n - 1):
                lo, hi = d[i] - d[i - 1], d[i] - d[i + 1]
                if (lo > STEP_DB and hi > STEP_DB) or (lo < -STEP_DB and hi < -STEP_DB):
                    hits[i] = max(hits.get(i, 0.0), min(abs(lo), abs(hi)) / STEP_DB)
    keep = sorted(hits, key=lambda i: -hits[i])[:limit] if limit is not None else list(hits)
    return sorted(keep)


def extra_points(freqs, idx, side: int = SIDE, lo: float = 0.0, hi: float = np.inf) -> np.ndarray:
    """New frequencies around the features at idx: `side` per side, evenly in log f towards each neighbour, only
    where lo < f < hi and not already on the grid."""
    f = np.asarray(freqs, float)
    out = []
    for i in idx:
        for nb in (i - 1, i + 1):
            if 0 <= nb < len(f):
                t = np.arange(1, side + 1) / (side + 1)
                out += list(f[i] * (f[nb] / f[i]) ** t)
    out = np.array(sorted(set(np.round(out, 6))), float)
    out = out[(out > lo) & (out < hi)]
    if len(out) and len(f):
        near = np.min(np.abs(np.log(out[:, None] / f[None, :])), axis=1)
        out = out[near > 1e-6]
    return out


def merge(a, b):
    """One SweepResult from two over different frequencies (a's snapshots, timings and probes are kept)."""
    from ..fem.simulation import SweepResult
    f = np.concatenate([np.asarray(a.freqs, float), np.asarray(b.freqs, float)])
    o = np.argsort(f, kind="stable")
    cat = lambda x, y: np.concatenate([x, y])[o]          # noqa: E731
    G = cat(a.G, b.G) if a.G is not None and b.G is not None else a.G
    out = SweepResult(f[o], a.source_labels, a.source_kinds, cat(a.Za, b.Za), cat(a.D, b.D), cat(a.H, b.H), a.obs,
                      a.snap_freqs, a.snap_fields, dict(a.timings), a.mesh_summary, a.probes, G)
    if a.Pt is not None and b.Pt is not None:
        out.Pt = cat(a.Pt, b.Pt)
    return out


def log_weights(f) -> np.ndarray:
    """Weight of each point in a log-frequency average (half the log distance to each neighbour), so averages and
    smoothing stay right where extra points were added."""
    lf = np.log(np.asarray(f, float))
    if len(lf) < 2:
        return np.ones(len(lf))
    e = np.concatenate([[lf[0]], 0.5 * (lf[1:] + lf[:-1]), [lf[-1]]])
    w = np.diff(e)
    return np.maximum(w, 1e-12)
