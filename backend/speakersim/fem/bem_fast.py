"""The Burton-Miller BEM of fem/bem.py compressed with an H-matrix: for surfaces without mirror symmetry, and for ones
too big for dense matrices (improvement plan A3, option B). bem.solve_surface picks it; nothing else calls it.

Same formulation, quadrature and self terms as fem/bem.py (constant triangles, collocation at the centroids,
Burton-Miller with a = -j/k, e^{+jwt}):

    (1/2 I - H - a W) p = -(G + a K' + a/2 I) q

but the matrices are never formed densely:
  * a cluster tree (recursive bisection of the element centroids, leaves of <= `leaf` elements) and a block tree
    with the standard admissibility  min(diam s, diam t) <= eta * dist(s, t);
  * admissible (far) blocks by adaptive cross approximation with partial pivoting (ACA, Bebendorf 2000), then
    QR + SVD recompression to the tolerance; inadmissible (near) blocks dense, with fem/bem.py's near-field rules
    (112-point subdivided rule below 2.2 h, Dunavant-7 below 6 h, centroid beyond, closed-form self terms);
  * GMRES on the left matrix with a block-Jacobi preconditioner (dense LU of the diagonal blocks of clusters of
    about `pc_size` elements), the right-hand side by the second H-matrix;
  * every kernel entry, ACA and the H-matrix-vector product are compiled (Numba) code that releases the GIL; the
    threads are Python's own, because Numba's parallel loops abort the process when two solves overlap;
  * blocks are stored in complex64 (the compression is the larger error), vectors are complex128.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
import os

import numpy as np
from numba import njit

from ..constants import C0, RHO0
from . import bem as B

log = logging.getLogger("speakersim.bem")

_FOUR_PI = 4.0 * np.pi


def _jit(fn):
    """Compiled without the GIL; kept on disk between runs where Numba finds a place for it."""
    try:
        return njit(cache=True, nogil=True)(fn)
    except RuntimeError:                  # "no locator available": no writable cache folder
        return njit(nogil=True)(fn)


def _threads() -> int:
    return max(1, min(16, os.cpu_count() or 2))


# ------------------------------------------------------------------ geometry data for the kernels
class Geo:
    """Arrays the Numba kernels need, in the cluster (permuted) order."""

    def __init__(self, s: B.Surface, perm: np.ndarray):
        P = s.V[s.F][perm]
        self.c = np.ascontiguousarray(s.c[perm])
        self.n = np.ascontiguousarray(s.n[perm])
        self.A = np.ascontiguousarray(s.A[perm])
        self.h = np.ascontiguousarray(s.h[perm])
        self.q7 = np.ascontiguousarray(np.einsum("qv,nvd->nqd", B._DUN_L, P))
        self.qn = np.ascontiguousarray(np.einsum("qv,nvd->nqd", B._NEAR_L, P))
        self.w7 = np.ascontiguousarray(B._DUN_W.astype(float))
        self.wn = np.ascontiguousarray(B._NEAR_W.astype(float))
        self.N = len(perm)


@_jit
def _acc(xx, xy, xz, nx0, nx1, nx2, yx, yy, yz, ny0, ny1, ny2, k, wy, out):
    """Add the 4 kernels (G, H=dG/dn_y, K=dG/dn_x, W) at one quadrature point to out[0..3]."""
    rx, ry, rz = yx - xx, yy - xy, yz - xz
    R = np.sqrt(rx * rx + ry * ry + rz * rz)
    if R < 1e-12:
        R = 1e-12
    kr = k * R
    e = complex(np.cos(kr), -np.sin(kr)) / _FOUR_PI
    G = e / R
    G1 = -(1.0 + 1j * kr) * e / (R * R)
    G2 = e * (2.0 + 2j * kr - kr * kr) / (R * R * R)
    rny = rx * ny0 + ry * ny1 + rz * ny2
    rnx = rx * nx0 + ry * nx1 + rz * nx2
    nxny = nx0 * ny0 + nx1 * ny1 + nx2 * ny2
    out[0] += G * wy
    out[1] += G1 * rny / R * wy
    out[2] += -G1 * rnx / R * wy
    out[3] += (-G2 * rnx * rny / (R * R) - G1 * nxny / R + G1 * rnx * rny / (R * R * R)) * wy


@_jit
def _entry(i, j, mode, c, n, A, h, q7, qn, w7, wn, k, alpha, Gii, Wii):
    """mode 0: (1/2 I - H - a W)_ij,   mode 1: -(G + a K' + a/2 I)_ij."""
    if i == j:
        if mode == 0:
            return 0.5 - alpha * Wii[i]
        return -Gii[i] - 0.5 * alpha
    out = np.zeros(4, np.complex128)
    dx, dy, dz = c[j, 0] - c[i, 0], c[j, 1] - c[i, 1], c[j, 2] - c[i, 2]
    d = np.sqrt(dx * dx + dy * dy + dz * dz)
    hh = max(h[i], h[j])
    if d < 2.2 * hh:
        for q in range(qn.shape[1]):
            _acc(c[i, 0], c[i, 1], c[i, 2], n[i, 0], n[i, 1], n[i, 2], qn[j, q, 0], qn[j, q, 1], qn[j, q, 2],
                 n[j, 0], n[j, 1], n[j, 2], k, wn[q] * A[j], out)
    elif d < 6.0 * hh:
        for q in range(q7.shape[1]):
            _acc(c[i, 0], c[i, 1], c[i, 2], n[i, 0], n[i, 1], n[i, 2], q7[j, q, 0], q7[j, q, 1], q7[j, q, 2],
                 n[j, 0], n[j, 1], n[j, 2], k, w7[q] * A[j], out)
    else:
        _acc(c[i, 0], c[i, 1], c[i, 2], n[i, 0], n[i, 1], n[i, 2], c[j, 0], c[j, 1], c[j, 2],
             n[j, 0], n[j, 1], n[j, 2], k, A[j], out)
    if mode == 0:
        return -out[1] - alpha * out[3]
    return -out[0] - alpha * out[2]


@_jit
def _dense_block(r0, m, c0, nn, mode, c, n, A, h, q7, qn, w7, wn, k, alpha, Gii, Wii):
    out = np.empty((m, nn), np.complex128)
    for a in range(m):
        for b in range(nn):
            out[a, b] = _entry(r0 + a, c0 + b, mode, c, n, A, h, q7, qn, w7, wn, k, alpha, Gii, Wii)
    return out


@_jit
def _aca(r0, m, c0, nn, mode, eps, maxrank, c, n, A, h, q7, qn, w7, wn, k, alpha, Gii, Wii):
    """ACA with partial pivoting. Returns (U (m, r), V (r, nn), ok). ok False: not compressible below maxrank."""
    U = np.zeros((maxrank, m), np.complex128)
    V = np.zeros((maxrank, nn), np.complex128)
    used = np.zeros(m, np.bool_)
    i = 0
    rank = 0
    norm2 = 0.0
    tries = 0
    while rank < maxrank:
        row = np.empty(nn, np.complex128)
        for b in range(nn):
            row[b] = _entry(r0 + i, c0 + b, mode, c, n, A, h, q7, qn, w7, wn, k, alpha, Gii, Wii)
        for l in range(rank):
            row -= U[l, i] * V[l]
        used[i] = True
        j = np.argmax(np.abs(row))
        piv = row[j]
        if np.abs(piv) < 1e-300:
            # zero residual row: try another unused row
            tries += 1
            nxt = -1
            for a in range(m):
                if not used[a]:
                    nxt = a
                    break
            if nxt < 0 or tries > 3:
                break
            i = nxt
            continue
        v = row / piv
        col = np.empty(m, np.complex128)
        for a in range(m):
            col[a] = _entry(r0 + a, c0 + j, mode, c, n, A, h, q7, qn, w7, wn, k, alpha, Gii, Wii)
        for l in range(rank):
            col -= V[l, j] * U[l]
        nu = np.real(np.vdot(col, col))
        nv = np.real(np.vdot(v, v))
        cross = 0.0
        for l in range(rank):
            cross += 2.0 * np.real(np.vdot(U[l], col) * np.vdot(V[l], v))
        U[rank] = col
        V[rank] = v
        rank += 1
        norm2 += nu * nv + cross
        if np.sqrt(nu * nv) <= eps * np.sqrt(abs(norm2)):
            return U[:rank].T.copy(), V[:rank].copy(), True
        best = -1.0
        nxt = -1
        for a in range(m):
            if not used[a] and np.abs(col[a]) > best:
                best = np.abs(col[a])
                nxt = a
        if nxt < 0:
            return U[:rank].T.copy(), V[:rank].copy(), True
        i = nxt
    if rank == 0:
        return np.zeros((m, 0), np.complex128), np.zeros((0, nn), np.complex128), True
    return U[:rank].T.copy(), V[:rank].copy(), rank < maxrank


@_jit
def _recompress(U, V, eps):
    """Truncate U V to the relative tolerance eps by QR + SVD."""
    r = U.shape[1]
    if r <= 1:
        return U, V
    Qu, Ru = np.linalg.qr(U)
    Qv, Rv = np.linalg.qr(V.T.copy())
    W = np.ascontiguousarray(Ru) @ np.ascontiguousarray(Rv.T)
    X, s, Yh = np.linalg.svd(W)
    tot = s[0]
    kk = 1
    while kk < len(s) and s[kk] > eps * tot:
        kk += 1
    Xs = np.ascontiguousarray(X[:, :kk] * s[:kk])
    Yk = np.ascontiguousarray(Yh[:kk].T)
    Un = np.ascontiguousarray(Qu) @ Xs
    Vn = (np.ascontiguousarray(Qv) @ Yk).T.copy()
    return Un, Vn


@_jit
def _apply(x, lst, acc, br0, bm, bc0, bn, voff, boff, brank, D, Uf, Vf):
    """acc += the blocks in lst times x (N, ncol). voff -1: a dense block, else the low-rank block's offset in Vf."""
    ncol = x.shape[1]
    for q in range(lst.shape[0]):
        bi = lst[q]
        r0, m, c0, nn, off = br0[bi], bm[bi], bc0[bi], bn[bi], boff[bi]
        if voff[bi] < 0:
            for a in range(m):
                for b in range(nn):
                    dv = D[off + a * nn + b]
                    for cc in range(ncol):
                        acc[r0 + a, cc] += dv * x[c0 + b, cc]
        else:
            r, vo = brank[bi], voff[bi]
            tmp = np.zeros((r, ncol), np.complex128)
            for l in range(r):
                for b in range(nn):
                    vv = Vf[vo + l * nn + b]
                    for cc in range(ncol):
                        tmp[l, cc] += vv * x[c0 + b, cc]
            for a in range(m):
                for l in range(r):
                    uv = Uf[off + a * r + l]
                    for cc in range(ncol):
                        acc[r0 + a, cc] += uv * tmp[l, cc]


# ------------------------------------------------------------------ trees
class Cluster:
    __slots__ = ("lo", "hi", "bmin", "bmax", "kids")

    def __init__(self, lo, hi, bmin, bmax):
        self.lo, self.hi, self.bmin, self.bmax, self.kids = lo, hi, bmin, bmax, []

    @property
    def size(self):
        return self.hi - self.lo

    @property
    def diam(self):
        return float(np.linalg.norm(self.bmax - self.bmin))


def cluster_tree(pts: np.ndarray, leaf: int):
    """Recursive bisection at the median along the longest bounding-box side. Returns (root, perm)."""
    perm = np.arange(len(pts))

    def build(lo, hi):
        p = pts[perm[lo:hi]]
        cl = Cluster(lo, hi, p.min(0), p.max(0))
        if hi - lo > leaf:
            ax = int(np.argmax(cl.bmax - cl.bmin))
            order = np.argsort(p[:, ax], kind="stable")
            perm[lo:hi] = perm[lo:hi][order]
            mid = (lo + hi) // 2
            cl.kids = [build(lo, mid), build(mid, hi)]
        return cl

    root = build(0, len(pts))
    return root, perm


def _dist(s, t):
    d = np.maximum(0.0, np.maximum(s.bmin - t.bmax, t.bmin - s.bmax))
    return float(np.linalg.norm(d))


def block_tree(root, eta):
    """Leaves of the block tree: [(s, t, admissible)]."""
    out = []
    stack = [(root, root)]
    while stack:
        s, t = stack.pop()
        if min(s.diam, t.diam) <= eta * _dist(s, t):
            out.append((s, t, True))
        elif not s.kids or not t.kids:
            if s.kids and not t.kids and s.size > 2 * t.size:
                stack += [(sk, t) for sk in s.kids]
            elif t.kids and not s.kids and t.size > 2 * s.size:
                stack += [(s, tk) for tk in t.kids]
            else:
                out.append((s, t, False))
        else:
            stack += [(sk, tk) for sk in s.kids for tk in t.kids]
    return out


# ------------------------------------------------------------------ the H-matrix
class HMatrix:
    def __init__(self, geo, blocks, mode, k, alpha, Gii, Wii, eps, dtype, pool, threads):
        self.N = geo.N
        args = (geo.c, geo.n, geo.A, geo.h, geo.q7, geo.qn, geo.w7, geo.wn, k, alpha, Gii, Wii)
        res = [None] * len(blocks)

        def work(bi):
            s, t, adm = blocks[bi]
            m, nn = s.size, t.size
            if adm:
                maxr = max(1, min(m, nn) // 2)
                U, V, ok = _aca(s.lo, m, t.lo, nn, mode, eps, maxr, *args)
                if ok:
                    if U.shape[1] > 1:
                        U, V = _recompress(U, V, eps)
                    res[bi] = (1, U.astype(dtype), V.astype(dtype))
                    return
            res[bi] = (0, _dense_block(s.lo, m, t.lo, nn, mode, *args).astype(dtype), None)

        order = sorted(range(len(blocks)), key=lambda b: -blocks[b][0].size * blocks[b][1].size)
        list(pool.map(work, order))
        # pack
        nbk = len(blocks)
        br0 = np.empty(nbk, np.int64); bm = np.empty(nbk, np.int64)
        bc0 = np.empty(nbk, np.int64); bn = np.empty(nbk, np.int64)
        voff = -np.ones(nbk, np.int64); boff = np.zeros(nbk, np.int64); brank = np.zeros(nbk, np.int64)
        nd = sum(r[1].size for r in res if r[0] == 0)
        nu = sum(r[1].size for r in res if r[0] == 1)
        nv = sum(r[2].size for r in res if r[0] == 1)
        D = np.empty(max(nd, 1), dtype); Uf = np.empty(max(nu, 1), dtype); Vf = np.empty(max(nv, 1), dtype)
        od = ou = ov = 0
        cost = np.empty(nbk)
        self.n_dense = self.n_lowrank = 0
        self.ranks = []
        for bi, (s, t, _adm) in enumerate(blocks):
            br0[bi], bm[bi], bc0[bi], bn[bi] = s.lo, s.size, t.lo, t.size
            kind, X, Y = res[bi]
            if kind == 0:
                D[od:od + X.size] = X.ravel(); boff[bi] = od; od += X.size
                cost[bi] = X.size
                self.n_dense += 1
            else:
                r = X.shape[1]
                Uf[ou:ou + X.size] = X.ravel(); boff[bi] = ou; ou += X.size
                Vf[ov:ov + Y.size] = Y.ravel(); voff[bi] = ov; ov += Y.size
                brank[bi] = r
                cost[bi] = r * (s.size + t.size)
                self.n_lowrank += 1
                self.ranks.append(r)
            res[bi] = None
        self.pool, self.nth = pool, threads
        # balance the product: biggest blocks first, each to the least-loaded thread
        load = np.zeros(self.nth)
        lists = [[] for _ in range(self.nth)]
        for bi in np.argsort(-cost):
            t = int(np.argmin(load)); lists[t].append(bi); load[t] += cost[bi]
        self.assign = [np.array(sorted(x), np.int64) for x in lists if x]
        self.packed = (br0, bm, bc0, bn, voff, boff, brank, D, Uf, Vf)
        self.nbytes = D.nbytes + Uf.nbytes + Vf.nbytes

    def matvec(self, x):
        x2 = np.ascontiguousarray(x.reshape(self.N, -1), np.complex128)

        def part(lst):
            acc = np.zeros_like(x2)
            _apply(x2, lst, acc, *self.packed)
            return acc
        return sum(self.pool.map(part, self.assign)).reshape(x.shape)


class Solver:
    """Both H-matrices of a surface at one frequency; solve() gives the surface pressure. Use as a context manager."""

    def __init__(self, s: B.Surface, f: float, eps: float = 1e-4, leaf: int = 32, eta: float = 1.0,
                 dtype=np.complex64, pc_size: int = 384, threads: int | None = None):
        import scipy.linalg as sla
        t0 = time.perf_counter()
        self.s, self.f = s, f
        k = 2 * np.pi * f / C0
        alpha = -1j / k
        threads = threads or _threads()
        self.pool = ThreadPoolExecutor(max_workers=threads)
        root, perm = cluster_tree(s.c, leaf)
        self.perm = perm
        self.iperm = np.empty_like(perm)
        self.iperm[perm] = np.arange(len(perm))
        geo = Geo(s, perm)
        Gii, Wii = B._self_terms(s, k)                          # closed form; in cluster order
        Gii, Wii = np.ascontiguousarray(Gii[perm]), np.ascontiguousarray(Wii[perm])
        blocks = block_tree(root, eta)
        self.A = HMatrix(geo, blocks, 0, k, alpha, Gii, Wii, eps, dtype, self.pool, threads)
        self.Bm = HMatrix(geo, blocks, 1, k, alpha, Gii, Wii, eps, dtype, self.pool, threads)
        # block-Jacobi preconditioner on clusters of about pc_size elements
        diag, stack = [], [root]
        while stack:
            cl = stack.pop()
            if cl.size <= pc_size or not cl.kids:
                diag.append(cl)
            else:
                stack += cl.kids
        args = (geo.c, geo.n, geo.A, geo.h, geo.q7, geo.qn, geo.w7, geo.wn, k, alpha, Gii, Wii)

        def fac(cl):
            return cl.lo, cl.hi, sla.lu_factor(_dense_block(cl.lo, cl.size, cl.lo, cl.size, 0, *args),
                                               check_finite=False)
        self.pc = list(self.pool.map(fac, diag))
        self.build_s = time.perf_counter() - t0
        self.nbytes = self.A.nbytes + self.Bm.nbytes + sum(lu.nbytes for _a, _b, (lu, _p) in self.pc)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.pool.shutdown()

    def _prec(self, x):
        import scipy.linalg as sla
        y = np.empty_like(x)
        for lo, hi, lu in self.pc:
            y[lo:hi] = sla.lu_solve(lu, x[lo:hi], check_finite=False)
        return y

    def solve(self, vn: np.ndarray, rtol: float = 1e-6, restart: int = 200, maxiter: int = 3):
        """Surface pressure (N, ncols) for outward normal velocities vn (N, ncols)."""
        from scipy.sparse.linalg import LinearOperator, gmres
        N = self.s.N
        vn = np.asarray(vn, complex).reshape(N, -1)
        rhs = self.Bm.matvec(-1j * 2 * np.pi * self.f * RHO0 * vn[self.perm])
        Aop = LinearOperator((N, N), matvec=lambda x: self.A.matvec(np.ravel(x)), dtype=complex)
        Mop = LinearOperator((N, N), matvec=lambda x: self._prec(np.ravel(x)), dtype=complex)
        out = np.zeros_like(rhs)
        self.iters = []
        for col in range(rhs.shape[1]):
            count = [0]
            if np.any(rhs[:, col]):
                def cb(_r, count=count):
                    count[0] += 1
                x, info = gmres(Aop, rhs[:, col], rtol=rtol, restart=restart, maxiter=maxiter, M=Mop, callback=cb,
                                callback_type="pr_norm")
                if info != 0:
                    raise RuntimeError(f"the compressed BEM did not converge at {self.f:.0f} Hz ({count[0]} steps)")
                out[:, col] = x
            self.iters.append(count[0])
        return out[self.iperm]


def solve_surface(s: B.Surface, f: float, vn: np.ndarray, **kw):
    """Surface pressure like bem.solve_surface, from compressed matrices."""
    t0 = time.perf_counter()
    with Solver(s, f, **kw) as sv:
        out = sv.solve(vn)
        log.debug("compressed BEM: %d elements at %.0f Hz, %.0f MB, GMRES %s, %.1f s (%.1f s building)", s.N, f,
                  sv.nbytes / 1e6, "/".join(map(str, sv.iters)), time.perf_counter() - t0, sv.build_s)
    return out
