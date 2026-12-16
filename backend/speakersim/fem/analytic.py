"""Analytic high-frequency model for the hybrid solver.

Above the 3D FEM solver's cut-over (SweepSettings.fem_fmax) every driver is modelled as a rigid circular piston on
the flat baffle it is mounted on:

  direct sound   p = j w rho S u e^{-jkr} / (2 pi r) * 2 J1(ka sin t) / (ka sin t)   in front of the baffle,
                 nothing behind it (an infinite baffle);
  edge diffraction  every point of the baffle's outline re-radiates -1/2 of the sound arriving there
                 (weights = share of the perimeter). At low frequency the edges therefore cancel half of the direct
                 sound in front and fill in the back: the 6 dB baffle step, and an omni pattern, come out right.
                 At high frequency the edge terms only add the familiar diffraction ripple;
  radiation load Za_ii = rho c S (R1(2ka) + j X1(2ka)) on the front (and on the back for drivers whose rear opens
                 into the box), mutual coupling between pistons on the same baffle j w rho S_i S_j e^{-jkd}/(2 pi d).

Room boundaries use the same image method as the FEM. Results fill the same per-source transfer arrays the FEM
produces (Za, D, H), so every downstream graph works unchanged. Time convention e^{+jwt}.

It is an approximation: the cabinet's other faces, internal box resonances and port output are not included above
the cut-over (they matter mostly below it, where the FEM is used).
"""
from __future__ import annotations

import numpy as np
from scipy.special import j1, struve

from ..constants import C0, RHO0


def _piston_dir(ka_sin):
    x = np.asarray(ka_sin, float)
    out = np.ones_like(x)
    m = np.abs(x) > 1e-6
    out[m] = 2 * j1(x[m]) / x[m]
    return out


def radiation_impedance(a, k):
    """Baffled piston radiation impedance (force / velocity), N s/m, e^{+jwt}."""
    x = 2 * k * a
    S = np.pi * a * a
    with np.errstate(divide="ignore", invalid="ignore"):
        R1 = np.where(x > 1e-9, 1 - 2 * j1(x) / x, 0.0)
        X1 = np.where(x > 1e-9, 2 * struve(1, x) / x, 0.0)
    return RHO0 * C0 * S * (R1 + 1j * X1)


def baffle_outline(center, axis, lo, hi, n=96):
    """Points (n, 3) and weights (n,) along the rectangle of the box face the driver sits on."""
    ai = int(np.argmax(np.abs(axis)))
    u, v = [i for i in range(3) if i != ai]
    corners = [(lo[u], lo[v]), (hi[u], lo[v]), (hi[u], hi[v]), (lo[u], hi[v])]
    per = 2 * ((hi[u] - lo[u]) + (hi[v] - lo[v]))
    pts, wts = [], []
    for (a0, b0), (a1, b1) in zip(corners, corners[1:] + corners[:1]):
        L = np.hypot(a1 - a0, b1 - b0)
        m = max(2, int(round(n * L / per)))
        t = (np.arange(m) + 0.5) / m
        for tt in t:
            p = np.array(center, float).copy()
            p[u], p[v] = a0 + (a1 - a0) * tt, b0 + (b1 - b0) * tt
            pts.append(p)
            wts.append(L / m / per)
    return np.array(pts), np.array(wts)


def _field(center, axis, a, k, w, pts, edges, ewts):
    """Pressure at pts (nobs,) per unit piston velocity, all frequencies: (nf, nobs)."""
    S = np.pi * a * a
    n = np.asarray(axis, float) / np.linalg.norm(axis)
    d = pts - center
    r = np.linalg.norm(d, axis=1)
    cos_t = (d @ n) / r
    sin_t = np.sqrt(np.clip(1 - cos_t ** 2, 0, 1))
    front = cos_t > 0
    A = 1j * w * RHO0 * S / (2 * np.pi)                        # (nf,)
    direct = np.zeros((len(k), len(pts)), complex)
    direct[:, front] = (A[:, None] * np.exp(-1j * np.outer(k, r[front])) / r[front]
                        * _piston_dir(np.outer(k, a * sin_t[front])))
    # edge diffraction: incident (grazing) sound at each edge point, re-radiated with weight -1/2 on the lit side
    # (in front of the face) and +1/2 in its shadow (behind it): across the shadow boundary the diffracted wave jumps
    # by the whole incident wave, so a small box radiates the same in-phase monopole all round at low frequency
    # (direct - 1/2 in front, +1/2 behind). (Until 2026-12-13 it was -1/2 everywhere: anything heard from behind
    # its own panel, a rear port or radiator or the back of a polar, had its polarity inverted at low frequency.)
    rse = np.linalg.norm(edges - center, axis=1)                # source -> edge
    rex = np.linalg.norm(pts[:, None, :] - edges[None, :, :], axis=2)  # (nobs, nedge)
    graze = _piston_dir(np.outer(k, a * np.ones_like(rse)))     # (nf, nedge): the piston's level at 90 deg
    inc = A[:, None] * np.exp(-1j * np.outer(k, rse)) * graze * ewts[None, :]   # (nf, nedge), 1/r_se removed
    diff = np.einsum("fe,foe->fo", inc, np.exp(-1j * k[:, None, None] * rex[None]) / rex[None])
    return direct + np.where(front, -0.5, 0.5)[None, :] * diff


def throat_pt(placements, kinds, freqs):
    """(nf, nc): mean throat pressure per unit p_s of a matched source into a baffled piston's radiation load,
    Pt = z_L / (rho c + z_L), z_L = Zr / S (the analytic model's compression drivers)."""
    f = np.asarray(freqs, float)
    k = 2 * np.pi * f / C0
    cols = []
    for j, pl in enumerate(placements):
        if kinds[j] == "compression":
            zL = radiation_impedance(pl.radius, k) / (np.pi * pl.radius ** 2)
            cols.append(zL / (RHO0 * C0 + zL))
    return np.stack(cols, axis=1) if cols else np.zeros((len(f), 0), complex)


def hf_transfer(placements, kinds, obs, freqs, box_lo, box_hi, image_points=None):
    """Za (nf, nw, nw), D (nf, nw, nc), H (nf, nobs, nsrc) for the analytic model at `freqs`."""
    f = np.asarray(freqs, float)
    w = 2 * np.pi * f
    k = w / C0
    widx = [j for j, kd in enumerate(kinds) if kd != "compression"]
    cidx = [j for j, kd in enumerate(kinds) if kd == "compression"]
    pts = obs.points()
    groups = image_points(pts, obs.planes) if (obs.planes and image_points) else [pts]
    nf, ns = len(f), len(placements)
    H = np.zeros((nf, len(pts), ns), complex)
    for j, pl in enumerate(placements):
        c = np.asarray(pl.front_center, float)
        edges, ewts = baffle_outline(c, pl.axis, box_lo, box_hi)
        for q in groups:
            H[:, :, j] += _field(c, pl.axis, pl.radius, k, w, np.asarray(q, float), edges, ewts)
        if kinds[j] == "compression":   # unit source pressure p_s behind the matched rho c source impedance,
            S = np.pi * pl.radius ** 2   # into the throat's radiation load: u = p_s / (rho c + Zr / S)
            H[:, :, j] /= (RHO0 * C0 + radiation_impedance(pl.radius, k) / S)[:, None]
    Za = np.zeros((nf, len(widx), len(widx)), complex)
    for r_, j in enumerate(widx):
        pl = placements[j]
        Zr = radiation_impedance(pl.radius, k)
        Za[:, r_, r_] = Zr * (1.0 if pl.one_sided else 2.0)     # rear into the box: about the same load
        for c_, jj in enumerate(widx):
            if jj == j:
                continue
            q = placements[jj]
            dvec = np.asarray(q.front_center, float) - np.asarray(pl.front_center, float)
            dist = float(np.linalg.norm(dvec))
            same_baffle = abs(np.dot(np.asarray(pl.axis, float), np.asarray(q.axis, float))) > 0.99
            if dist > 1e-6 and same_baffle:
                Si, Sj = np.pi * pl.radius ** 2, np.pi * q.radius ** 2
                Za[:, r_, c_] = 1j * w * RHO0 * Si * Sj * np.exp(-1j * k * dist) / (2 * np.pi * dist)
    D = np.zeros((nf, len(widx), len(cidx)), complex)
    return Za, D, H
