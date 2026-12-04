"""Array backend for the FDTD solver: CuPy on an NVIDIA GPU when available, else NumPy."""
from __future__ import annotations

import glob
import logging
import os
import site

log = logging.getLogger("speakersim.fdtd")
_CP = None
_REASON = ""


def _nvidia_dirs():
    """Folders holding NVIDIA's DLLs: the installed GPU add-on, else the development environment's pip wheels."""
    out = []
    try:
        from ..fem.gpu import addon_dirs
        for d in addon_dirs():
            out += glob.glob(os.path.join(str(d), "site-packages", "nvidia", "*", "bin"))
    except Exception:  # noqa: BLE001
        pass
    for sp in site.getsitepackages() + [site.getusersitepackages()]:
        out += glob.glob(os.path.join(sp, "nvidia", "*", "bin"))
    return out


def cupy():
    """The CuPy module ready to compile kernels, or None (then the reason is in reason())."""
    global _CP, _REASON
    if _CP is not None or _REASON:
        return _CP
    try:
        from ..fem.gpu import _activate_addon
        _activate_addon()
    except Exception:  # noqa: BLE001
        pass
    for d in _nvidia_dirs():
        try:
            os.add_dll_directory(d)
        except (OSError, AttributeError):
            pass
        if d not in os.environ.get("PATH", ""):
            os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")   # NVRTC loads its builtins by PATH
    try:
        import cupy as cp
        cp.cuda.runtime.getDeviceCount()
        cp.RawKernel('extern "C" __global__ void t(float* a){a[0]=1.f;}', "t").compile()
        _CP = cp
        log.info("FDTD on the GPU: %s", cp.cuda.runtime.getDeviceProperties(0)["name"].decode())
    except Exception as e:  # noqa: BLE001
        _REASON = f"{type(e).__name__}: {e}".splitlines()[0][:200]
        log.info("FDTD GPU not available (%s); using the CPU", _REASON)
    return _CP


def reason() -> str:
    return _REASON


def available() -> bool:
    return cupy() is not None
