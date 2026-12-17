"""A3 option B prototype: SimCaste's own Burton-Miller collocation BEM, compressed with an H-matrix.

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
  * every kernel entry, ACA and the H-matrix-vector product are Numba (nogil / parallel) CPU code;
  * storage in complex128 or complex64 (`dtype`).

Prototype only (A3, decision D6): not used by the product.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
import os

import numpy as np
import numba as nb
from numba import njit, prange

from ...constants import C0, RHO0
from .. import bem as B

_FOUR_PI = 4.0 * np.pi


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


@njit(cache=True, nogil=True, fastmath=False)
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


@njit(cache=True, nogil=True)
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


@njit(cache=True, nogil=True)
def _dense_block(r0, m, c0, nn, mode, c, n, A, h, q7, qn, w7, wn, k, alpha, Gii, Wii):
    out = np.empty((m, nn), np.complex128)
    for a in range(m):
        for b in range(nn):
            out[a, b] = _entry(r0 + a, c0 + b, mode, c, n, A, h, q7, qn, w7, wn, k, alpha, Gii, Wii)
    return out


@njit(cache=True, nogil=True)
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


@njit(cache=True, nogil=True)
def _recompress(U, V, eps):
    """Truncate U V to the relative tolerance eps by QR + SVD."""
    r = U.shape[1]
    if r <= 1:
        return U, V
    Qu, Ru = np.linalg.qr(U)
    Qv, Rv = np.linalg.qr(V.T.copy())
    W = Ru @ Rv.T
    X, s, Yh = np.linalg.svd(W)
    tot = s[0]
    kk = 1
    while kk < len(s) and s[kk] > eps * tot:
        kk += 1
    Xs = np.ascontiguousarray(X[:, :kk] * s[:kk])
    Yk = np.ascontiguousarray(Yh[:kk].T)
    Un = Qu @ Xs
    Vn = (Qv @ Yk).T.copy()
    return Un, Vn


@njit(cache=True, parallel=True)
def _matvec(x, N, nth, assign, br0, bm, bc0, bn, bkind, boff, brank, D, Uf, Vf):
    """y = A x for the packed H-matrix; x (N, ncol) complex128."""
    ncol = x.shape[1]
    acc = np.zeros((nth, N, ncol), np.complex128)
    for t in prange(nth):
        lst = assign[t]
        for q in range(lst.shape[0]):
            bi = lst[q]
            r0, m, c0, nn, off = br0[bi], bm[bi], bc0[bi], bn[bi], boff[bi]
            if bkind[bi] == 0:
                for a in range(m):
                    for b in range(nn):
                        dv = D[off + a * nn + b]
                        for cc in range(ncol):
                            acc[t, r0 + a, cc] += dv * x[c0 + b, cc]
            else:
                r = brank[bi]
                uoff = off
                vo = bkind[bi] - 1   # low-rank blocks keep (offset into Vf) + 1 in bkind; dense ones 0
                tmp = np.zeros((r, ncol), np.complex128)
                for l in range(r):
                    for b in range(nn):
                        vv = Vf[vo + l * nn + b]
                        for cc in range(ncol):
                            tmp[l, cc] += vv * x[c0 + b, cc]
                for a in range(m):
                    for l in range(r):
                        uv = Uf[uoff + a * r + l]
                        for cc in range(ncol):
                            acc[t, r0 + a, cc] += uv * tmp[l, cc]
    y = np.zeros((N, ncol), np.complex128)
    for t in range(nth):
        y += acc[t]
    return y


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

    import sys
    sys.setrecursionlimit(10000)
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
    def __init__(self, geo, blocks, mode, k, alpha, Gii, Wii, eps, dtype, threads):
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
                    res[bi] = (1, U, V)
                    return
            res[bi] = (0, _dense_block(s.lo, m, t.lo, nn, mode, *args), None)

        order = sorted(range(len(blocks)), key=lambda b: -blocks[b][0].size * blocks[b][1].size)
        with ThreadPoolExecutor(max_workers=threads) as ex:
            list(ex.map(work, order))
        # pack
        nbk = len(blocks)
        br0 = np.empty(nbk, np.int64); bm = np.empty(nbk, np.int64)
        bc0 = np.empty(nbk, np.int64); bn = np.empty(nbk, np.int64)
        bkind = np.zeros(nbk, np.int64); boff = np.zeros(nbk, np.int64); brank = np.zeros(nbk, np.int64)
        nd = sum(r[1].size for r in res if r[0] == 0)
        nu = sum(r[1].size for r in res if r[0] == 1)
        nv = sum(r[2].size for r in res if r[0] == 1)
        D = np.empty(nd, dtype); Uf = np.empty(nu, dtype); Vf = np.empty(max(nv, 1), dtype)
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
                Vf[ov:ov + Y.size] = Y.ravel(); bkind[bi] = ov + 1; ov += Y.size
                brank[bi] = r
                cost[bi] = r * (s.size + t.size)
                self.n_lowrank += 1
                self.ranks.append(r)
        res.clear()
        self.nth = nb.get_num_threads()
        # balance the product: biggest blocks first, each to the least-loaded thread
        load = np.zeros(self.nth)
        lists = [[] for _ in range(self.nth)]
        for bi in np.argsort(-cost):
            t = int(np.argmin(load)); lists[t].append(bi); load[t] += cost[bi]
        self.assign = nb.typed.List([np.array(sorted(l), np.int64) for l in lists])
        self.packed = (br0, bm, bc0, bn, bkind, boff, brank, D, Uf, Vf)
        self.nbytes = D.nbytes + Uf.nbytes + Vf.nbytes
        self.dense_bytes = self.N * self.N * np.dtype(dtype).itemsize

    def matvec(self, x):
        x2 = np.ascontiguousarray(x.reshape(self.N, -1), np.complex128)
        y = _matvec(x2, self.N, self.nth, self.assign, *self.packed)
        return y.reshape(x.shape)


class Solver:
    """Builds both H-matrices for a surface at one frequency and solves for the surface pressure."""

    def __init__(self, s: B.Surface, f: float, eps: float = 1e-4, leaf: int = 48, eta: float = 1.0,
                 dtype=np.complex128, pc_size: int = 384, threads: int | None = None):
        t0 = time.perf_counter()
        self.s, self.f = s, f
        w = 2 * np.pi * f
        self.k = k = w / C0
        self.alpha = alpha = -1j / k
        threads = threads or max(1, min(8, os.cpu_count() or 2))
        root, perm = cluster_tree(s.c, leaf)
        self.perm = perm
        self.iperm = np.empty_like(perm); self.iperm[perm] = np.arange(len(perm))
        geo = Geo(s, perm)
        # self terms (closed form), in cluster order
        Gii, Wii = B._self_terms(s, k)
        Gii, Wii = np.ascontiguousarray(Gii[perm]), np.ascontiguousarray(Wii[perm])
        blocks = block_tree(root, eta)
        self.n_blocks = len(blocks)
        t1 = time.perf_counter()
        self.A = HMatrix(geo, blocks, 0, k, alpha, Gii, Wii, eps, dtype, threads)
        self.Bm = HMatrix(geo, blocks, 1, k, alpha, Gii, Wii, eps, dtype, threads)
        t2 = time.perf_counter()
        # block-Jacobi preconditioner on clusters of about pc_size elements
        import scipy.linalg as sla
        diag = []
        stack = [root]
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
        with ThreadPoolExecutor(max_workers=threads) as ex:
            self.pc = list(ex.map(fac, diag))
        t3 = time.perf_counter()
        self.timings = {"tree_s": t1 - t0, "assembly_s": t2 - t1, "precond_s": t3 - t2}
        self.nbytes = self.A.nbytes + self.Bm.nbytes + sum(lu.nbytes for _a, _b, (lu, _p) in self.pc)

    def _prec(self, x):
        import scipy.linalg as sla
        y = np.empty_like(x)
        for lo, hi, lu in self.pc:
            y[lo:hi] = sla.lu_solve(lu, x[lo:hi], check_finite=False)
        return y

    def solve(self, vn: np.ndarray, rtol: float = 1e-6, restart: int = 200, maxiter: int = 2000):
        """Surface pressure (N, ncols) for outward normal velocities vn (N, ncols)."""
        from scipy.sparse.linalg import LinearOperator, gmres
        t0 = time.perf_counter()
        N = self.s.N
        vn = np.asarray(vn, complex).reshape(N, -1)
        q = -1j * 2 * np.pi * self.f * RHO0 * vn[self.perm]
        rhs = self.Bm.matvec(q)
        Aop = LinearOperator((N, N), matvec=lambda x: self.A.matvec(x.reshape(N, 1)).ravel(), dtype=complex)
        Mop = LinearOperator((N, N), matvec=lambda x: self._prec(x.reshape(N, 1)).ravel(), dtype=complex)
        out = np.empty_like(rhs)
        self.iters = []
        for col in range(rhs.shape[1]):
            if not np.any(rhs[:, col]):
                out[:, col] = 0
                self.iters.append(0)
                continue
            cnt = [0]

            def cb(_r):
                cnt[0] += 1
            x, info = gmres(Aop, rhs[:, col], rtol=rtol, restart=restart, maxiter=maxiter, M=Mop,
                            callback=cb, callback_type="pr_norm")
            if info != 0:
                raise RuntimeError(f"GMRES did not converge (info={info})")
            out[:, col] = x
            self.iters.append(cnt[0])
        self.timings["solve_s"] = time.perf_counter() - t0
        return out[self.iperm]


def solve_surface(s: B.Surface, f: float, vn: np.ndarray, **kw):
    """Drop-in for fem.bem.solve_surface."""
    return Solver(s, f, **kw).solve(vn)
