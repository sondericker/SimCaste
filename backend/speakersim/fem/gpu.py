"""Optional NVIDIA GPU backend for the sparse factorisation (cuDSS through nvmath-python).

The NVIDIA libraries are an optional component of the SimCaste installer (installed into <app>/gpu; they are
free to redistribute but not open source, so they stay out of the main app folder). When present and enabled in
Settings, FEMModel factorises on the GPU; everything else (assembly, GMRES iterations, far field) stays on the CPU. Benchmark on the
para-flex sub (23k unknowns, RTX 4070 Ti): SuperLU 35 s per factorisation, cuDSS 0.34 s, same
accuracy (complex128 throughout).

    status()  -> {"available": bool, "device": str, "memory_gb": float, "reason": str}
    GpuLU(A)  -> object with .solve(b) and .free(), a drop-in for scipy's SuperLU
"""
from __future__ import annotations

import logging
import os
import sys
import threading
from pathlib import Path

import numpy as np
import scipy.sparse as sp

log = logging.getLogger("speakersim.gpu")
LOCK = threading.Lock()  # kept for callers that want to serialise their own GPU work
_GPU_POOL = None
_POOL_LOCK = threading.Lock()


def on_gpu_thread(fn, *args):
    """Run fn on SimCaste's single GPU thread and return its result (exceptions propagate).

    All nvmath/cuDSS calls go through one thread: the card is one device anyway, and nvmath keeps per-thread
    state (reading a plan's memory estimates from another thread fails), so the sweep's worker threads hand
    their GPU work to this thread instead of calling cuDSS themselves."""
    global _GPU_POOL
    if threading.current_thread().name.startswith("simcaste-gpu"):
        return fn(*args)
    with _POOL_LOCK:
        if _GPU_POOL is None:
            from concurrent.futures import ThreadPoolExecutor
            _GPU_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="simcaste-gpu")
    return _GPU_POOL.submit(fn, *args).result()
_STATUS: dict | None = None


def addon_dirs() -> list[Path]:
    """Where the optional NVIDIA GPU acceleration may be installed (frozen app: <app>/gpu; also per user)."""
    out = []
    base = Path(sys.executable).resolve().parent
    out.append(base / "gpu")
    la = os.environ.get("LOCALAPPDATA")
    if la:
        out.append(Path(la) / "SimCaste" / "gpu")
    home = Path.home() / "Library" / "Application Support" / "SimCaste" / "gpu"
    out.append(home)
    return out


def _activate_addon():
    """Make installed GPU acceleration importable: its site-packages on sys.path and NVIDIA DLL folders on
    the DLL search path. Harmless when running from a development environment that has the packages."""
    for d in addon_dirs():
        site = d / "site-packages"
        if not site.is_dir():
            continue
        if str(site) not in sys.path:
            sys.path.append(str(site))
        if hasattr(os, "add_dll_directory"):
            for bin_dir in list(site.glob("nvidia/*/bin")) + list(site.glob("nvidia/cu*/bin")):
                try:
                    os.add_dll_directory(str(bin_dir))
                except OSError:
                    pass
        _preload_dlls(site)
        log.info("NVIDIA GPU acceleration found in %s", d)
        return


# dependency order: each library only needs the ones before it
_DLL_ORDER = ["nvidia/cuda_runtime/bin/cudart64_*.dll", "nvidia/nvjitlink/bin/nvJitLink*.dll",
              "nvidia/cublas/bin/cublasLt64_*.dll", "nvidia/cublas/bin/cublas64_*.dll", "nvidia/cu12/bin/cudss64_*.dll"]


def _preload_dlls(site: Path):
    """Load the NVIDIA DLLs by full path. cuda.pathfinder (used by nvmath) looks for them in Python's
    site-packages, which a frozen app doesn't have, but it accepts libraries that are already loaded."""
    if sys.platform != "win32":
        return
    import ctypes
    for pat in _DLL_ORDER:
        for dll in sorted(site.glob(pat)):
            try:
                ctypes.WinDLL(str(dll))
            except OSError as e:
                log.debug("could not preload %s: %s", dll.name, e)


def status(refresh: bool = False) -> dict:
    """Detect the GPU libraries and a CUDA device, and prove they work with a tiny solve (cached).
    Runs on the GPU thread: nvmath sets up per-thread state when it is first imported, so it must be imported
    (and always used) on that one thread."""
    if _STATUS is not None and not refresh:
        return _STATUS
    return on_gpu_thread(_status_impl)


def _status_impl() -> dict:
    global _STATUS
    st = {"available": False, "device": "", "memory_gb": 0.0, "reason": ""}
    try:
        _activate_addon()
        import nvmath  # noqa: F401
        from nvmath.sparse.advanced import DirectSolver  # noqa: F401
    except Exception as e:  # noqa: BLE001
        st["reason"] = ("the NVIDIA GPU acceleration component is not installed" if isinstance(e, ModuleNotFoundError)
                        and str(getattr(e, "name", "")).split(".")[0] in ("nvmath", "cuda", "nvidia")
                        else f"GPU libraries failed to load: {type(e).__name__}: {e}")
        log.debug("nvmath import failed: %s", e)
        _STATUS = st
        return st
    try:
        name, mem = _device_info()
        st.update(device=name, memory_gb=mem)
        lu = GpuLU(sp.csr_matrix(np.array([[4, 1, 0], [1, 3, 1j], [0, 1j, 2]], complex)))
        x = lu.solve(np.array([1, 2, 3], complex))
        lu.free()
        if not np.all(np.isfinite(x)):
            raise RuntimeError("self-test produced non-finite values")
        st["available"] = True
    except Exception as e:  # noqa: BLE001
        st["reason"] = f"GPU not usable: {type(e).__name__}: {e}"
        log.debug("GPU self-test failed", exc_info=True)
    _STATUS = st
    return st


def _device_info():
    try:
        from cuda.bindings import runtime as rt
        err, n = rt.cudaGetDeviceCount()
        if int(err) != 0 or n < 1:
            raise RuntimeError("no CUDA device")
        err, prop = rt.cudaGetDeviceProperties(0)
        name = prop.name.decode() if isinstance(prop.name, bytes) else str(prop.name)
        return name.strip("\x00 "), round(prop.totalGlobalMem / 2 ** 30, 1)
    except ImportError:
        return "NVIDIA GPU", 0.0


def _quiet_options():
    from nvmath.sparse.advanced import DirectSolverOptions
    q = logging.getLogger("speakersim.gpu.nvmath")
    q.setLevel(logging.ERROR)  # nvmath warns about its optional CPU threading layer on every solver
    return DirectSolverOptions(logger=q)


class GpuMemoryError(MemoryError):
    """The factorisation does not fit on this computer (graphics card + RAM). Carries a plain-language message."""


def host_need_normal(peak_dev_gb: float) -> float:
    """RAM (GB) cuDSS 0.8 uses while factorising entirely on the card: about one copy of the factor (measured on an
    RTX 4070 Ti, 2026-12-06; its own plan estimate says ~50 MB)."""
    return 1.1 * peak_dev_gb + 0.5


def host_need_hybrid(hybrid_max_gb: float, limit_gb: float) -> float:
    """RAM (GB) cuDSS 0.8 uses in hybrid memory mode: about 1.8x the whole factor plus the card share again,
    not just the overflow (measured 2026-12-06: 11.4 GB for a 4.5 GB factor at a 2.45 GB card share, 21.7 / 26.3 GB
    for a 9.5 GB factor at 4.5 / 9.0 GB). When that much RAM can't be had, cuDSS crashes the process instead of
    reporting an error, so the budget includes a margin."""
    return 2.0 * hybrid_max_gb + 1.1 * limit_gb + 0.5


def too_big_message(need_gb: float, gpu_gb: float, ram_free_gb: float, hybrid: bool = False) -> str:
    how = (" (it doesn't fit on the card, and solving partly from RAM needs about that much RAM)" if hybrid else
           " of RAM next to the graphics card")
    return (f"This simulation is too big for this computer: the 3D FEM solver needs about {need_gb:.0f} GB{how}, "
            f"and this PC has {gpu_gb:.0f} GB on the graphics card and {ram_free_gb:.0f} GB of free RAM. "
            "Lower the 3D FEM limit on the Simulate page (the chosen solver covers the higher frequencies) "
            "or choose a coarser 3D FEM mesh, then run it again. Closing other apps frees RAM too.")


class GpuLU:
    """Sparse LU on the GPU (cuDSS, complex128). Same .solve(b) as scipy's SuperLU.

    Memory: cuDSS's plan step reports what the factorisation will need before anything big is allocated.
    If it fits the card's free memory it runs normally; if not, cuDSS's hybrid memory mode keeps part of it in RAM
    (still computed on the card). Both modes need much more RAM than cuDSS's own estimate (host_need_normal,
    host_need_hybrid), and cuDSS crashes the process (Windows 0xC0000005) when it can't get it, so when the free RAM
    can't hold that, GpuMemoryError is raised with a plain-language message instead."""

    DEVICE_SHARE = 0.85   # of the card's free memory
    RAM_SHARE = 0.80      # of the free RAM
    HYBRID_MIN_MARGIN = 1.1   # the card share never goes below this times cuDSS's hybrid minimum

    def __init__(self, A):
        self._A = sp.csr_matrix(A, dtype=np.complex128)
        self._A.sort_indices()
        self._solver = None
        self.hybrid = False
        self.need_gb = 0.0
        on_gpu_thread(self._build)

    def _build(self):
        """Plan, choose normal or hybrid memory, factorise. Runs on the GPU thread."""
        from nvmath.sparse.advanced import DirectSolver, ExecutionCUDA, HybridMemoryModeOptions
        from .. import sysinfo
        b0 = np.zeros(self._A.shape[0], dtype=np.complex128)
        solver = DirectSolver(self._A, b0, options=_quiet_options(), execution=ExecutionCUDA())
        try:
            solver.plan()
            me = solver.plan_info.memory_estimates
            peak_dev = float(np.asarray(me["peak_device_memory"]).ravel()[0]) / 2 ** 30
            total = float(np.asarray(me["hybrid_max_device_memory"]).ravel()[0]) / 2 ** 30
            min_dev = float(np.asarray(me["hybrid_min_device_memory"]).ravel()[0]) / 2 ** 30
            dev_total, dev_free = sysinfo.gpu_gb()
            _, ram_free = sysinfo.ram_gb()
            self.need_gb = max(peak_dev, total)
            ram_ok = ram_free * self.RAM_SHARE if ram_free else float("inf")
            if dev_free and peak_dev > self.DEVICE_SHARE * dev_free:
                limit = self.DEVICE_SHARE * dev_free
                floor = self.HYBRID_MIN_MARGIN * min_dev
                # cuDSS's hybrid mode keeps far more than the overflow in RAM (host_need_hybrid); a smaller card share
                # lowers that, so step it down before giving up. An allocation cuDSS can't get crashes the process.
                while limit > floor and host_need_hybrid(total, limit) > ram_ok:
                    limit = max(floor, limit * 0.85)
                if min_dev > self.DEVICE_SHARE * dev_free or host_need_hybrid(total, limit) > ram_ok:
                    raise GpuMemoryError(too_big_message(host_need_hybrid(total, max(floor, min_dev)), dev_total,
                                                         ram_free, hybrid=True))
                solver.free()
                solver = None
                log.info("factorisation needs %.1f GB: using %.1f GB of the card and about %.0f GB of RAM "
                         "(hybrid mode)", self.need_gb, limit, host_need_hybrid(total, limit))
                hm = HybridMemoryModeOptions(hybrid_memory_mode=True, hybrid_device_memory_limit=int(limit * 2 ** 30),
                                             register_cuda_memory=False)  # don't pin tens of GB of RAM
                solver = DirectSolver(self._A, b0, options=_quiet_options(),
                                      execution=ExecutionCUDA(hybrid_memory_mode_options=hm))
                solver.plan()
                self.hybrid = True
            elif host_need_normal(peak_dev) > ram_ok:
                raise GpuMemoryError(too_big_message(host_need_normal(peak_dev), dev_total, ram_free))
            solver.factorize()
        except BaseException:
            if solver is not None:   # never leave a half-built cuDSS solver behind (native crash on cleanup)
                try:
                    solver.free()
                except Exception:  # noqa: BLE001
                    pass
            raise
        self._solver = solver

    def solve(self, b):
        b = np.ascontiguousarray(b, dtype=np.complex128)

        def run():
            self._solver.reset_operands(b=b)
            return np.array(self._solver.solve(), dtype=np.complex128)
        return on_gpu_thread(run)

    def free(self):
        s, self._solver = getattr(self, "_solver", None), None
        if s is not None:
            def run():
                try:
                    s.free()
                except Exception:  # noqa: BLE001
                    pass
            try:
                on_gpu_thread(run)
            except Exception:  # noqa: BLE001 - interpreter shutting down
                pass

    def __del__(self):
        self.free()
