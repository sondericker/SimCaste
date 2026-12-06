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


@needs_gpu
def test_ram_budget_stops_before_cudss_can_crash(monkeypatch):
    """cuDSS keeps about one copy of the factor in RAM (far more than its own estimate) and crashes the process when
    it can't get it: with little free RAM GpuLU stops with the plain message even though the card has room."""
    from speakersim import sysinfo
    monkeypatch.setattr(sysinfo, "gpu_gb", lambda: (12.0, 12.0))
    monkeypatch.setattr(sysinfo, "ram_gb", lambda: (32.0, 0.1))
    n = 300
    A = (sp.random(n, n, density=0.02, random_state=4) + sp.eye(n) * 6.0).tocsc().astype(complex)
    with pytest.raises(gpu.GpuMemoryError, match="too big for this computer"):
        gpu.GpuLU(A)


@needs_gpu
def test_hybrid_lowers_the_card_share_to_fit_the_ram(monkeypatch):
    """Hybrid mode's RAM use grows with the card share (host_need_hybrid): when the first share doesn't fit the free
    RAM, a smaller one is used instead of crashing; the result is still right."""
    from nvmath.sparse.advanced import DirectSolver, ExecutionCUDA
    from speakersim import sysinfo
    n = 400
    A = (sp.random(n, n, density=0.02, random_state=5) + sp.eye(n) * 6.0).tocsr().astype(complex)
    A.sort_indices()

    def estimates():   # nvmath runs on the app's GPU thread
        s = DirectSolver(A, np.zeros(n, complex), execution=ExecutionCUDA())
        s.plan()
        me = s.plan_info.memory_estimates
        out = {k: float(np.asarray(me[k]).ravel()[0]) / 2 ** 30 for k in me.dtype.names}
        s.free()
        return out
    g = gpu.on_gpu_thread(estimates)
    free = g["peak_device_memory"] / 0.85 * 0.99            # just too small for the normal mode
    first = gpu.GpuLU.DEVICE_SHARE * free
    floor = gpu.GpuLU.HYBRID_MIN_MARGIN * g["hybrid_min_device_memory"]
    assert first > floor
    used = []
    real = gpu.host_need_hybrid

    def need(total, limit):
        used.append(limit)
        return real(total, limit)
    ram = (real(g["hybrid_max_device_memory"], 0.5 * (first + floor))) / gpu.GpuLU.RAM_SHARE
    monkeypatch.setattr(gpu, "host_need_hybrid", need)
    monkeypatch.setattr(sysinfo, "gpu_gb", lambda: (12.0, free))
    monkeypatch.setattr(sysinfo, "ram_gb", lambda: (32.0, ram))
    lu = gpu.GpuLU(A)
    try:
        assert lu.hybrid and min(used) < first
        b = np.arange(n, dtype=complex)
        assert np.linalg.norm(A @ lu.solve(b) - b) < 1e-9 * np.linalg.norm(b)
    finally:
        lu.free()
