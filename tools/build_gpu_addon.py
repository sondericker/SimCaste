"""Assemble SimCaste's optional NVIDIA GPU acceleration (cuDSS solver) next to the frozen app.

    python tools/build_gpu_addon.py            -> dist/SimCaste/gpu/site-packages
    (tools/build_windows.ps1 runs it after PyInstaller; the installer offers it as the optional
     "NVIDIA GPU acceleration" component, ticked by default)

NVIDIA's CUDA, cuBLAS and cuDSS libraries are free to redistribute but not open source; the user approved
bundling them as an optional installer component (decision 2026-12-01, see CLAUDE.md). SimCaste finds them at
run time (speakersim/fem/gpu.py: addon_dirs, _activate_addon) and uses the GPU when enabled in Settings.

The transient (FDTD) solver adds CuPy (MIT, with fastrlock) and NVIDIA's NVRTC and cuSPARSE.

Only what the sparse direct solver needs is copied (about 0.9 GB instead of the 3 GB the pip extras pull in).
Needs: pip install -r requirements-gpu.txt in the venv.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "SimCaste" / "gpu" / "site-packages"

# whole packages (Python code + their own DLLs)
PACKAGES = ["nvmath", "cuda", "cuda_bindings.libs", "cuda_core.libs",
            "cupy", "cupy_backends", "cupyx", "fastrlock"]                  # CuPy (MIT): the transient solver  # *.libs: private DLLs delvewheel loads at import
# NVIDIA library wheels: (folder under site-packages/nvidia, DLL name patterns to keep)
NVIDIA = {
    "cu12": ["cudss64_*.dll", "cudss_mtlayer_vcomp*.dll"],          # cuDSS (+ its optional OpenMP threading layer)
    "cublas": ["cublas64_*.dll", "cublasLt64_*.dll"],               # cuDSS depends on cuBLAS / cuBLASLt
    "cuda_runtime": ["cudart64_*.dll"],
    "nvjitlink": ["nvJitLink*.dll"],
    "cuda_nvrtc": ["nvrtc64_*.dll", "nvrtc-builtins64_*.dll"],     # CuPy compiles the FDTD kernels at run time
    "cusparse": ["cusparse64_*.dll"],                              # sparse recording operators (cupyx)
}
DIST_INFO = ["nvmath_python", "cuda_bindings", "cuda_core", "cuda_pathfinder", "nvidia_cudss_cu12", "nvidia_cublas_cu12",
             "nvidia_cuda_runtime_cu12", "nvidia_nvjitlink_cu12", "cupy_cuda12x", "fastrlock",
             "nvidia_cuda_nvrtc_cu12", "nvidia_cusparse_cu12"]
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pxd", "*.pyx", "include", "*.h", "*.lib", "tests")
# CuPy compiles the transient solver's kernels at run time with NVRTC and needs its own headers (cupy/_core/include)
SKIP_CUPY = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pxd", "*.pyx", "*.lib", "tests")


def main():
    import nvmath
    site = Path(nvmath.__file__).resolve().parents[1]
    if not (ROOT / "dist" / "SimCaste").exists():
        sys.exit("build the app first (dist/SimCaste missing)")
    if OUT.parent.exists():
        shutil.rmtree(OUT.parent)
    OUT.mkdir(parents=True)
    for pkg in PACKAGES:
        shutil.copytree(site / pkg, OUT / pkg, ignore=SKIP_CUPY if pkg.startswith("cupy") else SKIP)
    (OUT / "nvidia").mkdir()
    if (site / "nvidia" / "__init__.py").exists():
        shutil.copy2(site / "nvidia" / "__init__.py", OUT / "nvidia" / "__init__.py")
    for folder, patterns in NVIDIA.items():
        src = site / "nvidia" / folder
        if not src.exists():
            sys.exit(f"missing nvidia/{folder}: pip install -r requirements-gpu.txt first")
        dst = OUT / "nvidia" / folder
        for f in src.rglob("*.py"):  # package markers
            (dst / f.relative_to(src)).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst / f.relative_to(src))
        n = 0
        for pat in patterns:
            for dll in src.rglob(pat):
                (dst / dll.relative_to(src)).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dll, dst / dll.relative_to(src))
                n += 1
        if n == 0:
            sys.exit(f"no {patterns} found in nvidia/{folder}")
    # CuPy compiles with NVRTC against the CUDA runtime headers of the nvidia-cuda-runtime wheel (4.5 MB); without
    # them it looks for an installed CUDA toolkit, which users don't have
    shutil.copytree(site / "nvidia" / "cuda_runtime" / "include", OUT / "nvidia" / "cuda_runtime" / "include")
    for name in DIST_INFO:
        for d in site.glob(f"{name}-*.dist-info"):
            shutil.copytree(d, OUT / d.name)
    lic = OUT.parent / "NVIDIA-LICENSES.txt"
    lic.write_text("SimCaste's GPU acceleration contains NVIDIA CUDA runtime, cuBLAS, cuBLASLt, nvJitLink, cuDSS, NVRTC "
                   "and cuSPARSE libraries, redistributed under the NVIDIA Software License Agreement and CUDA EULA "
                   "(https://docs.nvidia.com/cuda/eula/), nvmath-python and cuda-python (Apache-2.0 / NVIDIA "
                   "Software License), and CuPy with fastrlock (MIT). The license files of each package are in "
                   "site-packages/*.dist-info.\n",
                   encoding="utf-8")
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 2 ** 20
    print(f"GPU acceleration assembled in {OUT.parent} ({size:.0f} MB)")


if __name__ == "__main__":
    main()
