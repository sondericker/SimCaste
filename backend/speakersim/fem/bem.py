"""Boundary-element radiation from the real cabinet shape (engines["bem"]).

The outside of the cabinet is a closed surface S: rigid walls, plus the vibrating cone fronts and the port / line
mouths as velocity patches. With the normal n pointing out of the cabinet into the air and e^{+jwt}, the pressure
outside is the Kirchhoff-Helmholtz integral

    p(x) = integral_S [ p(y) dG/dn_y - G(x, y) q(y) ] dS_y,    G = e^{-jkR} / (4 pi R),   q = dp/dn = -j w rho v_n

and on the surface (collocation at element centroids, constant elements) the Burton-Miller combination of the
boundary integral equation and its normal derivative removes the spurious "irregular frequencies" of the
cabinet's interior volume (Burton & Miller 1971):

    (1/2 I - H - a W) p = -G q - a (K' + 1/2 I) q,     a = -j / k

    G_ij = int G,  H_ij = int dG/dn_y,  K'_ij = int dG/dn_x,  W_ij = f.p. int d2G/dn_x dn_y   over element j at x_i.

Self terms on flat triangles use closed forms for the 1/R and 1/R^3 singularities (sub-triangles from the
centroid); nearby elements use subdivided Gauss quadrature, distant ones the centroid rule. The surface mesh is
refined per half-octave band (about 7 elements per wavelength) and capped at max_elements() (by this computer's memory), which sets the highest
frequency this engine can reach for a given cabinet.
"""
from __future__ import annotations

import logging
import time

import numpy as np

from ..constants import C0, RHO0

log = logging.getLogger("speakersim.bem")
ELEMS_PER_WAVELENGTH = 7.0
MIN_CAP, MAX_CAP, NO_RAM_CAP = 3200, 80000, 20000    # limits of max_elements(); the last when the RAM is unknown
RAM_SHARE = 0.4          # share of the computer's RAM one solve may use
FAST_MIN = 2000          # elements above which a surface without mirror planes uses the H-matrix (bem_fast.py)
FAST_BYTES = 1.3e5        # bytes per element the H-matrix solver may need
WORK_BYTES = 1.3e9       # the threads' blocks of rows while the matrices are filled (measured at 41,000 elements)

# Dunavant degree-5 rule on the reference triangle (barycentric coordinates, weights summing to 1)
_A1, _B1 = 0.059715871789770, 0.470142064105115
_A2, _B2 = 0.797426985353087, 0.101286507323456
_DUN_L = np.array([[1 / 3, 1 / 3, 1 / 3],
                   [_A1, _B1, _B1], [_B1, _A1, _B1], [_B1, _B1, _A1],
                   [_A2, _B2, _B2], [_B2, _A2, _B2], [_B2, _B2, _A2]])
_DUN_W = np.array([0.225, *([0.132394152788506] * 3), *([0.125939180544827] * 3)])


def _subdivide(levels=2):
    """Barycentric points/weights for a triangle split into 4^levels sub-triangles, Dunavant on each."""
    tris = [np.eye(3)]
    for _ in range(levels):
        nxt = []
        for T in tris:
            a, b, c = T
            ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
            nxt += [np.array([a, ab, ca]), np.array([ab, b, bc]), np.array([ca, bc, c]), np.array([ab, bc, ca])]
        tris = nxt
    L = np.concatenate([_DUN_L @ T for T in tris])
    W = np.tile(_DUN_W, len(tris)) / len(tris)
    return L, W


_NEAR_L, _NEAR_W = _subdivide(2)


# ------------------------------------------------------------------ surface
class Surface:
    """Triangulated closed surface with outward normals and velocity patches."""

    def __init__(self, V, F, patch):
        self.V = np.asarray(V, float)
        self.F = np.asarray(F, int)
        self.patch = np.asarray(patch, int)       # -1 rigid, else patch index
        P0, P1, P2 = self.V[self.F[:, 0]], self.V[self.F[:, 1]], self.V[self.F[:, 2]]
        cr = np.cross(P1 - P0, P2 - P0)
        self.A = 0.5 * np.linalg.norm(cr, axis=1)
        self.n = cr / (2 * self.A[:, None])
        self.c = (P0 + P1 + P2) / 3
        self.h = np.sqrt(2 * self.A)
        self.N = len(self.F)


def box_surface(lo, hi, h, patches):
    """Surface of the axis-aligned box [lo, hi] with cells of about h and velocity patches.

    patches: [{"center", "normal", "kind": "disc" | "rect", "radius" | ("half", "axes"), "area"}]. A triangle whose
    centroid lies inside a patch on the same face belongs to it (the nearest triangle if none does); each patch's
    velocity is later scaled by its true area / the area of its triangles, so its volume velocity is exact."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    V, F = [], []
    for ax in range(3):
        u, v = [i for i in range(3) if i != ax]
        # even counts: with the alternating diagonals the surface is then its own mirror image about the box's three
        # centre planes, element by element (mirror_maps)
        nu = 2 * max(1, int(np.ceil((hi[u] - lo[u]) / h / 2)))
        nv = 2 * max(1, int(np.ceil((hi[v] - lo[v]) / h / 2)))
        us, vs = np.linspace(lo[u], hi[u], nu + 1), np.linspace(lo[v], hi[v], nv + 1)
        for side, val in ((-1, lo[ax]), (1, hi[ax])):
            base = len(V)
            for j in range(nv + 1):
                for i in range(nu + 1):
                    p = np.zeros(3); p[ax] = val; p[u] = us[i]; p[v] = vs[j]
                    V.append(p)
            for j in range(nv):
                for i in range(nu):
                    a = base + j * (nu + 1) + i
                    b, c, d = a + 1, a + nu + 2, a + nu + 1
                    t1, t2 = ((a, b, c), (a, c, d)) if (i + j) % 2 == 0 else ((a, b, d), (b, c, d))
                    for t in (t1, t2):
                        P = np.array([V[k] for k in t])
                        nrm = np.cross(P[1] - P[0], P[2] - P[0])
                        F.append(t if np.sign(nrm[ax]) == side else (t[0], t[2], t[1]))
    V = np.array(V)
    # merge duplicate vertices along the box edges
    key = np.round(V / (1e-6 + 1e-9), 0)
    _u, inv = np.unique(key, axis=0, return_inverse=True)
    Vm = np.zeros((inv.max() + 1, 3))
    Vm[inv.ravel()] = V
    F = inv.ravel()[np.array(F)]
    return assign_patches(Surface(Vm, F, -np.ones(len(F), int)), h, patches)


def assign_patches(s, h, patches):
    """Give the surface its velocity patches (see box_surface): s.patch per triangle and s.scale per patch."""
    patch = -np.ones(s.N, int)
    for k, pt in enumerate(patches):
        nrm = np.asarray(pt["normal"], float)
        cen = np.asarray(pt["center"], float)
        on_face = (s.n @ nrm > 0.99) & (np.abs((s.c - cen) @ nrm) < 0.5 * h + 1e-6)
        d = s.c - cen
        if pt["kind"] == "disc":
            inside = on_face & (np.linalg.norm(d - (d @ nrm)[:, None] * nrm, axis=1) <= pt["radius"])
        else:
            (hu, hv), (au, av) = pt["half"], pt["axes"]
            inside = on_face & (np.abs(d[:, au]) <= hu) & (np.abs(d[:, av]) <= hv)
        inside &= patch < 0
        if not inside.any():
            cand = np.where(on_face & (patch < 0))[0]
            if not len(cand):
                cand = np.where(patch < 0)[0]
            inside = np.zeros(s.N, bool)
            inside[cand[np.argmin(np.linalg.norm(s.c[cand] - cen, axis=1))]] = True
        patch[inside] = k
    s.patch = patch
    s.scale = np.array([pt["area"] / s.A[patch == k].sum() for k, pt in enumerate(patches)])
    return s


# ------------------------------------------------------------------ kernels
def _kern(x, nx, y, ny, k):
    """G, dG/dn_y, dG/dn_x, d2G/dn_x dn_y for arrays broadcasting x (..., 3) against y (..., 3)."""
    r = y - x
    R = np.linalg.norm(r, axis=-1)
    R = np.maximum(R, 1e-12)
    e = np.exp(-1j * k * R) / (4 * np.pi)
    G = e / R
    G1 = -(1 + 1j * k * R) * e / R ** 2
    G2 = e * (2 + 2j * k * R - (k * R) ** 2) / R ** 3
    rny = np.sum(r * ny, axis=-1)
    rnx = np.sum(r * nx, axis=-1)
    nxny = np.sum(nx * ny, axis=-1)
    Hy = G1 * rny / R
    Kx = -G1 * rnx / R
    W = -G2 * rnx * rny / R ** 2 - G1 * nxny / R + G1 * rnx * rny / R ** 3
    return G, Hy, Kx, W


def _self_terms(s, k):
    """Closed-form singular parts at each element's own centroid (flat triangles): G_ii and W_ii."""
    P = s.V[s.F]                                     # (N, 3, 3)
    x = s.c
    I1 = np.zeros(s.N)                               # integral of 1/R
    I3 = np.zeros(s.N)                               # finite part of integral of 1/R^3
    for e in range(3):
        a, b = P[:, e], P[:, (e + 1) % 3]
        ab = b - a
        L = np.linalg.norm(ab, axis=1)
        t = ab / L[:, None]
        foot = a + ((x - a) * t).sum(1)[:, None] * t
        hgt = np.linalg.norm(x - foot, axis=1)
        ta = ((a - foot) * t).sum(1) / hgt
        tb = ((b - foot) * t).sum(1) / hgt
        I1 += hgt * (np.arcsinh(tb) - np.arcsinh(ta))
        I3 += -(tb / np.sqrt(1 + tb ** 2) - ta / np.sqrt(1 + ta ** 2)) / hgt
    # regular remainders by quadrature (7 points; the centroid point uses the limits)
    Q = np.einsum("qv,nvd->nqd", _NEAR_L, P)
    R = np.linalg.norm(Q - x[:, None, :], axis=2)
    Rs = np.maximum(R, 1e-12)
    g_rem = np.where(R > 1e-12, (np.exp(-1j * k * Rs) - 1) / Rs, -1j * k)
    w_rem = np.where(R > 1e-12, ((1 + 1j * k * Rs) * np.exp(-1j * k * Rs) - 1 - (k * Rs) ** 2 / 2) / Rs ** 3,
                     -1j * k ** 3 / 3)
    wq = _NEAR_W[None, :] * s.A[:, None]
    Gii = (I1 + (g_rem * wq).sum(1)) / (4 * np.pi)
    Wii = (I3 + (k ** 2 / 2) * I1 + (w_rem * wq).sum(1)) / (4 * np.pi)
    return Gii, Wii


def _kern_fast(x, nx, y, ny, k):
    """_kern for x (b, 3) against y (N, 3) (all pairs), in real arithmetic on coordinate components: (b, N) each."""
    rx = y[None, :, 0] - x[:, None, 0]
    ry = y[None, :, 1] - x[:, None, 1]
    rz = y[None, :, 2] - x[:, None, 2]
    R = np.sqrt(rx * rx + ry * ry + rz * rz)
    np.maximum(R, 1e-12, out=R)
    iR = 1.0 / R
    kr = k * R
    er = np.cos(kr) * (0.25 / np.pi)
    ei = np.sin(kr) * (-0.25 / np.pi)
    rny = (rx * ny[None, :, 0] + ry * ny[None, :, 1] + rz * ny[None, :, 2]) * iR      # cos to n_y
    rnx = (rx * nx[:, None, 0] + ry * nx[:, None, 1] + rz * nx[:, None, 2]) * iR      # cos to n_x
    nxny = nx[:, None, 0] * ny[None, :, 0] + nx[:, None, 1] * ny[None, :, 1] + nx[:, None, 2] * ny[None, :, 2]
    del rx, ry, rz
    iR2 = iR * iR
    G = (er + 1j * ei) * iR
    g1r = -(er - kr * ei) * iR2                          # G' = dG/dR
    g1i = -(ei + kr * er) * iR2
    H = (g1r + 1j * g1i) * rny
    K = -(g1r + 1j * g1i) * rnx
    A_, B_ = 2 - kr * kr, 2 * kr
    g2r = (er * A_ - ei * B_) * iR2 * iR                # G''
    g2i = (er * B_ + ei * A_) * iR2 * iR
    c = rnx * rny
    W = -(g2r + 1j * g2i) * c - (g1r + 1j * g1i) * iR * (nxny - c)
    return G, H, K, W


class _Rows:
    """The rows of G, H, K', W for chosen collocation elements, a block at a time (threads can share one)."""

    def __init__(self, s: Surface, k: float):
        self.s, self.k = s, k
        P = s.V[s.F]
        self.q7 = np.einsum("qv,nvd->nqd", _DUN_L, P)          # (N, 7, 3)
        self.qn = np.einsum("qv,nvd->nqd", _NEAR_L, P)         # (N, 112, 3)
        self.Gii, self.Wii = _self_terms(s, k)

    def __call__(self, r):
        """(G, H, K', W), each (len(r), N), for the collocation elements r."""
        s, k = self.s, self.k
        A = s.A[None, :]
        G, H, K, W = (m * A for m in _kern_fast(s.c[r], s.n[r], s.c, s.n, k))
        dist = np.linalg.norm(s.c[r][:, None, :] - s.c[None, :, :], axis=2)
        hh = np.maximum(s.h[r][:, None], s.h[None, :])
        for (lim_lo, lim_hi, Wq, qp) in ((2.2, 6.0, _DUN_W, self.q7), (0.0, 2.2, _NEAR_W, self.qn)):
            ii, jj = np.where((dist >= lim_lo * hh) & (dist < lim_hi * hh))
            sel = r[ii] != jj
            ii, jj = ii[sel], jj[sel]
            for c0 in range(0, len(ii), 3000):
                a, b = ii[c0:c0 + 3000], jj[c0:c0 + 3000]
                g, hy, kx, w = _kern(s.c[r[a]][:, None, :], s.n[r[a]][:, None, :], qp[b], s.n[b][:, None, :], k)
                wq = Wq[None, :] * s.A[b][:, None]
                G[a, b] = (g * wq).sum(1); H[a, b] = (hy * wq).sum(1)
                K[a, b] = (kx * wq).sum(1); W[a, b] = (w * wq).sum(1)
        i = np.arange(len(r))
        G[i, r], W[i, r] = self.Gii[r], self.Wii[r]
        H[i, r] = K[i, r] = 0.0
        return G, H, K, W


def _threads():
    import os
    return max(1, min(8, os.cpu_count() or 2))


def assemble(s: Surface, k: float, block: int = 256):
    """G, H, K', W (N x N complex)."""
    from concurrent.futures import ThreadPoolExecutor
    N = s.N
    out = [np.empty((N, N), complex) for _ in range(4)]
    rows = _Rows(s, k)

    def fill(i0):
        r = np.arange(i0, min(N, i0 + block))
        for M, m in zip(out, rows(r)):
            M[r] = m
    with ThreadPoolExecutor(max_workers=_threads()) as ex:
        list(ex.map(fill, range(0, N, block)))
    return tuple(out)


def mirror_maps(s: Surface):
    """One element permutation per centre plane of the surface's bounding box about which it is its own mirror image
    (kept on the surface). A box has all three, wherever its drivers sit: they are in the right-hand side only."""
    if not hasattr(s, "_mirror"):
        from scipy.spatial import cKDTree
        lo, hi = s.V.min(0), s.V.max(0)
        tree = cKDTree(s.c)
        tol = 1e-7 * float((hi - lo).max())
        s._mirror = []
        for ax in range(3):
            c, n = s.c.copy(), s.n.copy()
            c[:, ax] = lo[ax] + hi[ax] - c[:, ax]
            n[:, ax] *= -1
            d, j = tree.query(c)
            if (d.max() < tol and np.array_equal(j[j], np.arange(s.N)) and (j != np.arange(s.N)).all()
                    and np.abs(s.n[j] - n).max() < 1e-6 and np.abs(s.A[j] / s.A - 1).max() < 1e-6
                    and _same_shape(s, j, ax, lo[ax] + hi[ax], tol)):
                s._mirror.append(j)
    return s._mirror


def _same_shape(s, j, ax, two_c, tol):
    """The mirrored triangles have their partners' corners (not just the same centroid, area and normal)."""
    P = s.V[s.F]
    M = P.copy()
    M[..., ax] = two_c - M[..., ax]
    d = np.linalg.norm(M[:, :, None, :] - P[j][:, None, :, :], axis=-1)
    return bool((d.min(axis=2) < 10 * tol).all())


def solve_surface(s: Surface, f: float, vn: np.ndarray):
    """Surface pressure (N, ncols) for normal velocities vn (N, ncols) (outward, m/s).

    On a surface with mirror planes the equations separate exactly into one system per combination of even / odd
    about each plane: 8 systems of N / 8 unknowns for a box, with only N / 8 rows to evaluate. Without mirror planes,
    or when those systems would not fit in memory, the compressed solver (bem_fast.py) takes over."""
    import itertools
    from concurrent.futures import ThreadPoolExecutor
    import scipy.linalg as sla
    w = 2 * np.pi * f
    k = w / C0
    a = -1j / k
    q = -1j * w * RHO0 * np.asarray(vn, complex)
    N, nc = q.shape
    maps = mirror_maps(s)
    if _use_fast(N, len(maps)):
        try:
            from . import bem_fast
            return bem_fast.solve_surface(s, f, vn)
        except Exception as e:  # noqa: BLE001 - no Numba, or GMRES gave up: the dense solver, if it fits
            if not _dense_fits(N, len(maps)):
                raise
            log.warning("compressed BEM failed (%s: %s); solving with dense matrices", type(e).__name__, e)
    group = [(np.arange(N), ())]
    for p, m in enumerate(maps):
        group += [(m[g], t + (p,)) for g, t in group]
    reps = np.where(np.min([g for g, _t in group], axis=0) == np.arange(N))[0]
    orbit = np.array([g[reps] for g, _t in group])                     # (|G|, n): the images of each representative
    n, ng = len(reps), len(group)
    chars = np.array([[np.prod([sg[p] for p in t]) if t else 1.0 for _g, t in group]
                      for sg in itertools.product((1, -1), repeat=len(maps))])          # (sectors, |G|)
    qs = np.einsum("sg,gnc->snc", chars, q[orbit]) / ng                  # each sector's share of the velocities
    live = [i for i in range(ng) if np.abs(qs[i]).max() > 1e-13 * max(np.abs(q).max(), 1e-300)]
    A = {i: np.empty((n, n), complex) for i in live}
    rhs = {i: np.empty((n, nc), complex) for i in live}
    rows = _Rows(s, k)
    block = max(16, min(256, int(4e6 // N)))

    def fill(i0):
        i1 = min(n, i0 + block)
        G, H, K, W = rows(reps[i0:i1])
        B = H + a * W
        C = G + a * K
        Bo, Co = [B[:, o] for o in orbit], [C[:, o] for o in orbit]
        for i in live:
            A[i][i0:i1] = -sum(c * m for c, m in zip(chars[i], Bo))
            rhs[i][i0:i1] = -(sum(c * m for c, m in zip(chars[i], Co)) @ qs[i])
    with ThreadPoolExecutor(max_workers=_threads()) as ex:
        list(ex.map(fill, range(0, n, block)))
    out = np.zeros((N, nc), complex)
    for i in live:
        M = A.pop(i)
        M[np.arange(n), np.arange(n)] += 0.5
        b = rhs[i] - 0.5 * a * qs[i]
        y = sla.lu_solve(sla.lu_factor(M, overwrite_a=True, check_finite=False), b, check_finite=False)
        for c, o in zip(chars[i], orbit):
            out[o] += c * y
    return out


def field(s: Surface, f: float, p_s: np.ndarray, vn: np.ndarray, pts: np.ndarray):
    """Pressure at points (no, 3) outside the surface (centroid rule; for points well away from it)."""
    w = 2 * np.pi * f
    k = w / C0
    q = -1j * w * RHO0 * np.asarray(vn, complex)
    out = np.zeros((len(pts), p_s.shape[1]), complex)
    for o0 in range(0, len(pts), 128):
        x = pts[o0:o0 + 128, None, :]
        g, hy, _kx, _w = _kern(x, np.zeros_like(x), s.c[None], s.n[None], k)
        out[o0:o0 + 128] = (hy * s.A[None]) @ p_s - (g * s.A[None]) @ q
    return out


def mesh_size(f: float) -> float:
    return C0 / (ELEMS_PER_WAVELENGTH * f)


def _dense_fits(n: int, planes: int) -> bool:
    """Whether the dense systems of n elements with this many mirror planes fit in this computer's share of RAM."""
    return n <= max_elements() / 2 ** (0.5 * (3 - planes))


def _use_fast(n: int, planes: int) -> bool:
    return (planes == 0 and n > FAST_MIN) or not _dense_fits(n, planes)


def box_bytes(n: int) -> float:
    """Peak memory of solve_surface on a box of n elements: eight complex matrices of (n / 8)^2, and the work space."""
    return 2.0 * n ** 2 + WORK_BYTES


def max_elements(ram_bytes: float | None = None) -> int:
    """Most surface elements a box solve may use on this computer: what fits in RAM_SHARE of its RAM (16 GB: about
    53,000). From the total, not the free memory, so a design gives the same answer every time.
    $SIMCASTE_BEM_MAX overrides it."""
    import os
    if ram_bytes is None:
        env = os.environ.get("SIMCASTE_BEM_MAX", "").strip()
        if env.isdigit() and int(env) > 0:
            return int(env)
        from ..sysinfo import ram_gb
        ram_bytes = _RAM.setdefault("total", ram_gb()[0] * 2.0 ** 30)
    if ram_bytes <= 0:
        return NO_RAM_CAP
    n = np.sqrt(max(RAM_SHARE * ram_bytes - WORK_BYTES, 0.0) / 2.0)
    return int(min(max(n, MIN_CAP), MAX_CAP))


def max_elements_fast() -> int:
    """Most elements for a surface without mirror planes (bem_fast.py): a whole process peaked
    at 97 kB an element with 47,000 (M2, 2026-12-17), the rest is reserve. Without Numba, what the dense solver can hold."""
    from importlib.util import find_spec
    n = max_elements()
    if find_spec("numba") is None:
        return int(n / 2 ** 1.5)
    ram = _RAM.get("total", 0.0)
    return int(min(MAX_CAP, max(RAM_SHARE * ram / FAST_BYTES, MIN_CAP))) if ram > 0 else NO_RAM_CAP


_RAM: dict = {}


def max_freq(lo, hi, cap: int | None = None) -> float:
    """Highest frequency the element cap (default: max_elements()) allows for a box [lo, hi]."""
    cap = cap or max_elements()
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    d = hi - lo
    return max_freq_area(2 * (d[0] * d[1] + d[1] * d[2] + d[0] * d[2]), cap)


def max_freq_area(area: float, cap: int, per_cell: float = 2.0) -> float:
    """The same for a surface of this area with per_cell triangles per h x h (a box: 2)."""
    h = np.sqrt(per_cell * area / cap) * 1.05
    return float(mesh_size(1.0) / h)
