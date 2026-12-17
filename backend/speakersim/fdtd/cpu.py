"""Compiled multi-core CPU kernels for the transient solver (numba, BSD license): the same update as the CUDA
kernels in engine.py, parallel over the x index. Used when there is no usable NVIDIA GPU (every Mac, and PCs
without one); about 10x faster than plain NumPy. Falls back to NumPy when numba is missing."""
from __future__ import annotations

import logging

log = logging.getLogger("speakersim.fdtd")
_K = None
_REASON = ""


def kernels():
    """(upd_v, upd_p, set_v, cut_p) compiled functions, or None."""
    global _K, _REASON
    if _K is not None or _REASON:
        return _K
    try:
        import numba
        from numba import njit, prange

        @njit(parallel=True, fastmath=True, cache=False)
        def upd_v(p, vx, vy, vz, mat, ax, bx, ay, by, az, bz, tA, tB, nx, ny, nz):
            sx = ny * nz
            sy = nz
            for i in prange(nx):
                for j in range(ny):
                    base = i * sx + j * sy
                    for k in range(nz):
                        idx = base + k
                        s = mat[idx]
                        pc = p[idx]
                        if i > 0:
                            o = idx - sx
                            so = mat[o]
                            if s == 1 or so == 1:
                                vx[idx] = 0.0
                            else:
                                m = s if s > so else so
                                if m:
                                    vx[idx] = tA[m] * vx[idx] - tB[m] * (pc - p[o])
                                else:
                                    vx[idx] = ax[i] * vx[idx] - bx[i] * (pc - p[o])
                        if j > 0:
                            o = idx - sy
                            so = mat[o]
                            if s == 1 or so == 1:
                                vy[idx] = 0.0
                            else:
                                m = s if s > so else so
                                if m:
                                    vy[idx] = tA[m] * vy[idx] - tB[m] * (pc - p[o])
                                else:
                                    vy[idx] = ay[j] * vy[idx] - by[j] * (pc - p[o])
                        if k > 0:
                            o = idx - 1
                            so = mat[o]
                            if s == 1 or so == 1:
                                vz[idx] = 0.0
                            else:
                                m = s if s > so else so
                                if m:
                                    vz[idx] = tA[m] * vz[idx] - tB[m] * (pc - p[o])
                                else:
                                    vz[idx] = az[k] * vz[idx] - bz[k] * (pc - p[o])

        @njit(parallel=True, fastmath=True, cache=False)
        def upd_p(p, px, py, pz, vx, vy, vz, mat, cx, dx, cy, dy, cz, dz, tK, kappa, nx, ny, nz, npml):
            sx = ny * nz
            sy = nz
            for i in prange(nx):
                for j in range(ny):
                    base = i * sx + j * sy
                    for k in range(nz):
                        idx = base + k
                        m = mat[idx]
                        if m == 1:
                            continue
                        dvx = (vx[idx + sx] if i + 1 < nx else 0.0) - vx[idx]
                        dvy = (vy[idx + sy] if j + 1 < ny else 0.0) - vy[idx]
                        dvz = (vz[idx + 1] if k + 1 < nz else 0.0) - vz[idx]
                        if i < npml or i >= nx - npml or j < npml or j >= ny - npml or k < npml or k >= nz - npml:
                            a = cx[i] * px[idx] - dx[i] * dvx
                            b = cy[j] * py[idx] - dy[j] * dvy
                            c = cz[k] * pz[idx] - dz[k] * dvz
                            px[idx] = a
                            py[idx] = b
                            pz[idx] = c
                            p[idx] = a + b + c
                        else:
                            kk = tK[m] if m else kappa
                            p[idx] -= kk * (dvx + dvy + dvz)

        @njit(cache=False)
        def set_v(v, idx, w, u):
            for t in range(len(idx)):
                v[idx[t]] = u * w[t]

        @njit(parallel=True, fastmath=True, cache=False)
        def cut_p(p, vx, vy, vz, idx, ptr, face, c, n, slave, slave_of):
            for t in prange(len(idx)):
                s = 0.0
                for q in range(ptr[t], ptr[t + 1]):
                    f = face[q]
                    comp = f // n
                    i = f - comp * n
                    if comp == 0:
                        s += c[q] * vx[i]
                    elif comp == 1:
                        s += c[q] * vy[i]
                    else:
                        s += c[q] * vz[i]
                p[idx[t]] += s
            for t in prange(len(slave)):
                p[slave[t]] = p[slave_of[t]]

        _K = (upd_v, upd_p, set_v, cut_p)
        log.info("FDTD on the CPU: compiled kernels on %d threads", numba.get_num_threads())
    except Exception as e:  # noqa: BLE001
        _REASON = f"{type(e).__name__}: {e}".splitlines()[0][:200]
        log.info("compiled CPU kernels not available (%s); using NumPy", _REASON)
    return _K


def available() -> bool:
    return kernels() is not None
