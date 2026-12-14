"""Driver and crossover-part tolerance study (Monte Carlo).

Real drivers differ from their datasheet: Fs, Qms, Qes and Vas by 10-20 % from sample to sample, Re by a few %.
A stored run's solve does not depend on the drivers' T/S data (its air loads and transfer functions are per unit
cone velocity), so every sample is only a new evaluate() of the same run: 200 samples take seconds, no new solve.

Each sample scales the datasheet values by random factors and rebuilds a consistent driver from them:
    Cms  ~ Vas            (the suspension's compliance)
    Mms  = 1 / ((2 pi Fs)^2 Cms)
    Rms  = 2 pi Fs Mms / Qms
    Bl   = sqrt(2 pi Fs Mms Re / Qes)
so Bl and the moving mass follow from the spread of Fs, Vas, Qes and Re (a datasheet's own Bl and Mms tolerances
are the same variation seen from the other side; varying them too would count it twice). The cone area Sd stays.
The base values are the driver's own mechanical ones (Q from Mms, Rms, Bl, Re), so a zero spread gives back exactly
the nominal response even when a datasheet's printed Q values disagree slightly with its other numbers.

Spreads are +- fractions: uniform within +-spread, or normal with spread = 2 sigma (95 % of samples inside, cut at
+-1.5 x spread). batch=True gives every driver of the same model the same draw (a matched set from one batch);
False draws each driver on its own. Passive crossover parts (capacitors, coils, resistors) vary too when
parts=True. Compression drivers keep their data (their model has no T/S spread to apply)."""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field, replace

import numpy as np

SPREAD = {"Fs": 0.10, "Qms": 0.15, "Qes": 0.10, "Vas": 0.15, "Re": 0.05, "Le": 0.0}
PART_SPREAD = {"C": 0.05, "L": 0.05, "R": 0.02}
NAMES = {"Fs": "Fs", "Qms": "Qms", "Qes": "Qes", "Vas": "Vas", "Re": "Re", "Le": "Le"}
PERCENTILES = (10.0, 50.0, 90.0)


@dataclass
class ToleranceSpec:
    spread: dict = field(default_factory=lambda: dict(SPREAD))
    distribution: str = "uniform"     # "uniform" | "normal" (spread = 2 sigma)
    batch: bool = False               # drivers of the same model share one draw
    parts: bool = False               # vary passive crossover parts too
    part_spread: dict = field(default_factory=lambda: dict(PART_SPREAD))
    n: int = 200
    seed: int = 1


def _factor(rng, s: float, dist: str) -> float:
    if not s:
        return 1.0
    if dist == "normal":
        return 1.0 + float(np.clip(rng.normal(0.0, s / 2.0), -1.5 * s, 1.5 * s))
    return 1.0 + float(rng.uniform(-s, s))


def draw(rng, spec: ToleranceSpec) -> dict:
    """One set of factors {parameter: factor}."""
    return {k: _factor(rng, float(spec.spread.get(k, 0.0) or 0.0), spec.distribution) for k in SPREAD}


def perturb(d, fac: dict):
    """The driver with its datasheet values scaled by fac (see the module notes); unchanged without T/S data."""
    if d.kind == "compression" or not d.Mms or not d.Cms or not d.Sd:
        return d
    w = 2 * math.pi
    Fs0 = 1.0 / (w * math.sqrt(d.Mms * d.Cms))
    Rms0 = d.Rms if d.Rms else w * Fs0 * d.Mms / (d.Qms or 5.0)
    Qms0 = w * Fs0 * d.Mms / Rms0
    Fs = Fs0 * fac.get("Fs", 1.0)
    Cms = d.Cms * fac.get("Vas", 1.0)
    Mms = 1.0 / ((w * Fs) ** 2 * Cms)
    Qms = Qms0 * fac.get("Qms", 1.0)
    Rms = w * Fs * Mms / Qms
    out = replace(d, Fs=Fs, Cms=Cms, Mms=Mms, Rms=Rms, Qms=Qms, warnings=list(d.warnings),
                  Vas=(d.Vas or 0.0) * fac.get("Vas", 1.0) or None,
                  Mmd=(d.Mmd + (Mms - d.Mms)) if d.Mmd is not None else None)
    if d.kind == "passive" or not d.Bl or not d.Re:
        return out
    Qes0 = w * Fs0 * d.Mms * d.Re / d.Bl ** 2
    Re = d.Re * fac.get("Re", 1.0)
    Qes = Qes0 * fac.get("Qes", 1.0)
    out.Re, out.Qes = Re, Qes
    out.Bl = math.sqrt(w * Fs * Mms * Re / Qes)
    out.Qts = Qms * Qes / (Qms + Qes)
    if d.Le:
        out.Le = d.Le * fac.get("Le", 1.0)
    return out


def perturb_parts(channels, rng, spec: ToleranceSpec):
    """A copy of the crossover channels with every passive part's value scaled (C, L, R families; a coil's DCR
    stays)."""
    out = copy.deepcopy(channels)
    for ch in out or []:
        for p in ch.get("network") or []:
            for key in list(p):
                fam = "C" if key.startswith("C") else "L" if key.startswith("L") else \
                    "R" if key.startswith("R") else None
                if fam and isinstance(p[key], (int, float)):
                    p[key] = float(p[key]) * _factor(rng, float(spec.part_spread.get(fam, 0.0) or 0.0),
                                                     spec.distribution)
    return out


def _curves(res) -> dict:
    """The curves a study follows: on-axis SPL and phase, each driver's impedance and every cone's excursion
    (peak, mm; radiators too), the amplifier's load per crossover channel."""
    from .response import spl
    sq2 = math.sqrt(2.0)
    out = {"SPL (on-axis)": spl(res["on_axis"]),
           "Phase (on-axis)": np.degrees(np.unwrap(np.angle(res["on_axis"])))}
    for lab, d in res.get("drivers", {}).items():
        if "impedance" in d:
            out[f"Impedance {lab}"] = np.abs(d["impedance"])
        if "excursion" in d:
            out[f"Excursion {lab}"] = np.abs(d["excursion"]) * sq2 * 1e3
    for lab, d in (res.get("passive") or {}).items():
        out[f"Excursion {lab} (radiator)"] = np.abs(d["excursion"]) * sq2 * 1e3
    for name, c in (res.get("channels") or {}).items():
        if len(res.get("channels") or {}) > 1 and "impedance" in c:
            out[f"Amplifier load {name}"] = np.abs(c["impedance"])
    return out


def study(doc, run_id: str, spec: ToleranceSpec | None = None, lib=None, progress=None, cancel=None) -> dict:
    """{"f", "n", "nominal": {curve: (nf,)}, "samples": {curve: (n, nf)}, "bands": {curve: (p10, p50, p90)},
    "factors": [{instance label: {parameter: factor}}], "spec"}. progress(fraction), cancel() -> True stops early
    (the samples so far are returned)."""
    from ..project.pipeline import evaluate_inputs, run_inputs
    spec = spec or ToleranceSpec()
    sweep, drv, dr, channels, insts = run_inputs(doc, run_id, lib)
    nominal = _curves(evaluate_inputs(sweep, drv, dr, channels))
    rng = np.random.default_rng(spec.seed)
    samples = {k: [] for k in nominal}
    factors = []
    for i in range(int(spec.n)):
        if cancel is not None and cancel():
            break
        by_model, fac_i, drv_i = {}, {}, []
        for inst, d in zip(insts, drv):
            key = d.id if spec.batch else inst.label
            if key not in by_model:
                by_model[key] = draw(rng, spec)
            fac_i[inst.label] = by_model[key]
            drv_i.append(perturb(d, by_model[key]))
        ch_i = perturb_parts(channels, rng, spec) if (spec.parts and channels) else copy.deepcopy(channels)
        cur = _curves(evaluate_inputs(sweep, drv_i, dr, ch_i))
        for k in samples:
            samples[k].append(cur.get(k, np.full_like(nominal[k], np.nan)))
        factors.append(fac_i)
        if progress is not None:
            progress((i + 1) / spec.n)
    S = {k: np.array(v) for k, v in samples.items()}
    bands = {}
    for k, a in S.items():
        if len(a):
            with np.errstate(all="ignore"):
                bands[k] = tuple(np.nanpercentile(a, q, axis=0) for q in PERCENTILES)
    return {"f": np.asarray(sweep.freqs, float), "n": len(factors), "nominal": nominal, "samples": S,
            "bands": bands, "factors": factors, "spec": spec}
