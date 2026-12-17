"""Simulation planning: suggested settings, the frequency plan (3D vs analytic) and run-time / memory estimates.

The 3D sweep factorises the system once per frequency group (fem.simulation.CLUSTER_OCTAVES wide) and gets the
members from preconditioned solves: a few per frequency, or about GROUP_SOLVES per group when the group is big enough
for a reduced model (fem/reduced.py). Its time is

    groups x t_factor(N) / parallel  +  solves x t_solve(N) x sources / threads

summed over the mirror-symmetry parts (fem/symmetry.py), each with its own smaller N,

calibrated on measured runs (12-thread desktop CPU, SuperLU in symmetric mode, P2 elements): one factorisation of
30 000 unknowns takes ~28 s and grows about as N^2; one preconditioned solve ~0.045 s, ~N^1.25. The boundary-element
radiation engine splits a box into eight systems and costs about 2 s a frequency at 11 000 elements, 24 s at 41 000
(bem_seconds). Projects
scatter about 2x either way, so the estimate is shown as a range, and `speed` (measured / predicted from the user's
own finished runs) corrects it for the machine.
"""
from __future__ import annotations

import numpy as np

from ..constants import C0

T_FACTOR_REF = 28.0        # s, one sparse factorisation at N_REF unknowns
T_SOLVE_REF = 0.045        # s, one preconditioned GMRES iteration (one source) at N_REF unknowns
N_REF = 30000.0
EXP_FACTOR, EXP_SOLVE = 2.0, 1.25
ITERS_PER_FREQ = 14        # typical GMRES iterations per frequency
GROUP_SOLVES = 40          # solves that build one group's reduced model, whatever its number of frequencies
GROUP_OCTAVES = 1.5        # = fem.simulation.CLUSTER_OCTAVES
T_ANALYTIC = 0.004         # s per analytic frequency (all sources)
T_SETUP = 4.0              # geometry + mesh + assembly, s
MEM_REF_GB, MEM_N_REF = 6.3, 225000.0   # measured peak at ~225k unknowns (2-way box meshed to 2.24 kHz)
QUALITY = {"Quick preview": 4.0, "Standard": 5.0, "Fine": 6.0, "Very fine": 8.0}   # mesh cells per wavelength


# automatic 3D cut-over by box type (Hz), leaning fast: sealed and ported boxes do almost everything below 250 Hz;
# lines, bandpass and para-flex have their line/chamber resonances in the low midrange, which only the 3D FEM solver sees
AUTO_FEM_FMAX = {"sealed": 250.0, "ported": 250.0, "bandpass4": 400.0, "tl": 500.0, "paraflex": 500.0}
LONG_RUN_S = 15 * 60       # runs expected to take longer than this ask before starting


def auto_fem_fmax(project) -> float:
    """The automatic 3D cut-over for this design (imported CAD and empty projects: 250 Hz)."""
    enc = getattr(project, "enclosure", None)
    if enc is not None and enc.kind == "wizard" and enc.params:
        return AUTO_FEM_FMAX.get(enc.params.get("type"), 250.0)
    return 250.0


def suggested(project, lib=None, fem_fmax=None) -> dict:
    """Settings to start from: from well below the lowest resonance to 20 kHz, 12 points per octave, standard mesh,
    the 3D FEM solver up to `fem_fmax` (None = automatic from the box type, auto_fem_fmax)."""
    if fem_fmax is None:
        fem_fmax = auto_fem_fmax(project)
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
        if enc.params.get("ports") and enc.params.get("ports_fb"):     # the wizard's general ports
            lows.append(float(enc.params["ports_fb"]))
        if enc.params.get("paraflex", {}).get("fb"):
            lows.append(float(enc.params["paraflex"]["fb"]))
    f_lo = max(10.0, float(round(0.5 * min(lows)))) if lows else 20.0
    # the speaker's role (project/role.py) trims the range to its band, with room either side to see the roll-off
    from .role import effective_role, passband
    role = effective_role(project, lib)
    lo_e, hi_e = passband(project)
    f_hi = 20000.0
    if role == "sub":
        f_hi = float(min(20000.0, max(1000.0, 4 * hi_e))) if hi_e else 1000.0
    elif role == "bassmid":
        f_hi = float(min(20000.0, max(2000.0, 4 * hi_e))) if hi_e else 8000.0
    elif role in ("mid", "top"):
        hf = []
        for inst in project.drivers:
            try:
                d = lib.get(inst.driver_id)
            except KeyError:
                continue
            if d.kind == "tweeter" and d.Fs:
                hf.append(d.Fs)
        floor = lo_e / 4 if lo_e else (0.5 * min(hf) if hf and role == "top" else (300.0 if role == "top" else 0.0))
        f_lo = max(f_lo, float(round(floor)))
    f_lo = min(f_lo, f_hi / 8)
    return {"f_min": float(f_lo), "f_max": f_hi, "fem_fmax": float(fem_fmax), "points_per_octave": 12,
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
            "fem_top": float(top), "groups": n_groups(f_min, top), "freqs": freqs}


def cell_size(fem_top, elements_per_wavelength) -> float:
    return C0 / fem_top / elements_per_wavelength


def t_factor(ndofs) -> float:
    return T_FACTOR_REF * (max(ndofs, 1000.0) / N_REF) ** EXP_FACTOR


def t_solve(ndofs) -> float:
    return T_SOLVE_REF * (max(ndofs, 1000.0) / N_REF) ** EXP_SOLVE


def n_groups(f_lo, f_hi) -> int:
    return max(1, int(np.ceil(np.log2(max(f_hi, f_lo * 1.0001) / f_lo) / GROUP_OCTAVES)))


def split_sizes(ndofs, mirror=None, pairs=None) -> list:
    """Unknowns of every system solved for a mesh with these mirror planes (mesh.info "mirror" / "mirror_pairs"):
    half per plane, twice over when a plane has a mirrored pair of drivers (even and odd parts)."""
    n = len(mirror or [])
    if not n:
        return [float(ndofs)]
    return [1.03 * ndofs / 2 ** n] * 2 ** sum(bool(x) for x in (pairs or []))


def fem_seconds(ndofs, n_fem, groups=None, nsrc=1, iters=None, lowrank=0, sizes=None) -> float:
    """Machine-independent model of the 3D sweep (s at speed 1): factorisations + preconditioned solves.
    sizes: the unknowns of each symmetry part (split_sizes), instead of one system of ndofs."""
    if sizes:
        return float(sum(fem_seconds(n, n_fem, groups, nsrc, iters, lowrank / 2) for n in sizes))
    g = groups if groups is not None else max(1, round(n_fem / 14))
    par = min(g, 3)
    t = np.ceil(g / par) * t_factor(ndofs) * (1.0 + 0.12 * (par - 1))       # concurrent factorisations share memory
    t += g * lowrank * t_solve(ndofs)                                      # exact boundary: its low-rank block
    its = iters if iters is not None else min(n_fem * ITERS_PER_FREQ, g * GROUP_SOLVES) * max(1, nsrc)
    t += its * t_solve(ndofs) * 2.0 / 4.0 * (2 if lowrank else 1)          # 4 threads; Woodbury doubles a solve
    return float(t)


def bem_seconds(freqs, box_area, cap=None, box=True) -> float:
    """box=False: a cabinet outline without mirror planes, solved with compressed matrices (fem/bem_fast.py; M2,
    2026-12-17: 5.5 s at 11,600 elements, 28 s at 47,000)."""
    from ..fem.bem import max_elements
    if not box:
        return float(sum(0.2 + 4.7 * (2.3 * box_area * (7.0 * f / C0) ** 2 / 1e4) ** 1.15 for f in freqs))
    cap = cap or max_elements()
    t = 0.0
    for f in freqs:
        h = C0 / (7.0 * f)
        n = min(cap, 2 * box_area / h ** 2)
        x = n / 1e4
        t += 0.1 + x + 0.35 * x ** 2 + 0.2 * x ** 3
    return t


def seconds(ndofs, n_fem, n_analytic=0, speed=1.0, groups=None, nsrc=1, lowrank=0, extra=0.0, sizes=None):
    """(estimate, low, high) in seconds. extra: engine time already in seconds at speed 1 (BEM, eigenmodes)."""
    t = (T_SETUP + fem_seconds(ndofs, n_fem, groups, nsrc, lowrank=lowrank, sizes=sizes) + n_analytic * T_ANALYTIC + extra) * speed
    return t, t / 2.0, t * 2.0


DOFS_PER_CELL = 7.0         # P2 unknowns per (air volume / cell size^3), measured on the examples at 1.5-2 kHz


def extrapolate_ndofs(n0, air_volume, h0, h1) -> float:
    """Unknowns at cell size h1 from a measured mesh (n0 unknowns at cell size h0): the cabinet's own detail stays,
    the air adds DOFS_PER_CELL per cell volume. (Pure cubic scaling badly overshoots: at low frequencies the detail
    dominates and the count hardly grows.)"""
    extra = DOFS_PER_CELL * air_volume * (1.0 / h1 ** 3 - (0.0 if not np.isfinite(h0) else 1.0 / h0 ** 3))
    return float(max(n0 + extra, n0 * 0.9, 1000.0))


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
    if s < 48 * 3600:
        return f"{s / 3600:.1f} h"
    if s < 60 * 86400:
        return f"{s / 86400:.0f} days"
    return "months or more"


def fmt_range(lo, hi) -> str:
    a, b = fmt_duration(lo), fmt_duration(hi)
    if a == b:
        return a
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
