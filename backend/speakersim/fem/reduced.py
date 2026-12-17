"""Reduced-basis frequency sweeps (improvement plan A2).

The FEM system is a short sum of fixed sparse matrices with scalar frequency functions,

    A(f) = sum_q theta_q(f) A_q  (+ U diag(c(f)) U^T, the exact boundary's low-rank part)

(FEMModel.affine / lowrank), and so is the right-hand side. Within one frequency group the solutions for all
sources lie close to a low-dimensional space, so:

  1. Solve exactly at the group's factorisation frequency, then at a few frequencies chosen greedily (below). The
     orthonormalised solutions span V (all sources together).
  2. Project each term once: A_q,r = V^T A_q V (small dense matrices; Galerkin with the plain transpose keeps the
     complex-symmetric structure, which makes the driver forces - "compliant" outputs - converge quadratically).
  3. At any other frequency solve the small system  sum_q theta_q(f) A_q,r y = V^T b(f)  and take P = V y.

Greedy choice and stop: the residual ||A(f) V y - b(f)|| of the full system is evaluated cheaply at every member
(the products A_q V are kept); full solves are added at the largest local maxima of that residual, several in
parallel. Each new full solve is first predicted by the reduced model: when every prediction in a round is within
`tol` of the exact field, the basis is good enough and the round's snapshots join the basis for the final
evaluation. A member that is a snapshot keeps its exact field.

The full solves are GMRES preconditioned by the group's factorisation (as before), so the number of expensive
triangular solves drops from (members x iterations) to (snapshots x iterations).
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

log = logging.getLogger("speakersim.reduced")

TOL = 1e-5            # relative field error at the round's snapshots that ends the enrichment
MIN_MEMBERS = 5       # fewer frequencies in a group: plain preconditioned solves are as cheap
MAX_MEMORY = 1.5e9    # bytes for V and the products A_q V; above it the group falls back to the plain method


def applicable(model, n_members: int) -> bool:
    if n_members < MIN_MEMBERS or model.affine() is None:
        return False
    nq = len(model.affine()) + 1
    est = model.ndofs * 16 * (nq + 1) * min(n_members, 12) * max(1, len(model.sources))
    return est < MAX_MEMORY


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

    def evaluate(self, f, want_residual=True):
        """(y, b, relative residual per source) at f."""
        m = self.model
        th = [complex(t(f)) for _A, t in self.terms]
        Ar = sum(t * A for t, A in zip(th, self.Ar))
        c = None
        if self.U is not None:
            c = m.lowrank(f)[1]
            Ar = Ar + self.W.T @ (c[:, None] * self.W)
        b = m.rhs(f)
        y = np.linalg.solve(Ar, self.V.T @ b)
        if not want_residual:
            return y, b, None
        r = -b
        for t, AVq in zip(th, self.AV):
            r = r + t * (AVq @ y)
        if c is not None:
            r = r + self.U @ (c[:, None] * (self.W @ y))
        nb = np.maximum(np.linalg.norm(b, axis=0), 1e-300)
        return y, b, np.linalg.norm(r, axis=0) / nb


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


def solve_group(model, members, lu, fc, exact_solve, workers=1, tol=TOL):
    """Fields for every member frequency of one group: {f: P}, plus stats.

    exact_solve(f) -> (P, seconds, gmres_iterations): the group's usual preconditioned full solve."""
    t0 = time.time()
    B = _Basis(model)
    rhs_c = model.rhs(fc)
    P0 = lu.solve(rhs_c) if type(lu).__name__ == "AugLU" else np.column_stack(
        [lu.solve(rhs_c[:, j]) for j in range(rhs_c.shape[1])])
    B.add(P0)
    exact = {}
    iters = 0
    rounds = 0
    members = sorted(float(f) for f in members)
    while True:
        rounds += 1
        todo = [f for f in members if f not in exact]
        if not todo:
            break
        res = np.array([B.evaluate(f)[2].max() for f in todo])
        pick = [todo[i] for i in _peaks(todo, res, max(1, workers))]
        pred = {f: B.V @ B.evaluate(f, want_residual=False)[0] for f in pick}
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(pick)))) as ex:
            got = list(ex.map(exact_solve, pick))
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
    stats = {"snapshots": len(exact), "basis": B.size, "rounds": rounds, "gmres_iterations": iters,
             "seconds": time.time() - t0}
    log.info("reduced group %.1f-%.1f Hz: %d of %d frequencies solved in full (basis %d, %d rounds)",
             members[0], members[-1], len(exact), len(members), B.size, rounds)
    return out, stats
