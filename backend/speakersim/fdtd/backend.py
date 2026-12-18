"""GPU for the FDTD solver: CuPy on an NVIDIA GPU, else Metal on an Apple Silicon Mac (fdtd/metal.py), else none
(the compiled CPU kernels, fdtd/cpu.py)."""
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
    import sys
    if sys.platform == "darwin":
        _REASON = "no NVIDIA GPU on a Mac"
        return None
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
        import warnings
        with warnings.catch_warnings():     # "CUDA path could not be detected": harmless (the wheels' DLLs are
            warnings.filterwarnings("ignore", message="CUDA path could not be detected")   # found above); it
            import cupy as cp               # landed in the middle of the progress lines
        cp.cuda.runtime.getDeviceCount()
        cp.RawKernel('extern "C" __global__ void t(float* a){a[0]=1.f;}', "t").compile()
        _CP = cp
        log.info("FDTD on the GPU: %s", cp.cuda.runtime.getDeviceProperties(0)["name"].decode())
    except Exception as e:  # noqa: BLE001
        _REASON = f"{type(e).__name__}: {e}".splitlines()[0][:200]
        log.info("FDTD GPU not available (%s); using the CPU", _REASON)
    return _CP


def _metal():
    import sys
    if sys.platform != "darwin":
        return None
    from . import metal
    return metal if metal.available() else None


def kind() -> str:
    """"cuda", "metal" or "" (no usable GPU)."""
    if cupy() is not None:
        return "cuda"
    return "metal" if _metal() is not None else ""


def name() -> str:
    """The GPU's name for messages and reports ("" without one)."""
    k = kind()
    if k == "cuda":
        return _CP.cuda.runtime.getDeviceProperties(0)["name"].decode()
    if k == "metal":
        return _metal().device().name
    return ""


def free_memory_gb() -> float:
    """Memory the transient solver may still take on the GPU (GB); 0 without one. Apple Silicon shares the computer's
    memory: Metal's recommended working set less what is already allocated on it."""
    k = kind()
    if k == "cuda":
        return _CP.cuda.runtime.memGetInfo()[0] / 1e9
    if k == "metal":
        d = _metal().device().dev
        return max(0.0, float(d.recommendedMaxWorkingSetSize()) - float(d.currentAllocatedSize())) / 1e9
    return 0.0


def reason() -> str:
    """Why there is no usable GPU."""
    import sys
    if sys.platform == "darwin":
        from . import metal
        return metal.reason()
    return _REASON


def available() -> bool:
    return kind() != ""
