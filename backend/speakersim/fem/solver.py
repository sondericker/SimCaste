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
        self.m_straight = self.m          # point location / probes (same DOF numbering as the curved mesh)
        if order == 2 and getattr(mesh, "edge_points", None) is not None and len(mesh.edge_points):
            self.m = _curved(self.m, mesh)
        self.elem = ElementTetP2() if order == 2 else ElementTetP1()
        self.basis = Basis(self.m, self.elem)
        self.probe_basis = self.basis if self.m is self.m_straight else Basis(self.m_straight, self.elem)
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
        self.flex, self.ring_load = {}, {}      # cone flex: per source, its ConeGeometry and one load per ring
        for s in sources:
            i = s.index
            fbf = FacetBasis(self.m, self.elem, facets=self._facets_for(f"cone_front_{i}"))
            g = getattr(s.placement, "cone", None)
            self.load[f"front_{i}"] = _asm_load(fbf) if g is None else _asm_cone_load(fbf, s.placement, +1)
            flex = g is not None and hasattr(g, "ring_nodes") and not s.is_cd
            if flex:
                self.flex[i] = g
                self.ring_load[f"front_{i}"] = _asm_ring_loads(fbf, s.placement, +1)
            if s.is_cd:
                self.B_throat[i] = _asm_mass(fbf)
            elif getattr(s.placement, "one_sided", False):   # sealed-back velocity source (dome tweeter)
                self.load[f"back_{i}"] = np.zeros_like(self.load[f"front_{i}"])
                if flex:
                    self.ring_load[f"back_{i}"] = np.zeros_like(self.ring_load[f"front_{i}"])
            else:
                fbb = FacetBasis(self.m, self.elem, facets=self._facets_for(f"cone_back_{i}"))
                self.load[f"back_{i}"] = _asm_load(fbb) if g is None else _asm_cone_load(fbb, s.placement, -1)
                if flex:
                    self.ring_load[f"back_{i}"] = _asm_ring_loads(fbb, s.placement, -1)
        # exact piston areas from the mesh (used to report Sd mismatch); for a real cone the projected, taper-weighted
        # area, which must equal Sd (a cone partly hidden behind a wall shows here)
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
    def affine(self):
        """The system as a short sum system(f) = sum_q theta_q(f) A_q of fixed sparse matrices: [(A_q, theta_q)], or
        None when a term isn't of that form (the PML). The exact boundary's low-rank part is separate (lowrank).
        Used by the reduced-basis sweep (fem/reduced.py); system() is built from it, so the two never differ."""
        if self.pml is not None:
            return None
        R = float(self.mesh.domain_radius)

        def w_(f):
            return 2 * np.pi * f
        terms = []
        for mat, K, M in self.regions:
            if mat is None:
                terms.append((K, lambda f: 1.0 / RHO0))
                terms.append((M, lambda f: -(w_(f) ** 2) / (RHO0 * C0 ** 2)))
            else:
                terms.append((K, lambda f, mat=mat: 1.0 / complex(mat.rho_k(f)[0])))
                terms.append((M, lambda f, mat=mat: -(w_(f) ** 2) / complex(mat.rho_k(f)[1])))
        terms.append((self.B_outer, lambda f: (1j * w_(f) / C0 + 1.0 / R) / RHO0))
        if self.boundary_losses:
            terms.append((self.S_wall, lambda f: boundary_layer_coeffs(w_(f))[0]))
            terms.append((self.M_wall, lambda f: boundary_layer_coeffs(w_(f))[1]))
        if self.lining is not None:
            from ..materials.damping import wall_admittance
            lin = self.lining
            terms.append((self.M_lining, lambda f: 1j * w_(f) * complex(wall_admittance(lin[0], lin[1], f))))
        if self.cabinet_beta:
            beta = self.cabinet_beta
            terms.append((self.M_cab, lambda f: 1j * w_(f) * beta / (RHO0 * C0)))
        for B in self.B_throat.values():
            terms.append((B, lambda f: 1j * w_(f) / C0 / RHO0))
        return terms

    def system(self, f: float):
        terms = self.affine()
        if terms is not None:
            A = None
            for Aq, th in terms:
                t = Aq * th(f)
                A = t if A is None else A + t
            return A.tocsc()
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
                        "is too big to finish safely on the CPU. Lower the 3D FEM limit or choose a coarser 3D FEM mesh on the "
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

    def src_load(self, s, f: float, force: bool = False):
        """Front minus back load of woofer s at f: with a flexing real cone, the rings weighted by their motion per
        unit voice-coil velocity (geometry/cone.ConeGeometry.ring_weights), else the rigid load. force: the
        weights for the force on the voice coil, conjugated (power-consistent: F u* = integral of p v* dS)."""
        i = s.index
        if i in self.flex:
            wk = self.flex[i].ring_weights(f)
            if force:
                wk = np.conj(wk)
            return self.ring_load[f"front_{i}"] @ wk - self.ring_load[f"back_{i}"] @ wk
        return self.load[f"front_{i}"] - self.load[f"back_{i}"]

    def rhs(self, f: float):
        w = 2 * np.pi * f
        k = w / C0
        rhs = np.zeros((self.ndofs, len(self.sources)), dtype=complex)
        for j, s in enumerate(self.sources):
            i = s.index
            if s.is_cd:
                rhs[:, j] = (1j * k / RHO0) * self.load[f"front_{i}"]
            else:
                rhs[:, j] = 1j * w * self.src_load(s, f)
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
        A = self.system(f)
        rhs = self.rhs(f)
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

    def piston_forces(self, P, f: float = None):
        """F[i, j] = <P_j>_front_i - <P_j>_back_i for woofer i (rows: all sources, CD rows = 0). A flexing cone's
        force on its voice coil goes through the same ring weights (reciprocity), so f is needed then."""
        n = len(self.sources)
        F = np.zeros((n, P.shape[1]), dtype=complex)
        for r, s in enumerate(self.sources):
            if s.is_cd:
                continue
            if s.index in self.flex and f is None:
                raise ValueError("piston_forces: a flexing cone needs the frequency")
            F[r] = (self.src_load(s, f, force=True) if s.index in self.flex else
                    self.load[f"front_{s.index}"] - self.load[f"back_{s.index}"]) @ P
        return F

    KH_CACHE_BYTES = 400e6   # the far field's frequency-independent geometry is kept up to this size

    def _kh_geometry(self, obs):
        """Per Kirchhoff surface: (r, cos / r) between every observation point and quadrature point, kept per set of
        observation points (they don't change with frequency); None when too big to keep (computed per call)."""
        cache = self.__dict__.setdefault("_kh_geo", {})
        key = (obs.shape, hash(obs.tobytes()))
        if key in cache:
            return cache[key]
        nq = sum(xq.reshape(3, -1).shape[1] for _fb, xq, _wq, _nq in self.kh_data)
        if len(obs) * nq * 16 > self.KH_CACHE_BYTES or len(cache) > 8:
            return None
        geo = []
        for _fb, xq, _wq, nq_ in self.kh_data:
            x = xq.reshape(3, -1)
            n = nq_.reshape(3, -1)
            d = x[None, :, :] - obs[:, :, None]                 # (no, 3, Q) y - x
            r = np.linalg.norm(d, axis=1)
            cr = np.einsum("oiq,iq->oq", d, n) / r / r       # cos(angle) / r
            geo.append((r, cr))
        cache[key] = geo
        return geo

    def far_field(self, P, f: float, obs: np.ndarray) -> np.ndarray:
        """Kirchhoff-Helmholtz: pressure at obs points (n_obs,3) for each column of P."""
        k = 2 * np.pi * f / C0
        obs = np.asarray(obs, float)
        geo = self._kh_geometry(obs)
        if geo is not None:
            out = np.zeros((len(obs), P.shape[1]), dtype=complex)
            for (fb, _xq, wq, nq), (r, cr) in zip(self.kh_data, geo):
                n = nq.reshape(3, -1)
                w = wq.reshape(-1)
                pv = np.empty((r.shape[1], P.shape[1]), complex)
                dpn = np.empty_like(pv)
                for j in range(P.shape[1]):
                    fld = fb.interpolate(P[:, j])
                    pv[:, j] = fld.value.reshape(-1)
                    dpn[:, j] = np.sum(fld.grad.reshape(3, -1) * n, axis=0)
                kr = k * r
                E = np.exp(-1j * kr) * (1.0 / (4 * np.pi)) / r          # G
                out += (E * (-(1 + 1j * kr) * cr)) @ (pv * w[:, None]) - E @ (dpn * w[:, None])
            return out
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
    a, b = boundary_layer_coeffs(w)
    return S_T * a + M_G * b


def boundary_layer_coeffs(w):
    """The two coefficients of boundary_layer_terms: (on the tangential stiffness, on the wall mass)."""
    from ..constants import ETA, GAMMA, PRANDTL
    nu = ETA / RHO0
    dv = np.sqrt(2 * nu / w)
    dt = dv / np.sqrt(PRANDTL)
    k = w / C0
    c = 1j * (1 + 1j) / 2 / RHO0
    return c * dv, c * (GAMMA - 1) * dt * k ** 2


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


def _robust_invF(self, x, tind=None, newton_max_iters=50, newton_tol=1e-12):
    """Inverse isoparametric map for skfem (replaces MappingIsoparametric.invF): Newton from the straight
    element's (affine) inverse, which is already close, without clipping to the unit box, and a convergence test
    per point that tiny (0.1 mm) elements can meet."""
    t = self.mesh.t if tind is None else self.mesh.t[:, tind]
    p = self.mesh.p
    p0 = p[:, t[0]]                                               # (dim, nel)
    A = np.stack([p[:, t[k]] - p0 for k in range(1, t.shape[0])], axis=1)   # (dim, dim, nel)
    Ainv = np.linalg.inv(np.moveaxis(A, -1, 0))                   # (nel, dim, dim)
    X = np.einsum("eij,jep->iep", Ainv, x - p0[:, :, None])
    for _ in range(newton_max_iters):
        F = self.F(X, tind)
        dX = np.einsum("ijkl,jkl->ikl", self.invDF(X, tind), x - F)
        X = X + dX
        # per point, in reference coordinates: 1e-10 is far below any quadrature error and above the round-off
        # floor of 0.1 mm elements (skfem's summed 1e-12 never stops there although the residual is 1e-16 m)
        if np.abs(dX).max() < max(newton_tol, 1e-10):
            return X
    # a strongly curved tet can leave a few points dithering at ~1e-9 (a nearly singular Jacobian there): still
    # exact for any quadrature, so only a real failure stops the run
    if np.abs(dX).max() < 1e-6:
        return X
    raise Exception(f"Newton iteration didn't converge up to TOL={newton_tol}")



def _det_noraise(mp, X):
    """Jacobian determinant of an isoparametric mapping at reference points X, like skfem's detDF but returning an
    exact zero (an edge midpoint pulled onto the surface so far that the tet folds) instead of raising: _curved then
    straightens that tet's edges."""
    J = [[mp.J(i, j, X) for j in range(3)] for i in range(3)]
    return (J[0][0] * (J[1][1] * J[2][2] - J[1][2] * J[2][1]) - J[0][1] * (J[1][0] * J[2][2] - J[1][2] * J[2][0])
            + J[0][2] * (J[1][0] * J[2][1] - J[1][1] * J[2][0]))


def _curved(m1, mesh):
    """Isoparametric P2 mesh: the straight mesh with the curved edges' midpoints moved onto the true surface
    (mesh.edge_nodes/edge_points, from netgen's SecondOrder). Element and vertex numbering stay as they are."""
    from skfem import MeshTet2
    from skfem.mapping import MappingIsoparametric
    if MappingIsoparametric.invF is not _robust_invF:
        MappingIsoparametric.invF = _robust_invF
    M = MeshTet2.from_mesh(m1)
    D = M.doflocs.copy()
    nv = m1.p.shape[1]
    E = np.sort(M.edges.T, axis=1)
    key = E[:, 0] * nv + E[:, 1]
    ce = np.sort(np.asarray(mesh.edge_nodes, np.int64), axis=1)
    ck = ce[:, 0] * nv + ce[:, 1]
    order = np.argsort(key)
    pos = np.searchsorted(key[order], ck)
    ok = (pos < len(key)) & (key[order][np.minimum(pos, len(key) - 1)] == ck)
    D[:, nv + order[pos[ok]]] = np.asarray(mesh.edge_points, float)[ok].T
    straight = M.doflocs.copy()
    t2e = M.t2e                                    # (6, nel) edge numbers of each tet
    X = np.array([[0, 1, 0, 0, .5, .5, 0, .5, 0, 0, .25], [0, 0, 1, 0, .5, 0, .5, 0, .5, 0, .25],
                  [0, 0, 0, 1, 0, .5, .5, 0, 0, .5, .25]], float)       # reference vertices, mid-edges, centre
    det0s = np.linalg.det(np.stack([m1.p[:, m1.t[k]] - m1.p[:, m1.t[0]] for k in (1, 2, 3)], axis=1).T)
    det0, sgn = np.abs(det0s), np.where(det0s < 0, -1.0, 1.0)   # signed: left- or right-handed tets
    for _ in range(6):
        Mc = MeshTet2(D, M.t.copy(), sort_t=False)
        det = _det_noraise(Mc._mapping(), X)        # (nel, npts); skfem's detDF raises on an exact 0
        # folded (or all but folded) tets, judged in the straight tet's own orientation: netgen's tets are all
        # left-handed and the mirrored half's right-handed, so both halves get the same test. A well-curved
        # boundary tet can be squeezed to ~0.3 % of its straight Jacobian at a corner; that is fine, a fold is not.
        bad = np.nonzero((det * sgn[:, None]).min(axis=1) < 1e-3 * det0)[0]
        if not len(bad):
            return Mc
        e = np.unique(t2e[:, bad])                  # straighten every edge of the over-bent tets
        D[:, nv + e] = straight[:, nv + e]
    return MeshTet2(D, M.t.copy(), sort_t=False)


def _asm_ring_loads(b, pl, side):
    """(ndofs, K): the cone load split over the flex rings (hat functions of the ring nodes in r)."""
    g = pl.cone
    nodes = g.ring_nodes()
    return np.column_stack([
        _asm_cone_load(b, pl, side, shape=lambda r, k=k: g.ring_shapes(r.ravel(), nodes)[:, k].reshape(r.shape))
        for k in range(len(nodes))])


def _asm_cone_load(b, pl, side, shape=None):
    """Load vector of a real (curved) cone surface: <w, q> with w = taper(r) * (axis . nu) * side, nu the unit
    normal into the air (skfem's facet normal points out of the air domain, so nu = -n). side = +1 on the front
    (w = +taper on a flat front face, like the flat disc's <1, q>), -1 on the back (also +taper on a flat back face,
    the solver subtracts the back load). Rigid axial motion u then gives the air normal velocity u w, and
    F = <w, p> is the force on the cone (reciprocity)."""
    from skfem import LinearForm, asm

    axis = np.asarray(pl.axis, float)
    axis = axis / np.linalg.norm(axis)
    c = np.asarray(pl.front_center, float)
    g = pl.cone

    @LinearForm
    def l(v, w):
        x = w.x
        d0, d1, d2 = x[0] - c[0], x[1] - c[1], x[2] - c[2]
        along = d0 * axis[0] + d1 * axis[1] + d2 * axis[2]
        r = np.sqrt(np.maximum(d0 * d0 + d1 * d1 + d2 * d2 - along * along, 0.0))
        an = -(w.n[0] * axis[0] + w.n[1] * axis[1] + w.n[2] * axis[2])
        return (side * an) * g.taper(r) * (1.0 if shape is None else shape(r)) * v
    return asm(l, b)


def _asm_load(b):
    from skfem import LinearForm, asm

    @LinearForm
    def l(v, w):
        return v
    return asm(l, b)
