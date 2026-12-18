"""Axisymmetric acoustic FEM (r-z plane): drivers, phase plugs, horns and compression drivers that are solids of
revolution, solved in 2D at a fraction of the 3D cost, up to the top of the audio band.

Coordinates: x = r (radius, >= 0), y = z (along the axis). Every integral carries the 2 pi r of the revolution, so
loads, forces and areas are the true 3D values and the conventions are those of fem/solver.py (time e^{+jwt}):

    A(f) = K / rho - w^2 M / (rho c^2) - DtN,     rhs = j w (load_front - load_back),   Za = F / u.

Outside air: an exact Dirichlet-to-Neumann boundary on a sphere of radius R round the origin (on the axis):
outside it p = sum_n a_n h_n(kr) P_n(cos theta). Two set-ups:

- free space ("full"): the domain is the half disc r >= 0, |(r, z)| <= R; all orders n.
- infinite baffle ("baffle"): the plane z = 0 is rigid and the air is z >= 0 only (the quarter disc); the field
  is even about the plane, so only even n (mirror image).

Geometry comes as a netgen 2D mesh whose boundary edges are named: "outer" (the arc), "cone_front_<i>" /
"cone_back_<i>" (moving surfaces), anything else is a rigid wall; the axis r = 0 and the baffle plane are left
unnamed or named "axis" / "baffle" (natural boundary: nothing to add). Edges between two regions of a glued
geometry are named "interface" (air on both sides: no wall). Elements are P2 on curved (second-order)
triangles by default.

An edge named "absorber" ends a plane-wave tube (a compression driver's test tube): an impedance boundary of
absorber_z x rho c (1 = an endless tube for the plane wave; the tube's axisymmetric cross modes start at k a = 3.83
of its radius). The sweep reports the mean pressure over it (AxiSweep.Pt), what a plane-wave-tube microphone reads.

Narrow regions (phase-plug slots, the gap in front of a compression driver's dome, voice-coil gaps): faces of
the geometry named in `narrow={name: gap width}` get the low-reduced-frequency slit model (Stinson 1991): a
complex density (viscous boundary layers) and compressibility (heat exchange with the walls) for a gap of that
width, so their losses and the slower sound speed in them are included.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import os

import numpy as np
import scipy.sparse as sp
# imported here, not inside the solve path: the sweeps solve in worker threads, and with Qt loaded every import
# statement goes through PySide6's import hook (shibokensupport); keep the threaded path free of imports
from scipy.linalg import lu_factor, lu_solve
from scipy.special import eval_legendre, spherical_jn, spherical_yn
from skfem import Basis, BilinearForm, LinearForm

from .solver import boundary_layer_terms
import scipy.sparse.linalg as spla

from ..constants import C0, RHO0
from .threads import blas_single


@dataclass
class AxiMesh:
    points: np.ndarray          # (N, 2): r, z
    tris: np.ndarray            # (M, 3)
    edges: np.ndarray           # (K, 2) boundary segments
    edge_tag: np.ndarray        # (K,) index into tag_names
    tag_names: list
    R: float                    # radius of the outer arc (centre at the origin)
    baffle: bool                # infinite baffle at z = 0 (air z >= 0 only)
    edge_nodes: np.ndarray = None   # curved edges (vertex pairs) and their true midpoints, for P2 on MeshTri2
    edge_points: np.ndarray = None
    info: dict = field(default_factory=dict)
    tri_domain: np.ndarray = None   # (M,) index into domain_names (the geometry's face names)
    domain_names: list = field(default_factory=lambda: ["air"])

    def edges_with_tag(self, name: str) -> np.ndarray:
        if name not in self.tag_names:
            return np.zeros((0, 2), int)
        return self.edges[self.edge_tag == self.tag_names.index(name)]


def from_netgen_2d(ng, R: float, baffle: bool, curved: bool = True, info=None) -> AxiMesh:
    """AxiMesh from a netgen 2D mesh (OCC geometry with dim=2). Edge names come from the boundary condition names
    netgen carries over from the CAD edges."""
    pts = np.array(ng.Coordinates(), float, copy=True)[:, :2]
    e2 = ng.Elements2D().NumPy()
    tris = e2["nodes"][:, :3].astype(np.int64) - 1
    dnames, tdom = [], np.empty(len(tris), int)
    for k in np.unique(e2["index"]):
        nm = ng.GetMaterial(int(k)) or "air"
        if nm not in dnames:
            dnames.append(nm)
        tdom[e2["index"] == k] = dnames.index(nm)
    e1 = ng.Elements1D().NumPy()
    segs = e1["nodes"][:, :2].astype(np.int64) - 1
    idx = e1["index"].astype(int)
    names, tag = [], np.empty(len(segs), int)
    for k in np.unique(idx):
        nm = ng.GetBCName(int(k) - 1) or "wall"
        if nm in ("default", ""):
            nm = "wall"
        if nm not in names:
            names.append(nm)
        tag[idx == k] = names.index(nm)
    en = ep = None
    if curved:
        nv = len(pts)
        try:
            ng.SecondOrder()
            P = np.array(ng.Coordinates(), float, copy=True)[:, :2]
            T = ng.Elements2D().NumPy()["nodes"].astype(np.int64) - 1
            if T.shape[1] >= 6 and np.allclose(P[:nv], pts) and (T[:, :3] == tris).all() and (T[:, 3:6] >= 0).all():
                pairs = np.array([(0, 1), (0, 2), (1, 2)])
                a, b = tris[:, pairs[:, 0]], tris[:, pairs[:, 1]]
                straight = 0.5 * (P[a] + P[b])                       # (M, 3, 2)
                mids = P[T[:, 3:6]]
                d = np.linalg.norm(mids[:, :, None] - straight[:, None], axis=-1)
                which = d.argmin(axis=2)
                rows = np.arange(len(T))[:, None]
                moved = np.linalg.norm(mids - straight[rows, which], axis=-1) > 1e-12 * max(1.0, R)
                if moved.any():
                    e = np.sort(np.stack([a[rows, which][moved], b[rows, which][moved]], 1), axis=1)
                    en, i0 = np.unique(e, axis=0, return_index=True)
                    ep = mids[moved][i0]
        except Exception:  # noqa: BLE001 - no geometry: straight-sided
            en = ep = None
    return AxiMesh(pts, tris, segs, tag, names, float(R), bool(baffle), en, ep, info=info or {}, tri_domain=tdom,
                   domain_names=dnames)


def narrow_slit(f, d):
    """Effective density and bulk modulus (rho, kappa) of air in a slit of width d (m) at f (Hz), e^{+jwt}
    (Stinson 1991, low reduced frequency): rho = rho0 / (1 - G(s)), 1/kappa = (1 + (gamma - 1) G(s sqrt Pr)) /
    (gamma P0), G(s) = tanh(s) / s, s = (d / 2) sqrt(j w rho0 / eta). Wide or fast: plain air; narrow or slow:
    Poiseuille flow resistance 3 eta / (d/2)^2 and isothermal compression."""
    from ..constants import ETA, GAMMA, P0, PRANDTL
    w = 2 * np.pi * np.asarray(f, float)
    s = 0.5 * d * np.sqrt(1j * w * RHO0 / ETA)

    def G(z):
        z = np.asarray(z, complex)
        small = np.abs(z) < 1e-3
        zz = np.where(small, 1.0, z)
        big = zz.real > 20                                  # tanh = 1 to double precision (and no overflow)
        th = np.where(big, 1.0, np.tanh(np.where(big, 1.0, zz)))
        return np.where(small, 1 - z * z / 3, th / zz)
    rho = RHO0 / (1 - G(s))
    kappa = GAMMA * P0 / (1 + (GAMMA - 1) * G(s * np.sqrt(PRANDTL)))
    return rho, kappa


def disc_domain(R: float, baffle: bool, cut=None, named=None, maxh=None, edge_maxh=None, curved=True):
    """Netgen mesh of the air: the half disc (free space) or quarter disc (baffle) of radius R, minus `cut` (an
    OCC face, e.g. a plug or a driver body in r-z; its edges keep their names). named: extra faces fused in to
    carry edge names (not removed). maxh: overall element size; edge_maxh: {edge name: size}."""
    import netgen.occ as occ
    wp = occ.WorkPlane()
    if baffle:
        wp.MoveTo(0, 0).LineTo(R, 0, name="baffle").ArcTo(0, R, occ.gp_Vec2d(0, 1), name="outer")
        wp.LineTo(0, 0, name="axis")
    else:
        wp.MoveTo(0, -R).ArcTo(0, R, occ.gp_Vec2d(1, 0), name="outer").LineTo(0, -R, name="axis")
    air = wp.Face()
    if cut is not None:
        air = air - cut
    for e in air.edges:
        if edge_maxh and e.name in edge_maxh:
            e.maxh = edge_maxh[e.name]
    geo = occ.OCCGeometry(air, dim=2)
    ng = geo.GenerateMesh(maxh=maxh or R / 8)
    return from_netgen_2d(ng, R, baffle, curved=curved)


def _tri_mesh(mesh: AxiMesh):
    from skfem import MeshTri, MeshTri2
    m1 = MeshTri(mesh.points.T.copy(), mesh.tris.T.copy())
    if mesh.edge_points is None or not len(mesh.edge_points):
        return m1, m1
    M = MeshTri2.from_mesh(m1)
    D = M.doflocs.copy()
    nv = m1.p.shape[1]
    E = np.sort(M.facets.T, axis=1)
    key = E[:, 0] * nv + E[:, 1]
    ce = np.sort(np.asarray(mesh.edge_nodes, np.int64), axis=1)
    ck = ce[:, 0] * nv + ce[:, 1]
    order = np.argsort(key)
    pos = np.searchsorted(key[order], ck)
    ok = (pos < len(key)) & (key[order][np.minimum(pos, len(key) - 1)] == ck)
    D[:, nv + order[pos[ok]]] = np.asarray(mesh.edge_points, float)[ok].T
    return MeshTri2(D, M.t.copy(), sort_t=False), m1


@dataclass
class AxiSource:
    """A moving surface: unit axial velocity, weighted by taper(r) (1 = rigid piston), on the edges named
    cone_front_<index> / cone_back_<index>."""
    index: int = 0
    taper: object = None
    normal: bool = False       # move along the surface normal instead of the axis (pulsating sources, checks)
    flex: object = None        # geometry.cone.ConeGeometry: the cone flexes (ring weights per frequency)


class AxiModel:
    """Assembled axisymmetric problem. Za(f) and the far field per unit velocity of each source."""

    def __init__(self, mesh: AxiMesh, sources: list[AxiSource], order: int = 2, f_top: float = 20000.0,
                 narrow: dict | None = None, wall_losses: bool = True, absorber_z: float = 1.0):
        from skfem import Basis, ElementTriP1, ElementTriP2, ElementTriP3, FacetBasis
        from skfem import BilinearForm, LinearForm
        from skfem.helpers import dot, grad

        t0 = time.time()
        self.mesh, self.sources = mesh, sources
        self.m, self.m_straight = _tri_mesh(mesh)
        if order == 3:
            self.m = self.m_straight            # P3 on straight sides (curving is P2 geometry)
        self.elem = {1: ElementTriP1(), 2: ElementTriP2(), 3: ElementTriP3()}[order]
        self.basis = Basis(self.m, self.elem, intorder=2 * order + 1)
        self.ndofs = self.basis.N

        @BilinearForm
        def stiff(u, v, w):
            return dot(grad(u), grad(v)) * 2 * np.pi * w.x[0]

        @BilinearForm
        def mass(u, v, w):
            return u * v * 2 * np.pi * w.x[0]

        self.K = stiff.assemble(self.basis).tocsr()
        self.M = mass.assemble(self.basis).tocsr()
        self._facets = self._facet_lookup()
        # narrow regions: their own matrices, taken out of the plain-air ones
        self.narrow = []
        dom = mesh.tri_domain if mesh.tri_domain is not None else np.zeros(len(mesh.tris), int)
        for name, d in (narrow or {}).items():
            if name not in mesh.domain_names:
                raise ValueError(f"no region named {name!r} in the geometry (have {mesh.domain_names})")
            els = np.nonzero(dom == mesh.domain_names.index(name))[0]
            b = Basis(self.m, self.elem, elements=els, intorder=2 * order + 1)
            Kn, Mn = stiff.assemble(b).tocsr(), mass.assemble(b).tocsr()
            self.K = self.K - Kn
            self.M = self.M - Mn
            self.narrow.append((name, float(d), Kn, Mn))
        # viscothermal boundary layers on the rigid walls (as fem/solver.boundary_layer_terms), except where a
        # narrow region already has them
        self.S_wall = self.M_wall = None
        if wall_losses:
            wf = self._wall_facets(dom, {n for n, *_ in self.narrow})
            if len(wf):
                from skfem.helpers import dot

                @BilinearForm
                def tstiff(u, v, w):
                    n = w.n
                    gu, gv = grad(u), grad(v)
                    return dot(gu - dot(gu, n) * n, gv - dot(gv, n) * n) * 2 * np.pi * w.x[0]
                bw = FacetBasis(self.m, self.elem, facets=wf, intorder=2 * order + 2)
                self.S_wall = tstiff.assemble(bw).tocsr()
                self.M_wall = mass.assemble(bw).tocsr()

        def fb(name):
            return FacetBasis(self.m, self.elem, facets=self._facets_for(name), intorder=2 * order + 2)

        # the plane-wave tube's absorbing end
        self.M_abs, self.abs_vec, self.abs_area, self.absorber_z = None, None, 0.0, float(absorber_z)
        if len(mesh.edges_with_tag("absorber")):
            ba = fb("absorber")
            self.M_abs = mass.assemble(ba).tocsr()

            @LinearForm
            def ones(v, w):
                return v * 2 * np.pi * w.x[0]
            self.abs_vec = ones.assemble(ba)
            self.abs_area = float(self.abs_vec.sum())

        self.load, self.areas, self.ring_load = {}, {}, {}
        for s in sources:
            taper = s.taper or (lambda r: np.ones_like(r))
            nodes = s.flex.ring_nodes() if s.flex is not None else None
            for side, nm in ((1, f"cone_front_{s.index}"), (-1, f"cone_back_{s.index}")):
                if not len(mesh.edges_with_tag(nm)):
                    self.load[nm] = np.zeros(self.ndofs)
                    self.areas[nm] = 0.0
                    continue
                b = fb(nm)

                def assemble(shape):
                    @LinearForm
                    def lf(v, w, taper=taper, normal=s.normal):
                        # velocity into the air per unit source velocity: axial motion -> -n_z (skfem's n points
                        # out of the air), normal motion -> 1
                        an = 1.0 + 0.0 * w.n[1] if normal else -w.n[1]
                        return an * taper(w.x[0]) * shape(w.x[0]) * v * 2 * np.pi * w.x[0]
                    return lf.assemble(b)
                self.load[nm] = assemble(lambda r: np.ones_like(r))
                self.areas[nm] = float(self.load[nm].sum())     # P2 basis sums to one: weighted area
                if nodes is not None:                         # one load per flex ring (hat functions in r)
                    self.ring_load[nm] = np.column_stack([
                        assemble(lambda r, k=k: s.flex.ring_shapes(r.ravel(), nodes)[:, k].reshape(r.shape))
                        for k in range(len(nodes))])
        # exact DtN on the outer arc: orders 0..L (even only with a baffle)
        self.closed = not len(mesh.edges_with_tag("outer"))     # no outside air (a closed test cavity)
        if self.closed:
            self.orders = np.zeros(0, int)
            self.B = sp.csr_matrix((self.ndofs, 0))
            self.N = np.zeros(0)
            self.M_arc = sp.csr_matrix((self.ndofs, self.ndofs))
            self.setup_time = time.time() - t0
            return
        self.fb_outer = fb("outer")
        kR = 2 * np.pi * f_top / C0 * mesh.R
        L = int(math.ceil(kR + 8 + 2.0 * kR ** (1 / 3)))
        self.orders = np.arange(0, L + 1, 2 if mesh.baffle else 1)
        self.B = self._legendre_moments(self.orders)             # (ndofs, nL), sparse
        # norms: int over the (half) sphere of P_n^2 dS = 2 pi R^2 * 2 / (2n + 1) (full) or 1 / (2n + 1) (baffle)
        fac = 1.0 if mesh.baffle else 2.0
        self.N = 2 * np.pi * mesh.R ** 2 * fac / (2 * self.orders + 1)
        self.setup_time = time.time() - t0

    def _wall_facets(self, dom, skip_domains):
        """Facets of the rigid walls: boundary edges not named outer / axis / baffle / cone_*, and not bordering a
        narrow region."""
        out = []
        skip = {self.mesh.domain_names.index(n) for n in skip_domains if n in self.mesh.domain_names}
        f2t = self.m_straight.f2t
        for k, name in enumerate(self.mesh.tag_names):
            if name in ("outer", "axis", "baffle", "absorber", "interface") or name.startswith("cone_"):
                continue
            fac = self._facets_for(name)
            if skip and len(fac):
                fac = fac[~np.isin(dom[f2t[0, fac]], list(skip))]
            out.append(fac)
        return np.concatenate(out) if out else np.zeros(0, np.int64)

    def _facet_lookup(self):
        f = np.sort(self.m.facets.T, axis=1)
        nv = self.m.p.shape[1]
        return {int(a) * nv + int(b): i for i, (a, b) in enumerate(f)}, nv

    def _facets_for(self, name):
        look, nv = self._facets
        e = np.sort(self.mesh.edges_with_tag(name), axis=1)
        try:
            return np.array([look[int(a) * nv + int(b)] for a, b in e], dtype=np.int64)
        except KeyError:            # the mesher left part of this wall unmeshed (netgen: "not all faces meshed")
            raise ValueError(f"the mesher could not fill the air along the {name.replace('_', ' ')}: a sliver of "
                             "the part or of the air is too thin there. Make it a little thicker, or move it "
                             "further from the cone") from None

    def _legendre_moments(self, orders):
        cols = []
        for n in orders:
            @LinearForm
            def lf(v, w, n=n):
                ct = w.x[1] / np.sqrt(w.x[0] ** 2 + w.x[1] ** 2)
                return eval_legendre(n, ct) * v * 2 * np.pi * w.x[0]
            cols.append(sp.csr_matrix(lf.assemble(self.fb_outer)).T)
        B = sp.hstack(cols).tocsr()
        B.eliminate_zeros()
        return B

    def _gamma(self, k):
        """d/dr log h_n(kr) at R (outgoing, e^{+jwt}: h_n = j_n - i y_n)."""
        x = k * self.mesh.R
        n = self.orders
        h = spherical_jn(n, x) - 1j * spherical_yn(n, x)
        hp = spherical_jn(n, x, derivative=True) - 1j * spherical_yn(n, x, derivative=True)
        return k * hp / h, h

    def operator(self, f):
        """The full (dense-on-the-arc) system matrix; for checks. solve() uses the low-rank form."""
        w = 2 * np.pi * f
        k = w / C0
        g, _h = self._gamma(k)
        D = self.B @ sp.diags(g / self.N) @ self.B.T
        return (self._volume(f) - D / RHO0).tocsc()

    def _volume(self, f):
        """K / rho - w^2 M / kappa over the air and the narrow regions."""
        w = 2 * np.pi * f
        A = self.K / RHO0 - (w * w / (RHO0 * C0 * C0)) * self.M
        for _name, d, Kn, Mn in self.narrow:
            rho, kappa = narrow_slit(f, d)
            A = A + Kn / complex(rho) - (w * w / complex(kappa)) * Mn
        if self.S_wall is not None:
            A = A + boundary_layer_terms(self.S_wall, self.M_wall, w)
        if self.M_abs is not None:                      # dp/dn = -j k p / z on the tube's end
            A = A + (1j * w / C0 / (RHO0 * self.absorber_z)) * self.M_abs
        return A

    def tube_pressure(self, P):
        """Mean pressure over the absorber (nsrc,), or None without one."""
        return None if self.abs_vec is None else (self.abs_vec @ P) / self.abs_area

    def factor(self, f):
        """The system as sparse part + rank-L correction (Woodbury): DtN = -(jk + 1/R) I + sum_n (gamma_n + jk +
        1/R) Proj_n, so the identity part is a local (first-order absorbing) term on the arc, and orders above L
        keep it (they are evanescent at the arc). Returns solve(b)."""
        w = 2 * np.pi * f
        k = w / C0
        g, _h = self._gamma(k)
        if not hasattr(self, "M_arc"):

            @BilinearForm
            def mass(u, v, w_):
                return u * v * 2 * np.pi * w_.x[0]
            self.M_arc = mass.assemble(self.fb_outer).tocsr()
        beta = 1j * k + 1.0 / self.mesh.R
        A0 = (self._volume(f) + (beta / RHO0) * self.M_arc).tocsc()
        lu = spla.splu(A0, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.1,     # complex symmetric: keep the
                       options=dict(SymmetricMode=True))                      # diagonal, 2-4x faster, same residual
        if self.closed:
            return lambda b: lu.solve(np.asarray(b, complex))
        c = -(g + beta) / self.N / RHO0                       # A = A0 + B diag(c) B^T
        U = self.B.toarray()
        Z = lu.solve(U.astype(complex))                       # A0^-1 B
        # (A0 + U C U^T)^-1 = A0^-1 - Z C (I + U^T Z C)^-1 U^T A0^-1   (C may have zeros: order 0 is exact already)
        S_lu = lu_factor(np.eye(len(c)) + (U.T @ Z) * c[None, :])

        def solve(b):
            y = lu.solve(np.asarray(b, complex))
            return y - Z @ (c * lu_solve(S_lu, U.T @ y))
        return solve

    def source_load(self, s, f, force: bool = False):
        """Front minus back load of source s at f (with flex: the rings weighted by their motion at f; force: the
        conjugate weights, power-consistent)."""
        out = []
        for nm in (f"cone_front_{s.index}", f"cone_back_{s.index}"):
            if s.flex is not None and nm in self.ring_load:
                wk = s.flex.ring_weights(f)
                out.append(self.ring_load[nm] @ (np.conj(wk) if force else wk))
            else:
                out.append(self.load[nm])
        return out[0] - out[1]

    def solve(self, f):
        """Unit-velocity fields P (ndofs, nsrc)."""
        w = 2 * np.pi * f
        self._f = f
        rhs = np.column_stack([1j * w * self.source_load(s, f) for s in self.sources])
        sol = self.factor(f)
        return np.column_stack([sol(rhs[:, j]) for j in range(rhs.shape[1])])

    def forces(self, P, f=None):
        """F[i, j]: force on source i (on its voice coil, by reciprocity through the same ring weights) per unit
        velocity of source j (Za). f: the frequency P was solved at (default: the last solve)."""
        f = self._f if f is None else f
        return np.array([[self.source_load(s, f, force=True) @ P[:, j] for j in range(P.shape[1])]
                         for s in self.sources])

    def far_field(self, P, f, r, theta):
        """Pressure at distance r (>= R) and polar angles theta (rad, 0 = on axis, +z) per unit velocity:
        (len(theta), nsrc)."""
        k = 2 * np.pi * f / C0
        _g, hR = self._gamma(k)
        n = self.orders
        hr = spherical_jn(n, k * r) - 1j * spherical_yn(n, k * r)
        a = (self.B.T @ P) / self.N[:, None]                     # p on the arc = sum a_n P_n
        Pn = np.array([eval_legendre(nn, np.cos(np.asarray(theta, float))) for nn in n])   # (nL, nth)
        return Pn.T @ ((hr / hR)[:, None] * a)

    def field_at(self, P, pts):
        """Pressure at points (n, 2) in r-z inside the mesh: (n, nsrc)."""
        b = Basis(self.m_straight, self.elem)
        return (b.probes(np.asarray(pts, float).T) @ P)


def piston_in_baffle(a: float, f_max: float, R: float = None, ppw: float = 8.0, order: int = 2):
    """The reference case: a rigid piston of radius a in an infinite baffle (Tier A of the validation)."""
    import netgen.occ as occ
    R = R or max(3 * a, 0.1)
    lam = C0 / f_max
    h = lam / ppw * (order / 2)
    wp = occ.WorkPlane()
    wp.MoveTo(0, 0).LineTo(a, 0, name="cone_front_0").LineTo(R, 0, name="baffle")
    wp.ArcTo(0, R, occ.gp_Vec2d(0, 1), name="outer").LineTo(0, 0, name="axis")
    face = wp.Face()
    for e in face.edges:
        if e.name == "cone_front_0":
            e.maxh = min(h, a / 6)
    ng = occ.OCCGeometry(face, dim=2).GenerateMesh(maxh=h)
    mesh = from_netgen_2d(ng, R, baffle=True)
    return AxiModel(mesh, [AxiSource(0)], order=order, f_top=f_max)


# ------------------------------------------------------------------ sweeps: a mesh per frequency band
@dataclass
class AxiDesign:
    """What an axisymmetric sweep needs to mesh itself again at any size: the air as an OCC face in r-z (edges
    named as in the module docstring), the outer radius, the baffle flag, fixed edge sizes (e.g. fine on a gap)
    and the narrow regions."""
    air: object                       # netgen.occ face
    R: float
    baffle: bool
    sources: list
    edge_maxh: dict = field(default_factory=dict)
    narrow: dict = field(default_factory=dict)
    order: int = 2
    wall_losses: bool = True          # viscothermal boundary layers on rigid walls (off: lossless checks)
    absorber_z: float = 1.0           # the "absorber" edge's impedance in rho c

    def model(self, f_top: float, ppw: float = 6.0) -> AxiModel:
        """Mesh for frequencies up to f_top (ppw elements per wavelength, P2) and assemble."""
        # a mesh size can leave one badly curved element by a wall (skfem's inverse mapping then fails); a slightly
        # finer mesh is still within the accuracy target, so try that before giving up
        for k, fac in enumerate((1.0, 0.91, 0.83, 0.75)):
            try:
                return self._model(f_top, ppw / fac)
            except Exception as e:  # noqa: BLE001
                if "Newton iteration" not in str(e) or k == 3:
                    raise

    def _model(self, f_top: float, ppw: float) -> AxiModel:
        import netgen.occ as occ
        h = C0 / max(f_top, 1.0) / ppw * (self.order / 2)
        face = self.air
        for e in face.edges:
            hh = min(h, self.edge_maxh.get(e.name, h))
            if (e.name or "").startswith("cone_"):          # moving surfaces: at least ~6 elements across
                lo, hi = e.bounding_box
                hh = min(hh, max(float(np.linalg.norm([hi.x - lo.x, hi.y - lo.y])) / 6, 1e-4))
            e.maxh = hh
        # closeedgefac: cells across narrow passages (a tube, a horn throat, a plug gap) even where the
        # wavelength alone would allow big ones; without it their end corrections come out wrong at low f
        ng = occ.OCCGeometry(face, dim=2).GenerateMesh(maxh=min(h, self.R / 8), closeedgefac=2)
        mesh = from_netgen_2d(ng, self.R, self.baffle)
        return AxiModel(mesh, self.sources, order=self.order, f_top=f_top, narrow=self.narrow,
                        wall_losses=self.wall_losses, absorber_z=self.absorber_z)


def bands(freqs, octaves: float = 1.0):
    """Split sorted frequencies into groups spanning at most `octaves` each."""
    freqs = np.sort(np.asarray(freqs, float))
    out, start = [], 0
    for i in range(1, len(freqs) + 1):
        if i == len(freqs) or freqs[i] > freqs[start] * 2 ** octaves:
            out.append(freqs[start:i])
            start = i
    return out


@dataclass
class AxiSweep:
    freqs: np.ndarray
    Za: np.ndarray                    # (nf, ns, ns)
    angles: np.ndarray                # polar angles (deg)
    H: np.ndarray                     # (nf, nangles, ns): pressure at r_eval per unit velocity
    r_eval: float
    ndofs: list                       # per band
    convergence_db: float = None      # largest change in |H| (dB) when each band's mesh is refined once more
    Pt: np.ndarray = None             # (nf, ns): mean pressure on the "absorber" (a tube's end) per unit velocity


class Cancelled(Exception):
    """A sweep stopped by its cancel() check."""


def work(freqs) -> np.ndarray:
    """Relative cost of solving at each frequency (the mesh grows as f^2 above the lowest bands): for progress and
    time-left estimates."""
    f = np.asarray(freqs, float)
    return 1.0 + (f / 3000.0) ** 2


def sweep(design: AxiDesign, freqs, angles_deg=(0.0,), r_eval: float = 1.0, ppw: float = 6.0,
          check: bool = False, tick=None, cancel=None) -> AxiSweep:
    """Solve at `freqs` with one mesh per octave band (sized for the band's top). check: also solve the top of
    every band on a mesh 1.5x finer and report the largest change of the far field (dB). tick(f): called after
    each frequency is solved; cancel(): True stops the sweep (raises Canceled) before the next mesh or
    frequency."""
    freqs = np.sort(np.asarray(freqs, float))
    th = np.radians(np.asarray(angles_deg, float))
    ns = len(design.sources)
    Za = np.zeros((len(freqs), ns, ns), complex)
    H = np.zeros((len(freqs), len(th), ns), complex)
    Pt = np.zeros((len(freqs), ns), complex)
    has_tube = False
    ndofs, worst, k = [], 0.0, 0
    from concurrent.futures import ThreadPoolExecutor
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))

    def stop():
        if cancel is not None and cancel():
            raise Cancelled()

    def one(m, f):
        stop()
        P = m.solve(f)
        pt = m.tube_pressure(P)
        out = m.forces(P, f), m.far_field(P, f, r_eval, th), (np.zeros(ns) if pt is None else pt)
        if tick is not None:
            tick(f)
        return out
    for band in bands(freqs):
        stop()
        m = design.model(band[-1], ppw)
        ndofs.append(m.ndofs)
        has_tube = has_tube or m.abs_vec is not None
        m.factor(band[0])                   # builds the shared pieces once, before the threads (SuperLU frees the GIL)
        with blas_single(), ThreadPoolExecutor(max_workers=min(workers, len(band))) as ex:
            for za, h, pt in ex.map(lambda f: one(m, f), band):
                Za[k], H[k], Pt[k] = za, h, pt
                k += 1
        if check:
            mf = design.model(band[-1], 1.5 * ppw)
            Pf = mf.solve(band[-1])
            Hf = mf.far_field(Pf, band[-1], r_eval, th)
            worst = max(worst, float(np.max(np.abs(20 * np.log10(np.abs(Hf) / np.abs(H[k - 1]))))))
    return AxiSweep(freqs, Za, np.asarray(angles_deg, float), H, r_eval, ndofs, worst if check else None,
                    Pt if has_tube else None)


def ring_sweep(design: AxiDesign, freqs, angles_deg=(0.0,), r_eval: float = 1.0, ppw: float = 6.0):
    """(freqs, H (nf, nangles, K)): the far field per unit velocity of each flex ring of the first source on its
    own (front minus back), so the response for any ring motion is a weighted sum (the break-up fit,
    post/breakup_fit.py). The source must have flex (its ConeGeometry)."""
    freqs = np.sort(np.asarray(freqs, float))
    th = np.radians(np.asarray(angles_deg, float))
    src = design.sources[0]
    if src.flex is None:
        raise ValueError("the ring sweep needs a flexing cone")
    K = len(src.flex.ring_nodes())
    H = np.zeros((len(freqs), len(th), K), complex)
    from concurrent.futures import ThreadPoolExecutor
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    k0 = 0
    for band in bands(freqs):
        m = design.model(band[-1], ppw)
        zero = np.zeros((m.ndofs, K))
        R = m.ring_load.get(f"cone_front_{src.index}", zero) - m.ring_load.get(f"cone_back_{src.index}", zero)
        m.factor(band[0])

        def one(f):
            sol = m.factor(f)
            rhs = 2j * np.pi * f * R
            P = np.column_stack([sol(rhs[:, j]) for j in range(K)])
            return m.far_field(P, f, r_eval, th)
        with blas_single(), ThreadPoolExecutor(max_workers=min(workers, len(band))) as ex:
            for h in ex.map(one, band):
                H[k0] = h
                k0 += 1
    return freqs, H


# ------------------------------------------------------------------ drivers in r-z
def profile_in_baffle(pieces, R: float, index: int = 0, fixed=(), spline: bool = True) -> object:
    """The air in front of a moving profile set in an infinite baffle at z = 0 (air above), as an OCC face for
    AxiDesign: pieces = [(r, z) point lists] from the axis outwards, ending on the plane; their edges are the moving
    surface cone_front_<index>, except pieces whose position is in `fixed` (e.g. a pole piece: 'wall')."""
    import netgen.occ as occ
    wp = occ.WorkPlane()
    wp.MoveTo(*pieces[0][0])
    for k, p in enumerate(pieces):
        nm = "wall" if k in fixed else f"cone_front_{index}"
        if spline and len(p) > 2:
            wp.Spline([occ.gp_Pnt2d(*q) for q in p[1:]], name=nm)
        else:
            for q in p[1:]:
                wp.LineTo(*q, name=nm)
    end = pieces[-1][-1]
    if abs(end[1]) > 1e-12:
        wp.LineTo(end[0], 0.0, name="wall")
    wp.LineTo(R, 0.0, name="baffle").ArcTo(0.0, R, occ.gp_Vec2d(0, 1), name="outer")
    wp.LineTo(0.0, pieces[0][0][1], name="axis")
    face = wp.Face()
    if face.mass < 0:
        face = face.Reversed()
    return face


def cone_in_baffle(geom, R: float = None, index: int = 0, plug=None, flex: bool = False) -> AxiDesign:
    """A real cone's front (geometry/cone.ConeGeometry) in an infinite baffle at the frame plane (the rim of the
    surround, as fem/airload.py does), moving axially with its surround taper: the bare driver of the phase-plug
    designer. plug: a geometry.device.PhasePlug in front of it (a fixed solid)."""
    ze = geom.z_edge
    segs = [[(r, z - ze) for r, z in p] for n, p in geom.segments() if n != "pole"]
    fixed = ()
    if geom.r_hole > 0:                       # open centre: the fixed pole face closes it
        segs = [[(0.0, geom.z_inner - ze), (geom.r_hole, geom.z_inner - ze)]] + segs
        fixed = (0,)
    top = 0.0
    if plug is not None:
        top = plug.top(geom) - ze
    R = R or max(4 * geom.r_sur, 2.5 * top, 0.1)
    face = profile_in_baffle(segs, R, index, fixed)
    edge_maxh = {}
    if plug is not None:
        import netgen.occ as occ
        for P in plug.polygons(geom):
            pts = [(r, z - ze) for r, z in P]
            wp = occ.WorkPlane()
            wp.MoveTo(*pts[0])
            for q in pts[1:]:
                wp.LineTo(*q, name="plug")
            wp.Close(name="plug")
            cut = wp.Face()
            if cut.mass < 0:
                cut = cut.Reversed()
            face = face - cut
        edge_maxh["plug"] = max(min(plug.base_radius / 6, 1.5 * plug.gap if plug.mount == "conformal" else 1.0,
                                    plug.slot_width if plug.slots else 1.0), 2e-4)
    return AxiDesign(face, R, True, [AxiSource(index, taper=geom.taper, flex=geom if flex else None)],
                     edge_maxh=edge_maxh)


def horn_in_baffle(horn, geom=None, R: float = None, index: int = 0, flex: bool = False,
                   a: float = None) -> AxiDesign:
    """A round horn / waveguide (geometry.horn.Horn) on an infinite baffle, its throat over a driver: a real cone
    (geometry.cone.ConeGeometry, set in the baffle as cone_in_baffle does) or, with geom=None, a flat piston filling
    the throat (a compression driver's exit, plane-wave source). horn=None: the same driver without a horn (a =
    the flat piston's radius then)."""
    import netgen.occ as occ
    top = horn.depth if horn is not None else 0.0
    if R is None:                       # just round the horn (the DtN boundary is exact at any radius around it)
        # (no horn: the bare piston, which the ball must hold too; a fixed 6 cm ball cut wider pistons in two)
        reach = math.hypot(top, horn.mouth_radius + max(horn.rim, 1e-3)) if horn is not None else float(a or 0.0)
        if geom is not None:
            reach = max(reach, 1.2 * geom.r_sur)
        R = max(1.1 * reach + 0.01, 0.06 if geom is None else 0.1)
    if geom is not None:
        base = cone_in_baffle(geom, R=R, index=index, flex=flex)
        face, sources = base.air, base.sources
    else:
        a = horn.throat_radius if horn is not None else a
        wp = occ.WorkPlane()
        wp.MoveTo(0, 0).LineTo(a, 0, name=f"cone_front_{index}").LineTo(R, 0, name="baffle")
        wp.ArcTo(0, R, occ.gp_Vec2d(0, 1), name="outer").LineTo(0, 0, name="axis")
        face = wp.Face()
        if face.mass < 0:
            face = face.Reversed()
        sources = [AxiSource(index)]
    if horn is None:
        return AxiDesign(face, R, True, sources)
    # the base reaches 1 mm under the baffle (outside the air) so no horn edge lies along the baffle line; the
    # throat wall rises straight from there to the baffle (a dipped first profile segment would cross the baffle a
    # hair outside the throat radius and leave a micrometre sliver that breaks the curved mesh)
    P = horn.polygon()
    a0 = horn.throat_radius
    pts = []
    for i, (r, z) in enumerate(P):
        if z > 1e-9:
            pts.append((r, z))
            continue
        if abs(r - a0) < 1e-12:
            nxt = P[(i + 1) % len(P)]
            if nxt[1] > 1e-9:                # the profile follows: under, then up to the baffle
                pts += [(r, -1e-3), (r, 0.0)]
            else:                            # the profile came before (reversed order): baffle, then under
                pts += [(r, 0.0), (r, -1e-3)]
            continue
        pts.append((r, -1e-3))
    wp = occ.WorkPlane()
    wp.MoveTo(*pts[0])
    for q in pts[1:]:
        wp.LineTo(*q, name="horn")
    wp.Close(name="horn")
    cut = wp.Face()
    if cut.mass < 0:
        cut = cut.Reversed()
    face = face - cut
    return AxiDesign(face, R, True, sources, edge_maxh={"horn": max(horn.throat_radius / 4, 5e-4)})


def cover_in_baffle(cover, geom=None, R: float = None, index: int = 0, flex: bool = False,
                    a: float = None) -> AxiDesign:
    """A slotted cover (geometry.cover.Cover) on an infinite baffle over a driver: a real cone (set in the baffle as
    cone_in_baffle does, the roll standing out of it) or, with geom=None, a flat piston of radius a. Exact for a
    central hole and ring slots without bridges; other patterns become rings with the same open area
    (Cover.rz_rings)."""
    import netgen.occ as occ
    top = cover.depth
    # the cover stands on the frame plane of the 3D model: the cone's roll top (cone_in_baffle puts the baffle at
    # the roll's clamping height, the roll above it)
    z0 = -geom.z_edge if geom is not None else 0.0
    if R is None:
        reach = math.hypot(top + z0, cover.outer_radius)
        if geom is not None:
            reach = max(reach, 1.2 * geom.r_sur)
        R = max(1.1 * reach + 0.01, 0.1)
    if geom is not None:
        base = cone_in_baffle(geom, R=R, index=index, flex=flex)
        face, sources = base.air, base.sources
    else:
        wp = occ.WorkPlane()
        wp.MoveTo(0, 0).LineTo(a, 0, name=f"cone_front_{index}").LineTo(R, 0, name="baffle")
        wp.ArcTo(0, R, occ.gp_Vec2d(0, 1), name="outer").LineTo(0, 0, name="axis")
        face = wp.Face()
        if face.mass < 0:
            face = face.Reversed()
        sources = [AxiSource(index)]
    for poly in cover.rz_polygons(under=1e-3 + z0):
        wp = occ.WorkPlane()
        pts = [(r, z + z0) for r, z in poly]
        wp.MoveTo(*pts[0])
        for q in pts[1:]:
            wp.LineTo(*q, name="cover")
        wp.Close(name="cover")
        cut = wp.Face()
        if cut.mass < 0:
            cut = cut.Reversed()
        face = face - cut
    from ..geometry.cover import min_gap
    return AxiDesign(face, R, True, sources, edge_maxh={"cover": max(min_gap(cover) / 3, 3e-4)})
