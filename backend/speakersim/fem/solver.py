"""Frequency-domain acoustic FEM with coupled electro-mechanical drivers.

Weak form (time convention e^{+jwt}), per region with (rho, K):

    sum_r [ (1/rho_r) (grad p, grad q) - w^2/K_r (p, q) ]_r
      + (1/rho0)(jk + 1/R) <p, q>_outer                 (1st-order BGT absorbing BC; see fem/exterior.py for the
                                                         exact DtN boundary and the PML)
      + (1/rho0) jk <p, q>_throat_c                     (matched CD source impedance)
      + (j w Y(w)) <p, q>_lining                        (lined walls: porous layer minus displaced air)
    = sum_i  jw u_i ( <1,q>_front_i - <1,q>_back_i )    (woofer pistons, velocity u_i)
      + sum_c (1/rho0) jk p_s,c <1,q>_throat_c          (CD generators)

One sparse LU per frequency, one right-hand side per source (unit excitation).
Driver coupling is then a small dense system:

    (diag(Zm_i + Bl_i^2/Ze_i) + Za) u = Bl V / Ze - D s
    Za_ij = <P_j>_front_i - <P_j>_back_i     (force on piston i per unit u_j)
    D_ic  = <Q_c>_front_i - <Q_c>_back_i

Far field at arbitrary points via the Kirchhoff-Helmholtz integral over the
outer sphere.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from ..constants import C0, P_REF, RHO0
from ..drivers.model import Driver
from ..geometry.scene import DriverPlacement
from ..materials.porous import PorousMaterial
from ..mesh.acoustic_mesh import AcousticMesh

import contextlib as _contextlib
import threading as _threading

_CPU_LU_LOCK = _threading.Lock()          # serialises large CPU factorisations (see FEMModel.factor)
_NO_LOCK = _contextlib.nullcontext()


@dataclass
class Source:
    placement: DriverPlacement
    driver: Driver
    index: int  # placement index (tag suffix)

    @property
    def is_cd(self):
        return self.driver.kind == "compression"


class FEMModel:
    def __init__(self, mesh: AcousticMesh, sources: list[Source], order: int = 2, boundary_losses: bool = False,
                 lining=None, exterior: str = "sphere", f_top: float = 1000.0, cabinet=None):
        """exterior: outside-air treatment (fem/exterior.py): "sphere" (Bayliss-Turkel), "dtn" (exact boundary,
        spherical-harmonic order chosen for f_top) or "pml" (layer; R1 and thickness from mesh.info["pml"])."""
        from skfem import Basis, FacetBasis, MeshTet, ElementTetP1, ElementTetP2

        self.mesh = mesh
        self.sources = sources
        self.order = order
        t0 = time.time()
        self.m = MeshTet(mesh.points.T.copy(), mesh.tets.T.copy())
        self.elem = ElementTetP2() if order == 2 else ElementTetP1()
        self.basis = Basis(self.m, self.elem)
        self.ndofs = self.basis.N
        self._facet_index = self._build_facet_lookup()

        # outside air
        self.exterior = exterior if exterior in ("sphere", "dtn", "pml") else "sphere"
        R = float(mesh.domain_radius)
        c = np.asarray(mesh.domain_center, float)
        in_pml = np.zeros(len(mesh.tets), bool)
        self.pml = None
        if self.exterior == "pml":
            R1, d = mesh.info.get("pml", (0.8 * R, 0.2 * R))
            vr = np.linalg.norm(mesh.points - c, axis=1)
            in_pml = (vr[mesh.tets] > R1 + 1e-9).any(axis=1)        # any part of the element inside the layer
            from .exterior import PMLShell
            self.pml = PMLShell(self.m, self.elem, np.where(in_pml)[0], c, R1, d)
            self.pml_R1 = float(R1)

        # region matrices (unit coefficients)
        self.regions = []  # list of (material or None, K, M)
        for r in np.unique(mesh.tet_region):
            els = np.where((mesh.tet_region == r) & ~in_pml)[0]
            if not len(els):
                continue
            mat = None if r == 0 else mesh.foam_materials[r - 1]
            b = Basis(self.m, self.elem, elements=els)
            self.regions.append((mat, _asm_stiff(b), _asm_mass(b)))

        # boundary pieces
        self.boundary_losses = boundary_losses
        if boundary_losses and len(self.mesh.tris_with_tag("wall")):
            fbw = FacetBasis(self.m, self.elem, facets=self._facets_for("wall"))
            self.S_wall = _asm_tangential_stiff(fbw)
            self.M_wall = _asm_mass(fbw)
        else:
            self.boundary_losses = False
        # wall lining: (PorousMaterial, thickness) applied as a surface impedance on the 'lining' walls
        self.lining = None
        if lining is not None and len(self.mesh.tris_with_tag("lining")):
            self.lining = lining
            self.M_lining = _asm_mass(FacetBasis(self.m, self.elem, facets=self._facets_for("lining")))
        # cabinet losses: panels that flex and absorb a little, a constant normalised admittance beta on the inside
        # walls (cabinet = (beta, tris (n, 3))), i.e. j w beta / (rho0 c0) <p, q> there (materials/damping.WALLS)
        self.cabinet_beta = 0.0
        if cabinet is not None and cabinet[0] > 0 and len(cabinet[1]):
            idx = self._facets_of(cabinet[1])
            if len(idx):
                self.cabinet_beta = float(cabinet[0])
                self.M_cab = _asm_mass(FacetBasis(self.m, self.elem, facets=idx))
        self.fb_outer = FacetBasis(self.m, self.elem, facets=self._facets_for("outer"))
        self.B_outer = _asm_mass(self.fb_outer)
        self.load = {}
        self.B_throat = {}
        for s in sources:
            i = s.index
            fbf = FacetBasis(self.m, self.elem, facets=self._facets_for(f"cone_front_{i}"))
            self.load[f"front_{i}"] = _asm_load(fbf)
            if s.is_cd:
                self.B_throat[i] = _asm_mass(fbf)
            elif getattr(s.placement, "one_sided", False):   # sealed-back velocity source (dome tweeter)
                self.load[f"back_{i}"] = np.zeros_like(self.load[f"front_{i}"])
            else:
                fbb = FacetBasis(self.m, self.elem, facets=self._facets_for(f"cone_back_{i}"))
                self.load[f"back_{i}"] = _asm_load(fbb)
        # exact piston areas from the mesh (used to report Sd mismatch)
        self.areas = {k: float(v.sum()) for k, v in self.load.items()}

        # exact boundary: low-rank spherical-harmonic update of the sparse matrix
        self.U_dtn = None
        if self.exterior == "dtn":
            from .exterior import dtn_basis, dtn_order
            self.dtn_L = dtn_order(f_top, R)
            self.U_dtn = dtn_basis(self.fb_outer, c, self.dtn_L)

        # far-field (Kirchhoff-Helmholtz) surfaces: the outer sphere, or with a PML the surface between the physical
        # ball and the layer (element faces with the physical element on the inside)
        self.kh = []
        if self.exterior == "pml":
            f2t = self.m.f2t
            inner = ~in_pml
            both = (f2t[1] >= 0)
            t0_, t1_ = f2t[0], np.where(both, f2t[1], 0)
            for side, sel in ((0, both & inner[t0_] & ~inner[t1_]), (1, both & inner[t1_] & ~inner[t0_])):
                idx = np.where(sel)[0]
                if len(idx):
                    self.kh.append(FacetBasis(self.m, self.elem, facets=idx, side=side))
        else:
            self.kh.append(self.fb_outer)
        self.kh_data = []
        for fb in self.kh:
            x = fb.global_coordinates().value
            n = fb.normals.copy()
            flip = np.sum((x - c[:, None, None]) * n, axis=(0, 2)) < 0      # outward, facet by facet
            n[:, flip, :] *= -1
            self.kh_data.append((fb, x, fb.dx, n))
        fb0, self.kh_x, self.kh_w, self.kh_n = self.kh_data[0]
        self.setup_time = time.time() - t0

    # ------------------------------------------------------------ helpers
    def _build_facet_lookup(self):
        f = np.sort(self.m.facets.T, axis=1)
        return {tuple(row): k for k, row in enumerate(f)}

    def _facets_for(self, tag):
        tris = self.mesh.tris_with_tag(tag)
        if len(tris) == 0:
            raise ValueError(f"mesh has no boundary '{tag}'")
        return self._facets_of(tris)

    def _facets_of(self, tris):
        idx = [self._facet_index.get(tuple(row)) for row in np.sort(tris, axis=1)]
        idx = np.array([i for i in idx if i is not None], dtype=np.int64)
        return idx

    def vertex_dofs(self):
        return self.basis.nodal_dofs[0]

    # ------------------------------------------------------------ solve
    def system(self, f: float):
        w = 2 * np.pi * f
        k = w / C0
        A = None
        for mat, K, M in self.regions:
            if mat is None:
                rho, kap = RHO0, RHO0 * C0**2
            else:
                rho, kap = mat.rho_k(f)
                rho, kap = complex(rho), complex(kap)
            term = K * (1.0 / rho) - M * (w**2 / kap)
            A = term if A is None else A + term
        if self.pml is not None:
            A = A + self.pml.matrix(f)
        A = A + self.B_outer * ((1j * k + 1.0 / self.mesh.domain_radius) / RHO0)
        if self.boundary_losses:
            A = A + boundary_layer_terms(self.S_wall, self.M_wall, w)
        if self.lining is not None:
            from ..materials.damping import wall_admittance
            y = complex(wall_admittance(self.lining[0], self.lining[1], f))
            A = A + self.M_lining * (1j * w * y)
        if self.cabinet_beta:
            A = A + self.M_cab * (1j * w * self.cabinet_beta / (RHO0 * C0))
        for B in self.B_throat.values():
            A = A + B * (1j * k / RHO0)
        return A.tocsc()

    backend = "cpu"  # "gpu": factorise with cuDSS (optional NVIDIA add-on, see fem/gpu.py)

    def lowrank(self, f: float):
        """(U, c) of the exact boundary's low-rank part at f, or None (the system is then just system(f))."""
        if getattr(self, "U_dtn", None) is None:
            return None
        from .exterior import dtn_coeffs
        return self.U_dtn, dtn_coeffs(f, float(self.mesh.domain_radius), self.dtn_L)

    def operator(self, f: float):
        """The full system at f: a sparse matrix, or a LinearOperator when the exact boundary adds a low-rank part."""
        A = self.system(f)
        lr = self.lowrank(f)
        if lr is None:
            return A
        from .exterior import aug_operator
        return aug_operator(A, *lr)

    def factor(self, f: float):
        """Factorisation of the system at f (used directly, or as a preconditioner for nearby f). With the exact
        boundary it is the sparse LU wrapped in the Woodbury low-rank update (exterior.AugLU)."""
        lu = self._factor_sparse(f)
        lr = self.lowrank(f)
        if lr is None:
            return lu
        from .exterior import AugLU
        return AugLU(lu, *lr)

    def _factor_sparse(self, f: float):
        A = self.system(f)
        if self.backend == "gpu":
            from .gpu import GpuLU, GpuMemoryError
            try:
                return GpuLU(A)
            except GpuMemoryError:
                raise   # doesn't fit card + RAM: the CPU solver (more fill-in) would need even more and crash
            except Exception as e:  # noqa: BLE001 - another GPU failure: the CPU can take over if the job is small
                import logging
                if self.ndofs > self.CPU_FALLBACK_MAX:
                    raise RuntimeError(
                        f"The GPU solver failed ({type(e).__name__}: {e}) and this {self.ndofs:,}-unknown simulation "
                        "is too big to finish safely on the CPU. Lower the 3D limit or choose a coarser 3D mesh on the "
                        "Simulate page and run it again.") from e
                logging.getLogger("speakersim.solver").warning(
                    "GPU factorisation failed (%s: %s); continuing on the CPU", type(e).__name__, e)
                self.backend = "cpu"
        with _CPU_LU_LOCK if self.ndofs > self.CPU_PARALLEL_MAX else _NO_LOCK:
            # big systems factorise one at a time: several concurrent SuperLU factorisations of a large mesh
            # exhaust the RAM, and SuperLU crashes the process when an allocation fails
            # SymmetricMode: the matrix is structurally symmetric (complex symmetric), so diagonal pivots with a
            # small threshold keep the minimum-degree ordering intact: ~2.7x faster than general partial pivoting
            return spla.splu(sp.csc_matrix(A, dtype=complex), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.01,
                             options={"SymmetricMode": True})

    CPU_FALLBACK_MAX = 300_000   # unknowns: above this a failed GPU run is not retried on the CPU
    CPU_PARALLEL_MAX = 150_000   # unknowns: above this CPU factorisations take turns

    def rhs(self, f: float):
        w = 2 * np.pi * f
        k = w / C0
        rhs = np.zeros((self.ndofs, len(self.sources)), dtype=complex)
        for j, s in enumerate(self.sources):
            i = s.index
            if s.is_cd:
                rhs[:, j] = (1j * k / RHO0) * self.load[f"front_{i}"]
            else:
                rhs[:, j] = 1j * w * (self.load[f"front_{i}"] - self.load[f"back_{i}"])
        return rhs

    def solve_unit_fields_precond(self, f: float, lu, rtol: float = 1e-10, maxiter: int = 80):
        """Solve at f with GMRES preconditioned by the LU of a NEARBY frequency.

        A(f) = K/rho - w^2 M/kappa + j w B changes smoothly with f, so the LU at a
        frequency within about an octave is an excellent preconditioner: ~10-25
        iterations to 1e-10, ~20x cheaper than a new factorisation. Falls back to
        a direct solve if GMRES does not converge. Returns (P, seconds, iterations)."""
        t0 = time.time()
        A = self.operator(f)
        rhs = self.rhs(f)
        M = spla.LinearOperator(A.shape, matvec=lu.solve, dtype=complex)
        P = np.zeros_like(rhs)
        iters = 0
        for j in range(rhs.shape[1]):
            count = [0]

            def cb(_r, count=count):
                count[0] += 1
            x, info = spla.gmres(A, rhs[:, j], M=M, rtol=rtol, restart=40, maxiter=max(2, maxiter // 40 + 1),
                                 callback=cb, callback_type="pr_norm")
            if info != 0:
                fl = self.factor(f)
                x = fl.solve(rhs[:, j])
                if hasattr(fl, "free"):
                    fl.free()
            P[:, j] = x
            iters += count[0]
        return P, time.time() - t0, iters

    def solve_unit_fields(self, f: float):
        """Return (P, lu_time): P[:, j] is the field for unit excitation of source j
        (unit piston velocity for woofers, unit p_s for compression drivers)."""
        w = 2 * np.pi * f
        k = w / C0
        A = self.system(f)
        rhs = np.zeros((self.ndofs, len(self.sources)), dtype=complex)
        for j, s in enumerate(self.sources):
            i = s.index
            if s.is_cd:
                rhs[:, j] = (1j * k / RHO0) * self.load[f"front_{i}"]
            else:
                rhs[:, j] = 1j * w * (self.load[f"front_{i}"] - self.load[f"back_{i}"])
        t0 = time.time()
        if self.backend == "gpu" or getattr(self, "U_dtn", None) is not None:
            lu = self.factor(f)
            P = (lu.solve(rhs) if type(lu).__name__ == "AugLU" else
                 np.column_stack([lu.solve(rhs[:, j]) for j in range(rhs.shape[1])]))
            if hasattr(lu, "free"):
                lu.free()
            return P, time.time() - t0
        P = solve_complex(A, rhs)
        return P, time.time() - t0

    def piston_forces(self, P):
        """F[i, j] = <P_j>_front_i - <P_j>_back_i for woofer i (rows: all sources, CD rows = 0)."""
        n = len(self.sources)
        F = np.zeros((n, P.shape[1]), dtype=complex)
        for r, s in enumerate(self.sources):
            if s.is_cd:
                continue
            F[r] = self.load[f"front_{s.index}"] @ P - self.load[f"back_{s.index}"] @ P
        return F

    def far_field(self, P, f: float, obs: np.ndarray) -> np.ndarray:
        """Kirchhoff-Helmholtz: pressure at obs points (n_obs,3) for each column of P."""
        k = 2 * np.pi * f / C0
        out = np.zeros((len(obs), P.shape[1]), dtype=complex)
        for fb, xq, wq, nq in self.kh_data:
            x = xq.reshape(3, -1)  # (3, Q)
            n = nq.reshape(3, -1)
            wq = wq.reshape(-1)
            for j in range(P.shape[1]):
                fld = fb.interpolate(P[:, j])
                pv = fld.value.reshape(-1)
                dpn = np.sum(fld.grad.reshape(3, -1) * n, axis=0)
                for o0 in range(0, len(obs), 64):
                    ob = obs[o0:o0 + 64]
                    d = x[None, :, :] - ob[:, :, None]  # (no, 3, Q) y - x
                    r = np.linalg.norm(d, axis=1)
                    G = np.exp(-1j * k * r) / (4 * np.pi * r)
                    dGdr = -(1 + 1j * k * r) * np.exp(-1j * k * r) / (4 * np.pi * r**2)
                    dGdn = dGdr * np.sum(d * n[None], axis=1) / r
                    out[o0:o0 + 64, j] += ((pv * dGdn - G * dpn) * wq).sum(axis=1)
        return out


def boundary_layer_terms(S_T, M_G, w):
    """Viscothermal boundary-layer losses on rigid walls (thin-layer limit, e^{+jwt}).

    Equivalent to a wall admittance: thermal part (gamma-1)(1+j)/2 k delta_T (normal
    heat exchange) and viscous part (1+j)/2 delta_v grad_T^2 (tangential shear). In the
    weak form (1/rho)(grad p, grad q) - w^2/K (p, q) + ... this adds

        (j/rho) [ (1+j)/2 delta_v (grad_T p, grad_T q)_wall
                  + (1+j)/2 (gamma-1) delta_T k^2 (p, q)_wall ]

    For a duct this reproduces Kirchhoff's attenuation
    alpha = P/(2 S c) sqrt(w nu / 2) (1 + (gamma-1)/sqrt(Pr))."""
    from ..constants import ETA, GAMMA, PRANDTL
    nu = ETA / RHO0
    dv = np.sqrt(2 * nu / w)
    dt = dv / np.sqrt(PRANDTL)
    k = w / C0
    c = 1j * (1 + 1j) / 2 / RHO0
    return S_T * (c * dv) + M_G * (c * (GAMMA - 1) * dt * k ** 2)


def _asm_tangential_stiff(fb):
    """Boundary 'Laplace-Beltrami' stiffness: integral of grad_T u . grad_T v over facets."""
    from skfem import BilinearForm, asm
    from skfem.helpers import dot, grad

    @BilinearForm
    def a(u, v, w):
        n = w.n
        gu, gv = grad(u), grad(v)
        gut = gu - dot(gu, n) * n
        gvt = gv - dot(gv, n) * n
        return dot(gut, gvt)
    return asm(a, fb)


def solve_complex(A, rhs):
    """Solve A X = rhs for a sparse complex A and a dense (n, m) rhs.

    One sparse LU factorisation, reused for all columns. The FEM matrix is
    structurally symmetric, so minimum-degree ordering on A^T+A gives about
    half the fill of COLAMD. SuperLU releases the GIL, so callers may run
    several frequencies in parallel threads."""
    A = sp.csc_matrix(A, dtype=complex)
    rhs = np.asarray(rhs, dtype=complex)
    lu = spla.splu(A, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.01, options={"SymmetricMode": True})
    X = lu.solve(rhs if rhs.ndim == 2 else rhs[:, None])
    return X if rhs.ndim == 2 else X[:, 0]


def _asm_stiff(b):
    from skfem import BilinearForm, asm
    from skfem.helpers import dot, grad

    @BilinearForm
    def a(u, v, w):
        return dot(grad(u), grad(v))
    return asm(a, b)


def _asm_mass(b):
    from skfem import BilinearForm, asm

    @BilinearForm
    def a(u, v, w):
        return u * v
    return asm(a, b)


def _asm_load(b):
    from skfem import LinearForm, asm

    @LinearForm
    def l(v, w):
        return v
    return asm(l, b)
