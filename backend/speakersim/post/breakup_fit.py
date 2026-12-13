"""Calibrate a cone's break-up to a measured (or datasheet) curve of the bare driver.

The flex model (geometry/cone.py) has three numbers the physics only estimates:
  wave_speed  the cone material's wave speed: every ring's ring frequency scales with it (when the cone starts to
              flex, and how fast the flexing spreads inwards);
  zeta        the damping of each ring's roll-off (low: a peak at the ring frequency before the edge decouples;
              0.707: flat; higher: an early, soft roll-off);
  rigid       the share of the moving mass that never decouples (coil, former, cap): with less of the mass left on
              the coil, the level rises as the edge decouples.
Optionally (surround=True) the surround's own resonance too (geometry/cone.surround_transmissibility: its frequency
and damping), kept only when it lowers the error clearly (by SUR_GAIN_DB). They are fitted to the curve, or to
several curves at once: on- and off-axis curves of one measurement set (each record's "angle", degrees off axis)
share one level, and fitting them together keeps the fit from buying an on-axis match with a wrong directivity.
The bare cone is solved once per flex ring (fem/axisym.ring_sweep, the far field of each ring on its own, at every
angle in the same solve); the driver's level for any set of numbers is then the rings weighted by their motion,
divided by the coil's mass factor and times the cone's acceleration from its T/S data at the measurement setup's
voltage (post/measurement.py: its baffle, distance and smoothing; the gate is left out of the search, it only acts
well below the break-up band). The level of the curve is free (a datasheet's sensitivity and the T/S data seldom
agree to a dB); the fit is to the shape over the band, by a grid search and a Nelder-Mead polish of the RMS dB error.

The result is what was fitted, not a prediction: the driver's cone record keeps it with what it was calibrated to
(flex_source "datasheet" / "measurement" and a note), and the app labels the driver "calibrated".
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..geometry.cone import FLEX_RIGID, FLEX_ZETA, MATERIALS, flex_mass_factor, flex_weights

ZETAS = (0.1, 0.2, 0.3, 0.45, 0.6, 0.8, 1.0, 1.3)
RIGIDS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7)
SPEED_SCALES = np.geomspace(0.35, 3.0, 28)
LIMITS = {"zeta": (0.05, 2.0), "rigid": (0.02, 0.9), "sur_zeta": (0.04, 2.0)}
SUR_ZETAS = (0.08, 0.15, 0.25, 0.4, 0.7)
SUR_GAIN_DB = 0.25        # the surround term is kept only if it lowers the RMS error by at least this much


@dataclass
class Basis:
    f: np.ndarray            # Hz
    H: np.ndarray            # (nf, K): pressure at 1 m on axis per unit velocity of each ring (endless baffle)
    rec: dict                # the cone's flex_record (ring frequencies at wave speed c0)
    c0: float                # m/s
    accel: np.ndarray        # (nf,) the rigid cone's acceleration per volt from the T/S data
    a: float = 0.0           # m, the driver's piston radius (the measurement setup's baffle factor)


@dataclass
class FitResult:
    wave_speed: float
    zeta: float
    rigid: float
    rms_db: float            # after the fit
    rms_db_before: float     # with the physics-only numbers
    offset_db: float         # curve level minus the model's (after the fit)
    band: tuple
    f: np.ndarray = field(repr=False)
    ref_db: np.ndarray = field(repr=False)
    before_db: np.ndarray = field(repr=False)     # the model's level (dB SPL) under the setup, physics only
    after_db: np.ndarray = field(repr=False)      # ... and fitted
    sur_freq: float = 0.0    # Hz, the surround's resonance (0: none fitted)
    sur_zeta: float = 0.0
    rms_db_no_sur: float = 0.0   # the error of the best fit without the surround term
    curves: list = field(default_factory=list, repr=False)   # per curve: name, angle, ref_db, before_db, after_db,
    #                                                          rms_db (after the fit; the first curve is f/ref_db/...)


def bases(drv, geom, f, angles=(0.0,)) -> list:
    """One Basis per angle (degrees off axis), all from one ring-by-ring solve."""
    from ..fem import axisym
    from ..lumped.reference import infinite_baffle
    f = np.asarray(f, float)
    _f, H = axisym.ring_sweep(axisym.cone_in_baffle(geom, R=max(0.3, 4 * geom.r_sur), flex=True), f,
                              tuple(float(x) for x in angles))
    a = np.asarray(infinite_baffle(drv, f, 1.0)["a"], complex)
    return [Basis(f, H[:, i, :], geom.flex_record(), geom.wave_speed(), a, drv.piston_radius)
            for i in range(len(angles))]


def basis(drv, geom, f, angle: float = 0.0, progress=None) -> Basis:
    return bases(drv, geom, f, (angle,))[0]


def response(b: Basis, wave_speed: float, zeta: float, rigid: float, sur_freq: float = 0.0,
             sur_zeta: float = 0.0) -> np.ndarray:
    """Pressure at 1 m on an endless baffle per unit rigid-cone acceleration (as the device previews' H).
    sur_freq 0: no surround resonance."""
    s = wave_speed / b.c0
    rec = {**b.rec, "fr": [None if x is None else x * s for x in b.rec["fr"]], "zeta": zeta, "rigid": rigid,
           "sur": [sur_freq, sur_zeta] if sur_freq > 0 else None}
    w = flex_weights(rec, b.f)
    m = flex_mass_factor(rec, b.f)
    return (b.H * w).sum(axis=1) / (2j * np.pi * b.f * m)


def _level(bs, setup, factor, params, gate: bool = False, angles=(0.0,)):
    """dB SPL under the setup: (nf,) for one Basis, (nf, nang) for a list of them (one per angle)."""
    from . import measurement as ms
    s = setup if gate else ms.Setup(**{**setup.to_record(), "gate_ms": 0.0})
    one = isinstance(bs, Basis)
    bl = [bs] if one else bs
    H = np.stack([response(b, *params) for b in bl], axis=1)
    p = ms.apply(s, bl[0].f, H, bl[0].a, accel=bl[0].accel, angles=tuple(angles), factor=factor)
    y = 20 * np.log10(np.abs(p) / 2e-5)
    return y[:, 0] if one else y


def angle_of(ref) -> float:
    return float(ref.get("angle") or 0.0)


def band_for(geom, ref) -> tuple[float, float]:
    """The default fit band: from a quarter of the flex onset (the piston band ties the level) to the top of the
    curve (at most 20 kHz)."""
    f = np.asarray(ref["f"], float)
    lo = max(f[0], 0.25 * geom.flex_onset(), 150.0)
    hi = min(f[-1], 20000.0)
    return lo, hi


def fit(drv, geom, ref, setup=None, band=None, per_octave: int = 12, progress=None,
        surround: bool = False) -> FitResult:
    """Fit wave speed, damping and rigid share (and with surround=True the surround's resonance) to the SPL
    reference curve ref (post/reference.py record), or to a list of them (one measurement set at several angles:
    one shared level)."""
    from scipy.optimize import minimize

    from . import measurement as ms
    from .reference import curve
    refs = [ref] if isinstance(ref, dict) else list(ref)
    if not refs or any(r.get("kind") != "spl" for r in refs):
        raise ValueError("the break-up fit needs SPL curves")
    setup = setup or ms.PRESETS["endless"]
    lo, hi = band or band_for(geom, refs[0])
    hi = min([hi] + [float(r["f"][-1]) for r in refs])
    lo = max([lo] + [float(r["f"][0]) for r in refs])
    if hi < 2 * lo:
        raise ValueError("the curves need to reach at least an octave above the fit band's start")
    n = int(np.ceil(per_octave * np.log2(hi / lo))) + 1
    f = np.geomspace(lo, hi, n)
    targets = []
    for r in refs:
        fr, yr = curve(r)
        targets.append(np.interp(np.log(f), np.log(fr), yr))
    angles = sorted({angle_of(r) for r in refs})
    col = [angles.index(angle_of(r)) for r in refs]
    if progress:
        progress(0.05, "Solving the cone ring by ring…")
    bs = bases(drv, geom, f, angles)
    b = bs[0]
    if progress:
        progress(0.5, "The measurement setup…")
    factor = ms.baffle_factor(setup, b.a, f, tuple(angles))

    def resid(params, gate=False):
        y = _level(bs, setup, factor, params, gate, angles)
        return np.concatenate([y[:, c] - t for c, t in zip(col, targets)])

    def err(params):
        d = resid(params)
        return float(np.sqrt(np.mean((d - np.median(d)) ** 2)))

    if progress:
        progress(0.75, "Fitting…")
    before = (MATERIALS[geom.shape.material], FLEX_ZETA, FLEX_RIGID)     # physics only, even if calibrated
    best = min(((err((b.c0 * sc, z, r)), (b.c0 * sc, z, r)) for sc in SPEED_SCALES for z in ZETAS for r in RIGIDS),
               key=lambda t: t[0])

    def unpack(x):
        return (b.c0 * float(np.exp(x[0])), float(np.clip(x[1], *LIMITS["zeta"])),
                float(np.clip(x[2], *LIMITS["rigid"])))
    x0 = np.array([np.log(best[1][0] / b.c0), best[1][1], best[1][2]])
    res = minimize(lambda x: err(unpack(x)), x0, method="Nelder-Mead",
                   options={"xatol": 1e-3, "fatol": 1e-4, "maxiter": 400,
                            "initial_simplex": np.vstack([x0, x0 + [0.08, 0, 0], x0 + [0, 0.05, 0],
                                                          x0 + [0, 0, 0.05]])})
    params = unpack(res.x) if res.fun <= best[0] else best[1]
    e3 = err(params)
    if surround:
        if progress:
            progress(0.85, "Fitting the surround…")
        sf = np.geomspace(max(lo, 300.0), hi / 1.2, 18)
        cand = min(((err(params + (fs, zs)), params + (fs, zs)) for fs in sf for zs in SUR_ZETAS), key=lambda t: t[0])

        def unpack5(x):
            return unpack(x[:3]) + (float(np.exp(x[3])), float(np.clip(x[4], *LIMITS["sur_zeta"])))
        x5 = np.array([np.log(params[0] / b.c0), params[1], params[2], np.log(cand[1][3]), cand[1][4]])
        steps = np.diag([0.08, 0.05, 0.05, 0.1, 0.05])
        r5 = minimize(lambda x: err(unpack5(x)), x5, method="Nelder-Mead",
                      options={"xatol": 1e-3, "fatol": 1e-4, "maxiter": 800,
                               "initial_simplex": np.vstack([x5, x5 + steps])})
        p5 = unpack5(r5.x) if r5.fun <= cand[0] else cand[1]
        if err(p5) <= e3 - SUR_GAIN_DB:
            params = p5
    Yb = _level(bs, setup, factor, before, True, angles)
    Ya = _level(bs, setup, factor, params, True, angles)
    off = float(np.median(np.concatenate([Ya[:, c] - t for c, t in zip(col, targets)])))
    curves = [{"name": r.get("name", ""), "angle": angle_of(r), "ref_db": t, "before_db": Yb[:, c],
               "after_db": Ya[:, c], "rms_db": float(np.sqrt(np.mean((Ya[:, c] - off - t) ** 2)))}
              for r, c, t in zip(refs, col, targets)]
    if progress:
        progress(1.0, "Done")
    sur = params[3:] if len(params) == 5 else (0.0, 0.0)
    return FitResult(params[0], params[1], params[2], err(params), err(before), -off, (lo, hi), f, targets[0],
                     Yb[:, col[0]], Ya[:, col[0]], sur[0], sur[1], e3, curves)


def calibrated_record(drv_record: dict, shape, result: FitResult, source: str, curve_name: str) -> dict:
    """The driver's record with the fitted flex in its cone (the cone shape as used, estimated or not)."""
    from dataclasses import replace
    if source not in ("datasheet", "measurement"):
        raise ValueError("calibrated to a datasheet or a measurement")
    note = (f"fitted to '{curve_name}' {result.band[0]:.0f} Hz-{result.band[1] / 1000:.1f} kHz, "
            f"{result.rms_db:.1f} dB RMS (physics only {result.rms_db_before:.1f} dB)")
    if len(result.curves) > 1:
        note = note.replace("' ", "' at " + "/".join(f"{c['angle']:g}" for c in result.curves) + " deg, ", 1)
    if result.sur_freq:
        note += f"; surround resonance {result.sur_freq / 1000:.2f} kHz"
    new = replace(shape, wave_speed=round(result.wave_speed, 1), flex_zeta=round(result.zeta, 3),
                  flex_rigid=round(result.rigid, 3), sur_freq=round(result.sur_freq, 1),
                  sur_zeta=round(result.sur_zeta, 3), flex_source=source, flex_note=note)
    new.check()
    return {**drv_record, "cone": new.to_record()}


def physics_only(shape):
    """The cone shape with the calibration taken off."""
    from dataclasses import replace
    return replace(shape, wave_speed=0.0, flex_zeta=0.0, flex_rigid=0.0, sur_freq=0.0, sur_zeta=0.0, flex_source="",
                   flex_note="")


DEFAULTS = {"zeta": FLEX_ZETA, "rigid": FLEX_RIGID}
