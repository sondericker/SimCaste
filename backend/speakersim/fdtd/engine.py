"""FDTD time stepping (GPU kernels or NumPy) and the transforms to drive-independent transfer arrays."""
from __future__ import annotations

import logging
import time

import numpy as np

from ..constants import C0, RHO0
from . import backend as B

log = logging.getLogger("speakersim.fdtd")

COURANT = 0.98 / np.sqrt(3.0)   # c dt / h (the 3D scheme is stable up to 1 / sqrt(3))
PML_R = 1e-6                    # design reflection of the absorbing layer at normal incidence
PML_ORDER = 3

_KERNELS = r"""
extern "C" __global__ void upd_v(const float* __restrict__ p, float* __restrict__ vx, float* __restrict__ vy,
    float* __restrict__ vz, const unsigned char* __restrict__ mat,
    const float* __restrict__ ax, const float* __restrict__ bx, const float* __restrict__ ay,
    const float* __restrict__ by, const float* __restrict__ az, const float* __restrict__ bz,
    const float* __restrict__ tA, const float* __restrict__ tB,
    const int nx, const int ny, const int nz)
{
    long long id = (long long)blockDim.x * blockIdx.x + threadIdx.x;
    long long n = (long long)nx * ny * nz;
    if (id >= n) return;
    int k = (int)(id % nz); long long t = id / nz; int j = (int)(t % ny); int i = (int)(t / ny);
    long long sx = (long long)ny * nz, sy = nz;
    unsigned char s = mat[id];
    float pc = p[id];
    if (i > 0) { long long o = id - sx; unsigned char so = mat[o];
        if (s == 1 || so == 1) vx[id] = 0.f;
        else { unsigned char m = s > so ? s : so;
               vx[id] = m ? tA[m] * vx[id] - tB[m] * (pc - p[o]) : ax[i] * vx[id] - bx[i] * (pc - p[o]); } }
    if (j > 0) { long long o = id - sy; unsigned char so = mat[o];
        if (s == 1 || so == 1) vy[id] = 0.f;
        else { unsigned char m = s > so ? s : so;
               vy[id] = m ? tA[m] * vy[id] - tB[m] * (pc - p[o]) : ay[j] * vy[id] - by[j] * (pc - p[o]); } }
    if (k > 0) { long long o = id - 1; unsigned char so = mat[o];
        if (s == 1 || so == 1) vz[id] = 0.f;
        else { unsigned char m = s > so ? s : so;
               vz[id] = m ? tA[m] * vz[id] - tB[m] * (pc - p[o]) : az[k] * vz[id] - bz[k] * (pc - p[o]); } }
}

extern "C" __global__ void upd_p(float* __restrict__ p, float* __restrict__ px, float* __restrict__ py,
    float* __restrict__ pz, const float* __restrict__ vx, const float* __restrict__ vy,
    const float* __restrict__ vz, const unsigned char* __restrict__ mat,
    const float* __restrict__ cx, const float* __restrict__ dx, const float* __restrict__ cy,
    const float* __restrict__ dy, const float* __restrict__ cz, const float* __restrict__ dz,
    const float* __restrict__ tK, const float kappa, const int nx, const int ny, const int nz, const int npml)
{
    long long id = (long long)blockDim.x * blockIdx.x + threadIdx.x;
    long long n = (long long)nx * ny * nz;
    if (id >= n) return;
    unsigned char m = mat[id];
    if (m == 1) return;
    int k = (int)(id % nz); long long t = id / nz; int j = (int)(t % ny); int i = (int)(t / ny);
    long long sx = (long long)ny * nz, sy = nz;
    float dvx = ((i + 1 < nx) ? vx[id + sx] : 0.f) - vx[id];
    float dvy = ((j + 1 < ny) ? vy[id + sy] : 0.f) - vy[id];
    float dvz = ((k + 1 < nz) ? vz[id + 1] : 0.f) - vz[id];
    bool in_pml = i < npml || i >= nx - npml || j < npml || j >= ny - npml || k < npml || k >= nz - npml;
    if (in_pml) {
        float a = cx[i] * px[id] - dx[i] * dvx;
        float b = cy[j] * py[id] - dy[j] * dvy;
        float c = cz[k] * pz[id] - dz[k] * dvz;
        px[id] = a; py[id] = b; pz[id] = c;
        p[id] = a + b + c;
    } else {
        p[id] -= (m ? tK[m] : kappa) * (dvx + dvy + dvz);
    }
}

extern "C" __global__ void set_v(float* __restrict__ v, const long long* __restrict__ idx,
    const float* __restrict__ w, const float u, const int m)
{
    int t = blockDim.x * blockIdx.x + threadIdx.x;
    if (t < m) v[idx[t]] = u * w[t];
}

extern "C" __global__ void set_z(float* __restrict__ v, const float* __restrict__ p, const long long* __restrict__ idx,
    const long long* __restrict__ air, const float* __restrict__ w, const float* __restrict__ d, const float u,
    const int m)
{
    int t = blockDim.x * blockIdx.x + threadIdx.x;
    if (t < m) v[idx[t]] = w[t] * (u * d[t] - 0.5f * p[air[t]]);
}

extern "C" __global__ void cut_p(float* __restrict__ p, const float* __restrict__ vx,
    const float* __restrict__ vy, const float* __restrict__ vz, const long long* __restrict__ idx,
    const long long* __restrict__ ptr, const long long* __restrict__ face, const float* __restrict__ c,
    const long long n, const int m)
{
    int t = blockDim.x * blockIdx.x + threadIdx.x;
    if (t >= m) return;
    float s = 0.f;
    for (long long q = ptr[t]; q < ptr[t + 1]; q++) {
        long long f = face[q];
        int comp = (int)(f / n);
        long long i = f - comp * n;
        float v = comp == 0 ? vx[i] : (comp == 1 ? vy[i] : vz[i]);
        s += c[q] * v;
    }
    p[idx[t]] += s;
}

extern "C" __global__ void copy_p(float* __restrict__ p, const long long* __restrict__ dst,
    const long long* __restrict__ src, const int m)
{
    int t = blockDim.x * blockIdx.x + threadIdx.x;
    if (t < m) p[dst[t]] = p[src[t]];
}

extern "C" __global__ void scale_p(float* __restrict__ p, const long long* __restrict__ idx,
    const float* __restrict__ f, const int m)
{
    int t = blockDim.x * blockIdx.x + threadIdx.x;
    if (t < m) p[idx[t]] *= f[t];
}
"""


def _pml_profile(n, npml, h, dt, faces):
    """Per-index coefficients along one axis: (a, b) with a = (1 - s dt/2) / (1 + s dt/2), b = 1 / (1 + s dt/2).
    faces=True: positions i (the face at the lower side of cell i); else cell centers i + 0.5."""
    L = npml * h
    smax = -(PML_ORDER + 1) * C0 * np.log(PML_R) / (2 * L)
    x = np.arange(n) + (0.0 if faces else 0.5)
    d = np.maximum(np.maximum(npml - x, x - (n - npml)), 0.0) / npml
    sig = smax * np.clip(d, 0, 1) ** PML_ORDER
    b = 1.0 / (1.0 + 0.5 * sig * dt)
    a = (1.0 - 0.5 * sig * dt) * b
    return a.astype(np.float32), b.astype(np.float32)


MOVIE_SAMPLES_PER_WAVE = 4.0   # the movie shows the pulse band-limited to wavelengths of >= 4 frame samples


def pulse(t, tau, t0):
    """Cone velocity: derivative of a Gaussian (the cone moves out and back, ending where it started)."""
    x = (t - t0) / tau
    return (-x * np.exp(-0.5 * x * x)).astype(np.float64)


class _Stepper:
    """The fields and one time step, on the GPU (CuPy kernels) or the CPU (NumPy slices); identical maths."""

    def __init__(self, g, dt, use_gpu, compiled=None):
        self.g = g
        self.gpu = use_gpu
        from . import cpu as _cpu
        self.ck = None if use_gpu or compiled is False else _cpu.kernels()
        xp = B.cupy() if use_gpu else np
        self.xp = xp
        nx, ny, nz = g.shape
        n = g.ncells
        self.n = n
        h = g.h
        self.kappa = np.float32(RHO0 * C0 * C0 * dt / h)
        self.beta = dt / (RHO0 * h)
        prof = {}
        for k, nk in enumerate(g.shape):
            af, bf = _pml_profile(nk, g.pml, h, dt, True)
            ac, bc = _pml_profile(nk, g.pml, h, dt, False)
            prof[k] = (xp.asarray(af), xp.asarray((bf * self.beta).astype(np.float32)),
                       xp.asarray(ac), xp.asarray((bc * self.kappa).astype(np.float32)))
        self.prof = prof
        self.solid = xp.asarray(g.mat.ravel())        # material codes (0 air, 1 solid, 2.. porous)
        from .media import tables
        tA, tB, tK = tables(g, dt)
        self.tA, self.tB, self.tK = xp.asarray(tA), xp.asarray(tB), xp.asarray(tK)
        self._tK = tK
        z = lambda: xp.zeros(n, xp.float32)   # noqa: E731
        self.p, self.px, self.py, self.pz = z(), z(), z(), z()
        self.v = [z(), z(), z()]
        self.src = [(None, None, 0)] * 3
        self.ring = None          # cone flex: per axis (base weights, ring shapes (m, K)); step() then takes K drives
        self.thr = None
        # conformal walls (fdtd/conformal.py): cut cells' pressure corrected to the finite-volume update
        cut = getattr(g, "cut", None)
        self.cut = None
        if cut is not None and len(cut["idx"]):
            c = (cut["coef"] * self.kappa).astype(np.float32)
            self.link = (xp.asarray(cut["slave"]), xp.asarray(cut["slave_of"]), len(cut["slave"]))
            if use_gpu or self.ck is not None:
                self.cut = (xp.asarray(cut["idx"]), xp.asarray(cut["indptr"]), xp.asarray(cut["face"]), xp.asarray(c),
                            len(cut["idx"]))
            else:                   # NumPy: one sparse matrix per velocity component
                import scipy.sparse as sp
                A = sp.csr_matrix((c, cut["face"], cut["indptr"]), shape=(len(cut["idx"]), 3 * n))
                self.cut = (cut["idx"], [A[:, k * n:(k + 1) * n].tocsr() for k in range(3)], None, None,
                            len(cut["idx"]))
        if use_gpu:
            mod = xp.RawModule(code=_KERNELS)
            self.k_v, self.k_p, self.k_s = mod.get_function("upd_v"), mod.get_function("upd_p"), \
                mod.get_function("set_v")
            self.k_z, self.k_sc = mod.get_function("set_z"), mod.get_function("scale_p")
            self.k_cut, self.k_copy = mod.get_function("cut_p"), mod.get_function("copy_p")
            self.block = 256
            self.grid = ((n + self.block - 1) // self.block,)
        elif self.ck is not None:
            pass
        else:
            self.solid3 = g.solid
            self.in_pml = np.zeros(g.shape, bool)
            P = g.pml
            self.in_pml[:P] = self.in_pml[-P:] = True
            self.in_pml[:, :P] = self.in_pml[:, -P:] = True
            self.in_pml[:, :, :P] = self.in_pml[:, :, -P:] = True
            # a face is rigid when either neighbour is solid
            self.open = []
            for k in range(3):
                o = np.ones(g.shape, bool)
                sl_lo = [slice(None)] * 3
                sl_lo[k] = 0
                o[tuple(sl_lo)] = False
                prev = np.roll(g.solid, 1, axis=k)
                o &= ~(g.solid | prev)
                self.open.append(o.ravel())
            # porous faces (either neighbour porous) and cells: per-element coefficients
            self.porous = []
            if g.media:
                for k in range(3):
                    m = np.maximum(g.mat, np.roll(g.mat, 1, axis=k)).ravel()
                    sel = np.nonzero(self.open[k] & (m >= 2))[0]
                    self.porous.append((sel, tA[m[sel]], tB[m[sel]]))
                mc = g.mat.ravel()
                cs = np.nonzero(mc >= 2)[0]
                self.porous_p = (cs, tK[mc[cs]])

    def reset(self):
        for a in (self.p, self.px, self.py, self.pz, *self.v):
            a.fill(0)

    def host_p(self):
        """The pressure field as a NumPy array."""
        return self.p.get() if self.gpu else self.p

    def set_p(self, p):
        """Start from this pressure field (NumPy, one value per cube)."""
        self.p[...] = self.xp.asarray(linked_p(self.g, p))

    def set_sources(self, sides, geom=None):
        """sides: list of ConeSide that move with the driven cone (its front and back). geom: the cone's
        geometry.cone.ConeGeometry when it flexes: each face's velocity is then the sum of the ring drives weighted
        by its ring shapes, and step() takes one drive per ring."""
        xp = self.xp
        self.src = []
        self.ring = None
        nodes = geom.ring_nodes() if geom is not None else None
        rings = []
        for k in range(3):
            idx = np.concatenate([s.face[s.axis == k] for s in sides]) if sides else np.zeros(0, np.int64)
            w = np.concatenate([s.wv[s.axis == k] for s in sides]) if sides else np.zeros(0)
            self.src.append((xp.asarray(idx.astype(np.int64)), xp.asarray(w.astype(np.float32)), len(idx)))
            if nodes is not None:
                r = np.concatenate([s.rad[s.axis == k] for s in sides]) if sides else np.zeros(0)
                rings.append((xp.asarray(w.astype(np.float32)),
                              xp.asarray(geom.ring_shapes(r, nodes).astype(np.float32))))
        if nodes is not None:
            self.ring = rings

    def _ring_weights(self, u):
        """With flex: the per-face weights for this step's ring drives u (K,), and a unit drive."""
        for k in range(3):
            idx, _w, m = self.src[k]
            if m:
                w0, S = self.ring[k]
                self.src[k] = (idx, w0 * (S @ u), m)
        return 1.0

    def set_throats(self, throats, driven=None):
        """Compression-driver throats: faces with a matched (rho c) source impedance, v_n = (p_s - p) / (rho c), the
        driver's model in the 3D FEM solver (fem/solver.py). throats: ConeSide per compression driver (its front);
        driven: the index into throats whose source sends p_s = u (the others only absorb). The pressure in the
        face's air cell is taken at the middle of the step, (p^n + p^(n+1)) / 2: the faces get w (u d - p^n / 2)
        before the pressure update and each such cell is then divided by 1 + beta (beta = kappa / (2 rho c) x its
        throat area / h^2), which solves the implicit half exactly (unconditionally stable, no half-step lag)."""
        xp = self.xp
        self.thr = None
        if not throats:
            return
        h = self.g.h
        rc = RHO0 * C0
        idx, air, w, d = ([[] for _ in range(3)] for _ in range(4))
        cells = {}
        mc = self.g.mat.ravel()
        kap = self._tK
        phi = cut_phi(self.g)
        grp = cut_groups(self.g)
        for t, s in enumerate(throats):
            for k in range(3):
                sel = s.axis == k
                idx[k].append(s.face[sel])
                air[k].append(s.air[sel])
                w[k].append(s.wv[sel] / rc)
                d[k].append(np.full(int(sel.sum()), 1.0 if t == driven else 0.0))
            kc = np.where(mc[s.air] >= 2, kap[mc[s.air]], float(self.kappa))
            kc = kc / np.array([phi.get(int(a_), 1.0) for a_ in s.air])       # a cut cell's air volume
            for a_, b_ in zip(s.air, kc * s.wf / (h * h) / (2 * rc)):
                cells[int(a_)] = cells.get(int(a_), 0.0) + float(b_)
        cells = group_cells(cells, grp)
        out = []
        for k in range(3):
            i_ = np.concatenate(idx[k]).astype(np.int64)
            out.append((xp.asarray(i_), xp.asarray(np.concatenate(air[k]).astype(np.int64)),
                        xp.asarray(np.concatenate(w[k]).astype(np.float32)),
                        xp.asarray(np.concatenate(d[k]).astype(np.float32)), len(i_)))
        ci = np.array(list(cells), np.int64)
        cf = 1.0 / (1.0 + np.maximum(np.array([cells[c] for c in ci]), -0.5))
        self.thr = (out, xp.asarray(ci), xp.asarray(cf.astype(np.float32)), len(ci))

    def _throat_v(self, u):
        if self.thr is None:
            return
        for k in range(3):
            idx, air, w, d, m = self.thr[0][k]
            if not m:
                continue
            if self.gpu:
                self.k_z(((m + 255) // 256,), (256,), (self.v[k], self.p, idx, air, w, d, np.float32(u), np.int32(m)))
            else:
                self.v[k][idx] = w * (np.float32(u) * d - np.float32(0.5) * self.p[air])

    def _throat_p(self):
        if self.thr is None:
            return
        _, ci, cf, m = self.thr
        if self.gpu:
            self.k_sc(((m + 255) // 256,), (256,), (self.p, ci, cf, np.int32(m)))
        else:
            self.p[ci] *= cf

    def _cut_p(self):
        """Cut cells (conformal walls, fdtd/conformal.table): p[idx[t]] += kappa sum_q coef[q] v[face[q]], which turns
        the main kernel's whole-cube update into the finite-volume one (open face areas, air volume, linked small
        cubes). Runs after the pressure update and before the throats' implicit half.

        A linked cube's row gives its master's new pressure except for rounding, but then the master's value is copied
        over it: a difference, however small, drives the face between the two, which nothing pushes back, and in
        single precision the pair ran away after about 10^5 steps."""
        if self.cut is None:
            return
        idx, ptr, face, c, m = self.cut
        slave, slave_of, ml = self.link
        if self.gpu:
            self.k_cut(((m + 255) // 256,), (256,), (self.p, self.v[0], self.v[1], self.v[2], idx, ptr, face, c,
                                                      np.int64(self.n), np.int32(m)))
            if ml:
                self.k_copy(((ml + 255) // 256,), (256,), (self.p, slave, slave_of, np.int32(ml)))
        elif self.ck is not None:
            self.ck[3](self.p, self.v[0], self.v[1], self.v[2], idx, ptr, face, c, self.n, slave, slave_of)
        else:
            A = ptr
            self.p[idx] += (A[0] @ self.v[0] + A[1] @ self.v[1] + A[2] @ self.v[2]).astype(np.float32)
            self.p[slave] = self.p[slave_of]

    def step(self, u):
        g = self.g
        nx, ny, nz = g.shape
        pr = self.prof
        if self.ring is not None:
            u = self._ring_weights(u)
        if self.gpu:
            self.k_v(self.grid, (self.block,), (self.p, self.v[0], self.v[1], self.v[2], self.solid,
                                                pr[0][0], pr[0][1], pr[1][0], pr[1][1], pr[2][0], pr[2][1],
                                                self.tA, self.tB, np.int32(nx), np.int32(ny), np.int32(nz)))
            for k in range(3):
                idx, w, m = self.src[k]
                if m:
                    self.k_s(((m + 255) // 256,), (256,), (self.v[k], idx, w, np.float32(u), np.int32(m)))
            self._throat_v(u)
            self.k_p(self.grid, (self.block,), (self.p, self.px, self.py, self.pz, self.v[0], self.v[1], self.v[2],
                                                self.solid, pr[0][2], pr[0][3], pr[1][2], pr[1][3], pr[2][2],
                                                pr[2][3], self.tK, self.kappa, np.int32(nx), np.int32(ny), np.int32(nz),
                                                np.int32(g.pml)))
            self._cut_p()
            self._throat_p()
            return
        if self.ck is not None:
            kv, kp, ks = self.ck[:3]
            kv(self.p, self.v[0], self.v[1], self.v[2], self.solid, pr[0][0], pr[0][1], pr[1][0], pr[1][1],
               pr[2][0], pr[2][1], self.tA, self.tB, nx, ny, nz)
            for k in range(3):
                idx, w, m = self.src[k]
                if m:
                    ks(self.v[k], idx, w, np.float32(u))
            self._throat_v(u)
            kp(self.p, self.px, self.py, self.pz, self.v[0], self.v[1], self.v[2], self.solid, pr[0][2], pr[0][3],
               pr[1][2], pr[1][3], pr[2][2], pr[2][3], self.tK, np.float32(self.kappa), nx, ny, nz, g.pml)
            self._cut_p()
            self._throat_p()
            return
        shape = g.shape
        p3 = self.p.reshape(shape)
        for k in range(3):
            v3 = self.v[k].reshape(shape)
            a = pr[k][0].reshape([-1 if kk == k else 1 for kk in range(3)])
            b = pr[k][1].reshape([-1 if kk == k else 1 for kk in range(3)])
            grad = p3 - np.roll(p3, 1, axis=k)
            if self.porous:
                sel, pa, pb = self.porous[k]
                vold = self.v[k][sel].copy()
            v3[...] = a * v3 - b * grad
            if self.porous:
                self.v[k][sel] = pa * vold - pb * grad.ravel()[sel]
            self.v[k][~self.open[k]] = 0
            idx, w, m = self.src[k]
            if m:
                self.v[k][idx] = np.float32(u) * w
        self._throat_v(u)
        dv = []
        for k in range(3):
            v3 = self.v[k].reshape(shape)
            nxt = np.roll(v3, -1, axis=k)
            sl = [slice(None)] * 3
            sl[k] = -1
            nxt[tuple(sl)] = 0
            dv.append(nxt - v3)
        inner = ~self.in_pml & ~self.solid3
        div = dv[0] + dv[1] + dv[2]
        if self.g.media:
            cs, kc = self.porous_p
            pold = self.p[cs].copy()
        p3[inner] -= self.kappa * div[inner]
        if self.g.media:
            self.p[cs] = pold - kc * div.ravel()[cs]
        pm = self.in_pml & ~self.solid3
        comps = (self.px.reshape(shape), self.py.reshape(shape), self.pz.reshape(shape))
        for k in range(3):
            c = pr[k][2].reshape([-1 if kk == k else 1 for kk in range(3)])
            d = pr[k][3].reshape([-1 if kk == k else 1 for kk in range(3)])
            new = c * comps[k] - d * dv[k]
            comps[k][pm] = new[pm]
        p3[pm] = (comps[0] + comps[1] + comps[2])[pm]
        self._cut_p()
        self._throat_p()


def cut_phi(g) -> dict:
    """{flat cell index: air volume of its group, in cubes} of the grid's cut cells (empty without conformal walls)."""
    cut = getattr(g, "cut", None)
    if cut is None or not len(cut["idx"]):
        return {}
    return dict(zip(cut["idx"].tolist(), cut["phi"].tolist()))


def cut_groups(g) -> dict:
    """{flat cell index: its linked group's master cell} of the cut cells (conformal walls)."""
    cut = getattr(g, "cut", None)
    if cut is None or not len(cut["idx"]):
        return {}
    return dict(zip(cut["idx"].tolist(), cut["group"].tolist()))


def group_cells(cells: dict, grp: dict) -> dict:
    """A throat's implicit factors {cell: beta} summed over each linked group and given to all of its cells (one
    pressure per group)."""
    if not grp:
        return cells
    tot = {}
    for c, b in cells.items():
        m = grp.get(c, c)
        tot[m] = tot.get(m, 0.0) + b
    members = {}
    for c, m in grp.items():
        members.setdefault(m, []).append(c)
    out = {}
    for m, b in tot.items():
        for c in members.get(m, [m]):
            out[c] = b
    return out


def linked_p(g, p):
    """A start pressure field with every linked small cube at its master's pressure (float32 NumPy)."""
    p = np.array(p, np.float32).reshape(-1)
    cut = getattr(g, "cut", None)
    if cut is not None and len(cut.get("slave", ())):
        p[cut["slave"]] = p[cut["slave_of"]]
    return p


def stepper(g, dt, use_gpu, compiled=None):
    """The time stepper on the GPU there is (NVIDIA: CUDA kernels; Apple Silicon: Metal, fdtd/metal.py) or the CPU."""
    if use_gpu and B.kind() == "metal":
        from .metal import Stepper
        return Stepper(g, dt)
    return _Stepper(g, dt, use_gpu, compiled)


CONT_WINDOWS = (1.0, 1.5, 2.0)   # decay rates of the continuation windows, in units of 1 / T
CONT_GAIN_MAX = 30.0             # the continued value may exceed the windowed one by at most this factor


def warped_omega(w, h, dt, ndir: int = 64):
    """Dispersion correction: the angular frequency at which the discrete scheme carries the physical wavenumber
    k = w / c0, averaged over directions (staggered-grid dispersion relation
    sin^2(W dt / 2) / (c dt)^2 = sum_i sin^2(k_i h / 2) / h^2). Transforming at W instead of w puts every
    resonance and interference where the continuous physics has it."""
    w = np.asarray(w, float)
    i = np.arange(ndir) + 0.5
    phi = np.arccos(1 - 2 * i / ndir)
    th = np.pi * (1 + 5 ** 0.5) * i
    u = np.c_[np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)]          # (ndir, 3)
    k = w / C0
    s = np.sqrt((np.sin(0.5 * h * k[:, None, None] * u[None]) ** 2).sum(axis=2)) / h       # (nf, ndir)
    arg = np.clip(C0 * dt * s, 0, 1)
    return (2 / dt * np.arcsin(arg)).mean(axis=1)


def wall_loss_rate(w, volume: float, area: float):
    """Decay rate (1/s) the viscothermal boundary layers on the walls give a box resonance: sigma = w / (2 Q) with
    1 / Q = area (delta_v + (gamma - 1) delta_T) / (2 volume), the same physics as the 3D FEM solver's wall losses
    (fem/solver.boundary_layer_terms; for a 16 L box at 700 Hz Q = 630, the 3D eigenmode solver finds 634). The grid
    of cubes has no such loss, so resonance continuation stops at this rate instead of the lossless axis."""
    from ..constants import ETA, GAMMA, PRANDTL
    w = np.asarray(w, float)
    if volume <= 0 or area <= 0:
        return np.zeros_like(w)
    dv = np.sqrt(2 * ETA / RHO0 / np.maximum(w, 1e-9))
    return w * area * (dv + (GAMMA - 1) * dv / np.sqrt(PRANDTL)) / (4 * volume)


def continue_to_axis(ys, sig, s0=0.0, pole=False):
    """Resonance continuation. ys (3, ...): a response seen through exponential windows of decay rate sig (3,),
    i.e. H(sig_i + j w) by the Laplace shift. Fits y(s) = (A + B s) / (1 + C s) through the three values (exact for
    one resonance on a smooth background) and returns y(s0) = H(s0 + j w): the response without the window (s0 = 0)
    or with only the walls' own loss (s0 = wall_loss_rate, broadcast against the values). Where the
    fitted pole is not on the stable side, or the gain is implausible, the first (least damped) window is kept.
    Returns (values, mask of continued entries), plus the fitted C (pole = -1 / C) with pole=True."""
    y1, y2, y3 = ys
    s1, s2, s3 = sig
    # rows [1, s_i, -s_i y_i] [A B C]^T = y_i
    a11, a12, a13 = 1.0, s1, -s1 * y1
    a21, a22, a23 = 1.0, s2, -s2 * y2
    a31, a32, a33 = 1.0, s3, -s3 * y3
    det = a11 * (a22 * a33 - a23 * a32) - a12 * (a21 * a33 - a23 * a31) + a13 * (a21 * a32 - a22 * a31)
    detA = y1 * (a22 * a33 - a23 * a32) - a12 * (y2 * a33 - a23 * y3) + a13 * (y2 * a32 - a22 * y3)
    detB = a11 * (y2 * a33 - a23 * y3) - y1 * (a21 * a33 - a23 * a31) + a13 * (a21 * y3 - y2 * a31)
    detC = a11 * (a22 * y3 - y2 * a32) - a12 * (a21 * y3 - y2 * a31) + y1 * (a21 * a32 - a22 * a31)
    ok = np.abs(det) > 1e-30 * (np.abs(y1) + 1e-300)
    with np.errstate(all="ignore"):
        A = np.where(ok, detA / np.where(ok, det, 1), y1)
        Bc = np.where(ok, detB / np.where(ok, det, 1), 0)
        C = np.where(ok, detC / np.where(ok, det, 1), 0)
        p = -1.0 / C                          # pole of y(s) in the shift variable
        val = (A + Bc * s0) / (1 + C * s0)
        # stable once the walls' loss is added: the pole lies left of the evaluation point (lossless grid poles
        # sit on the axis, within noise)
        ok &= (np.isfinite(val) & (np.real(p) < 0.5 * np.real(s0))
               & (np.abs(val) <= CONT_GAIN_MAX * np.abs(y1) + 1e-300))
    if pole:
        return np.where(ok, val, y1), ok, np.where(ok, C, 0)
    return np.where(ok, val, y1), ok


def continue_with_pole(ys, sig, C, ok, s0=0.0):
    """Resonance continuation with a known pole. Every output of one driver's run (its cone load, the other cones,
    the far field in every direction, the probes) shares the same resonances, so the pole fitted on the driver's own
    cone load (where the resonance dominates and the fit is well conditioned) is used for all of them; each output
    only gets its own residue and background, A + B s + D s^2 = y (1 + C s) through the three windows (the s^2 term
    follows the slight delay of a far-field background, which a straight line in s does not). Fitting
    each output on its own puts a weakly showing resonance in a slightly different place (or nowhere), and products
    such as cone velocity x far-field transfer then spike where the two disagree. ok: where C is valid (else the
    least damped window is kept, consistently for every output)."""
    y1 = ys[0]
    s1, s2, s3 = (float(x) for x in sig)
    with np.errstate(all="ignore"):
        z1, z2, z3 = (ys[i] * (1 + C * si) for i, si in enumerate((s1, s2, s3)))
        # the quadratic through (s_i, z_i) evaluated at s0 (Lagrange form)
        z0 = (z1 * (s0 - s2) * (s0 - s3) / ((s1 - s2) * (s1 - s3))
              + z2 * (s0 - s1) * (s0 - s3) / ((s2 - s1) * (s2 - s3))
              + z3 * (s0 - s1) * (s0 - s2) / ((s3 - s1) * (s3 - s2)))
        val = z0 / (1 + C * s0)
        good = ok & np.isfinite(val) & (np.abs(val) <= CONT_GAIN_MAX * np.abs(y1) + 1e-300)
    return np.where(good, val, y1), good


def _ring_filter(f_r, dt, zeta=None):
    """Digital form (bilinear, prewarped at f_r) of a ring's roll-off 1 / (1 - x^2 + 2 j z x) (geometry/cone.py)."""
    from scipy.signal import bilinear
    from ..geometry.cone import FLEX_ZETA
    zeta = zeta or FLEX_ZETA
    w0 = 2 * np.pi * f_r
    k = w0 / np.tan(w0 * dt / 2)                     # prewarp: exact at f_r
    b, a = bilinear([1.0], [1.0 / w0 ** 2, 2 * zeta / w0, 1.0], fs=k / 2)
    return b, a


def _surround_filter(f_s, dt, zeta):
    """Digital form (bilinear, prewarped at f_s) of the surround's transmissibility (1 + 2 j z x) / (1 - x^2 + 2 j z x)."""
    from scipy.signal import bilinear
    w0 = 2 * np.pi * f_s
    k = w0 / np.tan(w0 * dt / 2)
    return bilinear([2 * zeta / w0, 1.0], [1.0 / w0 ** 2, 2 * zeta / w0, 1.0], fs=k / 2)


def _left(elapsed: float, done: int, total: int) -> str:
    """Time left for the progress line: none before the first steps are timed (step 0 gave "136254 s left"),
    minutes once it's long."""
    if done <= 0:
        return "starting"
    eta = elapsed / done * (total - done)
    return f"{eta:.0f} s left" if eta < 90 else f"about {eta / 60:.0f} min left"


def run(grid, placements, kinds, freqs, obs, probes=(), f_top=None, window=0.015, progress=None,
        use_gpu=None, cancel=None, continuation=True, warp=True, field_freqs=(), field_points=400_000,
        movie_frames=0, movie_points=150_000, wall_losses=None, cabinet_loss=0.0, refine=False):
    """Transfer arrays of every driver at freqs, as a fem.simulation.SweepResult (laid out like the 3D FEM solver's:
    Za between the cone drivers, D = force on each cone per unit source pressure p_s of each compression driver, H
    and the probe rows G per unit cone velocity or unit p_s).

    kinds: driver kind per placement ("woofer", "tweeter", "compression", ...; Driver objects are accepted too). A
    compression driver is a matched source at its throat (Stepper.set_throats): in its own run it sends the pulse
    as p_s, in the other runs it only absorbs, as its rho c source impedance does in the 3D FEM solver.
    window: time constant T (s) of the exponential window (resonances get a bandwidth of 1 / (pi T) Hz).
    f_top: highest frequency that must be right (sets the pulse width; default max(freqs)).
    continuation: resonance continuation (three windows from the one run, continued to the undamped axis).
    warp: dispersion-corrected transform (warped_omega).
    wall_losses: (volume, area) of the inside of the box: continuation stops at the walls' boundary-layer loss
    (wall_loss_rate) instead of the lossless axis, as the 3D FEM solver with wall losses does. None = lossless.
    cabinet_loss: decay rate (1/s) the cabinet panels add to every resonance (materials/damping.cabinet_rate); the
    continuation stops this much further off the axis.
    refine: add frequencies around resonances the grid of freqs is too coarse for (post/refine.py), evaluated from
    the continuation fits at the nearest grid points (no extra run); result.freqs then has more points than freqs.
    field_freqs: frequencies for 3D pressure fields (per unit cone velocity, on about field_points sampled cubes),
    returned as result.volume; movie_frames > 0: that many time frames of the pulse in the air (result.movie)."""
    from ..fem.simulation import SweepResult, image_points
    t_start = time.time()
    kinds = [getattr(d, "kind", d) for d in kinds]
    is_cd = [k == "compression" for k in kinds]
    widx = [j for j in range(len(kinds)) if not is_cd[j]]
    cidx = [j for j in range(len(kinds)) if is_cd[j]]
    use_gpu = B.available() if use_gpu is None else (use_gpu and B.available())
    metal = bool(use_gpu) and B.kind() == "metal"
    cuda = bool(use_gpu) and not metal
    xp = B.cupy() if cuda else np
    g = grid
    h = g.h
    dt = COURANT * h / C0
    f_top = float(f_top or np.max(freqs))
    tau = 3.0 / (2 * np.pi * f_top)            # pulse: spectrum peak near f_top / 3, -25 dB at f_top
    t0 = 6 * tau
    T = float(window)
    t_end = t0 + 6 * tau + 6.5 * T             # the window has fallen to -55 dB
    nsteps = int(np.ceil(t_end / dt))
    M = max(1, int(np.floor(1.0 / (4.5 * f_top * dt))))   # record every M steps (> 4.5 samples per period)
    nrec = nsteps // M + 1
    freqs = np.asarray(freqs, float)
    w = 2 * np.pi * freqs
    nf = len(freqs)
    ns = len(placements)

    # ---- recording rows: cone forces, then probe samples
    import scipy.sparse as sp
    rows = []
    # cone flex (geometry/cone.py): a flexing cone's force is recorded per ring and combined with the ring weights
    # at each frequency after the transform (the same reciprocity as the 3D FEM solver); its drive is one signal per
    # ring, the pulse through that ring's roll-off
    flexg = [getattr(pl, "cone", None) if (not is_cd[j] and hasattr(getattr(pl, "cone", None), "ring_nodes"))
             else None for j, pl in enumerate(placements)]
    cone_rows = []
    for j, c in enumerate(g.cones):
        sds = [sd for sd in (c["front"], c["back"]) if sd is not None]
        air = np.concatenate([sd.air for sd in sds])
        wf = np.concatenate([sd.wf for sd in sds])
        if flexg[j] is None:
            cone_rows.append((len(rows), None))
            rows.append(sp.csr_matrix((wf, (np.zeros(len(air), int), air)), shape=(1, g.ncells)))
        else:
            S = flexg[j].ring_shapes(np.concatenate([sd.rad for sd in sds]))
            cone_rows.append((len(rows), flexg[j]))
            for k in range(S.shape[1]):
                rows.append(sp.csr_matrix((wf * S[:, k], (np.zeros(len(air), int), air)), shape=(1, g.ncells)))
    n_cone_rows = len(rows)
    probe_rows, probe_meta = _probe_rows(g, list(probes))
    R = sp.vstack(rows + ([probe_rows] if probe_rows is not None else [])).tocsr().astype(np.float32)
    nrow = R.shape[0]
    kh = g.kh
    if cuda:
        import cupyx.scipy.sparse as csp
        Rg = csp.csr_matrix(R)
        Spg = csp.csr_matrix(kh["Sp"].astype(np.float32))
        Svg = [csp.csr_matrix(s.astype(np.float32)) for s in kh["Sv"]]
    else:
        Rg, Spg, Svg = R, kh["Sp"].astype(np.float32), [s.astype(np.float32) for s in kh["Sv"]]
    nq = kh["Sp"].shape[0]
    # DFT factors: pressure is known at (n + 1) dt after step n, velocity at (n + 1/2) dt; windows exp(-a t)
    wq = warped_omega(w, h, dt) if warp else w
    tp = (np.arange(nrec) * M + 1) * dt
    tv = tp - 0.5 * dt
    sig = np.array(CONT_WINDOWS if continuation else (1.0,)) / T
    s_wall = (wall_loss_rate(w, *wall_losses) if wall_losses else np.zeros(len(w))) + float(cabinet_loss)
    nw = len(sig)
    Ep = [(np.exp(-tp * a)[:, None] * np.exp(-1j * np.outer(tp, wq)) * M * dt).astype(np.complex64) for a in sig]
    Ev = [(np.exp(-tv * a)[:, None] * np.exp(-1j * np.outer(tv, wq)) * M * dt).astype(np.complex64) for a in sig]
    # the drive, sampled where the solver uses it (the velocity time of each step) and transformed the same way
    tu = (np.arange(nsteps) + 0.5) * dt
    u_all = pulse(tu, tau, t0)
    U = [(u_all * np.exp(-tu * a)) @ np.exp(-1j * np.outer(tu, wq)) * dt for a in sig]     # (nf,) each
    # 3D fields at field_freqs and the time movie, on sampled cubes
    field_freqs = np.asarray(sorted(field_freqs), float)
    s_wall_f = ((wall_loss_rate(2 * np.pi * field_freqs, *wall_losses) if wall_losses else np.zeros(len(field_freqs)))
                + float(cabinet_loss))
    nff = len(field_freqs)
    if not use_gpu:
        field_points = min(field_points, 60_000)       # the CPU accumulates the 3D fields on fewer points
    elif metal and len(field_freqs):
        # Apple GPUs share the memory bandwidth with everything else: keep the running 3D-field sums to ~2e11 bytes
        field_points = int(min(field_points, max(60_000, 2e11 / (len(field_freqs) * len(CONT_WINDOWS if continuation
                                                                                           else (1,)) * 16 * nrec))))
    vol = g.volume(field_points) if nff else None
    if nff:
        wf_ = 2 * np.pi * field_freqs
        wqf = warped_omega(wf_, h, dt) if warp else wf_
        Ef = [(np.exp(-tp * a)[:, None] * np.exp(-1j * np.outer(tp, wqf)) * M * dt).astype(np.complex64) for a in sig]
        Uf = [(u_all * np.exp(-tu * a)) @ np.exp(-1j * np.outer(tu, wqf)) * dt for a in sig]
        vidx = xp.asarray(vol["idx"])
        fields = np.zeros((nff,) + vol["shape"] + (ns,), np.complex64)
    mov = None
    if movie_frames:
        mov = g.volume(movie_points)
        # The frames are sampled every few cubes, coarser than the shortest wavelength of the pulse: show the
        # pulse band-limited to what the samples can draw (shortest wavelength = MOVIE_SAMPLES_PER_WAVE samples),
        # through a causal low-pass on each sampled point (4 one-pole stages, run every step), else the picture
        # aliases into noise. The filter delays and widens the pulse; t0 / tau of the movie say so.
        f_show = C0 / (MOVIE_SAMPLES_PER_WAVE * mov["spacing"])
        lp_a = 0.0
        t0m, taum = t0, tau
        if f_show < f_top:
            lp_a = 2 * np.pi * f_show / 0.435           # 4-stage -3 dB point = 0.435 a
            t0m = t0 + 4.0 / lp_a
            taum = float(np.sqrt(tau ** 2 + 4.0 / lp_a ** 2))
        mov["f_show"] = float(min(f_show, f_top))
        diag = float(np.linalg.norm(g.cab_hi - g.cab_lo))
        t_mov = t0m + 4 * taum + 1.6 * diag / C0
        every = max(1, int(round(t_mov / (movie_frames * dt))))
        # then as many frames again, further apart, through one window time constant of ringing: the box's own
        # resonances, the port and the sound settling after the pulse has passed
        n1 = int(movie_frames)
        s1 = np.arange(n1) * every
        t_ring = min(t_end, t_mov + T)
        s2 = np.unique(np.round(np.linspace(s1[-1] + every, t_ring / dt, n1)).astype(int))
        steps = np.concatenate([s1, s2[s2 > s1[-1]]])
        steps = steps[steps < nsteps]
        movie_frames = len(steps)
        mov["steps"], mov["every"], mov["dt"] = steps, every, every * dt
        mov["times"] = (steps + 1) * dt                 # pressure is known at (n + 1) dt after step n
        midx = xp.asarray(mov["idx"])
        frames = np.zeros((ns, movie_frames) + mov["shape"], np.float16)
        mov["drive_peak"] = float(np.abs(u_all).max())
        lp_k = float(1.0 - np.exp(-lp_a * dt)) if lp_a else 0.0
    st = stepper(g, dt, use_gpu)
    throats = [g.cones[j]["front"] for j in cidx]
    ring_drive, ring_w = {}, {}
    for j, gm in enumerate(flexg):
        if gm is None:
            continue
        from scipy.signal import lfilter
        fr = gm.ring_frequency(gm.ring_nodes())
        sigs = []
        for f_r in fr:              # the coil pulse through each ring's roll-off (geometry/cone.py)
            if not np.isfinite(f_r) or f_r > 0.45 / dt:
                sigs.append(u_all)
            else:
                b_, a_ = _ring_filter(f_r, dt, gm.flex_zeta())
                sigs.append(lfilter(b_, a_, u_all))
        sur = gm.surround()
        if sur and sur[0] < 0.45 / dt:            # the roll's own resonance on the last node (geometry/cone.py)
            b_, a_ = _surround_filter(sur[0], dt, sur[1])
            sigs[-1] = lfilter(b_, a_, sigs[-1])
        ring_drive[j] = np.array(sigs).T.astype(np.float32)              # (nsteps, K)
        ring_w[j] = np.conj([gm.ring_weights(f) for f in freqs])        # (nf, K): force weights (conjugate)
    if cuda:
        acc_k = xp.ElementwiseKernel("float32 x, complex64 e", "complex64 acc", "acc += x * e", "fdtd_acc")
    Za = np.zeros((nf, ns, ns), complex)     # every driver's row (cone force, or the force on a throat) per run
    H = np.zeros((nf, len(obs.points()), ns), complex)
    nG = probe_rows.shape[0] if probe_rows is not None else 0
    G = np.zeros((nf, nG, ns), complex)
    keep = []          # per driver, for refine: (window spectra, window far fields, pole C, pole valid)
    timings = {"steps": nsteps, "dt": dt, "cells": g.ncells, "h": h, "record_every": M, "gpu": bool(use_gpu),
               "gpu_kind": B.kind() if use_gpu else "", "gpu_name": B.name() if use_gpu else "",
               "continuation": bool(continuation), "warp": bool(warp), "window": T, "media": len(g.media)}
    total = ns * nsteps
    t_run = time.time()
    for j in range(ns):
        st.reset()
        c = g.cones[j]
        st.set_sources([] if is_cd[j] else [s for s in (c["front"], c["back"]) if s is not None], flexg[j])
        drive = xp.asarray(ring_drive[j]) if j in ring_drive else None
        st.set_throats(throats, cidx.index(j) if is_cd[j] else None)
        if metal:
            # the whole step loop on the Apple GPU (fdtd/metal.py): kernels record into shared arrays the CPU then
            # transforms; the surface histories are kept (like the CPU path) when they fit, else running sums
            if j == 0:
                mR = st.csr(R)
                mSp = st.csr(kh["Sp"].astype(np.float32))
                mSv = st.csr(sp.hstack([s.astype(np.float32) for s in kh["Sv"]]).tocsr())   # columns over vx|vy|vz
                if nff:
                    mvidx = st.buf(vol["idx"].shape, np.uint32, vol["idx"])
                    mEf = st.buf((nw, nrec, nff), np.complex64, np.stack(Ef))
                if mov is not None:
                    mm = len(mov["idx"])
                    mmidx = st.buf((mm,), np.uint32, mov["idx"])
                    mlast = st.buf((mm,), np.uint32, np.arange(3 * mm, 4 * mm)) if lp_k else None
            hist = nq * nrec * 8 < 2.0e9
            mrec = st.buf((nrec, nrow), np.float32)
            if hist:
                mPh, mVh = st.buf((nrec, nq), np.float32), st.buf((nrec, nq), np.float32)
            else:
                mtp, mtv = st.buf((nq,), np.float32), st.buf((nq,), np.float32)
                mPacc, mVacc = st.buf((nw, nq, nf), np.complex64), st.buf((nw, nq, nf), np.complex64)
                mEp, mEv = st.buf((nw, nrec, nf), np.complex64, np.stack(Ep)), \
                    st.buf((nw, nrec, nf), np.complex64, np.stack(Ev))
            if nff:
                mF = len(vol["idx"])
                mFacc = st.buf((nw, mF, nff), np.complex64)
            if mov is not None:
                mlp = st.buf((4 * mm,), np.float32) if lp_k else None
                mframes = st.buf((max(movie_frames, 1), mm), np.float32)
            r = 0
            fr = 0
            for n in range(nsteps):
                st.step(drive[n] if drive is not None else u_all[n])
                if mov is not None and fr < movie_frames:
                    if mlp is not None:
                        st.lowpass(mlp, mmidx, lp_k, mm)
                    if n == mov["steps"][fr]:
                        if mlp is not None:
                            st.frame(mframes, mlp, mlast, mm, fr * mm)
                        else:
                            st.frame(mframes, st.P, mmidx, mm, fr * mm)
                        fr += 1
                if n % M == 0:
                    if nff:
                        st.accumulate(mFacc, st.P, mvidx, mEf, mF, nff, nw, nrec, r)
                    st.spmv(mR, st.P, mrec, r * nrow)
                    if hist:
                        st.spmv(mSp, st.P, mPh, r * nq)
                        st.spmv(mSv, st.V, mVh, r * nq)
                    else:
                        st.spmv(mSp, st.P, mtp, 0)
                        st.spmv(mSv, st.V, mtv, 0)
                        st.accumulate(mPacc, mtp, None, mEp, nq, nf, nw, nrec, r)
                        st.accumulate(mVacc, mtv, None, mEv, nq, nf, nw, nrec, r)
                    r += 1
                st.end_step()
                if progress and n % 200 == 0:
                    done = j * nsteps + n
                    el = time.time() - t_run
                    progress(done, total, f"driver {j + 1}/{ns}: step {n:,}/{nsteps:,} ({_left(el, done, total)})")
                if cancel is not None and n % 500 == 0 and cancel():
                    st.finish()
                    raise RuntimeError("cancelled")
            st.finish()
            recH = mrec.a.copy()
            if hist:
                Pacc_h = [(Ep[q][:r].T @ mPh.a[:r].astype(np.complex64)).T for q in range(nw)]
                Vacc_h = [(Ev[q][:r].T @ mVh.a[:r].astype(np.complex64)).T for q in range(nw)]
                del mPh, mVh
            else:
                Pacc_h, Vacc_h = [mPacc.a[q].copy() for q in range(nw)], [mVacc.a[q].copy() for q in range(nw)]
                del mPacc, mVacc, mEp, mEv, mtp, mtv
            if nff:
                Facc = [mFacc.a[q].copy() for q in range(nw)]
                Efg = None
                del mFacc
            if mov is not None:
                frames[j, :fr] = mframes.a[:fr].reshape((fr,) + mov["shape"]).astype(np.float16)
            del mrec
            rec = Pacc = Vacc = Epg = Evg = None
        else:
            rec = xp.zeros((nrec, nrow), xp.float32)
            # CPU: keep the surface histories and transform them in one matrix product at the end (much faster than
            # running sums there); GPU: running sums
            hist = (not cuda) and nq * nrec * 8 < 2.0e9
            if hist:
                Ph = np.zeros((nrec, nq), np.float32)
                Vh = np.zeros((nrec, nq), np.float32)
                Pacc = Vacc = None
            else:
                Pacc = [xp.zeros((nq, nf), xp.complex64) for _ in range(nw)]
                Vacc = [xp.zeros((nq, nf), xp.complex64) for _ in range(nw)]
            Epg, Evg = [xp.asarray(e) for e in Ep], [xp.asarray(e) for e in Ev]
            if nff:
                Facc = [xp.zeros((len(vol["idx"]), nff), xp.complex64) for _ in range(nw)]
                Efg = [xp.asarray(e) for e in Ef]
            r = 0
            fr = 0
            lp = [xp.zeros(len(mov["idx"]), xp.float32) for _ in range(4)] if (mov is not None and lp_k) else None
            for n in range(nsteps):
                st.step(drive[n] if drive is not None else u_all[n])
                if lp is not None and fr < movie_frames:
                    x = st.p[midx]
                    for y in lp:
                        y += xp.float32(lp_k) * (x - y)
                        x = y
                if mov is not None and fr < movie_frames and n == mov["steps"][fr]:
                    fv = lp[-1] if lp is not None else st.p[midx]
                    frames[j, fr] = (fv.get() if cuda else fv).reshape(mov["shape"]).astype(np.float16)
                    fr += 1
                if n % M == 0:
                    if nff:
                        pv_ = st.p[vidx]
                        for q in range(nw):
                            if cuda:
                                acc_k(pv_[:, None], Efg[q][r][None, :], Facc[q])
                            else:
                                Facc[q] += pv_[:, None] * Ef[q][r][None, :]
                    rec[r] = Rg @ st.p
                    ps = Spg @ st.p
                    vs = Svg[0] @ st.v[0] + Svg[1] @ st.v[1] + Svg[2] @ st.v[2]
                    for q in range(0 if hist else nw):
                        if cuda:
                            acc_k(ps[:, None], Epg[q][r][None, :], Pacc[q])
                            acc_k(vs[:, None], Evg[q][r][None, :], Vacc[q])
                        else:
                            Pacc[q] += ps[:, None] * Ep[q][r][None, :]
                            Vacc[q] += vs[:, None] * Ev[q][r][None, :]
                    if hist:
                        Ph[r] = ps
                        Vh[r] = vs
                    r += 1
                if progress and n % 200 == 0:
                    done = j * nsteps + n
                    el = time.time() - t_run
                    progress(done, total, f"driver {j + 1}/{ns}: step {n:,}/{nsteps:,} ({_left(el, done, total)})")
                if cancel is not None and n % 500 == 0 and cancel():
                    raise RuntimeError("cancelled")
            if cuda:
                xp.cuda.Device().synchronize()
                recH = rec.get()
                Pacc_h, Vacc_h = [a.get() for a in Pacc], [a.get() for a in Vacc]
            else:
                recH = rec
                if hist:
                    Pacc_h = [(Ep[q][:r].T @ Ph[:r].astype(np.complex64)).T for q in range(nw)]
                    Vacc_h = [(Ev[q][:r].T @ Vh[:r].astype(np.complex64)).T for q in range(nw)]
                    del Ph, Vh
                else:
                    Pacc_h, Vacc_h = Pacc, Vacc
        specs = np.array([(Ep[q][:r].T @ recH[:r].astype(np.complex64)).astype(complex) / U[q][:, None]
                          for q in range(nw)])                                        # (nw, nf, nrow)
        if any(gm is not None for gm in flexg):       # per-ring force rows -> one row per cone
            comb = []
            for i, (start, gm) in enumerate(cone_rows):
                if gm is None:
                    comb.append(specs[:, :, start])
                else:
                    K = len(gm.ring_nodes())
                    comb.append(np.einsum("qfk,fk->qf", specs[:, :, start:start + K], ring_w[i]))
            specs = np.concatenate([np.stack(comb, axis=2), specs[:, :, n_cone_rows:]], axis=2)
        Pqs = np.array([Pacc_h[q].astype(complex) / U[q][None, :] for q in range(nw)])  # (nw, nq, nf)
        Vqs = np.array([Vacc_h[q].astype(complex) / U[q][None, :] for q in range(nw)])
        if nw == 3:
            # the resonances of this run, from the driver's own cone load (a compression driver's: the force on its
            # throat, which a horn's resonances bend the same way); every other output shares them
            own, okj, Cj = continue_to_axis(specs[:, :, j], sig, s_wall, pole=True)
            spec, okr = continue_with_pole(specs, sig, Cj[:, None], okj[:, None], s_wall[:, None])
            spec[:, j] = own
            timings["continued"] = timings.get("continued", []) + [float(okr[:, :ns].mean())]
        else:
            spec = specs[0]
        Za[:, :, j] = spec[:, :ns]
        if nG:
            G[:, :, j] = spec[:, ns:]
        if nff:
            Fh = np.array([(Facc[q].get() if cuda else Facc[q]).astype(complex) / Uf[q][None, :]
                           for q in range(nw)])                                       # (nw, m, nff)
            Fv = continue_to_axis(Fh, sig, s_wall_f[None, :])[0] if nw == 3 else Fh[0]
            fields[..., j] = np.moveaxis(Fv, 1, 0).reshape((nff,) + vol["shape"]).astype(np.complex64)
            del Facc, Efg
        del rec, Pacc, Vacc, Epg, Evg
        t_kh = time.time()
        pts = obs.points()
        groups = image_points(pts, obs.planes) if obs.planes else [pts]
        # the far field of each window, then continued as a whole (like the cone load): continuing every surface
        # patch on its own mixes continued and fallback patches and breaks the cancellations between cone and port
        Hw = sum(_kirchhoff(kh, Pqs, Vqs, freqs, q, "metal" if metal else cuda) for q in groups)          # (nw, nf, nobs)
        H[:, :, j] = continue_with_pole(Hw, sig, Cj[:, None], okj[:, None], s_wall[:, None])[0] if nw == 3 else Hw[0]
        if refine and nw == 3:
            keep.append((specs.astype(np.complex64), Hw.astype(np.complex64), Cj, okj))
        timings["farfield_s"] = timings.get("farfield_s", 0.0) + time.time() - t_kh
        if cuda:
            xp.get_default_memory_pool().free_all_blocks()    # don't sit on GPU memory the next run needs
    timings["total_s"] = time.time() - t_start
    timings["step_s"] = time.time() - t_run - timings.get("farfield_s", 0.0)
    timings["cell_updates_per_s"] = total * g.ncells / max(timings["step_s"], 1e-9)
    log.info("FDTD: %d driver run(s) x %d steps on %.1f M cells in %.1f s (%.2f G cell-updates/s, %s)", ns, nsteps,
             g.ncells / 1e6, timings["step_s"], timings["cell_updates_per_s"] / 1e9,
             f"GPU, {timings['gpu_name']}" if use_gpu else "CPU")
    if keep and nf >= 3:
        aq = np.asarray(kh["aq"], float)
        xc = (np.asarray(kh["xq"], float) * aq[:, None]).sum(axis=0) / aq.sum()
        tau = np.linalg.norm(obs.points() - xc, axis=1) / C0           # travel time to each listening point
        freqs, Za, H, G = _refine(freqs, Za, H, G, keep, sig, w, wall_losses, cabinet_loss, tau)
        timings["refined"] = int(len(freqs) - nf)
        if len(freqs) > nf:
            log.info("FDTD: %d extra frequencies around sharp resonances (from the continuation fits)", len(freqs) - nf)
        nf = len(freqs)
    if getattr(g, "cut", None) is not None:
        Za, H, G = _layer_mass(g, placements, is_cd, flexg, freqs, Za, H, G)
        timings["layer_mass"] = True
    labels = [pl.label for pl in placements]
    # compression drivers: the mean throat pressure of their own run (the force on the throat over its area)
    Pt = np.stack([Za[:, j, j] / (np.pi * placements[j].radius ** 2) for j in cidx], axis=1) if cidx else         np.zeros((len(freqs), 0), complex)
    D = Za[:, widx][:, :, cidx]
    Za = Za[:, widx][:, :, widx]
    summary = {"fdtd": True, "cells": int(g.ncells), "h": h, "shape": list(g.shape)}
    out = SweepResult(freqs, labels, kinds, Za, D, H, obs, np.zeros(0), np.zeros((0, 0, ns), complex), timings,
                      summary, probe_meta, G, Pt=Pt)
    out.volume = None
    if nff:
        out.volume = {"freqs": field_freqs, "fields": fields, "origin": vol["origin"], "spacing": vol["spacing"],
                      "solid": vol["solid"], "porous": vol["porous"]}
    out.movie = None
    if mov is not None:
        out.movie = {"frames": frames, "dt": mov["dt"], "times": mov["times"], "origin": mov["origin"],
                     "spacing": mov["spacing"],
                     "solid": mov["solid"], "t0": t0m, "tau": taum, "drive_peak": mov["drive_peak"],
                     "f_show": mov["f_show"]}
    return out


def _layer_mass(g, placements, is_cd, flexg, freqs, Za, H, G):
    """Conformal grids: the air layer between each moving surface and its cells' pressure nodes (conformal
    .source_layers), whose inertia the recorded force leaves out. A rigid cone's own load gains j w rho M
    (M = conformal.mass_layer of both sides); flexing cones are left as they are. A compression driver's throat is a
    rho c source on the node pressure, which is the real throat driven through rho c - j w rho M / S: its throat load
    gets the layer's mass back, z_L = z_node + j w rho M / S, and everything it radiates (H, G, the force on the other
    cones) is scaled to the plain rho c source, by (rho c + z_node) / (rho c + z_L)."""
    from .conformal import mass_layer
    w = 2 * np.pi * np.asarray(freqs, float)
    rc = RHO0 * C0
    Za, H, G = Za.copy(), H.copy(), G.copy()
    for j, c in enumerate(g.cones):
        M = mass_layer(c["front"]) + mass_layer(c["back"])
        if M == 0.0:
            continue
        if not is_cd[j]:
            if flexg[j] is None:
                Za[:, j, j] += 1j * w * RHO0 * M
            continue
        S = np.pi * placements[j].radius ** 2
        pt = Za[:, j, j] / S
        zn = rc * pt / (1 - pt)
        zl = zn + 1j * w * RHO0 * M / S
        f = (rc + zn) / (rc + zl)
        for i in range(Za.shape[1]):
            if i != j:
                Za[:, i, j] *= f
        Za[:, j, j] = S * zl / (rc + zl)
        H[:, :, j] *= f[:, None]
        if G.shape[1]:
            G[:, :, j] *= f[:, None]
    return Za, H, G


REFINE_FEATURES = 20      # resonances refined per round (the sharpest), 6 extra points each


def _refine(freqs, Za, H, G, keep, sig, w, wall_losses, cabinet_loss, tau, rounds=3):
    """Add frequencies around under-resolved resonances (post/refine.sharp_features). A value off the grid comes from
    the continuation fits of the two grid points either side (the fit at grid frequency w_k models H(s + j w_k), so
    w' is s0 = s_wall + j (w' - w_k)), blended by log-frequency position; where a fit was not valid the grid values
    are interpolated instead. The far field was integrated from the cabinet surface with the kernel at w_k: it gets
    the kernel's change to w' (travel time tau to each listening point, and the far field's growth with w)."""
    from ..post.refine import extra_points, sharp_features
    f0 = np.asarray(freqs, float)
    lf = np.log(f0)
    ns = Za.shape[2]
    cur = (f0, Za, H, G)
    for _ in range(rounds):
        fn = extra_points(cur[0], sharp_features(cur[0], cur[1], cur[2], limit=REFINE_FEATURES), lo=f0[0],
                          hi=f0[-1])
        if not len(fn):
            break
        x = np.log(fn)
        k0 = np.clip(np.searchsorted(lf, x) - 1, 0, len(f0) - 2)
        k1 = k0 + 1
        t = (x - lf[k0]) / (lf[k1] - lf[k0])
        wn = 2 * np.pi * fn
        sw = (wall_loss_rate(wn, *wall_losses) if wall_losses else np.zeros(len(fn))) + float(cabinet_loss)
        Zn = np.zeros((len(fn),) + Za.shape[1:], complex)
        Hn = np.zeros((len(fn),) + H.shape[1:], complex)
        Gn = np.zeros((len(fn),) + G.shape[1:], complex)
        for j, (sp_, hw, C, ok) in enumerate(keep):
            parts = []
            for k in (k0, k1):
                s0 = (sw + 1j * (wn - w[k]))[:, None]
                v, good = continue_with_pole(sp_[:, k, :].astype(complex), sig, C[k][:, None], ok[k][:, None], s0)
                grid = np.concatenate([Za[k, :, j], G[k, :, j]], axis=1)
                v = np.where(good, v, grid)
                hv, hgood = continue_with_pole(hw[:, k, :].astype(complex), sig, C[k][:, None], ok[k][:, None], s0)
                hv = np.where(hgood, hv, H[k, :, j]) * ((wn / w[k])[:, None]
                                                        * np.exp(-1j * (wn - w[k])[:, None] * tau[None, :]))
                parts.append((v, hv))
            v = (1 - t)[:, None] * parts[0][0] + t[:, None] * parts[1][0]
            hv = (1 - t)[:, None] * parts[0][1] + t[:, None] * parts[1][1]
            Zn[:, :, j], Gn[:, :, j], Hn[:, :, j] = v[:, :ns], v[:, ns:], hv
        fa = np.concatenate([cur[0], fn])
        o = np.argsort(fa, kind="stable")
        cur = (fa[o], np.concatenate([cur[1], Zn])[o], np.concatenate([cur[2], Hn])[o],
               np.concatenate([cur[3], Gn])[o])
    return cur


def _probe_rows(g, probes):
    """Probe rows as linear combinations of cell pressures (the FEM's probe layouts: point, disc, line)."""
    import scipy.sparse as sp
    from ..fem.probes import ProbeSpec, _disc_samples
    rows, meta, r0 = [], [], 0
    for spec in probes:
        spec = spec if isinstance(spec, ProbeSpec) else ProbeSpec.from_dict(spec)
        d = spec.to_dict()
        if spec.kind == "point":
            S, ok = g.sampler(np.asarray(spec.center, float)[None])
            if not ok[0]:
                d.update(valid=False, rows=[r0, r0])
                meta.append(d)
                continue
            rows.append(S)
            d.update(valid=True, rows=[r0, r0 + 1], layout=["p"])
            r0 += 1
        elif spec.kind == "disc":
            pts, wts, n = _disc_samples(np.asarray(spec.center, float), spec.normal, spec.radius)
            delta = max(min(0.25 * spec.radius, 0.01), 1.5 * g.h)
            Sc, okc = g.sampler(pts)
            Sp_, okp = g.sampler(pts + delta * n)
            Sm, okm = g.sampler(pts - delta * n)
            ok = okc & okp & okm
            if ok.sum() < 3:
                d.update(valid=False, rows=[r0, r0])
                meta.append(d)
                continue
            area = np.pi * spec.radius ** 2
            wts = wts[ok] * area / wts[ok].sum()
            Wm = sp.csr_matrix(wts[None])
            rows += [Wm @ Sc[ok] / area, Wm @ ((Sp_[ok] - Sm[ok]) / (2 * delta))]
            d.update(valid=True, rows=[r0, r0 + 2], layout=["p_mean", "dpdn_int"], area=area,
                     area_eff=spec.area_eff or area, coverage=float(ok.mean()))
            r0 += 2
        elif spec.kind == "line":
            path = np.asarray(spec.path, float)
            seg = np.linalg.norm(np.diff(path, axis=0), axis=1)
            s_nodes = np.r_[0, np.cumsum(seg)]
            s = np.linspace(0, s_nodes[-1], spec.n)
            pts = np.c_[[np.interp(s, s_nodes, path[:, k]) for k in range(3)]].T
            tang = np.gradient(pts, axis=0)
            tang /= np.linalg.norm(tang, axis=1, keepdims=True) + 1e-30
            delta = 1.5 * g.h
            S0, ok0 = g.sampler(pts)
            Sp_, okp = g.sampler(pts + delta * tang)
            Sm, okm = g.sampler(pts - delta * tang)
            keep = np.where(ok0 & okp & okm)[0]
            if len(keep) < 2:
                d.update(valid=False, rows=[r0, r0])
                meta.append(d)
                continue
            rows += [S0[keep], (Sp_[keep] - Sm[keep]) / (2 * delta)]
            k = len(keep)
            d.update(valid=True, rows=[r0, r0 + 2 * k], layout=["p"] * k + ["dpds"] * k,
                     s=s[keep].tolist(), length=float(s_nodes[-1]))
            r0 += 2 * k
        else:
            raise ValueError(f"unknown probe kind '{spec.kind}'")
        meta.append(d)
    return (sp.vstack(rows).tocsr() if rows else None), meta


def _kirchhoff(kh, Pq, Vq, freqs, obs_pts, use_gpu):
    """Pressure at obs_pts (nobs, 3) from patch pressure Pq and outward normal velocity Vq (nw, nq, nf), one set
    per window: p(x) = sum over patches of (p dG/dn - G dp/dn) dA, dp/dn = -j w rho v_n, G = exp(-jkR) / (4 pi R).
    Returns (nw, nf, nobs); the geometry is evaluated once for all windows."""
    if use_gpu == "metal":
        from . import metal
        aq = np.asarray(kh["aq"], float)
        w = 2 * np.pi * np.asarray(freqs, float)
        P = np.moveaxis(Pq * aq[None, :, None], 2, 0)                              # (nf, nw, nq)
        D = np.moveaxis(Vq * aq[None, :, None], 2, 0) * (-1j * w * RHO0)[:, None, None]
        out = metal.kirchhoff(kh["xq"], kh["nq"], P, D, w / C0, np.asarray(obs_pts, float))
        return np.moveaxis(out, 0, 1)                       # (nw, nf, nobs)
    xp = B.cupy() if use_gpu else np
    xq = xp.asarray(kh["xq"])
    nq = xp.asarray(kh["nq"])
    aq_h = np.asarray(kh["aq"], float)
    nw = Pq.shape[0]
    out = np.zeros((nw, len(freqs), len(obs_pts)), complex)
    ob = np.asarray(obs_pts, float)
    chunk = max(1, int(6e6 // max(len(aq_h), 1)))        # keeps the temporaries to a few hundred MB
    for i, f in enumerate(freqs):
        w = 2 * np.pi * f
        k = w / C0
        P = xp.asarray(Pq[:, :, i] * aq_h[None, :])                       # (nw, nq)
        dpn = -1j * w * RHO0 * xp.asarray(Vq[:, :, i] * aq_h[None, :])
        for o0 in range(0, len(ob), chunk):
            o = xp.asarray(ob[o0:o0 + chunk])
            d = xq[None, :, :] - o[:, None, :]                 # y - x
            r = xp.sqrt((d * d).sum(axis=2))
            e = xp.exp(-1j * k * r)
            Gf = e / (4 * np.pi * r)
            dGdr = -(1 + 1j * k * r) * e / (4 * np.pi * r * r)
            dGdn = dGdr * (d * nq[None]).sum(axis=2) / r
            val = dGdn @ P.T - Gf @ dpn.T                                      # (nobs chunk, nw)
            out[:, i, o0:o0 + chunk] = (val.get() if use_gpu else val).T
    return out
