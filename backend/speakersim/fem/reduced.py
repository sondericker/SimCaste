"""Reduced-basis frequency sweeps (improvement plan A2).

The FEM system is a short sum of fixed sparse matrices with scalar frequency functions,

    A(f) = sum_q theta_q(f) A_q  (+ U diag(c(f)) U^T, the exact boundary's low-rank part)

(FEMModel.affine / lowrank). Within one frequency group the solutions for all sources lie close to a
low-dimensional space V, so every member is solved in that space: the small system
sum_q theta_q(f) (V^T A_q V) y = V^T b(f), then P = V y (Galerkin with the plain transpose keeps the complex-symmetric
structure, so the driver forces converge quadratically).

Building V (solve_group):
  1. Start from the solve at the group's factorisation frequency.
  2. Each round, the full-system residual r(f) = A(f) V y - b(f) is evaluated at every member (batched; the
     products A_q V are kept), and at the few members where it peaks one solve with the group's factorisation
     gives the correction d = LU^-1 r. That is one preconditioned step: |d| / |P| estimates the error there, and d
     joins V. Stop when every picked member's estimate is below TOL.
  3. If the basis reaches its memory cap first, full preconditioned GMRES solves (the plain grouped method) take
     over at the worst members until predictions match them.

So a group of 37 frequencies costs one factorisation and about a dozen triangular solves instead of 37 GMRES
solves of 10-30 iterations each, and a later sweep of extra frequencies inside the group (the points around sharp
resonances) continues the same basis (run_sweep keeps the groups on the model until release_reduced).

Measured on the benchmark cases (M2, 2026-12-17): whole runs 1.7-3.3x faster, the extra resonance points ~50x;
SPL within 0.005 dB and Za within 3e-8 of the plain method.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

log = logging.getLogger("speakersim.reduced")

TOL = 1e-6            # relative field error at the round's snapshots that ends the enrichment
MAX_BASIS = 80        # cheap enrichment gives up here and full solves take over
MIN_BASIS = 16        # a model so big that fewer basis vectors fit in MAX_MEMORY uses the plain method
MIN_MEMBERS = 12      # fewer frequencies in a group: plain preconditioned solves are as cheap
MAX_MEMORY = 1.0e9    # bytes for V and the products A_q V of one group (caps the basis size)


def max_basis(model) -> int:
    """The basis size that keeps V and the products A_q V within MAX_MEMORY."""
    terms = model.affine()
    if terms is None:
        return 0
    return int(min(MAX_BASIS, MAX_MEMORY // (model.ndofs * 16 * (len(terms) + 2))))


def applicable(model, n_members: int) -> bool:
    if n_members < MIN_MEMBERS or model.affine() is None:
        return False
    return max_basis(model) >= MIN_BASIS


class _Basis:
    """V (orthonormal columns), the products A_q V, their projections V^T A_q V and the low-rank pieces."""

    def __init__(self, model):
        self.model = model
        self.terms = model.affine()
        lr = model.lowrank(1.0)
        self.U = None
        if lr is not None:
            self.U = lr[0].tocsc()
            self.Ut = lr[0].T.tocsr()
        n = model.ndofs
        self.V = np.zeros((n, 0), complex)
        self._at = {}                                # f -> (theta_q, low-rank c, rhs): fixed per frequency
        self.AV = [np.zeros((n, 0), complex) for _ in self.terms]

    @property
    def size(self):
        return self.V.shape[1]

    def add(self, P):
        """Orthonormalise the columns of P against V (twice, for stability) and append the new directions."""
        X = np.array(P, complex, copy=True)
        nrm0 = np.linalg.norm(X, axis=0)
        for _ in range(2):
            if self.size:
                X -= self.V @ (self.V.conj().T @ X)
        keep = []
        for j in range(X.shape[1]):
            x = X[:, j]
            for k in keep:                       # against the new columns already kept
                x = x - X[:, k] * np.vdot(X[:, k], x)
            nx = np.linalg.norm(x)
            if nrm0[j] > 0 and nx > 1e-9 * nrm0[j]:
                X[:, j] = x / nx
                keep.append(j)
        if not keep:
            return 0
        Xn = X[:, keep]
        self.V = np.hstack([self.V, Xn])
        for q, (Aq, _th) in enumerate(self.terms):
            self.AV[q] = np.hstack([self.AV[q], Aq @ Xn])
        self._project()
        return len(keep)

    def _project(self):
        Vt = self.V.T
        self.Ar = [Vt @ AVq for AVq in self.AV]
        if self.U is not None:
            self.W = self.Ut @ self.V                # (r, n_basis)

    def evaluate(self, f, want_residual=True, vector=False):
        """(y, b, relative residual per source) at f; vector=True: the residual itself (n, sources) instead."""
        m = self.model
        if f not in self._at:
            self._at[f] = ([complex(t(f)) for _A, t in self.terms],
                           m.lowrank(f)[1] if self.U is not None else None, m.rhs(f))
        th, c, b = self._at[f]
        Ar = sum(t * A for t, A in zip(th, self.Ar))
        if c is not None:
            Ar = Ar + self.W.T @ (c[:, None] * self.W)
        y = np.linalg.solve(Ar, self.V.T @ b)
        if not want_residual:
            return y, b, None
        r = -b
        for t, AVq in zip(th, self.AV):
            r = r + t * (AVq @ y)
        if c is not None:
            r = r + self.U @ (c[:, None] * (self.W @ y))
        if vector:
            return y, b, r
        nb = np.maximum(np.linalg.norm(b, axis=0), 1e-300)
        return y, b, np.linalg.norm(r, axis=0) / nb


def _norms(B, fs, block=16):
    """Relative residual (largest over sources) at every frequency in fs, batched: the products A_q V Y for a block
    of members at once (matrix-matrix, not one matrix-vector product per member and term)."""
    out = np.zeros(len(fs))
    for i0 in range(0, len(fs), block):
        fb = fs[i0:i0 + block]
        ys, bs, ths, cs = [], [], [], []
        for f in fb:
            y, b, _ = B.evaluate(f, want_residual=False)
            th, c, _b = B._at[f]
            ys.append(y)
            bs.append(b)
            ths.append(th)
            cs.append(c)
        s = ys[0].shape[1]
        R = -np.hstack(bs)                                            # (n, members x sources)
        for q, AVq in enumerate(B.AV):
            Yq = np.hstack([th[q] * y for th, y in zip(ths, ys)])
            R += AVq @ Yq
        if B.U is not None:
            Z = np.hstack([c[:, None] * (B.W @ y) for c, y in zip(cs, ys)])
            R += B.U @ Z
        nr = np.linalg.norm(R, axis=0).reshape(len(fb), s)
        nb = np.maximum(np.linalg.norm(np.hstack(bs), axis=0), 1e-300).reshape(len(fb), s)
        out[i0:i0 + len(fb)] = (nr / nb).max(axis=1)
    return out


def _lu_solve(lu, R):
    if type(lu).__name__ == "AugLU":
        return lu.solve(R)
    return np.column_stack([lu.solve(R[:, j]) for j in range(R.shape[1])])


def _peaks(fs, res, k):
    """Up to k members at local maxima of the residual, largest first."""
    order = []
    n = len(fs)
    for i in range(n):
        left = res[i - 1] if i > 0 else -np.inf
        right = res[i + 1] if i < n - 1 else -np.inf
        if res[i] >= left and res[i] >= right:
            order.append(i)
    order.sort(key=lambda i: -res[i])
    return order[:k]


def solve_group(model, members, lu, fc, exact_solve, workers=1, tol=TOL, basis=None):
    """Fields for every member frequency of one group: {f: P}, plus stats.

    exact_solve(f) -> (P, seconds, gmres_iterations): the group's usual preconditioned full solve.
    basis: the _Basis of an earlier call on the same group (same lu): it is extended for the new members (the
    extra frequencies around sharp resonances); stats["basis_obj"] is the basis to pass next time."""
    t0 = time.time()
    if basis is None:
        B = _Basis(model)
        B.add(_lu_solve(lu, model.rhs(fc)))
    else:
        B = basis
    exact = {}
    iters = 0
    rounds = 0
    t_full = 0.0
    members = sorted(float(f) for f in members)
    # 1. cheap enrichment: at the members where the reduced model is worst, one solve with the group's factorisation
    #    turns the residual into a correction d = LU^-1 r (one preconditioned step); d estimates the error there and
    #    joins the basis. Stops when every picked member's estimated error is below tol.
    k = max(4, workers)
    tt = [0.0, 0.0, 0.0]
    converged = False
    est = np.inf
    cap = max_basis(model)
    while B.size + k <= cap:
        rounds += 1
        ta = time.time()
        res = _norms(B, members)
        pick = [members[i] for i in _peaks(members, res, k)]
        ev = [B.evaluate(f, vector=True) for f in pick]
        tb = time.time()
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(pick)))) as ex:
            ds = list(ex.map(lambda e: _lu_solve(lu, e[2]), ev))
        tc = time.time()
        tt[0] += tb - ta
        tt[1] += tc - tb
        est = 0.0
        for (y, _b, _r), d in zip(ev, ds):
            P = B.V @ y
            est = max(est, float(np.max(np.linalg.norm(d, axis=0) / np.maximum(np.linalg.norm(P, axis=0), 1e-300))))
        log.debug("reduced group %.1f-%.1f Hz round %d: basis %d, estimated error %.2e", members[0], members[-1],
                  rounds, B.size, est)
        if est < tol:
            converged = True
            break
        n_add = B.add(np.column_stack(ds))
        tt[2] += time.time() - tc
        if n_add == 0:
            break
    while not converged:
        rounds += 1
        todo = [f for f in members if f not in exact]
        if not todo:
            break
        res = np.array([B.evaluate(f)[2].max() for f in todo])
        pick = [todo[i] for i in _peaks(todo, res, max(1, workers))]
        pred = {f: B.V @ B.evaluate(f, want_residual=False)[0] for f in pick}
        t1 = time.time()
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(pick)))) as ex:
            got = list(ex.map(exact_solve, pick))
        t_full += time.time() - t1
        err = 0.0
        for f, (P, _tl, it) in zip(pick, got):
            exact[f] = P
            iters += it
            nP = np.linalg.norm(P)
            err = max(err, np.linalg.norm(pred[f] - P) / max(nP, 1e-300))
        for f in pick:
            B.add(exact[f])
        log.debug("reduced group %.1f-%.1f Hz round %d: %d snapshots, basis %d, worst error %.2e",
                  members[0], members[-1], rounds, len(exact), B.size, err)
        if err < tol:
            break
    out = {}
    for f in members:
        out[f] = exact[f] if f in exact else B.V @ B.evaluate(f, want_residual=False)[0]
    stats = {"snapshots": len(exact), "basis": B.size, "rounds": rounds, "gmres_iterations": iters, "estimate": est,
             "seconds": time.time() - t0, "full_s": t_full, "basis_obj": B}
    log.info("reduced group %.1f-%.1f Hz: %d of %d frequencies solved in full (basis %d, %d rounds; %.2f s, "
             "%.2f s of it full solves; checks %.2f, corrections %.2f, basis %.2f)", members[0], members[-1], len(exact),
             len(members), B.size, rounds, stats["seconds"], t_full, *tt)
    return out, stats
