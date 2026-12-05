"""Box resonances: eigenmodes of the 3D acoustic model (SweepSettings.engines["modes"]).

The FEM system A(w) = K + j w C - w^2 M (+ frequency-dependent parts: porous fill, lining, wall losses, the exact
boundary, the PML) is singular at the complex resonance frequencies w = w_r + j w_i of the air in and around the
cabinet (e^{+jwt}: a mode rings as e^{j w_r t} e^{-w_i t}). Its quality factor is Q = w_r / (2 w_i).

Near a target frequency s the frequency-dependent parts are frozen at s and the quadratic eigenproblem is
linearised (first companion form, z = [x; w x]):

    [K_s  0] z = w [-jC  M] z,       K_s = A(s) - j s C + s^2 M  (so the pencil is exact at w = s)
    [0    I]       [ I   0]

and solved by shift-invert Arnoldi around s (ARPACK). The shifted solve reduces to one solve with A(s) itself
(the same factorisation the frequency sweep uses):  A(s) u1 = r1 + s M r2,  u2 = r2 + s u1.

Modes are kept when they ring (Q >= Q_MIN) and most of their energy is inside the cabinet (the air ball around it
has its own heavily damped "modes", which are artefacts of the truncation).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import numpy as np
import scipy.sparse.linalg as spla

from ..constants import C0, RHO0

log = logging.getLogger("speakersim.modes")
Q_MIN = 1.5
INSIDE_MIN = 0.6     # share of the mode's energy that must be inside the cabinet


@dataclass
class ModeSet:
    freqs: np.ndarray          # (n,) resonance frequency, Hz
    q: np.ndarray              # (n,) quality factor
    inside: np.ndarray         # (n,) share of the energy inside the cabinet
    shapes: np.ndarray         # (n, nverts) complex pressure at the mesh vertices (normalised, max |p| = 1)
    where: list                # (n,) short description of where the mode lives

    def save(self, path):
        np.savez_compressed(path, freqs=self.freqs, q=self.q, inside=self.inside,
                            shapes=self.shapes.astype(np.complex64), where=np.array(self.where, dtype=object))

    @staticmethod
    def load(path):
        d = np.load(path, allow_pickle=True)
        return ModeSet(d["freqs"], d["q"], d["inside"], d["shapes"], list(d["where"]))


def _parts(model):
    """(M, C): the w^2 and j w parts of the system that are exactly polynomial."""
    M = None
    for mat, _K, Mr in model.regions:
        kap = RHO0 * C0 ** 2 if mat is None else None
        if kap is None:
            continue
        M = Mr / kap if M is None else M + Mr / kap
    C = model.B_outer / (RHO0 * C0)
    for B in model.B_throat.values():
        C = C + B / (RHO0 * C0)
    if getattr(model, "cabinet_beta", 0.0):
        C = C + model.M_cab * (model.cabinet_beta / (RHO0 * C0))
    return M.tocsr(), C.tocsr()


def _vertex_weights(model):
    """Lumped volume per mesh vertex (for energy shares)."""
    P, T = model.mesh.points, model.mesh.tets
    v = np.abs(np.einsum("ij,ij->i", P[T[:, 1]] - P[T[:, 0]],
                         np.cross(P[T[:, 2]] - P[T[:, 0]], P[T[:, 3]] - P[T[:, 0]]))) / 6
    w = np.zeros(len(P))
    np.add.at(w, T.ravel(), np.repeat(v / 4, 4))
    return w


def targets(f_lo: float, f_hi: float, per_octave: float = 1.5) -> list[float]:
    n = max(1, int(np.ceil(np.log2(f_hi / f_lo) * per_octave)))
    return list(np.geomspace(f_lo, f_hi, n + 1)[:-1] * 2 ** (0.5 / per_octave))


def find_modes(model, f_lo: float, f_hi: float, inside_mask: np.ndarray, count: int = 12,
               describe=None, progress=None) -> ModeSet:
    """Resonances between f_lo and f_hi (at most `count`, lowest first). inside_mask: (nverts,) bool, vertices
    inside the cabinet. describe(shape) -> str names where a mode lives (optional)."""
    t0 = time.time()
    M, C = _parts(model)
    n = model.ndofs
    vd = model.vertex_dofs()
    wv = _vertex_weights(model)
    found = []          # (w complex, x)
    ts = targets(f_lo, f_hi)
    for it, ft in enumerate(ts):
        s = 2 * np.pi * ft
        lu = model.factor(ft)

        def op(z):
            r1, r2 = z[:n], z[n:]
            b1 = -1j * (C @ r1) + M @ r2          # B z, first block
            b2 = r1                               # B z, second block
            u1 = lu.solve(b1 + s * (M @ b2))
            return np.concatenate([u1, b2 + s * u1])
        OP = spla.LinearOperator((2 * n, 2 * n), matvec=op, dtype=complex)
        k = min(max(6, count // max(1, len(ts)) + 4), 2 * n - 2)
        try:
            nu, Z = spla.eigs(OP, k=k, which="LM", tol=1e-6, maxiter=400)
        except spla.ArpackNoConvergence as e:
            nu, Z = e.eigenvalues, e.eigenvectors
        if hasattr(lu, "free"):
            lu.free()
        for j in range(len(nu)):
            if abs(nu[j]) < 1e-30:
                continue
            w = s + 1.0 / nu[j]
            if w.real <= 0:
                continue
            found.append((w, Z[:n, j]))
        if progress:
            progress(it + 1, len(ts))
    # dedupe, filter, sort
    out = []
    for w, x in sorted(found, key=lambda t: t[0].real):
        f = w.real / (2 * np.pi)
        if not (f_lo * 0.97 <= f <= f_hi * 1.03):
            continue
        q = w.real / (2 * abs(w.imag)) if abs(w.imag) > 1e-12 else 1e4
        pv = x[vd]
        e = np.abs(pv) ** 2 * wv
        share = float(e[inside_mask].sum() / max(e.sum(), 1e-300))
        if q < Q_MIN or share < INSIDE_MIN:
            continue
        dup = None
        for i_, o in enumerate(out):                   # the same mode found twice (two targets, or a spurious twin)
            if abs(o[0] - f) / f < 0.03:
                c = abs(np.vdot(o[3] * wv, pv)) / (np.sqrt(np.vdot(o[3] * wv, o[3]).real * np.vdot(pv * wv, pv).real)
                                                   + 1e-300)
                if c > 0.9:
                    dup = i_
                    break
        if dup is not None:
            if q > out[dup][1]:
                out[dup] = (f, q, share, pv)
            continue
        out.append((f, q, share, pv))
    out = out[:count]
    shapes = np.array([pv / (np.abs(pv).max() or 1.0) for *_x, pv in out]) if out else np.zeros((0, len(vd)), complex)
    # fix the phase: the largest value real and positive
    for i in range(len(shapes)):
        j = int(np.argmax(np.abs(shapes[i])))
        shapes[i] *= np.exp(-1j * np.angle(shapes[i][j]))
    where = [describe(s) if describe else "" for s in shapes]
    log.info("found %d box resonances between %.0f and %.0f Hz in %.1f s", len(out), f_lo, f_hi, time.time() - t0)
    return ModeSet(np.array([o[0] for o in out]), np.array([o[1] for o in out]), np.array([o[2] for o in out]),
                   shapes, where)
