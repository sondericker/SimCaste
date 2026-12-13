"""Fit the voice coil's inductance to a measured impedance curve (a ZMA file).

A datasheet's single Le describes the coil at one frequency (often 1 kHz). Real coils lose inductance as frequency
rises (eddy currents in the pole piece), so with Le alone the modelled impedance above 1 kHz is far too high, the
current too low and the response droops several dB too early. The semi-inductance model Re + jwLe + (jwL2 || R2)
follows a measured curve closely. This fits Le, L2 and R2 to the curve's magnitude above the bass resonance; the
driver's other T/S data stay as they are (they set the curve below the fit band).

The fitted values are kept in the driver record with a `vc_fit` entry that names the curve and keeps the datasheet
values, so the library shows them as fitted (not datasheet) and the fit can be taken off again.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

KEYS = ("Le_mH", "L2_mH", "R2_ohm")
BOUNDS = ([0.005, 0.005, 0.1], [5.0, 20.0, 200.0])   # mH, mH, ohm


@dataclass
class VcFit:
    Le: float                 # H
    L2: float                 # H
    R2: float                 # ohm
    band: tuple               # (lo, hi) Hz used for the fit
    rms_pct: float            # RMS impedance error in the band after the fit
    rms_pct_before: float     # the same with the driver's own coil values
    f: np.ndarray             # Hz, the measured curve (all of it)
    z: np.ndarray             # ohm, measured |Z|
    z_before: np.ndarray      # model |Z| with the driver's own coil values
    z_after: np.ndarray       # model |Z| with the fitted coil

    def values(self) -> dict:
        return {"Le_mH": round(float(self.Le) * 1e3, 4), "L2_mH": round(float(self.L2) * 1e3, 4),
                "R2_ohm": round(float(self.R2), 3)}


def _model(drv, f):
    from ..lumped.reference import infinite_baffle
    return np.abs(infinite_baffle(drv, f, 1.0)["Z"])


def default_band(drv, f) -> tuple:
    """From well above the bass resonance (where the coil dominates) to the top of the curve, at most 20 kHz."""
    lo = max(300.0, 5.0 * (drv.Fs or 0.0))
    return lo, float(min(20000.0, np.max(f)))


def fit(drv, f, z, band: tuple | None = None) -> VcFit:
    """Fit Le, L2 and R2 of `drv` (a completed Driver) to the measured |Z| (f, z). Least squares on log|Z|."""
    from scipy.optimize import least_squares
    if drv.kind == "compression" or not (drv.Re and drv.Bl):
        raise ValueError("the voice-coil fit needs a cone driver or dome with Re and BL")
    f = np.asarray(f, float)
    z = np.abs(np.asarray(z, float))
    lo, hi = band or default_band(drv, f)
    sel = (f >= lo) & (f <= hi) & (z > 0)
    if np.count_nonzero(sel) < 10:
        raise ValueError(f"the curve has too few points between {lo:.0f} Hz and {hi:.0f} Hz to fit the voice coil")
    if np.min(z[sel]) < 0.8 * drv.Re:
        raise ValueError(f"the curve falls well below Re ({drv.Re:g} Ω): is it an impedance curve of this driver?")
    fs, zs = f[sel], z[sel]

    def resid(x):
        d = replace(drv, Le=x[0] * 1e-3, L2=x[1] * 1e-3, R2=x[2])
        return np.log(_model(d, fs) / zs)

    x0 = [min(max((drv.Le or 3e-4) * 1e3 * 0.4, 0.02), 4.0), min(max((drv.Le or 3e-4) * 1e3 * 0.6, 0.02), 15.0),
          max(drv.Re, 1.0)]
    best = None
    for start in (x0, [0.1, 0.3, 3.0], [0.5, 1.5, 15.0]):        # a few starts: the problem has shallow valleys
        r = least_squares(resid, start, bounds=BOUNDS, x_scale=[0.2, 0.5, 5.0])
        if best is None or r.cost < best.cost:
            best = r
    Le, L2, R2 = best.x[0] * 1e-3, best.x[1] * 1e-3, float(best.x[2])
    after = replace(drv, Le=Le, L2=L2, R2=R2)
    before_err = np.log(_model(drv, fs) / zs)
    return VcFit(Le, L2, R2, (float(lo), float(hi)), 100 * float(np.sqrt(np.mean(best.fun ** 2))),
                 100 * float(np.sqrt(np.mean(before_err ** 2))), f, z, _model(drv, f), _model(after, f))


def apply(rec: dict, result: VcFit, curve_name: str) -> dict:
    """The driver record with the fitted coil. The coil values it had before (datasheet) are kept in `vc_fit`;
    fitting again keeps the original datasheet values, not the previous fit."""
    out = dict(rec)
    prev = rec.get("vc_fit") or {}
    datasheet = prev.get("datasheet") if "datasheet" in prev else {k: rec[k] for k in KEYS if rec.get(k) is not None}
    out.update(result.values())
    out["vc_fit"] = {"curve": curve_name, "band_Hz": [round(result.band[0]), round(result.band[1])],
                     "rms_pct": round(result.rms_pct, 1), "rms_pct_before": round(result.rms_pct_before, 1),
                     "fitted": result.values(), "datasheet": datasheet}
    return out


def revert(rec: dict) -> dict:
    """The record with the fit taken off: the datasheet's coil values back."""
    prev = rec.get("vc_fit")
    if not prev:
        return dict(rec)
    out = {k: v for k, v in rec.items() if k != "vc_fit" and k not in KEYS}
    out.update(prev.get("datasheet") or {})
    return out


def still_fitted(rec: dict) -> bool:
    """True while the record's coil values are the fitted ones (an edit by hand makes them the user's own)."""
    vc = rec.get("vc_fit") or {}
    fitted = vc.get("fitted") or {}
    return bool(fitted) and all(abs((rec.get(k) or 0.0) - v) <= 1e-6 * max(1.0, abs(v)) for k, v in fitted.items())


def describe(vc: dict | None) -> str:
    """One line for the library: what the coil values are."""
    if not vc:
        return ""
    ds = vc.get("datasheet") or {}
    lo, hi = (vc.get("band_Hz") or [0, 0])[:2]
    txt = (f"Voice coil fitted to '{vc.get('curve', '?')}' ({lo:.0f} Hz – {hi / 1000:.0f} kHz): "
           f"{vc.get('rms_pct', 0):.1f} % RMS error, {vc.get('rms_pct_before', 0):.0f} % with the datasheet coil")
    if ds.get("Le_mH") is not None:
        txt += f" (datasheet Le {ds['Le_mH']:g} mH)"
    return txt + "."
