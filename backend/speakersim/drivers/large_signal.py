"""Large-signal driver data (improvement plan C1-b, D6a): how the motor and suspension change with cone position.

At small excursion a driver is linear: its force factor Bl, suspension stiffness Kms = 1 / Cms and coil inductance
Le are constants (the Thiele-Small model). At high level they depend on the coil's position x (Klippel's
large-signal model):
    Bl(x)    falls as the coil leaves the magnetic gap
    Kms(x)   rises as the spider and surround stretch (and is often asymmetric: the cone drifts, "DC offset")
    Le(x)    changes as the coil moves into or out of the pole piece (and pushes the cone: the reluctance force
             F = i^2 / 2 dLe/dx)
    L2(x), R2(x) the coil's semi-inductance branch, when the driver has one
Kms follows Klippel's convention: the restoring force is Kms(x) x (a secant stiffness).

Record (Driver.large_signal, JSON), all SI (x in metres):
    {"curves": {"Bl": curve, "Kms": curve, "Le": curve, "L2": curve, "R2": curve},
     "thermal": {"Rtv", "Ctv", "Rtm", "Ctm" (K/W, J/K), "coil": "copper" | "aluminium", "alpha" (1/K),
                 "cooling" (fraction of Rtv lost per m/s of coil speed, optional), "label", "source"},
     "scale_to_ts": true}
    curve = {"poly": [c0, c1, ...] (ascending powers of x in m) | "x": [m], "y": [SI],
             "range": [x_min, x_max] (m), "label": "measured" | "datasheet" | "estimated", "source": "..."}
A missing curve stays at the driver's small-signal value. With scale_to_ts (default) each curve is scaled so its
value at x = 0 equals the driver's own T/S value (Bl, 1 / Cms, Le, L2, R2): the curves give the shape, the
datasheet the level, and the large-signal result tends to the linear one at low level. A warning lists curves whose
x = 0 value differs from the T/S value by more than 10 %.

Outside a curve's range it continues in a straight line (its end slope), floored (Bl at 2 % of its rest value, Kms
at 5 %, inductances at 0): a polynomial fitted over +-10 mm is not trusted beyond it, and the result flags any
excursion past the range.

Tabulated curves become polynomials (order up to 8, Klippel's form) for the time stepping; the fit's error is
reported.
"""
from __future__ import annotations

import copy
import io
import math
import re

import numpy as np

CURVES = ("Bl", "Kms", "Le", "L2", "R2")
NAMES = {"Bl": "Force factor Bl(x)", "Kms": "Suspension stiffness Kms(x)", "Le": "Coil inductance Le(x)",
         "L2": "Semi-inductance L2(x)", "R2": "Eddy-current resistance R2(x)"}
UNITS = {"Bl": "T·m", "Kms": "N/m", "Le": "H", "L2": "H", "R2": "Ω"}
FLOOR = {"Bl": 0.02, "Kms": 0.05, "Le": 0.0, "L2": 0.0, "R2": 0.01}   # fraction of the value at x = 0
LABELS = ("measured", "datasheet", "estimated")
MAX_ORDER = 8
ALPHA = {"copper": 0.00393, "aluminium": 0.00403}                  # 1/K, resistance temperature coefficient


def ts_value(drv, name: str):
    """The driver's small-signal value of a curve (SI), or None."""
    if name == "Bl":
        return drv.Bl
    if name == "Kms":
        return 1.0 / drv.Cms if drv.Cms else None
    return getattr(drv, name, None)


# ------------------------------------------------------------------------------------------------ curve maths
def poly_of(curve: dict, order: int = MAX_ORDER):
    """(coefficients ascending in x [m], (x_min, x_max), rms fit error as a fraction of the curve's size)."""
    if curve.get("poly") is not None:
        c = np.asarray(curve["poly"], float)
        rng = curve.get("range")
        if not rng:
            raise ValueError("a polynomial curve needs its x range")
        return c, (float(rng[0]), float(rng[1])), 0.0
    x = np.asarray(curve["x"], float)
    y = np.asarray(curve["y"], float)
    if len(x) < 2:
        raise ValueError("a tabulated curve needs at least two points")
    o = int(min(order, len(x) - 1))
    xs = max(abs(x).max(), 1e-12)
    c = np.polynomial.polynomial.polyfit(x / xs, y, o)
    c = c / xs ** np.arange(o + 1)
    fit = np.polynomial.polynomial.polyval(x, c)
    err = float(np.sqrt(np.mean((fit - y) ** 2)) / max(np.abs(y).max(), 1e-30))
    rng = curve.get("range") or (float(x.min()), float(x.max()))
    return c, (float(rng[0]), float(rng[1])), err


def eval_poly(c, rng, x, floor: float = None, deriv: bool = False):
    """Value (and first derivative) of a curve at x: the polynomial inside its range, its end tangent outside,
    floored."""
    x = np.asarray(x, float)
    lo, hi = rng
    P = np.polynomial.polynomial
    dc = P.polyder(c) if len(c) > 1 else np.zeros(1)
    xc = np.clip(x, lo, hi)
    y = P.polyval(xc, c) + P.polyval(xc, dc) * (x - xc)
    d = P.polyval(xc, dc)
    if floor is not None:
        under = y < floor
        y = np.where(under, floor, y)
        d = np.where(under, 0.0, d)
    return (y, d) if deriv else y


def curve_set(drv, rec: dict | None = None) -> dict:
    """Per curve: {"c": coefficients (scaled), "range", "floor", "scale", "label", "source", "fit_err", "given"}:
    the curves the time stepping uses (missing ones: a constant at the T/S value)."""
    rec = rec if rec is not None else (getattr(drv, "large_signal", None) or {})
    curves = rec.get("curves") or {}
    scale_ts = rec.get("scale_to_ts", True)
    out = {}
    for name in CURVES:
        v0 = ts_value(drv, name)
        cur = curves.get(name)
        if name in ("L2", "R2") and not (drv.L2 and drv.R2) and not cur:
            continue
        if cur is None:
            if v0 is None:
                continue
            out[name] = {"c": np.array([float(v0)]), "range": (-1.0, 1.0), "floor": FLOOR[name] * abs(v0),
                         "scale": 1.0, "label": "small-signal", "source": "T/S data", "fit_err": 0.0, "given": False}
            continue
        c, rng, err = poly_of(cur)
        y0 = float(np.polynomial.polynomial.polyval(0.0, c))
        scale = 1.0
        if scale_ts and v0 and y0:
            scale = float(v0) / y0
        c = c * scale
        base = float(v0) if v0 else y0 * scale
        out[name] = {"c": c, "range": rng, "floor": FLOOR[name] * abs(base), "scale": scale,
                     "label": cur.get("label", "measured"), "source": cur.get("source", ""), "fit_err": err,
                     "given": True, "y0": y0}
    return out


def warnings(drv, rec: dict | None = None) -> list:
    """Plain-language checks of a record against the driver's T/S data."""
    rec = rec if rec is not None else (getattr(drv, "large_signal", None) or {})
    out = []
    for name, cs in curve_set(drv, rec).items():
        if not cs["given"]:
            continue
        v0 = ts_value(drv, name)
        if v0 and cs.get("y0") and abs(cs["y0"] / v0 - 1) > 0.10:
            how = "scaled to it" if rec.get("scale_to_ts", True) else "used as given"
            out.append(f"{name}(0) = {cs['y0']:.4g} {UNITS[name]} differs from the T/S value {v0:.4g} by "
                       f"{100 * (cs['y0'] / v0 - 1):+.0f} % ({how})")
        if cs["fit_err"] > 0.02:
            out.append(f"{name}: the order-{len(cs['c']) - 1} polynomial misses the table by "
                       f"{100 * cs['fit_err']:.1f} % rms")
        if cs["label"] == "estimated":
            out.append(f"{name}(x) is ESTIMATED (a generic shape), not measured")
    th = rec.get("thermal") or {}
    if th and th.get("label") == "estimated":
        out.append("thermal data is ESTIMATED from the power rating")
    return out


def thermal_of(drv, rec: dict | None = None) -> dict | None:
    """Thermal constants {Rtv, Ctv, Rtm, Ctm, alpha, cooling} or None when the record has none."""
    rec = rec if rec is not None else (getattr(drv, "large_signal", None) or {})
    th = rec.get("thermal")
    if not th:
        return None
    try:
        Rtv, Ctv, Rtm, Ctm = (float(th[k]) for k in ("Rtv", "Ctv", "Rtm", "Ctm"))
    except (KeyError, TypeError, ValueError):
        return None
    alpha = float(th.get("alpha") or ALPHA.get(th.get("coil", "copper"), ALPHA["copper"]))
    return {"Rtv": Rtv, "Ctv": Ctv, "Rtm": Rtm, "Ctm": Ctm, "alpha": alpha,
            "cooling": float(th.get("cooling") or 0.0)}


# -------------------------------------------------------------------------------------------------- estimate
def estimate(drv, include_le: bool = True) -> dict:
    """Generic curve shapes from the small-signal data (Klippel-style polynomials over +-Xlim), every one labelled
    ESTIMATED:
        Bl(x)  = Bl (1 - 0.18 (x / Xmax)^2): down to 82 % at Xmax (Klippel's definition of the motor's excursion
                 limit X_Bl: Bl down to 82 %)
        Kms(x) = Kms (1 + 3 (x / Xlim)^4): four times as stiff at the suspension's limit Xlim (Xmech, else
                 2 Xmax)
        Le(x)  = Le (1 - 0.10 x / Xmax - 0.05 (x / Xmax)^2): a little more inductance with the coil pushed in
                 (x < 0), a typical shape (only with include_le)
    and thermal constants from the power rating: Rtv + Rtm = 175 K / P_AES (the coil ~200 C at its rated power),
    split 60 / 40; time constants 15 s (coil) and 40 min (magnet)."""
    if not drv.Xmax:
        raise ValueError("an estimate needs Xmax")
    xm = float(drv.Xmax)
    xl = float(drv.Xmech) if drv.Xmech and drv.Xmech > xm else 2.0 * xm
    src = "estimated from Xmax" + (" and Xmech" if drv.Xmech and drv.Xmech > xm else " (Xlim = 2 Xmax)")
    rng = [-xl, xl]
    rec = {"curves": {}, "scale_to_ts": True}
    rec["curves"]["Bl"] = {"poly": [drv.Bl, 0.0, -0.18 * drv.Bl / xm ** 2], "range": rng, "label": "estimated",
                           "source": src}
    k0 = 1.0 / drv.Cms
    rec["curves"]["Kms"] = {"poly": [k0, 0.0, 0.0, 0.0, 3.0 * k0 / xl ** 4], "range": rng, "label": "estimated",
                            "source": src}
    if include_le and drv.Le:
        rec["curves"]["Le"] = {"poly": [drv.Le, -0.10 * drv.Le / xm, -0.05 * drv.Le / xm ** 2], "range": rng,
                               "label": "estimated", "source": "typical shape (more inductance with the coil in)"}
    if drv.power_aes:
        rt = 175.0 / float(drv.power_aes)
        Rtv, Rtm = 0.6 * rt, 0.4 * rt
        rec["thermal"] = {"Rtv": Rtv, "Ctv": 15.0 / Rtv, "Rtm": Rtm, "Ctm": 2400.0 / Rtm, "coil": "copper",
                          "label": "estimated", "source": f"from the {drv.power_aes:.0f} W rating"}
    return rec


# ---------------------------------------------------------------------------------------------------- import
_ALIASES = {"x": "x", "bl": "Bl", "kms": "Kms", "cms": "Cms", "le": "Le", "l2": "L2", "r2": "R2"}
_UNIT_SCALE = {"mm": 1e-3, "m": 1.0, "cm": 1e-2, "um": 1e-6, "tm": 1.0, "t·m": 1.0, "n/a": 1.0, "n/mm": 1e3,
               "n/m": 1.0, "kn/m": 1e3, "mm/n": 1e-3, "m/n": 1.0, "um/n": 1e-6, "mh": 1e-3, "h": 1.0, "uh": 1e-6,
               "ohm": 1.0, "Ω": 1.0, "ohms": 1.0}
_DEFAULT_UNIT = {"x": "mm", "Bl": "tm", "Kms": "n/mm", "Cms": "mm/n", "Le": "mh", "L2": "mh", "R2": "ohm"}


def _header_key(h: str):
    """('Bl', unit) from a column header such as 'Bl [T m]', 'Kms (N/mm)', 'x/mm' or 'Le mH'."""
    h = h.strip().strip('"').strip()
    m = re.match(r"^\s*([A-Za-z0-9]+)\s*(?:[\[\(/]\s*([^\]\)]*)[\]\)]?|\s+(\S+))?\s*$", h)
    if not m:
        return None, None
    key = _ALIASES.get(m.group(1).lower())
    unit = (m.group(2) or m.group(3) or "").strip().lower().replace(" ", "")
    unit = {"t*m": "tm", "t.m": "tm", "ohm": "ohm", "w": "ohm"}.get(unit, unit)
    return key, unit or None


def parse_csv(text: str, source: str = "", label: str = "measured") -> dict:
    """Curves from a table: a header row naming the columns (x, Bl, Kms or Cms, Le, L2, R2; units in brackets,
    default x mm, Bl T m, Kms N/mm, Cms mm/N, Le / L2 mH, R2 ohm), then one row per position. Commas, semicolons,
    tabs or spaces separate the columns."""
    rows = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if len(rows) < 3:
        raise ValueError("the table needs a header row and at least two rows of values")
    sep = next((s for s in (";", "\t", ",") if s in rows[0]), None)
    split = (lambda s: [p for p in s.split(sep)]) if sep else (lambda s: s.split())
    head = [_header_key(h) for h in split(rows[0])]
    if not head or head[0][0] != "x":
        raise ValueError("the first column must be the position x (e.g. 'x [mm]')")
    data = []
    for ln in rows[1:]:
        parts = split(ln)
        try:
            data.append([float(p.replace(",", ".")) if sep != "," else float(p) for p in parts])
        except ValueError:
            continue
    data = np.array([d for d in data if len(d) == len(head)], float)
    if len(data) < 2:
        raise ValueError("no rows of numbers found")
    out = {"curves": {}, "scale_to_ts": True}
    x = data[:, 0] * _UNIT_SCALE.get(head[0][1] or "mm", 1e-3)
    order = np.argsort(x)
    x = x[order]
    for col, (key, unit) in enumerate(head[1:], start=1):
        if key is None:
            continue
        sc = _UNIT_SCALE.get(unit or _DEFAULT_UNIT[key])
        if sc is None:
            raise ValueError(f"unknown unit '{unit}' for {key}")
        y = data[order, col] * sc
        if key == "Cms":
            key, y = "Kms", 1.0 / np.where(y > 0, y, np.nan)
            ok = np.isfinite(y)
            xs, y = x[ok], y[ok]
        else:
            xs = x
        out["curves"][key] = {"x": xs.tolist(), "y": y.tolist(), "label": label, "source": source}
    if not out["curves"]:
        raise ValueError("no Bl, Kms, Cms, Le, L2 or R2 column found")
    return out


def parse_poly(text: str, x_unit: str = "mm", range_mm=None, source: str = "", label: str = "measured") -> dict:
    """Curves from polynomial coefficients, one curve per line: 'Bl: 7.8, -0.12, -0.034' (b0, b1, b2, ... in
    ascending powers of x), optionally with units 'Kms [N/mm]: ...' (defaults as in parse_csv). x_unit: the unit
    of x the coefficients were fitted with (a Klippel report lists them per mm). range_mm: the valid +-x (mm); a
    'range: -10, 10' line overrides it."""
    xs = _UNIT_SCALE[x_unit.lower()]
    rng = None
    curves = {}
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#") or ":" not in ln and "=" not in ln:
            continue
        name, _, rest = ln.replace("=", ":", 1).partition(":")
        nums = [float(v) for v in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", rest)]
        if name.strip().lower() in ("range", "x range", "xrange"):
            if len(nums) >= 2:
                rng = (min(nums[:2]) * xs, max(nums[:2]) * xs)
            continue
        key, unit = _header_key(name)
        if key in (None, "x") or not nums:
            continue
        sc = _UNIT_SCALE.get(unit or _DEFAULT_UNIT[key])
        if sc is None:
            raise ValueError(f"unknown unit '{unit}' for {key}")
        c = np.array(nums) * sc / xs ** np.arange(len(nums))      # per (x unit)^k -> per m^k
        curves[key] = c
    if not curves:
        raise ValueError("no 'Bl:', 'Kms:', 'Cms:', 'Le:', 'L2:' or 'R2:' line found")
    if rng is None:
        if range_mm is None:
            raise ValueError("give the x range the polynomials are valid over (a 'range: -10, 10' line)")
        rng = (-abs(range_mm) * 1e-3, abs(range_mm) * 1e-3)
    out = {"curves": {}, "scale_to_ts": True}
    for key, c in curves.items():
        if key == "Cms":     # a compliance polynomial: tabulate its inverse (Kms) over the range
            x = np.linspace(rng[0], rng[1], 41)
            cm = np.polynomial.polynomial.polyval(x, c)
            out["curves"]["Kms"] = {"x": x.tolist(), "y": (1.0 / np.maximum(cm, 1e-12)).tolist(), "label": label,
                                    "source": source}
        else:
            out["curves"][key] = {"poly": c.tolist(), "range": list(rng), "label": label, "source": source}
    return out


def merge(base: dict | None, new: dict) -> dict:
    """base with the curves (and thermal data) of new replacing its own."""
    out = copy.deepcopy(base) if base else {"curves": {}, "scale_to_ts": True}
    out.setdefault("curves", {}).update(copy.deepcopy(new.get("curves") or {}))
    if new.get("thermal"):
        out["thermal"] = copy.deepcopy(new["thermal"])
    return out


def describe(drv) -> str:
    """One line for the library: which curves are given and how they are labelled."""
    rec = getattr(drv, "large_signal", None) or {}
    cur = rec.get("curves") or {}
    if not cur and not rec.get("thermal"):
        return "none (small-signal only)"
    parts = [f"{k} ({cur[k].get('label', 'measured')})" for k in CURVES if k in cur]
    if rec.get("thermal"):
        parts.append(f"thermal ({rec['thermal'].get('label', 'measured')})")
    return ", ".join(parts)


def excursion_range(drv) -> tuple[float, float] | None:
    """The x range (m) every given curve covers, or None."""
    rs = [c["range"] for c in curve_set(drv).values() if c["given"]]
    if not rs:
        return None
    return max(r[0] for r in rs), min(r[1] for r in rs)


def table_text(drv, step_mm: float = 1.0) -> str:
    """The curves as a CSV table (x mm, Bl T m, Kms N/mm, Le mH, ...) over the covered range, for export."""
    cs = curve_set(drv)
    r = excursion_range(drv) or (-(drv.Xmax or 0.01) * 1.5, (drv.Xmax or 0.01) * 1.5)
    x = np.arange(math.ceil(r[0] * 1e3 / step_mm) * step_mm, r[1] * 1e3 + 1e-9, step_mm) * 1e-3
    cols = [("x [mm]", x * 1e3)]
    unit_out = {"Bl": ("T m", 1.0), "Kms": ("N/mm", 1e-3), "Le": ("mH", 1e3), "L2": ("mH", 1e3), "R2": ("ohm", 1.0)}
    for k in CURVES:
        if k in cs:
            u, f = unit_out[k]
            cols.append((f"{k} [{u}]", eval_poly(cs[k]["c"], cs[k]["range"], x, cs[k]["floor"]) * f))
    buf = io.StringIO()
    buf.write(",".join(h for h, _ in cols) + "\n")
    for i in range(len(x)):
        buf.write(",".join(f"{c[i]:.6g}" for _, c in cols) + "\n")
    return buf.getvalue()
