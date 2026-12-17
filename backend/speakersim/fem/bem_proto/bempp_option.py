"""A3 option A prototype: the same radiation problem solved with bempp-cl (MIT).

Galerkin on the same flat-triangle surface mesh as fem/bem.py:
  * pressure p in continuous P1 (vertex values), normal velocity / q = dp/dn in DP0 (one value per triangle, so the
    cone and port patches are exactly fem/bem.py's);
  * Burton-Miller with bempp's Helmholtz hypersingular operator. In bempp's conventions (e^{-iwt},
    G = e^{ikR} / 4 pi R, normal out of the cabinet) the exterior traces satisfy
        (1/2 I - K) p = -V q            and          W p = -(1/2 I + K') q
    and the combination (1/2 I - K + eta W) p = -(V + eta (1/2 I + K')) q, eta = i / k, has no irregular
    frequencies;
  * q = i w rho v_n in bempp's time convention; results are conjugated back to SimCaste's e^{+jwt};
  * assembler "dense" (Numba kernels on macOS: bempp-cl never uses OpenCL on Darwin) or "fmm" (needs exafmm-t,
    which is not on PyPI, needs FFTW3 (GPL) and is not supported with clang: not usable for SimCaste);
  * the dense weak forms are solved by LU (or GMRES); the far field by bempp's potential operators.

Prototype only (A3, decision D6): not used by the product.
"""
from __future__ import annotations

import time

import numpy as np

from ...constants import C0, RHO0


def _bempp():
    import bempp_cl.api as bempp
    return bempp


class Solver:
    def __init__(self, V, F, f: float, assembler: str = "dense", precision: str = "double", eta_sign: float = 1.0):
        bempp = _bempp()
        from bempp_cl.api.operators.boundary import helmholtz, sparse
        t0 = time.perf_counter()
        self.f = f
        w = 2 * np.pi * f
        self.k = k = w / C0
        self.grid = bempp.Grid(np.asarray(V, float).T.copy(), np.asarray(F, np.uint32).T.copy())
        self.p1 = bempp.function_space(self.grid, "P", 1)
        self.dp0 = bempp.function_space(self.grid, "DP", 0)
        P1, DP0 = self.p1, self.dp0
        eta = eta_sign * 1j / k
        kw = dict(assembler=assembler, precision=precision)
        I11 = sparse.identity(P1, P1, P1)
        K = helmholtz.double_layer(P1, P1, P1, k, **kw)
        Wh = helmholtz.hypersingular(P1, P1, P1, k, **kw)
        Vs = helmholtz.single_layer(DP0, P1, P1, k, **kw)
        Kp = helmholtz.adjoint_double_layer(DP0, P1, P1, k, **kw)
        I01 = sparse.identity(DP0, P1, P1)
        self.lhs = 0.5 * I11 - K + eta * Wh
        self.rhs_op = -(Vs + eta * (0.5 * I01 + Kp))
        self.assembler = assembler
        if assembler == "dense":
            t1 = time.perf_counter()
            self.Lw = np.asarray(self.lhs.weak_form().A)
            self.Rw = np.asarray(self.rhs_op.weak_form().A)
            t2 = time.perf_counter()
            import scipy.linalg as sla
            self.lu = sla.lu_factor(self.Lw, check_finite=False)
            t3 = time.perf_counter()
            self.timings = {"setup_s": t1 - t0, "assembly_s": t2 - t1, "lu_s": t3 - t2}
            self.nbytes = self.Lw.nbytes + self.Rw.nbytes + self.lu[0].nbytes
        else:
            self.timings = {"setup_s": time.perf_counter() - t0}
            self.nbytes = 0

    @property
    def ndofs(self):
        return self.p1.global_dof_count

    def solve(self, vn):
        """P1 vertex pressures (nv, ncols) for outward normal velocities vn (ntri, ncols), e^{+jwt}."""
        import scipy.linalg as sla
        t0 = time.perf_counter()
        vn = np.asarray(vn, complex).reshape(self.dp0.global_dof_count, -1)
        q = 1j * 2 * np.pi * self.f * RHO0 * np.conj(vn)          # bempp's e^{-iwt}
        if self.assembler == "dense":
            p = sla.lu_solve(self.lu, self.Rw @ q, check_finite=False)
        else:
            from scipy.sparse.linalg import gmres, LinearOperator
            Lw, Rw = self.lhs.weak_form(), self.rhs_op.weak_form()
            n = self.ndofs
            p = np.empty((n, q.shape[1]), complex)
            self.iters = []
            for c in range(q.shape[1]):
                it = [0]
                x, info = gmres(LinearOperator((n, n), matvec=Lw.matvec, dtype=complex), Rw.matvec(q[:, c]),
                                rtol=1e-6, restart=200, callback=lambda r: it.__setitem__(0, it[0] + 1),
                                callback_type="pr_norm")
                p[:, c] = x
                self.iters.append(it[0])
        self._p, self._q = p, q
        self.timings["solve_s"] = time.perf_counter() - t0
        return np.conj(p)

    def element_mean(self, p_vertex):
        """Vertex values averaged onto each triangle (to compare with collocation at the centroids)."""
        F = self.grid.elements.T
        idx = self.p1.local2global if hasattr(self.p1, "local2global") else F
        return np.asarray(p_vertex)[idx].mean(axis=1)

    def field(self, pts):
        """Exterior pressure at points (no, 3), for the last solve, e^{+jwt}."""
        bempp = _bempp()
        from bempp_cl.api.operators.potential import helmholtz as pot
        pts = np.asarray(pts, float).T.copy()
        out = []
        for c in range(self._p.shape[1]):
            gp = bempp.GridFunction(self.p1, coefficients=self._p[:, c])
            gq = bempp.GridFunction(self.dp0, coefficients=self._q[:, c])
            u = pot.double_layer(self.p1, pts, self.k).evaluate(gp) - pot.single_layer(self.dp0, pts, self.k).evaluate(gq)
            out.append(np.conj(u.ravel()))
        return np.array(out).T
