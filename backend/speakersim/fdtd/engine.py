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
    float* __restrict__ vz, const unsigned char* __restrict__ solid,
    const float* __restrict__ ax, const float* __restrict__ bx, const float* __restrict__ ay,
    const float* __restrict__ by, const float* __restrict__ az, const float* __restrict__ bz,
    const int nx, const int ny, const int nz)
{
    long long id = (long long)blockDim.x * blockIdx.x + threadIdx.x;
    long long n = (long long)nx * ny * nz;
    if (id >= n) return;
    int k = (int)(id % nz); long long t = id / nz; int j = (int)(t % ny); int i = (int)(t / ny);
    long long sx = (long long)ny * nz, sy = nz;
    unsigned char s = solid[id];
    float pc = p[id];
    if (i > 0) { long long o = id - sx; vx[id] = (s | solid[o]) ? 0.f : ax[i] * vx[id] - bx[i] * (pc - p[o]); }
    if (j > 0) { long long o = id - sy; vy[id] = (s | solid[o]) ? 0.f : ay[j] * vy[id] - by[j] * (pc - p[o]); }
    if (k > 0) { long long o = id - 1;  vz[id] = (s | solid[o]) ? 0.f : az[k] * vz[id] - bz[k] * (pc - p[o]); }
}

extern "C" __global__ void upd_p(float* __restrict__ p, float* __restrict__ px, float* __restrict__ py,
    float* __restrict__ pz, const float* __restrict__ vx, const float* __restrict__ vy,
    const float* __restrict__ vz, const unsigned char* __restrict__ solid,
    const float* __restrict__ cx, const float* __restrict__ dx, const float* __restrict__ cy,
    const float* __restrict__ dy, const float* __restrict__ cz, const float* __restrict__ dz,
    const float kappa, const int nx, const int ny, const int nz, const int npml)
{
    long long id = (long long)blockDim.x * blockIdx.x + threadIdx.x;
    long long n = (long long)nx * ny * nz;
    if (id >= n) return;
    if (solid[id]) return;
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
        p[id] -= kappa * (dvx + dvy + dvz);
    }
}

extern "C" __global__ void set_v(float* __restrict__ v, const long long* __restrict__ idx,
    const float* __restrict__ w, const float u, const int m)
{
    int t = blockDim.x * blockIdx.x + threadIdx.x;
    if (t < m) v[idx[t]] = u * w[t];
}
"""


def _pml_profile(n, npml, h, dt, faces):
    """Per-index coefficients along one axis: (a, b) with a = (1 - s dt/2) / (1 + s dt/2), b = 1 / (1 + s dt/2).
    faces=True: positions i (the face at the lower side of cell i); else cell centres i + 0.5."""
    L = npml * h
    smax = -(PML_ORDER + 1) * C0 * np.log(PML_R) / (2 * L)
    x = np.arange(n) + (0.0 if faces else 0.5)
    d = np.maximum(np.maximum(npml - x, x - (n - npml)), 0.0) / npml
    sig = smax * np.clip(d, 0, 1) ** PML_ORDER
    b = 1.0 / (1.0 + 0.5 * sig * dt)
    a = (1.0 - 0.5 * sig * dt) * b
    return a.astype(np.float32), b.astype(np.float32)


def pulse(t, tau, t0):
    """Cone velocity: derivative of a Gaussian (the cone moves out and back, ending where it started)."""
    x = (t - t0) / tau
    return (-x * np.exp(-0.5 * x * x)).astype(np.float64)


class _Stepper:
    """The fields and one time step, on the GPU (CuPy kernels) or the CPU (NumPy slices); identical maths."""

    def __init__(self, g, dt, use_gpu):
        self.g = g
        self.gpu = use_gpu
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
        self.solid = xp.asarray(g.solid.astype(np.uint8).ravel())
        z = lambda: xp.zeros(n, xp.float32)   # noqa: E731
        self.p, self.px, self.py, self.pz = z(), z(), z(), z()
        self.v = [z(), z(), z()]
        if use_gpu:
            mod = xp.RawModule(code=_KERNELS)
            self.k_v, self.k_p, self.k_s = mod.get_function("upd_v"), mod.get_function("upd_p"), \
                mod.get_function("set_v")
            self.block = 256
            self.grid = ((n + self.block - 1) // self.block,)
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

    def reset(self):
        for a in (self.p, self.px, self.py, self.pz, *self.v):
            a.fill(0)

    def set_sources(self, sides):
        """sides: list of ConeSide that move with the driven cone (its front and back)."""
        xp = self.xp
        self.src = []
        for k in range(3):
            idx = np.concatenate([s.face[s.axis == k] for s in sides]) if sides else np.zeros(0, np.int64)
            w = np.concatenate([s.wv[s.axis == k] for s in sides]) if sides else np.zeros(0)
            self.src.append((xp.asarray(idx.astype(np.int64)), xp.asarray(w.astype(np.float32)), len(idx)))

    def step(self, u):
        g = self.g
        nx, ny, nz = g.shape
        pr = self.prof
        if self.gpu:
            self.k_v(self.grid, (self.block,), (self.p, self.v[0], self.v[1], self.v[2], self.solid,
                                                pr[0][0], pr[0][1], pr[1][0], pr[1][1], pr[2][0], pr[2][1],
                                                np.int32(nx), np.int32(ny), np.int32(nz)))
            for k in range(3):
                idx, w, m = self.src[k]
                if m:
                    self.k_s(((m + 255) // 256,), (256,), (self.v[k], idx, w, np.float32(u), np.int32(m)))
            self.k_p(self.grid, (self.block,), (self.p, self.px, self.py, self.pz, self.v[0], self.v[1], self.v[2],
                                                self.solid, pr[0][2], pr[0][3], pr[1][2], pr[1][3], pr[2][2],
                                                pr[2][3], self.kappa, np.int32(nx), np.int32(ny), np.int32(nz),
                                                np.int32(g.pml)))
            return
        shape = g.shape
        p3 = self.p.reshape(shape)
        for k in range(3):
            v3 = self.v[k].reshape(shape)
            a = pr[k][0].reshape([-1 if kk == k else 1 for kk in range(3)])
            b = pr[k][1].reshape([-1 if kk == k else 1 for kk in range(3)])
            grad = p3 - np.roll(p3, 1, axis=k)
            v3[...] = a * v3 - b * grad
            self.v[k][~self.open[k]] = 0
            idx, w, m = self.src[k]
            if m:
                self.v[k][idx] = np.float32(u) * w
        dv = []
        for k in range(3):
            v3 = self.v[k].reshape(shape)
            nxt = np.roll(v3, -1, axis=k)
            sl = [slice(None)] * 3
            sl[k] = -1
            nxt[tuple(sl)] = 0
            dv.append(nxt - v3)
        inner = ~self.in_pml & ~self.solid3
        p3[inner] -= self.kappa * (dv[0] + dv[1] + dv[2])[inner]
        pm = self.in_pml & ~self.solid3
        comps = (self.px.reshape(shape), self.py.reshape(shape), self.pz.reshape(shape))
        for k in range(3):
            c = pr[k][2].reshape([-1 if kk == k else 1 for kk in range(3)])
            d = pr[k][3].reshape([-1 if kk == k else 1 for kk in range(3)])
            new = c * comps[k] - d * dv[k]
            comps[k][pm] = new[pm]
        p3[pm] = (comps[0] + comps[1] + comps[2])[pm]


def run(grid, placements, kinds, freqs, obs, probes=(), f_top=None, window=0.015, progress=None,
        use_gpu=None, cancel=None):
    """Transfer arrays of every (non-compression) driver at freqs, as a fem.simulation.SweepResult.

    kinds: driver kind per placement ("woofer", "tweeter", ...; Driver objects are accepted too).
    window: time constant T (s) of the exponential window (resonances get a bandwidth of 1 / (pi T) Hz).
    f_top: highest frequency that must be right (sets the pulse width; default max(freqs))."""
    from ..fem.simulation import SweepResult, image_points
    t_start = time.time()
    kinds = [getattr(d, "kind", d) for d in kinds]
    if "compression" in kinds:
        raise ValueError("compression drivers are not supported by the transient solver yet")
    use_gpu = B.available() if use_gpu is None else (use_gpu and B.available())
    xp = B.cupy() if use_gpu else np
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
    for c in g.cones:
        air = np.concatenate([sd.air for sd in (c["front"], c["back"]) if sd is not None])
        wf = np.concatenate([sd.wf for sd in (c["front"], c["back"]) if sd is not None])
        rows.append(sp.csr_matrix((wf, (np.zeros(len(air), int), air)), shape=(1, g.ncells)))
    probe_rows, probe_meta = _probe_rows(g, list(probes))
    R = sp.vstack(rows + ([probe_rows] if probe_rows is not None else [])).tocsr().astype(np.float32)
    nrow = R.shape[0]
    kh = g.kh
    if use_gpu:
        import cupyx.scipy.sparse as csp
        Rg = csp.csr_matrix(R)
        Spg = csp.csr_matrix(kh["Sp"].astype(np.float32))
        Svg = [csp.csr_matrix(s.astype(np.float32)) for s in kh["Sv"]]
    else:
        Rg, Spg, Svg = R, kh["Sp"].astype(np.float32), [s.astype(np.float32) for s in kh["Sv"]]
    nq = kh["Sp"].shape[0]
    # DFT factors: pressure is known at (n + 1) dt after step n, velocity at (n + 1/2) dt; window exp(-t / T)
    tp = (np.arange(nrec) * M + 1) * dt
    tv = tp - 0.5 * dt
    Ep = (np.exp(-tp / T)[:, None] * np.exp(-1j * np.outer(tp, w)) * M * dt).astype(np.complex64)
    Ev = (np.exp(-tv / T)[:, None] * np.exp(-1j * np.outer(tv, w)) * M * dt).astype(np.complex64)
    # the drive, sampled where the solver uses it (the velocity time of each step) and transformed the same way
    tu = (np.arange(nsteps) + 0.5) * dt
    u_all = pulse(tu, tau, t0)
    U = (u_all * np.exp(-tu / T)) @ np.exp(-1j * np.outer(tu, w)) * dt           # (nf,)

    st = _Stepper(g, dt, use_gpu)
    if use_gpu:
        acc_k = xp.ElementwiseKernel("float32 x, complex64 e", "complex64 acc", "acc += x * e", "fdtd_acc")
    Za = np.zeros((nf, ns, ns), complex)
    H = np.zeros((nf, len(obs.points()), ns), complex)
    nG = probe_rows.shape[0] if probe_rows is not None else 0
    G = np.zeros((nf, nG, ns), complex)
    timings = {"steps": nsteps, "dt": dt, "cells": g.ncells, "h": h, "record_every": M, "gpu": bool(use_gpu)}
    total = ns * nsteps
    t_run = time.time()
    for j in range(ns):
        st.reset()
        c = g.cones[j]
        st.set_sources([s for s in (c["front"], c["back"]) if s is not None])
        rec = xp.zeros((nrec, nrow), xp.float32)
        Pacc = xp.zeros((nq, nf), xp.complex64)
        Vacc = xp.zeros((nq, nf), xp.complex64)
        Epg, Evg = xp.asarray(Ep), xp.asarray(Ev)
        r = 0
        for n in range(nsteps):
            st.step(u_all[n])
            if n % M == 0:
                rec[r] = Rg @ st.p
                ps = Spg @ st.p
                vs = Svg[0] @ st.v[0] + Svg[1] @ st.v[1] + Svg[2] @ st.v[2]
                if use_gpu:
                    acc_k(ps[:, None], Epg[r][None, :], Pacc)
                    acc_k(vs[:, None], Evg[r][None, :], Vacc)
                else:
                    Pacc += ps[:, None] * Ep[r][None, :]
                    Vacc += vs[:, None] * Ev[r][None, :]
                r += 1
            if progress and n % 200 == 0:
                done = j * nsteps + n
                el = time.time() - t_run
                eta = el / max(done, 1) * (total - done)
                progress(done, total, f"driver {j + 1}/{ns}: step {n:,}/{nsteps:,} ({eta:.0f} s left)")
            if cancel is not None and n % 500 == 0 and cancel():
                raise RuntimeError("cancelled")
        if use_gpu:
            xp.cuda.Device().synchronize()
            recH, Pacc_h, Vacc_h = rec.get(), Pacc.get(), Vacc.get()
        else:
            recH, Pacc_h, Vacc_h = rec, Pacc, Vacc
        spec = (Ep[:r].T @ recH[:r].astype(np.complex64)).astype(complex)        # (nf, nrow)
        spec /= U[:, None]
        Za[:, :, j] = spec[:, :ns]
        if nG:
            G[:, :, j] = spec[:, ns:]
        Pq = Pacc_h.astype(complex) / U[None, :]                 # (nq, nf) per unit cone velocity
        Vq = Vacc_h.astype(complex) / U[None, :]
        del rec, Pacc, Vacc, Epg, Evg
        t_kh = time.time()
        pts = obs.points()
        groups = image_points(pts, obs.planes) if obs.planes else [pts]
        H[:, :, j] = sum(_kirchhoff(kh, Pq, Vq, freqs, q, use_gpu) for q in groups)
        timings["farfield_s"] = timings.get("farfield_s", 0.0) + time.time() - t_kh
        if use_gpu:
            xp.get_default_memory_pool().free_all_blocks()    # don't sit on GPU memory the next run needs
    timings["total_s"] = time.time() - t_start
    timings["step_s"] = time.time() - t_run - timings.get("farfield_s", 0.0)
    timings["cell_updates_per_s"] = total * g.ncells / max(timings["step_s"], 1e-9)
    log.info("FDTD: %d driver run(s) x %d steps on %.1f M cells in %.1f s (%.2f G cell-updates/s, %s)", ns, nsteps,
             g.ncells / 1e6, timings["step_s"], timings["cell_updates_per_s"] / 1e9, "GPU" if use_gpu else "CPU")
    labels = [pl.label for pl in placements]
    D = np.zeros((nf, ns, 0), complex)
    summary = {"fdtd": True, "cells": int(g.ncells), "h": h, "shape": list(g.shape)}
    return SweepResult(freqs, labels, kinds, Za, D, H, obs, np.zeros(0), np.zeros((0, 0, ns), complex), timings,
                       summary, probe_meta, G)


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
    """Pressure at obs_pts (nobs, 3) from patch pressure Pq and outward normal velocity Vq (nq, nf):
    p(x) = sum over patches of (p dG/dn - G dp/dn) dA, dp/dn = -j w rho v_n, G = exp(-jkR) / (4 pi R)."""
    xp = B.cupy() if use_gpu else np
    xq = xp.asarray(kh["xq"])
    nq = xp.asarray(kh["nq"])
    aq = xp.asarray(kh["aq"])
    out = np.zeros((len(freqs), len(obs_pts)), complex)
    ob = np.asarray(obs_pts, float)
    chunk = max(1, int(6e6 // max(len(aq), 1)))        # keeps the temporaries to a few hundred MB
    for i, f in enumerate(freqs):
        w = 2 * np.pi * f
        k = w / C0
        P = xp.asarray(Pq[:, i])
        dpn = -1j * w * RHO0 * xp.asarray(Vq[:, i])
        for o0 in range(0, len(ob), chunk):
            o = xp.asarray(ob[o0:o0 + chunk])
            d = xq[None, :, :] - o[:, None, :]                 # y - x
            r = xp.sqrt((d * d).sum(axis=2))
            e = xp.exp(-1j * k * r)
            Gf = e / (4 * np.pi * r)
            dGdr = -(1 + 1j * k * r) * e / (4 * np.pi * r * r)
            dGdn = dGdr * (d * nq[None]).sum(axis=2) / r
            val = ((P[None] * dGdn - Gf * dpn[None]) * aq[None]).sum(axis=1)
            out[i, o0:o0 + chunk] = val.get() if use_gpu else val
    return out
