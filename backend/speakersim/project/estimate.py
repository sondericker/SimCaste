"""Simulation planning: suggested settings, the frequency plan (3D vs analytic) and run-time / memory estimates.

The estimates are calibrated on measured runs (Apple M-series, 8 cores, 6 solver workers, P2 elements):

    project         unknowns   3D freqs   solve time   s / frequency
    sealed_10          8 220         53       11.7 s           0.22
    tl_10             18 287         53       56.1 s           1.06
    paraflex_mid      21 890         49      128.6 s           2.62
    2-way ported      28 137         39       80.0 s           2.05

A power-law fit gives about 1.06 s * (N / 17 300)^2.0 per 3D frequency. Individual projects scatter about 2x either
way (number of sources, solver iterations), so the estimate is shown as a range, and `speed` (measured / predicted
from the user's own finished runs) corrects it for the machine.
"""
from __future__ import annotations

import numpy as np

from ..constants import C0

T_PER_FREQ_REF = 1.06      # s per 3D frequency at N_REF unknowns
N_REF = 17300.0
EXPONENT = 2.0
T_ANALYTIC = 0.004         # s per analytic frequency (all sources)
T_SETUP = 4.0              # geometry + mesh + assembly, s
MEM_REF_GB, MEM_N_REF = 6.3, 225000.0   # measured peak at ~225k unknowns (2-way box meshed to 2.24 kHz)
QUALITY = {"Quick preview": 4.0, "Standard": 5.0, "Fine": 6.0, "Very fine": 8.0}   # mesh cells per wavelength


def suggested(project, lib=None, fem_fmax=1000.0) -> dict:
    """Settings to start from: from well below the lowest resonance to 20 kHz, 12 points per octave, standard mesh,
    the 3D solver up to `fem_fmax` (the Settings default)."""
    from ..drivers import DriverLibrary
    lib = lib or DriverLibrary()
    lows = []
    for inst in project.drivers:
        try:
            d = lib.get(inst.driver_id)
        except KeyError:
            continue
        if d.kind not in ("tweeter", "compression") and d.Fs:
            lows.append(d.Fs)
    enc = project.enclosure
    if enc.kind == "wizard" and enc.params:      # a ported box plays below the driver's Fs
        port = (enc.params.get("port") or (enc.params.get("bandpass") or {}).get("port") or {})
        if port.get("fb"):
            lows.append(float(port["fb"]))
        if enc.params.get("paraflex", {}).get("fb"):
            lows.append(float(enc.params["paraflex"]["fb"]))
    f_lo = max(10.0, float(round(0.5 * min(lows)))) if lows else 20.0
    return {"f_min": f_lo, "f_max": 20000.0, "fem_fmax": float(fem_fmax), "points_per_octave": 12,
            "elements_per_wavelength": QUALITY["Standard"]}


def plan(f_min, f_max, ppo, fem_fmax) -> dict:
    """How many frequencies each solver gets."""
    from ..fem.simulation import log_frequencies
    from .pipeline import HYBRID_BLEND
    freqs = log_frequencies(f_min, f_max, int(ppo))
    hybrid = fem_fmax > 0 and freqs[-1] > fem_fmax * HYBRID_BLEND
    n_fem = int(np.sum(freqs <= fem_fmax * HYBRID_BLEND)) if hybrid else len(freqs)
    top = min(f_max, fem_fmax * HYBRID_BLEND) if fem_fmax > 0 else f_max
    return {"n": len(freqs), "n_fem": n_fem, "n_analytic": len(freqs) - n_fem if hybrid else 0, "hybrid": hybrid,
            "fem_top": float(top)}


def cell_size(fem_top, elements_per_wavelength) -> float:
    return C0 / fem_top / elements_per_wavelength


def seconds(ndofs, n_fem, n_analytic=0, speed=1.0) -> tuple[float, float, float]:
    """(estimate, low, high) in seconds."""
    per = T_PER_FREQ_REF * (max(ndofs, 1000.0) / N_REF) ** EXPONENT
    t = (T_SETUP + n_fem * per + n_analytic * T_ANALYTIC) * speed
    return t, t / 2.0, t * 2.0


def memory_gb(ndofs) -> float:
    return MEM_REF_GB * (ndofs / MEM_N_REF) ** 1.4


def complexity(est_s) -> tuple[str, str]:
    """(label, level) with level ok | warn | error, for colouring."""
    if est_s < 60:
        return "Light", "ok"
    if est_s < 300:
        return "Moderate", "ok"
    if est_s < 1800:
        return "Heavy", "warn"
    return "Very heavy", "error"


def fmt_duration(s) -> str:
    s = float(s)
    if s < 60:
        return f"{max(1, round(s / 5) * 5):.0f} s" if s >= 10 else f"{max(1, round(s)):.0f} s"
    if s < 3600:
        m = s / 60
        return f"{m:.0f} min" if m >= 3 else f"{m:.1f} min".replace(".0 min", " min")
    return f"{s / 3600:.1f} h"


def fmt_range(lo, hi) -> str:
    a, b = fmt_duration(lo), fmt_duration(hi)
    if a.split()[-1] == b.split()[-1]:
        return f"{a.split()[0]}–{b}"
    return f"{a} – {b}"


def mesh_ndofs(mesh, order=2) -> int:
    """Unknowns of a mesh: vertices (+ edges for quadratic elements)."""
    nv = len(mesh.points)
    if order < 2:
        return nv
    t = mesh.tets
    e = np.sort(np.vstack([t[:, [a, b]] for a, b in ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))]), axis=1)
    return int(nv + len(np.unique(e, axis=0)))
