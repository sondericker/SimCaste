"""Outside-air treatments for the 3D FEM (SweepSettings.exterior).

The FEM solves the air inside the cabinet and a ball of air around it. What happens at the edge of that ball decides
how big the ball must be:

* ``sphere`` (standard): first-order Bayliss-Turkel absorbing condition  dp/dn = -(jk + 1/R) p  on a sphere well
  clear of the cabinet (cabinet half-diagonal + 0.3 m). Exact for the monopole part of the field only, hence the
  generous margin.

* ``dtn`` (exact boundary): the exact Dirichlet-to-Neumann map of the outside air on a sphere that just clears the
  cabinet (Keller & Givoli 1989). Outside the sphere the field is a sum of outgoing spherical waves
  p = sum a_lm h_l(kr) Y_lm, so on the sphere  dp/dn = sum_lm gamma_l p_lm Y_lm,  gamma_l = k h_l'(kR) / h_l(kR)
  (spherical Hankel functions of the second kind, e^{+jwt}). This is what a boundary-element model of the outside
  air gives on a spherical interface, in closed form. Orders l <= L are treated exactly; the rest keep the
  Bayliss-Turkel condition (the "modified DtN"). In the weak form it is a low-rank update of the sparse matrix,

      A = A0 + U diag(c) U^T,   U[:, lm] = integral of phi_i Y_lm over the sphere,
      c_l = -(gamma_l + jk + 1/R) / (rho0 R^2)

  (A0 = the sparse matrix with the Bayliss-Turkel term), solved with the Woodbury identity around the sparse LU of
  A0 (AugLU). The sphere can hug the cabinet, so the air ball holds several times fewer unknowns.

* ``pml`` (perfectly matched layer): a spherical shell R1 < r < R1 + d around a tighter physical ball in which the
  radial coordinate is complex-stretched, r~ = r - (j/w) S(r), S' = sigma(r) = sigma0 ((r - R1)/d)^2, so outgoing
  waves (and the near field) die away without reflecting (Berenger 1994; Collino & Monk 1998). Weak form in the
  shell:  (1/rho0) (Lambda grad p, grad q) - (w^2/kappa0) s_r s_t^2 (p, q)  with
  Lambda = s_r (I - n n^T) + (s_t^2 / s_r) n n^T,  s_r = 1 - j sigma/w,  s_t = r~/r.  The far field is integrated on
  the surface between the physical ball and the shell.
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp

from ..constants import C0, RHO0

EXTERIORS = {"sphere": "Absorbing sphere", "dtn": "Exact boundary (BEM)", "pml": "Perfectly matched layer (PML)"}
SPHERE_MARGIN = 0.30      # m, standard absorbing sphere: clearance around the cabinet
DTN_L_CAP = 22            # highest spherical-harmonic order kept exactly (rank (L+1)^2 = 529)


# ------------------------------------------------------------------ domain sizes
def margins(exterior: str, h: float) -> tuple[float, float]:
    """(clearance between the cabinet's bounding sphere and the physical ball, PML thickness) in metres.

    h = the mesh cell size. The exact boundary needs only enough clearance for well-shaped cells between the
    cabinet's corners and the sphere; the PML needs a few cells of thickness to absorb smoothly."""
    if exterior == "dtn":
        return 0.05, 0.0          # just clear of the cabinet's corners: the fewest unknowns (measured, all examples)
    if exterior == "pml":
        return max(0.05, 0.6 * h), max(0.08, 2.5 * h)
    return SPHERE_MARGIN, 0.0


def dtn_order(f_top: float, R: float) -> int:
    """Spherical-harmonic order L to keep exactly up to f_top (a few orders beyond kR, where the outgoing
    waves turn evanescent)."""
    k = 2 * np.pi * max(f_top, 1.0) / C0
    return int(min(DTN_L_CAP, np.ceil(k * R) + 6))


# ------------------------------------------------------------------ spherical harmonics
def real_sph_harm(L: int, pts: np.ndarray, center: np.ndarray) -> np.ndarray:
    """Real orthonormal spherical harmonics Y_lm, l = 0..L, at points (n, 3): array (n, (L+1)^2)."""
    from scipy.special import sph_harm_y
    d = np.asarray(pts, float) - np.asarray(center, float)
    r = np.linalg.norm(d, axis=1)
    theta = np.arccos(np.clip(d[:, 2] / np.maximum(r, 1e-30), -1, 1))     # polar angle
    phi = np.arctan2(d[:, 1], d[:, 0])                                   # azimuth
    out = np.empty((len(d), (L + 1) ** 2))
    col = 0
    for l in range(L + 1):
        out[:, col] = sph_harm_y(l, 0, theta, phi).real
        col += 1
        for m in range(1, l + 1):
            Y = sph_harm_y(l, m, theta, phi)
            out[:, col] = np.sqrt(2.0) * Y.real
            out[:, col + 1] = np.sqrt(2.0) * Y.imag
            col += 2
    return out


def facet_integrator(fb) -> sp.csr_matrix:
    """Sparse Phi (ndofs, nfacets * nq): Phi @ g = integral of phi_i * g over the facets of FacetBasis fb, for a
    function g sampled at its quadrature points (flattened facet-major)."""
    nf, nq = fb.dx.shape
    rows, vals = [], []
    for i in range(fb.element_dofs.shape[0]):
        rows.append(np.repeat(fb.element_dofs[i], nq))
        vals.append((fb.basis[i][0].value * fb.dx).ravel())
    cols = np.tile(np.arange(nf * nq), fb.element_dofs.shape[0])
    return sp.csr_matrix((np.concatenate(vals), (np.concatenate(rows), cols)), shape=(fb.N, nf * nq))


def dtn_basis(fb_outer, center, L: int) -> sp.csr_matrix:
    """U (ndofs, (L+1)^2): U[i, lm] = integral over the outer sphere of phi_i * Y_lm (only boundary rows are
    non-zero, so U is stored sparse)."""
    x = fb_outer.global_coordinates().value.reshape(3, -1).T
    Y = real_sph_harm(L, x, center)
    U = facet_integrator(fb_outer) @ Y
    U = sp.csr_matrix(U)
    U.eliminate_zeros()
    return U


def dtn_coeffs(f: float, R: float, L: int) -> np.ndarray:
    """c_lm for the modified DtN (one value per (l, m), repeated over m)."""
    from scipy.special import spherical_jn, spherical_yn
    k = 2 * np.pi * f / C0
    x = k * R
    c = np.empty((L + 1) ** 2, complex)
    col = 0
    for l in range(L + 1):
        h = spherical_jn(l, x) - 1j * spherical_yn(l, x)
        hp = spherical_jn(l, x, derivative=True) - 1j * spherical_yn(l, x, derivative=True)
        gamma = k * hp / h
        c[col:col + 2 * l + 1] = -(gamma + 1j * k + 1.0 / R) / (RHO0 * R * R)
        col += 2 * l + 1
    return c


# ------------------------------------------------------------------ low-rank solves
def _inner_solve(lu, b):
    if type(lu).__name__ == "GpuLU" and np.ndim(b) == 2:
        return np.column_stack([lu.solve(b[:, j]) for j in range(b.shape[1])])
    return lu.solve(b)


class AugLU:
    """Solve (A0 + U diag(c) U^T) x = b with the Woodbury identity around a sparse LU of A0.

    Only S = U^T A0^-1 U (r x r) is kept; each solve costs two sparse solves plus small dense work, so memory stays
    at the level of the sparse factor (no dense n x r block is stored)."""

    def __init__(self, inner, U: sp.csr_matrix, c: np.ndarray, block: int = 48):
        self.inner = inner
        self.U = U.tocsc()
        self.Ut = U.T.tocsr()
        self.c = np.asarray(c, complex)
        r = U.shape[1]
        S = np.zeros((r, r), complex)
        for b0 in range(0, r, block):
            Zb = _inner_solve(inner, self.U[:, b0:b0 + block].toarray().astype(complex))
            S[:, b0:b0 + block] = self.Ut @ Zb
        self.core = np.linalg.inv(np.eye(r) + self.c[:, None] * S)

    def solve(self, b):
        b = np.asarray(b, complex)
        y = _inner_solve(self.inner, b)
        cu = self.Ut @ y
        t = self.core @ (self.c[:, None] * cu if cu.ndim == 2 else self.c * cu)
        return y - _inner_solve(self.inner, self.U @ t)

    def free(self):
        if hasattr(self.inner, "free"):
            self.inner.free()


def aug_operator(A0, U, c):
    """LinearOperator for A0 + U diag(c) U^T (for GMRES)."""
    from scipy.sparse.linalg import LinearOperator
    Ut = U.T.tocsr()
    c = np.asarray(c, complex)
    return LinearOperator(A0.shape, matvec=lambda x: A0 @ x + U @ (c * (Ut @ x)), dtype=complex)


# ------------------------------------------------------------------ PML
class PMLShell:
    """Frequency-dependent assembly of the PML shell, element-wise constant coefficients.

    The shell's element matrices (tangential stiffness, radial stiffness, mass) are assembled once without being
    summed; per frequency each element's coefficient scales its block and the blocks are summed into a sparse
    matrix (fast: no re-integration)."""

    def __init__(self, mesh_tet, elem, tets: np.ndarray, center, R1: float, d: float, sigma0: float | None = None):
        from skfem import Basis, BilinearForm
        from skfem.helpers import dot, grad
        self.tets = np.asarray(tets)
        b = Basis(mesh_tet, elem, elements=self.tets)
        c = np.asarray(center, float)

        def nhat(w):
            x = w.x - c[:, None, None]
            r = np.sqrt((x ** 2).sum(axis=0))
            return x / r

        @BilinearForm
        def k_rad(u, v, w):
            n = nhat(w)
            return dot(grad(u), n) * dot(grad(v), n)

        @BilinearForm
        def k_all(u, v, w):
            return dot(grad(u), grad(v))

        @BilinearForm
        def mass(u, v, w):
            return u * v
        self._coo = {}
        for name, form in (("rad", k_rad), ("all", k_all), ("mass", mass)):
            cd = form.coo_data(b)
            self._coo[name] = cd
        cen = mesh_tet.p[:, mesh_tet.t[:, self.tets]].mean(axis=1)
        r = np.linalg.norm(cen - c[:, None], axis=0)
        self.R1, self.d = float(R1), float(d)
        xi = np.clip((r - R1) / d, 0.0, 1.0)
        # sigma0: about 60 dB of round-trip attenuation for a wave crossing the layer and back (independent of f)
        self.sigma0 = sigma0 or 3 * C0 * np.log(1000.0) / (2 * d)
        self.sig = self.sigma0 * xi ** 2
        self.Sig = self.sigma0 * d * xi ** 3 / 3
        self.r = np.maximum(r, 1e-9)
        self.N = b.N

    def _sum(self, name, coef):
        cd = self._coo[name]
        data = cd.data.reshape(-1, len(self.tets)) * coef[None, :]
        return sp.coo_matrix((data.ravel(), (cd.indices[0], cd.indices[1])), shape=(self.N, self.N)).tocsr()

    def matrix(self, f: float):
        """The shell's contribution (1/rho0) Lambda-stiffness - (w^2/kappa0) m-mass at frequency f."""
        w = 2 * np.pi * f
        s_r = 1 - 1j * self.sig / w
        s_t = (self.r - 1j * self.Sig / w) / self.r
        a_t = s_r                       # tangential
        a_r = s_t ** 2 / s_r            # radial
        m = s_r * s_t ** 2
        K = (self._sum("all", a_t) + self._sum("rad", a_r - a_t)) / RHO0
        M = self._sum("mass", m) / (RHO0 * C0 ** 2)
        return K - (w ** 2) * M
