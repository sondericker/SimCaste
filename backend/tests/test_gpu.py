"""Optional NVIDIA GPU backend: CPU fallback always works; GPU results equal CPU results when a GPU is present."""
import numpy as np
import pytest
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from speakersim.fem import gpu


def test_status_reports_without_crashing():
    st = gpu.status()
    assert set(st) >= {"available", "device", "memory_gb", "reason"}
    assert st["available"] or st["reason"]


needs_gpu = pytest.mark.skipif(not gpu.status()["available"], reason="no GPU add-on / NVIDIA GPU here")


@needs_gpu
def test_gpu_lu_matches_superlu():
    rng = np.random.default_rng(1)
    n = 400
    A = sp.random(n, n, density=0.01, random_state=2, format="csr") + sp.random(n, n, density=0.01, random_state=3) * 1j
    A = (A + A.T + sp.eye(n) * 8.0).tocsc().astype(complex)
    b = rng.standard_normal(n) + 1j * rng.standard_normal(n)
    x_cpu = spla.splu(A).solve(b)
    lu = gpu.GpuLU(A)
    x_gpu = lu.solve(b)
    lu.free()
    assert np.linalg.norm(x_gpu - x_cpu) / np.linalg.norm(x_cpu) < 1e-10


@needs_gpu
def test_model_factor_falls_back_to_cpu(monkeypatch):
    """A failing GPU factorisation (e.g. out of memory) finishes on the CPU instead of failing the run."""
    from speakersim.fem.solver import FEMModel

    class Boom:
        def __init__(self, *a, **k):
            raise MemoryError("out of GPU memory")
    monkeypatch.setattr(gpu, "GpuLU", Boom)
    m = FEMModel.__new__(FEMModel)
    m.backend = "gpu"
    A = (sp.eye(5) * 2.0).tocsc().astype(complex)
    m.system = lambda f: A
    m.ndofs = 5
    lu = m.factor(50.0)
    assert m.backend == "cpu" and np.allclose(lu.solve(np.ones(5)), 0.5)


@needs_gpu
def test_too_big_stops_cleanly(monkeypatch):
    """When neither the card nor card + RAM can hold the factorisation: a clear GpuMemoryError, no crash,
    and FEMModel.factor does NOT fall back to the CPU (which would need even more memory)."""
    from speakersim import sysinfo
    from speakersim.fem.solver import FEMModel
    monkeypatch.setattr(sysinfo, "gpu_gb", lambda: (12.0, 1e-6))
    monkeypatch.setattr(sysinfo, "ram_gb", lambda: (32.0, 1e-6))
    n = 300
    A = (sp.random(n, n, density=0.02, random_state=4) + sp.eye(n) * 6.0).tocsc().astype(complex)
    with pytest.raises(gpu.GpuMemoryError, match="too big for this computer"):
        gpu.GpuLU(A)
    m = FEMModel.__new__(FEMModel)
    m.backend = "gpu"
    m.system = lambda f: A
    m.ndofs = n
    with pytest.raises(gpu.GpuMemoryError):
        m.factor(50.0)
    assert m.backend == "gpu"
