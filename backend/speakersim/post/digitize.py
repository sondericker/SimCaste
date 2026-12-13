"""Digitise a datasheet graph: turn a picture of a frequency-response or impedance curve into a reference record
(post/reference.py) for overlay and calibration. Nothing is measured; the picture is the user's (a screenshot or
scan of a datasheet).

  calibration  two known values on each axis, picked as pixel positions; frequency on a log axis, the level (dB or
               ohms) on a linear or log axis. The axes are taken as aligned with the picture (a straight scan or
               screenshot); a picture rotated by a degree moves values by about the rotation x the distance from
               the reference point, so straighten scans first.
  trace        follow one curve from a clicked point, column by column in both directions: in each column the runs
               of pixels close to the clicked colour, the run nearest the curve's last height is taken. Runs taller
               than a quarter of the plot (vertical grid lines and frames in the curve's colour) are stepped over;
               the trace stops after a gap of more than max_gap columns (the end of the curve or the plot frame).
  points       hand-picked points can be added to (or used instead of) the trace.
  record       points sorted by frequency, resampled on a 1/48-octave log grid (median of the points in each
               bin), as an "spl" or "z" reference record.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass
class Axis:
    """Two reference positions (pixels along the axis) and their values."""
    p1: float
    v1: float
    p2: float
    v2: float
    log: bool = False

    def check(self):
        if abs(self.p2 - self.p1) < 2:
            raise ValueError("pick two reference points further apart")
        if self.v1 == self.v2:
            raise ValueError("the two reference values must differ")
        if self.log and (self.v1 <= 0 or self.v2 <= 0):
            raise ValueError("a log axis needs values above zero")

    def value(self, p):
        t = (np.asarray(p, float) - self.p1) / (self.p2 - self.p1)
        if self.log:
            return self.v1 * (self.v2 / self.v1) ** t
        return self.v1 + t * (self.v2 - self.v1)

    def pixel(self, v):
        v = np.asarray(v, float)
        t = np.log(v / self.v1) / np.log(self.v2 / self.v1) if self.log else (v - self.v1) / (self.v2 - self.v1)
        return self.p1 + t * (self.p2 - self.p1)


def load_image(path: str | Path) -> np.ndarray:
    """(H, W, 3) uint8 RGB of a picture file (PNG, JPEG, BMP, GIF, TIFF...)."""
    from PIL import Image
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"), dtype=np.uint8).copy()


def colour_mask(rgb: np.ndarray, colour, tol: float) -> np.ndarray:
    """Pixels within tol (RGB distance) of colour."""
    d = rgb.astype(np.int32) - np.asarray(colour, np.int32)[None, None, :]
    return (d * d).sum(axis=2) <= tol * tol


def _runs(col: np.ndarray):
    """(start, end) inclusive index pairs of the True runs in a 1D mask."""
    if not col.any():
        return []
    x = np.diff(np.r_[0, col.astype(np.int8), 0])
    starts = np.flatnonzero(x == 1)
    ends = np.flatnonzero(x == -1) - 1
    return list(zip(starts, ends))


def seed_colour(rgb: np.ndarray, x: int, y: int, r: int = 3):
    """The curve's colour near a click: the pixel nearest the click that stands out from the background (the
    median of the picture) about as much as the most distinct pixel around it, so a click a pixel beside a thin
    line still finds it and a grid line crossing nearby doesn't win."""
    h, w, _ = rgb.shape
    x0, x1, y0, y1 = max(0, x - r), min(w, x + r + 1), max(0, y - r), min(h, y + r + 1)
    patch = rgb[y0:y1, x0:x1].reshape(-1, 3).astype(float)
    bg = np.median(rgb.reshape(-1, 3)[:: max(1, rgb.shape[0] * rgb.shape[1] // 20000)], axis=0)
    d = np.sqrt(((patch - bg) ** 2).sum(axis=1))
    px = np.arange(len(patch)) % (x1 - x0) + x0
    py = np.arange(len(patch)) // (x1 - x0) + y0
    near = (px - x) ** 2 + (py - y) ** 2
    cand = np.flatnonzero(d >= 0.5 * d.max())
    # not a pixel of a grid line: one whose colour runs on straight for 40 px either way along a row or column
    def on_line(k):
        c = rgb[py[k], px[k]].astype(int)
        row = colour_mask(rgb[py[k]:py[k] + 1, max(0, px[k] - 40):px[k] + 41], c, 40.0)[0]
        col = colour_mask(rgb[max(0, py[k] - 40):py[k] + 41, px[k]:px[k] + 1], c, 40.0)[:, 0]
        return row.mean() > 0.9 or col.mean() > 0.9
    free = [k for k in cand if not on_line(k)]
    cand = np.array(free) if free else cand
    k = int(cand[np.argmin(near[cand])])
    return patch[k].astype(int), (int(px[k]), int(py[k]))


def trace(rgb: np.ndarray, x: int, y: int, tol: float = 60.0, max_gap: int = 12, max_jump: float | None = None,
          x_range=None):
    """Pixel points (n, 2) [x, y] of the curve through (x, y), left and right of it. x_range: (lo, hi) pixel
    columns to stay within (the plot area), optional."""
    h, w, _ = rgb.shape
    colour, (sx, sy) = seed_colour(rgb, int(round(x)), int(round(y)))
    mask = colour_mask(rgb, colour, tol)
    tall = 0.25 * h
    jump = max_jump if max_jump is not None else 0.15 * h
    lo, hi = (0, w - 1) if x_range is None else (max(0, int(x_range[0])), min(w - 1, int(x_range[1])))
    # rows with a long horizontal stretch in the curve's colour: grid lines and frames (weak: they only bridge
    # between points of the curve, a trace never ends on one)
    longest = np.array([max((b - a + 1 for a, b in _runs(mask[r, lo:hi + 1])), default=0) for r in range(h)])
    line_row = longest > 0.3 * (hi - lo + 1)
    pts = {}

    def walk(step):
        yc, gap = float(sy), 0
        hist = []                                   # recent (column, height) of the curve: its slope
        pending = []                                # weak points waiting for the curve to show up again
        c = sx
        while lo <= c <= hi:
            pred = yc
            if len(hist) >= 2:
                (c0, y0), (c1, y1) = hist[0], hist[-1]
                slope = np.clip((y1 - y0) / (c1 - c0), -3.0, 3.0)
                pred = y1 + slope * (c - c1)
            best = None
            for a, b in _runs(mask[:, c]):
                if b - a + 1 > tall:
                    continue                        # a vertical line: step over it
                weak = bool(line_row[a:b + 1].all())
                d = 0.0 if a <= pred <= b else min(abs(a - pred), abs(b - pred))
                if d <= jump and (best is None or (weak, d) < (best[0], best[1])):
                    best = (weak, d, a, b)
            if best is None or (best[0] and len(pending) > max(4 * max_gap, 0.1 * w)):
                gap += 1
                if gap > max_gap:
                    break
            else:
                weak, _, a, b = best
                y = 0.5 * (a + b)                   # a steep stretch: the curve crosses the whole run
                if weak:
                    pending.append((c, y))
                else:
                    gap = 0
                    for cc, yy in pending:
                        pts[cc] = yy
                    pending.clear()
                    pts[c] = y
                    hist = (hist + [(c, y)])[-6:]
                yc = y
            c += step

    walk(1)
    walk(-1)
    if not pts:
        return np.zeros((0, 2))
    xs = np.array(sorted(pts))
    return np.c_[xs, [pts[c] for c in xs]].astype(float)


def to_values(xaxis: Axis, yaxis: Axis, pts) -> tuple[np.ndarray, np.ndarray]:
    pts = np.asarray(pts, float).reshape(-1, 2)
    return xaxis.value(pts[:, 0]), yaxis.value(pts[:, 1])


def resample(f, v, per_octave: int = 48):
    """Sorted, on a log grid: the median of the points in each 1/per_octave-octave bin (empty bins dropped)."""
    f = np.asarray(f, float)
    v = np.asarray(v, float)
    ok = np.isfinite(f) & np.isfinite(v) & (f > 0)
    f, v = f[ok], v[ok]
    if len(f) < 2:
        raise ValueError("not enough points on the curve")
    o = np.argsort(f)
    f, v = f[o], v[o]
    b = np.floor(np.log2(f / f[0]) * per_octave).astype(int)
    fo, vo = [], []
    for k in np.unique(b):
        s = b == k
        fo.append(float(np.exp(np.mean(np.log(f[s])))))
        vo.append(float(np.median(v[s])))
    return np.array(fo), np.array(vo)


def to_record(xaxis: Axis, yaxis: Axis, pts, kind: str, name: str, source: str = "") -> dict:
    from .reference import KINDS, thin
    if kind not in KINDS:
        raise ValueError(f"unknown reference kind {kind!r}")
    xaxis.check()
    yaxis.check()
    f, v = resample(*to_values(xaxis, yaxis, pts))
    if len(f) < 3:
        raise ValueError("the curve needs at least three points")
    f, v, _ = thin(f, v, None)
    return {"name": name or "Datasheet", "kind": kind, "f": [float(x) for x in f], "mag": [float(x) for x in v],
            "phase": None, "offset_db": 0.0, "source": source}
