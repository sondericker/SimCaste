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
LOCK = threading.Lock()  # one GPU: factorisations and solves from the sweep threads take turns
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
    """Detect the GPU libraries and a CUDA device, and prove they work with a tiny solve (cached)."""
    global _STATUS
    if _STATUS is not None and not refresh:
        return _STATUS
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


class GpuLU:
    """Sparse LU on the GPU (cuDSS, complex128). Same .solve(b) as scipy's SuperLU."""

    def __init__(self, A):
        from nvmath.sparse.advanced import DirectSolver
        self._A = sp.csr_matrix(A, dtype=np.complex128)
        self._A.sort_indices()
        b0 = np.zeros(self._A.shape[0], dtype=np.complex128)
        with LOCK:
            self._solver = DirectSolver(self._A, b0, options=_quiet_options())
            self._solver.plan()
            self._solver.factorize()

    def solve(self, b):
        b = np.ascontiguousarray(b, dtype=np.complex128)
        with LOCK:
            self._solver.reset_operands(b=b)
            return np.array(self._solver.solve(), dtype=np.complex128)

    def free(self):
        s, self._solver = getattr(self, "_solver", None), None
        if s is not None:
            with LOCK:
                try:
                    s.free()
                except Exception:  # noqa: BLE001
                    pass

    def __del__(self):
        self.free()
