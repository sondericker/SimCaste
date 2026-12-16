"""Box damping in the transient solver: wall lining and fibre fill as lossy porous cubes.

The frequency-domain solvers describe a porous material as an equivalent fluid with a complex, frequency-dependent
density rho_eq(w) and bulk modulus K_eq(w) (materials/porous.py, JCA or Miki). In the time domain each porous cube
uses the simplest equivalent fluid with the same physics, a Darcy / Rayleigh fluid (e^{+jwt}):

    rho_inf dv/dt + sigma_e v = -grad p        <=>  rho_eq(w) ~ rho_inf + sigma_e / (j w)
    (1 / K)  dp/dt            = -div v               K_eq(w)   ~ K

rho_inf, sigma_e and K are fitted to the frequency-domain model by least squares over the band the transient solver
covers (log-spaced, weighted to its lower part where box resonances live), so the transient and the 3D FEM solver see
the same material where they meet. The fit keeps the local sound speed at or below c0, which keeps the scheme stable.

Where (the same zones as the 3D FEM solver, materials/damping.py):
  * lining: the air cubes inside the cabinet within the lining thickness of a wall (the 3D FEM solver treats the
    lining as a surface impedance of that layer; here the layer occupies its real volume). Cubes next to the
    drivers are left open so the cones keep their air.
  * fill: the cubes in damping.fill_zone (wizard designs: the whole box, the rear chamber, or the first part of a
    line), ports kept clear.

Cell material codes in Grid.mat: 0 air, 1 solid, 2.. porous media (Grid.media[code - 2]).
"""
from __future__ import annotations

import logging

import numpy as np

from ..constants import C0, RHO0

log = logging.getLogger("speakersim.fdtd")


def fit_medium(mat, f_lo: float, f_hi: float, n: int = 24) -> dict:
    """Time-domain constants (rho_inf, sigma_e, K) for a PorousMaterial over f_lo..f_hi."""
    f_hi = max(min(f_hi, 4000.0), f_lo * 1.5)          # above a few kHz porous layers just absorb
    f = np.geomspace(f_lo, f_hi, n)
    w = 2 * np.pi * f
    rho, K = mat.rho_k(f)
    wt = 1.0 / np.sqrt(f / f[0])                        # weight the lower part of the band
    rho_inf = float(np.sum(wt * rho.real) / np.sum(wt))
    # Im rho_eq = -sigma_e / w  ->  least squares for sigma_e
    sig = float(-np.sum(wt * rho.imag / w) / np.sum(wt / w ** 2))
    Kr = float(np.sum(wt * np.abs(K)) / np.sum(wt))
    rho_inf = max(rho_inf, RHO0)
    sig = max(sig, 0.0)
    Kr = min(Kr, rho_inf * C0 * C0)                     # local sound speed <= c0
    return {"name": mat.name, "rho": rho_inf, "sigma": sig, "K": Kr}


def _enclosed(solid):
    """Air cells with solid somewhere in all six axis directions (inside the cabinet)."""
    out = ~solid
    for k in range(3):
        fwd = np.maximum.accumulate(solid, axis=k)
        bwd = np.flip(np.maximum.accumulate(np.flip(solid, axis=k), axis=k), axis=k)
        out &= fwd & bwd
    return out


def add_damping(g, doc, plugs, f_lo: float, f_hi: float) -> list:
    """Mark lining and fill cubes in g.mat and fill g.media. Returns log lines (empty when there is no damping)."""
    from ..materials import damping as dmp
    from scipy import ndimage
    project = doc.project
    if not dmp.is_active(project):
        return []
    solid = g.solid
    lines = []
    mat = g.mat
    # the cabinet's neighbourhood only (porous material is always inside it)
    lo = np.maximum(np.floor((g.cab_lo - g.origin) / g.h).astype(int) - 1, 0)
    hi = np.minimum(np.ceil((g.cab_hi - g.origin) / g.h).astype(int) + 1, np.array(g.shape))
    sl = tuple(slice(a, b) for a, b in zip(lo, hi))
    sub = solid[sl]
    ax = [g.origin[k] + (np.arange(lo[k], hi[k]) + 0.5) * g.h for k in range(3)]
    p = project.enclosure.params if (project.enclosure.kind == "wizard" and project.enclosure.params) else None

    def centres(mask):
        idx = np.argwhere(mask)
        return np.c_[ax[0][idx[:, 0]], ax[1][idx[:, 1]], ax[2][idx[:, 2]]], idx

    inside = _enclosed(sub)
    if p is not None:
        X, idx = centres(inside)
        keep = dmp._inside(p, X, 1e-4)
        for zone in dmp._port_zones(p):
            keep &= ~zone(X)
        inside = np.zeros_like(inside)
        inside[tuple(idx[keep].T)] = True
    plug = np.zeros_like(sub)
    for pg in plugs:
        plug |= pg[sl]
    near_driver = ndimage.binary_dilation(plug, iterations=3) & ~sub

    porous = np.zeros(sub.shape, np.uint8)
    spec = dmp.lining_spec(project)
    if spec is not None:
        m, d = spec
        dist, near = ndimage.distance_transform_edt(~sub, return_indices=True)
        layer = inside & ((dist - 0.5) * g.h < d)
        # the wall each cube is nearest to must not be a driver
        near_plug = plug[near[0], near[1], near[2]]
        layer &= ~near_plug & ~near_driver
        if layer.any():
            g.media.append(fit_medium(m, f_lo, f_hi))
            porous[layer] = 1 + len(g.media)
            lines.append(f"lining: {layer.sum() * g.h ** 3 * 1e3:.2f} L of {m.name} (layer {d * 1000:.0f} mm)")
    fm = dmp.fill_material(project)
    if fm is not None and p is not None:
        X, idx = centres(inside & (porous == 0))
        z = dmp.fill_zone(p, X, float(dmp.settings(project)["fill_extent"]))
        sel = tuple(idx[z].T)
        fill = np.zeros_like(inside)
        fill[sel] = True
        fill &= ~near_driver
        if fill.any():
            g.media.append(fit_medium(fm, f_lo, f_hi))
            porous[fill] = 1 + len(g.media)
            lines.append(f"fill: {fill.sum() * g.h ** 3 * 1e3:.2f} L of {fm.name}")
    if porous.any():
        block = mat[sl]
        block[porous > 0] = porous[porous > 0]
        mat[sl] = block
        for md in g.media:
            lines.append(f"  {md['name']}: rho {md['rho']:.2f} kg/m3, flow resistance {md['sigma']:.0f} Pa.s/m2, "
                         f"sound speed {np.sqrt(md['K'] / md['rho']):.0f} m/s")
    return lines


def tables(g, dt: float):
    """Per-material update coefficients (index = material code): velocity v = A v - B (p1 - p0), pressure
    p -= Kc div v. Codes 0 (air) and 1 (solid) are placeholders (air uses the PML profiles)."""
    n = 2 + len(g.media)
    A = np.ones(n, np.float32)
    Bv = np.full(n, dt / (RHO0 * g.h), np.float32)
    Kc = np.full(n, RHO0 * C0 * C0 * dt / g.h, np.float32)
    for i, md in enumerate(g.media):
        a = md["rho"] / dt
        s = 0.5 * md["sigma"]
        A[2 + i] = (a - s) / (a + s)
        Bv[2 + i] = (1.0 / g.h) / (a + s)
        Kc[2 + i] = md["K"] * dt / g.h
    return A, Bv, Kc
