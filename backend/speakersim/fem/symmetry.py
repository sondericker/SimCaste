"""Splitting the FEM system by mirror symmetry (improvement plan A1).

On a mesh that is its own mirror image (geometry/mirror.py) the reflection only permutes the unknowns, and the system
matrix commutes with that permutation. In the basis of even and odd combinations of mirrored unknowns the system
falls apart into independent parts of about half the size (four quarter-size parts with two planes):

    S_s^T A S_s y_s = S_s^T b,      P = sum_s S_s y_s,      S_s^T S_s = 1

This is exact (no new approximation): losses, damping, cone flex, throats and the outside boundary are all included,
because the projection acts on the assembled matrices. A part whose right-hand side vanishes is skipped: a driver on
the plane only excites the even part. A mirrored pair of drivers excites both parts, with the same right-hand side up
to the sign, so each part is solved for one of them only.

parts() checks numerically that the matrices really commute with the reflection (damping zones or anything else that
isn't symmetric shows there) and returns None otherwise: the model is then solved whole.
"""
from __future__ import annotations

import itertools
import logging

import numpy as np
import scipy.sparse as sp

from .solver import FEMModel

log = logging.getLogger("speakersim.sweep")
CHECK_TOL = 1e-7          # largest allowed asymmetry of a row, relative to the size of that row's terms


def permutations(model):
    """One permutation of the unknowns per mirror plane of the mesh (perm[i] = the mirror image of i), or None."""
    from scipy.spatial import cKDTree
    planes = model.mesh.info.get("mirror") or []
    X = model.probe_basis.doflocs.T            # on the straight mesh: edge unknowns at the true edge midpoints
    tree = cKDTree(X)
    out = []
    for axis, at in planes:
        Y = X.copy()
        Y[:, axis] = 2 * at - Y[:, axis]
        d, j = tree.query(Y)
        if d.max() > 1e-7 or not np.array_equal(j[j], np.arange(len(X))):
            return None
        out.append(j)
    return out or None


def _bases(perms, n):
    """[(signs, S)]: for every combination of even (+1) / odd (-1) per plane, the sparse orthonormal basis S."""
    group = [(np.arange(n), ())]
    for k, p in enumerate(perms):
        group += [(p[g], s + (k,)) for g, s in group]
    rep = np.min([g for g, _s in group], axis=0)
    reps = np.where(rep == np.arange(n))[0]
    out = []
    for signs in itertools.product((1, -1), repeat=len(perms)):
        rows = np.concatenate([g[reps] for g, _s in group])
        vals = np.concatenate([np.full(len(reps), float(np.prod([signs[k] for k in s]) if s else 1.0))
                               for _g, s in group])
        cols = np.tile(np.arange(len(reps)), len(group))
        S = sp.csc_matrix((vals, (rows, cols)), shape=(n, len(reps)))
        nrm = np.sqrt(np.asarray(S.multiply(S).sum(axis=0)).ravel())
        keep = nrm > 1e-12
        out.append((signs, (S[:, keep] @ sp.diags(1.0 / nrm[keep])).tocsc()))
    return out


class Part(FEMModel):
    """One symmetry part of a FEMModel: the same solve interface (factor, operator, rhs, affine...) on its own
    unknowns. rhs() holds only the independent columns; lift() gives the field of every source on the full mesh."""

    def __init__(self, base: FEMModel, signs, S, columns):      # noqa: D107 - not FEMModel's own set-up
        self.base = base
        self.signs = signs
        self.S = S
        self.St = S.T.tocsr()
        self.ndofs = S.shape[1]
        self.mesh = base.mesh
        self.active, self.columns = columns       # the solved sources; per source (index into active, sign) or None
        self.sources = [base.sources[j] for j in self.active]
        self._affine = False
        lr = base.lowrank(100.0)
        self.U_dtn = None
        if lr is not None:
            U = (self.St @ lr[0]).tocsc()
            size = np.sqrt(np.asarray(U.multiply(U).sum(axis=0)).ravel())
            full = np.sqrt(np.asarray(lr[0].multiply(lr[0]).sum(axis=0)).ravel())
            self._harm = np.where(size > 1e-9 * full.max())[0]    # the harmonics of this part's parity
            self.U_dtn = U[:, self._harm].tocsr()

    @property
    def backend(self):                       # shared with the whole model (a GPU failure switches every part)
        return self.base.backend

    @backend.setter
    def backend(self, v):
        self.base.backend = v

    def affine(self):
        if self._affine is False:
            t = self.base.affine()
            self._affine = None if t is None else [((self.St @ A @ self.S).tocsr(), th) for A, th in t]
        return self._affine

    def system(self, f):
        if self.affine() is None:
            return (self.St @ self.base.system(f) @ self.S).tocsc()
        return FEMModel.system(self, f)

    def lowrank(self, f):
        if self.U_dtn is None:
            return None
        return self.U_dtn, self.base.lowrank(f)[1][self._harm]

    def rhs(self, f):
        return self.St @ self.base.rhs(f)[:, self.active]

    def lift(self, Y):
        out = np.zeros((self.base.ndofs, len(self.columns)), complex)
        X = self.S @ Y
        for j, c in enumerate(self.columns):
            if c is not None:
                out[:, j] = X[:, c[0]] * c[1]
        return out


def _columns(Bs, full):
    """Which right-hand sides a part needs. Bs: its projected right-hand sides at a few frequencies."""
    n = Bs[0].shape[1]
    active, columns = [], []
    for j in range(n):
        if all(np.linalg.norm(B[:, j]) <= 1e-8 * np.linalg.norm(F[:, j]) for B, F in zip(Bs, full)):
            columns.append(None)
            continue
        hit = None
        for k, a in enumerate(active):
            for sg in (1.0, -1.0):
                if all(np.linalg.norm(B[:, j] - sg * B[:, a]) <= 1e-8 * np.linalg.norm(B[:, j]) for B in Bs):
                    hit = (k, sg)
        if hit is None:
            active.append(j)
            hit = (len(active) - 1, 1.0)
        columns.append(hit)
    return active, columns


def _asymmetry(model, perm, f, x):
    """Largest row-wise change of A x under the reflection, relative to the size of the row's terms."""
    A = model.system(f)
    y, z = A @ x[perm], A @ x
    scale = abs(A) @ np.abs(x)
    e = np.abs(y[perm] - z) / np.maximum(scale, 1e-300)
    return float(e.max())


def parts(model, f_lo: float = 50.0, f_hi: float = 500.0):
    """The symmetry parts to solve, or None to solve the model whole. Kept on the model."""
    if "_sym_parts" in model.__dict__:
        return model._sym_parts
    from ..geometry.mirror import enabled
    ps = None
    if enabled() and model.mesh.info.get("mirror"):
        perms = permutations(model)
        if perms is None:
            log.info("symmetry: the mesh isn't mirrored node by node; solving the whole model")
        else:
            # only the planes the system really has (a lined side wall, fill in one half... break one)
            x = np.random.default_rng(0).standard_normal(model.ndofs)
            x = x + 1j * x[::-1]
            good = [p for p in perms if max(_asymmetry(model, p, f, x) for f in (f_lo, f_hi)) < CHECK_TOL]
            if len(good) < len(perms):
                log.info("symmetry: the damping or losses aren't symmetric about %s",
                         "any plane; solving the whole model" if not good else "one plane")
            if good:
                full = [model.rhs(f) for f in (f_lo, f_hi)]
                ps = []
                for signs, S in _bases(good, model.ndofs):
                    cols = _columns([S.T @ F for F in full], full)
                    if cols[0]:
                        ps.append(Part(model, signs, S, cols))
                log.info("symmetry: %s unknowns solved as %s", f"{model.ndofs:,}",
                         " + ".join(f"{p.ndofs:,} ({'/'.join('even' if s > 0 else 'odd' for s in p.signs)})"
                                    for p in ps))
    model._sym_parts = ps
    return ps
