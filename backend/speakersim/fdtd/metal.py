"""The transient solver on an Apple GPU (Metal), through PyObjC (MIT license).

The same update as the CUDA kernels in engine.py, written in the Metal shading language. Apple Silicon shares one
memory between the CPU and the GPU, so every field lives in a shared Metal buffer that NumPy reads in place (no
copies): the kernels update the fields in place like the CUDA ones, and the recordings (cone forces, probes, the
pressure and velocity on the far-field surface, the 3D fields and the movie) are written by kernels straight into
arrays the CPU then transforms. One run's time steps are queued in batches of command buffers, with a few in
flight, so the GPU never waits for Python.

Layout differences from the CUDA path (same maths): the three velocity components are one array of 3 n (vx, then vy,
then vz), and so are the PML pressure components; the PML profiles and the material tables are one array each.
"""
from __future__ import annotations

import logging
import platform

import numpy as np

log = logging.getLogger("speakersim.fdtd")
_DEV = None
_REASON = ""

_MSL = r"""
#include <metal_stdlib>
using namespace metal;

struct Dims { uint nx; uint ny; uint nz; uint npml; uint n; uint L; float kappa; };

// profiles: ax bx (nx) ay by (ny) az bz (nz) | cx dx (nx) cy dy (ny) cz dz (nz); tables: tA tB tK (L each)
kernel void upd_v(device const float* p [[buffer(0)]], device float* v [[buffer(1)]],
                  device const uchar* mat [[buffer(2)]], device const float* prof [[buffer(3)]],
                  device const float* tab [[buffer(4)]], constant Dims& d [[buffer(5)]],
                  uint id [[thread_position_in_grid]])
{
    if (id >= d.n) return;
    uint nz = d.nz, ny = d.ny, nx = d.nx;
    uint k = id % nz; uint t = id / nz; uint j = t % ny; uint i = t / ny;
    uint sx = ny * nz, sy = nz;
    device const float* ax = prof;           device const float* bx = ax + nx;
    device const float* ay = bx + nx;        device const float* by = ay + ny;
    device const float* az = by + ny;        device const float* bz = az + nz;
    device const float* tA = tab;            device const float* tB = tab + d.L;
    uchar s = mat[id];
    float pc = p[id];
    if (i > 0) { uint o = id - sx; uchar so = mat[o]; uint q = id;
        if (s == 1 || so == 1) v[q] = 0.f;
        else { uchar m = s > so ? s : so;
               v[q] = m ? tA[m] * v[q] - tB[m] * (pc - p[o]) : ax[i] * v[q] - bx[i] * (pc - p[o]); } }
    if (j > 0) { uint o = id - sy; uchar so = mat[o]; uint q = d.n + id;
        if (s == 1 || so == 1) v[q] = 0.f;
        else { uchar m = s > so ? s : so;
               v[q] = m ? tA[m] * v[q] - tB[m] * (pc - p[o]) : ay[j] * v[q] - by[j] * (pc - p[o]); } }
    if (k > 0) { uint o = id - 1; uchar so = mat[o]; uint q = 2 * d.n + id;
        if (s == 1 || so == 1) v[q] = 0.f;
        else { uchar m = s > so ? s : so;
               v[q] = m ? tA[m] * v[q] - tB[m] * (pc - p[o]) : az[k] * v[q] - bz[k] * (pc - p[o]); } }
}

kernel void upd_p(device float* p [[buffer(0)]], device float* pc3 [[buffer(1)]],
                  device const float* v [[buffer(2)]], device const uchar* mat [[buffer(3)]],
                  device const float* prof [[buffer(4)]], device const float* tab [[buffer(5)]],
                  constant Dims& d [[buffer(6)]], uint id [[thread_position_in_grid]])
{
    if (id >= d.n) return;
    uchar m = mat[id];
    if (m == 1) return;
    uint nz = d.nz, ny = d.ny, nx = d.nx, n = d.n;
    uint k = id % nz; uint t = id / nz; uint j = t % ny; uint i = t / ny;
    uint sx = ny * nz, sy = nz;
    device const float* vx = v; device const float* vy = v + n; device const float* vz = v + 2 * n;
    float dvx = ((i + 1 < nx) ? vx[id + sx] : 0.f) - vx[id];
    float dvy = ((j + 1 < ny) ? vy[id + sy] : 0.f) - vy[id];
    float dvz = ((k + 1 < nz) ? vz[id + 1] : 0.f) - vz[id];
    uint P = d.npml;
    bool in_pml = i < P || i >= nx - P || j < P || j >= ny - P || k < P || k >= nz - P;
    if (in_pml) {
        device const float* cx = prof + 2 * (nx + ny + nz); device const float* dx = cx + nx;
        device const float* cy = dx + nx;   device const float* dy = cy + ny;
        device const float* cz = dy + ny;   device const float* dz = cz + nz;
        float a = cx[i] * pc3[id] - dx[i] * dvx;
        float b = cy[j] * pc3[n + id] - dy[j] * dvy;
        float c = cz[k] * pc3[2 * n + id] - dz[k] * dvz;
        pc3[id] = a; pc3[n + id] = b; pc3[2 * n + id] = c;
        p[id] = a + b + c;
    } else {
        device const float* tK = tab + 2 * d.L;
        p[id] -= (m ? tK[m] : d.kappa) * (dvx + dvy + dvz);
    }
}

kernel void set_v(device float* v [[buffer(0)]], device const uint* idx [[buffer(1)]],
                  device const float* w [[buffer(2)]], constant float& u [[buffer(3)]],
                  constant uint& m [[buffer(4)]], uint t [[thread_position_in_grid]])
{
    if (t < m) v[idx[t]] = u * w[t];
}

// a flexing cone: each face's velocity is its weight times its ring shapes . the ring drives u (K)
kernel void set_v_ring(device float* v [[buffer(0)]], device const uint* idx [[buffer(1)]],
                       device const float* w [[buffer(2)]], device const float* S [[buffer(3)]],
                       constant float* u [[buffer(4)]], constant uint2& mk [[buffer(5)]],
                       uint t [[thread_position_in_grid]])
{
    if (t >= mk.x) return;
    float s = 0.f;
    for (uint r = 0; r < mk.y; r++) s += S[t * mk.y + r] * u[r];
    v[idx[t]] = w[t] * s;
}

kernel void set_z(device float* v [[buffer(0)]], device const float* p [[buffer(1)]],
                  device const uint* idx [[buffer(2)]], device const uint* air [[buffer(3)]],
                  device const float* w [[buffer(4)]], device const float* dd [[buffer(5)]],
                  constant float& u [[buffer(6)]], constant uint& m [[buffer(7)]],
                  uint t [[thread_position_in_grid]])
{
    if (t < m) v[idx[t]] = w[t] * (u * dd[t] - 0.5f * p[air[t]]);
}

// conformal walls: a cut cell's pressure to the finite-volume update (engine._Stepper._cut_p): CSR rows over the
// velocity array (face = component * n + cell)
kernel void cut_p(device float* p [[buffer(0)]], device const float* v [[buffer(1)]],
                  device const uint* idx [[buffer(2)]], device const uint* ptr [[buffer(3)]],
                  device const uint* face [[buffer(4)]], device const float* c [[buffer(5)]],
                  constant uint& m [[buffer(6)]], uint t [[thread_position_in_grid]])
{
    if (t >= m) return;
    float s = 0.f;
    for (uint q = ptr[t]; q < ptr[t + 1]; q++) s += c[q] * v[face[q]];
    p[idx[t]] += s;
}

// a linked small cube takes its master's pressure exactly (engine._Stepper._cut_p says why)
kernel void copy_p(device float* p [[buffer(0)]], device const uint* dst [[buffer(1)]],
                   device const uint* src [[buffer(2)]], constant uint& m [[buffer(3)]],
                   uint t [[thread_position_in_grid]])
{
    if (t < m) p[dst[t]] = p[src[t]];
}

kernel void scale_p(device float* p [[buffer(0)]], device const uint* idx [[buffer(1)]],
                    device const float* f [[buffer(2)]], constant uint& m [[buffer(3)]],
                    uint t [[thread_position_in_grid]])
{
    if (t < m) p[idx[t]] *= f[t];
}

// out[off + row] = sum over the row of a CSR matrix times x
kernel void spmv(device float* out [[buffer(0)]], device const uint* indptr [[buffer(1)]],
                 device const uint* col [[buffer(2)]], device const float* val [[buffer(3)]],
                 device const float* x [[buffer(4)]], constant uint2& ro [[buffer(5)]],
                 uint row [[thread_position_in_grid]])
{
    if (row >= ro.x) return;
    float s = 0.f;
    for (uint q = indptr[row]; q < indptr[row + 1]; q++) s += val[q] * x[col[q]];
    out[ro.y + row] = s;
}

// running DFT of every window: acc[q, i, f] += x_i * E[q, r, f]; x_i = src[idx[i]] (gather) or src[i]
struct Acc { uint m; uint nf; uint nw; uint nrec; uint r; uint gather; };
kernel void acc(device float2* a [[buffer(0)]], device const float* src [[buffer(1)]],
                device const uint* idx [[buffer(2)]], device const float2* E [[buffer(3)]],
                constant Acc& c [[buffer(4)]], uint t [[thread_position_in_grid]])
{
    uint per = c.m * c.nf;
    if (t >= per * c.nw) return;
    uint q = t / per; uint rem = t - q * per; uint i = rem / c.nf; uint f = rem - i * c.nf;
    float x = c.gather ? src[idx[i]] : src[i];
    float2 e = E[(q * c.nrec + c.r) * c.nf + f];
    a[t] += x * e;
}

// the movie's band limit: four one-pole low-pass stages on the sampled points, every step
kernel void lowpass(device float* y [[buffer(0)]], device const float* p [[buffer(1)]],
                    device const uint* idx [[buffer(2)]], constant float2& km [[buffer(3)]],
                    uint i [[thread_position_in_grid]])
{
    uint m = (uint)km.y;
    if (i >= m) return;
    float x = p[idx[i]];
    for (uint s = 0; s < 4; s++) { float ys = y[s * m + i]; ys += km.x * (x - ys); y[s * m + i] = ys; x = ys; }
}

kernel void frame(device float* out [[buffer(0)]], device const float* src [[buffer(1)]],
                  device const uint* idx [[buffer(2)]], constant uint3& c [[buffer(3)]],
                  uint i [[thread_position_in_grid]])
{
    // c = (m, offset into out, gather)
    if (i >= c.x) return;
    out[c.y + i] = c.z ? src[idx[i]] : src[i];
}
// the far field (Kirchhoff): one thread per (observation point, frequency), summing every surface patch for each
// window, compensated (Kahan) so the cancellations between patches keep their digits.
// c = (nobs, nq, nw, nf); A = p dA, B = dp/dn dA, (nf, nw, nq); out (nf, nw, nobs)
kernel void kirch(device float2* out [[buffer(0)]], device const float4* xq [[buffer(1)]],
                  device const float4* nq [[buffer(2)]], device const float2* A [[buffer(3)]],
                  device const float2* B [[buffer(4)]], device const float* kk [[buffer(5)]],
                  device const float4* ob [[buffer(6)]], constant uint4& c [[buffer(7)]],
                  uint t [[thread_position_in_grid]])
{
    uint nobs = c.x, n = c.y, nw = c.z;
    if (t >= nobs * c.w) return;
    uint o = t % nobs, f = t / nobs;
    float k = kk[f];
    float3 x = ob[o].xyz;
    float2 s[3] = {float2(0), float2(0), float2(0)}, e[3] = {float2(0), float2(0), float2(0)};
    const float q4 = 0.07957747154594767f;          // 1 / (4 pi)
    for (uint q = 0; q < n; q++) {
        float3 d = xq[q].xyz - x;
        float r = length(d);
        float cs;
        float sn = precise::sincos(k * r, cs);
        float2 ex = float2(cs, -sn);                       // exp(-j k r)
        float2 G = ex * (q4 / r);
        float cn = dot(d, nq[q].xyz) / r;
        // dG/dn = -(1 + j k r) exp(-j k r) / (4 pi r^2) cos
        float2 a = float2(1.0f, k * r);
        float2 dG = -float2(a.x * ex.x - a.y * ex.y, a.x * ex.y + a.y * ex.x) * (q4 * cn / (r * r));
        for (uint w = 0; w < nw; w++) {
            float2 P = A[(f * nw + w) * n + q], D = B[(f * nw + w) * n + q];
            float2 v = float2(dG.x * P.x - dG.y * P.y, dG.x * P.y + dG.y * P.x)
                     - float2(G.x * D.x - G.y * D.y, G.x * D.y + G.y * D.x);
            float2 y = v - e[w];
            float2 tt = s[w] + y;
            e[w] = (tt - s[w]) - y;
            s[w] = tt;
        }
    }
    for (uint w = 0; w < nw; w++) out[(f * nw + w) * nobs + o] = s[w];
}
"""

_KERNEL_NAMES = ("upd_v", "upd_p", "set_v", "set_v_ring", "set_z", "cut_p", "copy_p", "scale_p", "spmv", "acc", "lowpass", "frame", "kirch")


class _Device:
    def __init__(self):
        import Metal
        self.M = Metal
        dev = Metal.MTLCreateSystemDefaultDevice()
        if dev is None:
            raise RuntimeError("no Metal device")
        self.dev = dev
        self.name = str(dev.name())
        opts = Metal.MTLCompileOptions.alloc().init()
        try:
            opts.setMathMode_(0)                   # MTLMathModeSafe: IEEE results, like the CUDA kernels
        except AttributeError:
            opts.setFastMathEnabled_(False)
        lib, err = dev.newLibraryWithSource_options_error_(_MSL, opts, None)
        if lib is None:
            raise RuntimeError(f"Metal kernels didn't compile: {err}")
        self.pso = {}
        for nm in _KERNEL_NAMES:
            fn = lib.newFunctionWithName_(nm)
            pso, err = dev.newComputePipelineStateWithFunction_error_(fn, None)
            if pso is None:
                raise RuntimeError(f"Metal kernel {nm}: {err}")
            self.pso[nm] = pso
        self.queue = dev.newCommandQueue()

    def memory(self) -> float:
        """Bytes the GPU should use at most (Metal's recommended working set: most of the shared memory)."""
        return float(self.dev.recommendedMaxWorkingSetSize())

    def max_buffer(self) -> float:
        return float(self.dev.maxBufferLength())


def device():
    """The Metal device with the kernels compiled, or None (then the reason is in reason())."""
    global _DEV, _REASON
    if _DEV is not None or _REASON:
        return _DEV
    try:
        if platform.system() != "Darwin" or platform.machine() != "arm64":
            raise RuntimeError("not an Apple Silicon Mac")
        d = _Device()
        if not d.dev.hasUnifiedMemory():
            raise RuntimeError(f"{d.name} has no shared memory")
        _DEV = d
        log.info("FDTD on the GPU: %s (Metal)", d.name)
    except Exception as e:  # noqa: BLE001
        _REASON = f"{type(e).__name__}: {e}".splitlines()[0][:200]
        log.info("Metal GPU not available for FDTD (%s)", _REASON)
    return _DEV


def available() -> bool:
    return device() is not None


def reason() -> str:
    return _REASON


class Buf:
    """A shared Metal buffer and the NumPy array over the same memory."""

    def __init__(self, d: _Device, shape, dtype, data=None):
        dtype = np.dtype(dtype)
        count = int(np.prod(shape)) if np.ndim(shape) else int(shape)
        nbytes = max(16, count * dtype.itemsize)
        if nbytes > d.max_buffer():
            raise MemoryError(f"{nbytes / 1e9:.1f} GB is more than one GPU buffer can hold "
                              f"({d.max_buffer() / 1e9:.1f} GB): use larger cubes")
        self.mtl = d.dev.newBufferWithLength_options_(nbytes, d.M.MTLResourceStorageModeShared)
        if self.mtl is None:
            raise MemoryError(f"couldn't get {nbytes / 1e9:.2f} GB of GPU memory")
        raw = np.frombuffer(self.mtl.contents().as_buffer(nbytes), dtype=np.uint8)
        self.a = raw[:count * dtype.itemsize].view(dtype).reshape(shape)
        if data is not None:
            self.a[...] = data
        else:
            self.a[...] = 0


def _csr(d, mat):
    import scipy.sparse as sp
    m = sp.csr_matrix(mat)
    m.sort_indices()
    return (Buf(d, m.indptr.shape, np.uint32, m.indptr), Buf(d, m.indices.shape, np.uint32, m.indices),
            Buf(d, m.data.shape, np.float32, m.data), m.shape[0])


class Stepper:
    """The fields and one time step on the Apple GPU; the same interface as engine._Stepper for the run loop, plus
    the recording kernels. Every call only queues work: finish() waits for it."""

    BATCH = 24          # time steps per command buffer
    IN_FLIGHT = 3       # command buffers queued ahead of the GPU

    def __init__(self, g, dt):
        from ..constants import C0, RHO0
        from .engine import _pml_profile
        from .media import tables
        d = device()
        if d is None:
            raise RuntimeError(f"no Metal GPU ({_REASON})")
        self.d = d
        self.g = g
        nx, ny, nz = g.shape
        n = g.ncells
        if 3 * n >= 2 ** 32:
            raise MemoryError("grid too large for the GPU kernels' 32-bit indices: use larger cubes")
        self.n = n
        h = g.h
        self.kappa = np.float32(RHO0 * C0 * C0 * dt / h)
        self.beta = dt / (RHO0 * h)
        vprof, pprof = [], []
        for k, nk in enumerate(g.shape):
            af, bf = _pml_profile(nk, g.pml, h, dt, True)
            ac, bc = _pml_profile(nk, g.pml, h, dt, False)
            vprof += [af, (bf * self.beta).astype(np.float32)]
            pprof += [ac, (bc * self.kappa).astype(np.float32)]
        prof = np.concatenate(vprof + pprof).astype(np.float32)
        tA, tB, tK = tables(g, dt)
        L = len(tA)
        self._tK = tK
        self.prof = Buf(d, prof.shape, np.float32, prof)
        self.tab = Buf(d, (3 * L,), np.float32, np.concatenate([tA, tB, tK]).astype(np.float32))
        self.mat = Buf(d, (n,), np.uint8, g.mat.ravel())
        self.P = Buf(d, (n,), np.float32)
        self.PC = Buf(d, (3 * n,), np.float32)
        self.V = Buf(d, (3 * n,), np.float32)
        self.dims = np.array([nx, ny, nz, g.pml, n, L], np.uint32).tobytes() + np.float32(self.kappa).tobytes()
        self.src = None
        self.ring = None
        self.thr = None
        cut = getattr(g, "cut", None)
        self.cut = None
        if cut is not None and len(cut["idx"]):
            m = len(cut["idx"])
            nq = len(cut["face"])
            self.cut = (Buf(d, (m,), np.uint32, cut["idx"]), Buf(d, (m + 1,), np.uint32, cut["indptr"]),
                        Buf(d, (nq,), np.uint32, cut["face"]),
                        Buf(d, (nq,), np.float32, (cut["coef"] * self.kappa).astype(np.float32)),
                        np.uint32(m).tobytes(), m)
            ml = len(cut["slave"])
            self.link = (Buf(d, (ml,), np.uint32, cut["slave"]), Buf(d, (ml,), np.uint32, cut["slave_of"]),
                         ml) if ml else None
        self._keep = []                      # buffers a queued command still reads
        self._flight = []
        self._cb = None
        self._enc = None
        self._in_batch = 0

    # ---- views the CPU reads (valid after finish())
    @property
    def p(self):
        return self.P.a

    def host_p(self):
        """The pressure field as a NumPy array (waits for the queued steps)."""
        self.finish()
        return self.P.a.copy()

    def set_p(self, p):
        """Start from this pressure field (NumPy, one value per cube)."""
        from .engine import linked_p
        self.finish()
        self.P.a[...] = linked_p(self.g, p)

    # ---- command encoding
    def _encoder(self):
        if self._enc is None:
            self._cb = self.d.queue.commandBuffer()
            self._enc = self._cb.computeCommandEncoder()
        return self._enc

    def _dispatch(self, name, bufs, consts, count):
        """bufs: Buf or (Buf, byte offset) by index; consts: {index: bytes}."""
        if count <= 0:
            return
        e = self._encoder()
        pso = self.d.pso[name]
        e.setComputePipelineState_(pso)
        for i, b in enumerate(bufs):
            if b is None:
                continue
            e.setBuffer_offset_atIndex_(b.mtl, 0, i)
        for i, c in consts.items():
            e.setBytes_length_atIndex_(c, len(c), i)
        tg = min(256, int(pso.maxTotalThreadsPerThreadgroup()))
        M = self.d.M
        e.dispatchThreads_threadsPerThreadgroup_(M.MTLSizeMake(int(count), 1, 1), M.MTLSizeMake(tg, 1, 1))

    def end_step(self):
        """After a step and its recordings: send the batch to the GPU when it is full."""
        self._in_batch += 1
        if self._in_batch >= self.BATCH:
            self.flush()

    def flush(self):
        if self._enc is None:
            return
        self._enc.endEncoding()
        self._cb.commit()
        self._flight.append(self._cb)
        self._enc = self._cb = None
        self._in_batch = 0
        while len(self._flight) > self.IN_FLIGHT:
            self._wait(self._flight.pop(0))

    def _wait(self, cb):
        cb.waitUntilCompleted()
        if cb.error() is not None:
            raise RuntimeError(f"the GPU stopped: {cb.error().localizedDescription()}")

    def finish(self):
        """Wait until every queued step and recording is done (then the CPU can read the arrays)."""
        self.flush()
        while self._flight:
            self._wait(self._flight.pop(0))
        self._keep = []

    # ---- the engine._Stepper interface
    def reset(self):
        self.finish()
        for b in (self.P, self.PC, self.V):
            b.a[...] = 0

    def set_sources(self, sides, geom=None):
        self.finish()
        n = self.n
        idx = [np.concatenate([s.face[s.axis == k] for s in sides]) + k * n if sides else np.zeros(0, np.int64)
               for k in range(3)]
        w = [np.concatenate([s.wv[s.axis == k] for s in sides]) if sides else np.zeros(0) for k in range(3)]
        idx, w = np.concatenate(idx), np.concatenate(w)
        self.src = (Buf(self.d, idx.shape, np.uint32, idx), Buf(self.d, w.shape, np.float32, w), len(idx))
        self.ring = None
        if geom is not None and len(idx):
            nodes = geom.ring_nodes()
            r = np.concatenate([np.concatenate([s.rad[s.axis == k] for s in sides]) for k in range(3)])
            S = geom.ring_shapes(r, nodes).astype(np.float32)          # (m, K)
            self.ring = (Buf(self.d, S.shape, np.float32, S), S.shape[1])

    def set_throats(self, throats, driven=None):
        from ..constants import C0, RHO0
        from .engine import cut_phi
        self.finish()
        self.thr = None
        if not throats:
            return
        from .engine import cut_groups, group_cells
        phi = cut_phi(self.g)
        grp = cut_groups(self.g)
        n = self.n
        h = self.g.h
        rc = RHO0 * C0
        idx, air, w, dd = [], [], [], []
        cells = {}
        mc = self.g.mat.ravel()
        kap = self._tK
        for t, s in enumerate(throats):
            for k in range(3):
                sel = s.axis == k
                idx.append(s.face[sel] + k * n)
                air.append(s.air[sel])
                w.append(s.wv[sel] / rc)
                dd.append(np.full(int(sel.sum()), 1.0 if t == driven else 0.0))
            kc = np.where(mc[s.air] >= 2, kap[mc[s.air]], float(self.kappa))
            kc = kc / np.array([phi.get(int(a_), 1.0) for a_ in s.air])       # a cut cell's air volume
            for a_, b_ in zip(s.air, kc * s.wf / (h * h) / (2 * rc)):
                cells[int(a_)] = cells.get(int(a_), 0.0) + float(b_)
        cells = group_cells(cells, grp)
        idx, air, w, dd = (np.concatenate(x) for x in (idx, air, w, dd))
        ci = np.array(list(cells), np.int64)
        cf = 1.0 / (1.0 + np.maximum(np.array([cells[c] for c in ci]), -0.5))
        D = self.d
        self.thr = ((Buf(D, idx.shape, np.uint32, idx), Buf(D, air.shape, np.uint32, air),
                     Buf(D, w.shape, np.float32, w), Buf(D, dd.shape, np.float32, dd), len(idx)),
                    (Buf(D, ci.shape, np.uint32, ci), Buf(D, cf.shape, np.float32, cf), len(ci)))

    def step(self, u):
        dims = self.dims
        n = self.n
        self._dispatch("upd_v", [self.P, self.V, self.mat, self.prof, self.tab], {5: dims}, n)
        if self.src is not None and self.src[2]:
            i_, w_, m = self.src
            if self.ring is not None:
                S, K = self.ring
                uu = np.ascontiguousarray(np.asarray(u, np.float32).reshape(-1)[:K])
                self._dispatch("set_v_ring", [self.V, i_, w_, S], {4: uu.tobytes(),
                                                                  5: np.array([m, K], np.uint32).tobytes()}, m)
            else:
                self._dispatch("set_v", [self.V, i_, w_], {3: np.float32(u).tobytes(),
                                                           4: np.uint32(m).tobytes()}, m)
        if self.thr is not None:
            (ti, ta, tw, td, m), (ci, cf, mc) = self.thr
            uf = np.float32(u if np.ndim(u) == 0 else 0.0).tobytes()
            self._dispatch("set_z", [self.V, self.P, ti, ta, tw, td], {6: uf, 7: np.uint32(m).tobytes()}, m)
        self._dispatch("upd_p", [self.P, self.PC, self.V, self.mat, self.prof, self.tab], {6: dims}, n)
        if self.cut is not None:
            ci_, cp_, cf_, cc_, cb_, cm_ = self.cut
            self._dispatch("cut_p", [self.P, self.V, ci_, cp_, cf_, cc_], {6: cb_}, cm_)
            if self.link is not None:
                dst, src, ml = self.link
                self._dispatch("copy_p", [self.P, dst, src], {3: np.uint32(ml).tobytes()}, ml)
        if self.thr is not None:
            self._dispatch("scale_p", [self.P, ci, cf], {3: np.uint32(mc).tobytes()}, mc)

    # ---- recording
    def spmv(self, csr, x, out, row_offset):
        ip, col, val, rows = csr
        self._dispatch("spmv", [out, ip, col, val, x], {5: np.array([rows, row_offset], np.uint32).tobytes()}, rows)

    def accumulate(self, acc, src, idx, E, m, nf, nw, nrec, r):
        c = np.array([m, nf, nw, nrec, r, 1 if idx is not None else 0], np.uint32).tobytes()
        self._dispatch("acc", [acc, src, idx if idx is not None else src, E], {4: c}, m * nf * nw)

    def lowpass(self, y, idx, k, m):
        self._dispatch("lowpass", [y, self.P, idx], {3: np.array([k, m], np.float32).tobytes()}, m)

    def frame(self, out, src, idx, m, offset):
        c = np.array([m, offset, 1 if idx is not None else 0], np.uint32).tobytes()
        self._dispatch("frame", [out, src, idx if idx is not None else src], {3: c}, m)

    def buf(self, shape, dtype, data=None) -> Buf:
        return Buf(self.d, shape, dtype, data)

    def csr(self, mat):
        return _csr(self.d, mat)


def kirchhoff(xq, nq, P, D, k, obs, work=4e9):
    """The far-field sum on the GPU: P, D (nf, nw, nq) complex = p dA and dp/dn dA, k (nf) wavenumbers, obs (nobs, 3).
    Returns (nf, nw, nobs) complex. The frequencies go in chunks of about `work` patch terms per command buffer,
    so no single GPU submission runs long (macOS stops one that hogs the GPU for seconds)."""
    d = device()
    nf, nw, n = P.shape
    nobs = len(obs)
    pad = lambda a: np.concatenate([np.asarray(a, np.float32), np.zeros((len(a), 1), np.float32)], axis=1)
    bx, bn, bo = Buf(d, (n, 4), np.float32, pad(xq)), Buf(d, (n, 4), np.float32, pad(nq)), \
        Buf(d, (nobs, 4), np.float32, pad(obs))
    fc = int(max(1, min(nf, work // max(1, n * nobs * nw))))
    out = np.zeros((nf, nw, nobs), complex)
    flight = []
    M = d.M
    pso = d.pso["kirch"]
    tg = min(256, int(pso.maxTotalThreadsPerThreadgroup()))

    def drain(item):
        cb, f0, f1, bout, keep = item
        cb.waitUntilCompleted()
        if cb.error() is not None:
            raise RuntimeError(f"the GPU stopped: {cb.error().localizedDescription()}")
        out[f0:f1] = bout.a[..., 0] + 1j * bout.a[..., 1]

    for f0 in range(0, nf, fc):
        f1 = min(nf, f0 + fc)
        m = f1 - f0
        bA = Buf(d, (m, nw, n, 2), np.float32, np.stack([P[f0:f1].real, P[f0:f1].imag], -1))
        bB = Buf(d, (m, nw, n, 2), np.float32, np.stack([D[f0:f1].real, D[f0:f1].imag], -1))
        bk = Buf(d, (m,), np.float32, k[f0:f1])
        bout = Buf(d, (m, nw, nobs, 2), np.float32)
        cb = d.queue.commandBuffer()
        e = cb.computeCommandEncoder()
        e.setComputePipelineState_(pso)
        for i, b in enumerate((bout, bx, bn, bA, bB, bk, bo)):
            e.setBuffer_offset_atIndex_(b.mtl, 0, i)
        cst = np.array([nobs, n, nw, m], np.uint32).tobytes()
        e.setBytes_length_atIndex_(cst, len(cst), 7)
        e.dispatchThreads_threadsPerThreadgroup_(M.MTLSizeMake(nobs * m, 1, 1), M.MTLSizeMake(tg, 1, 1))
        e.endEncoding()
        cb.commit()
        flight.append((cb, f0, f1, bout, (bA, bB, bk)))
        if len(flight) > 2:
            drain(flight.pop(0))
    while flight:
        drain(flight.pop(0))
    return out
