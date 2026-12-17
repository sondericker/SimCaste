"""Reference curves: measured (or datasheet) responses loaded from FRD / ZMA text files, kept in the project and
drawn over the simulated SPL and impedance for comparison and calibration. Nothing is captured here; the files come
from the user's own measurement software or from a digitized datasheet graph.

File format (the common one written by REW, ARTA, VituixCAD, XSim, Dayton/SEAS/Purifi downloads...): one point per
line, "frequency  magnitude  [phase in degrees]", separated by spaces, tabs, commas or semicolons. Lines that don't
start with a number (headers, "*" / "#" / ";" / "'" comments) are skipped. FRD magnitude is dB SPL, ZMA is ohms.

A record (stored in Project.references, JSON):
    {"name": str, "kind": "spl" | "z", "f": [Hz], "mag": [dB or ohm], "phase": [deg] | None, "offset_db": float,
     "source": file name}
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

KINDS = ("spl", "z")
MAX_POINTS = 2000                     # files with more points are thinned (log-spaced) before they go in the project
_SPLIT = re.compile(r"[\s,;]+")


def parse(text: str):
    """(f, mag, phase | None) from FRD / ZMA text, sorted by frequency, duplicates and f <= 0 dropped."""
    rows = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s[0] in "*#;'\"!/":
            continue
        parts = [p for p in _SPLIT.split(s) if p]
        try:
            vals = [float(p) for p in parts[:3]]
        except ValueError:
            continue                  # a header line
        if len(vals) >= 2 and vals[0] > 0 and np.all(np.isfinite(vals)):
            rows.append(vals if len(vals) == 3 else vals[:2] + [np.nan])
    if len(rows) < 3:
        raise ValueError("no frequency / magnitude data found (expected lines of 'Hz  value  [phase]')")
    a = np.array(rows, float)
    a = a[np.argsort(a[:, 0], kind="stable")]
    keep = np.concatenate([[True], np.diff(a[:, 0]) > 0])
    a = a[keep]
    ph = None if np.all(np.isnan(a[:, 2])) else np.nan_to_num(a[:, 2])
    return a[:, 0], a[:, 1], ph


def guess_kind(path: str | Path, mag) -> str:
    ext = Path(path).suffix.lower()
    if ext == ".zma":
        return "z"
    if ext == ".frd":
        return "spl"
    return "spl" if float(np.median(mag)) > 40.0 else "z"   # SPL sits around 80-100 dB, impedance at a few ohms


def thin(f, mag, phase, n: int = MAX_POINTS):
    """Log-spaced subset of at most n points (keeps the ends)."""
    if len(f) <= n:
        return f, mag, phase
    idx = np.unique(np.round(np.geomspace(1, len(f), n)).astype(int) - 1)
    return f[idx], mag[idx], (None if phase is None else phase[idx])


def load(path: str | Path, kind: str | None = None, name: str | None = None) -> dict:
    p = Path(path)
    f, mag, ph = parse(p.read_text(encoding="utf-8", errors="replace"))
    kind = kind or guess_kind(p, mag)
    if kind not in KINDS:
        raise ValueError(f"unknown reference kind {kind!r}")
    f, mag, ph = thin(f, mag, ph)
    rec = {"name": name or p.stem, "kind": kind, "f": [float(x) for x in f], "mag": [float(x) for x in mag],
           "phase": None if ph is None else [float(x) for x in ph], "offset_db": 0.0, "source": p.name}
    ang = guess_angle(p.stem) if kind == "spl" else None
    if ang:
        rec["angle"] = ang
    return rec


def guess_angle(name: str) -> float | None:
    """The off-axis angle in a measurement's file name ("RS180P-8@30", "woofer_45deg", "15°"), or None (a voltage
    or distance after "@", "@2.83V", "@1m", is not an angle)."""
    import re
    # "@30", "@30_h", "@30.frd", "@ 30 deg"; not "@ 2.83V" or "@1m"
    m = re.search(r"@\s*(\d{1,3})(?=\s*(?:deg|°)|[^\w.]|_|\.[A-Za-z]|$)", name) or \
        re.search(r"(?<![\d.])(\d{1,3})\s*(?:deg|°)", name, re.I)
    if m and 0 <= int(m.group(1)) <= 180:
        return float(m.group(1))
    return None


def check(rec) -> dict | None:
    """A cleaned record, or None if it isn't usable (bad data in a project file must not stop it opening)."""
    try:
        f = np.asarray(rec["f"], float)
        mag = np.asarray(rec["mag"], float)
        if rec.get("kind") not in KINDS or f.ndim != 1 or len(f) < 3 or len(f) != len(mag):
            return None
        ph = rec.get("phase")
        if ph is not None and len(ph) != len(f):
            ph = None
        return {"name": str(rec.get("name") or "Measurement"), "kind": rec["kind"], "f": [float(x) for x in f],
                "mag": [float(x) for x in mag], "phase": None if ph is None else [float(x) for x in ph],
                "offset_db": float(rec.get("offset_db") or 0.0), "source": str(rec.get("source") or ""),
                **({"angle": float(rec["angle"])} if rec.get("angle") and 0 < float(rec["angle"]) <= 180 else {})}
    except (KeyError, TypeError, ValueError):
        return None


def curve(rec):
    """(f, value) as drawn: dB SPL with the record's level offset, or |Z| in ohms."""
    f = np.asarray(rec["f"], float)
    y = np.asarray(rec["mag"], float)
    if rec["kind"] == "spl":
        y = y + float(rec.get("offset_db") or 0.0)
    return f, y


def level_offset(rec, f_sim, spl_sim, band) -> float:
    """dB to add to an SPL reference so it lines up with the simulation over `band` (Hz, low/high): the median
    difference on a log grid where both exist. A measurement's level depends on its voltage, distance and
    calibration, so lining up the levels is how the shapes are compared."""
    f = np.asarray(rec["f"], float)
    lo = max(band[0], f[0], f_sim[0])
    hi = min(band[1], f[-1], f_sim[-1])
    if not hi > lo:
        lo, hi = max(f[0], f_sim[0]), min(f[-1], f_sim[-1])
        if not hi > lo:
            raise ValueError("the measurement and the simulation don't share any frequencies")
    g = np.geomspace(lo, hi, 64)
    sim = np.interp(np.log(g), np.log(f_sim), spl_sim)
    ref = np.interp(np.log(g), np.log(f), np.asarray(rec["mag"], float))
    return float(np.median(sim - ref))
