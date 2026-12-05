"""The advanced engine suite: resonance continuation, dispersion correction, porous cubes, compiled CPU kernels,
displaced-air lining correction, smart seam, the Instant preset and the simulation-plan explorer."""
import numpy as np
import pytest

from speakersim.constants import C0, RHO0


# ------------------------------------------------------------------ resonance continuation
def test_continuation_is_exact_for_one_resonance_on_a_background():
    from speakersim.fdtd.engine import continue_to_axis
    w = 2 * np.pi * np.linspace(100, 1000, 50)
    pole = -2 * np.pi * 8 + 1j * 2 * np.pi * 400             # Q ~ 25 at 400 Hz
    H = lambda s: 3.0 / (s - pole) + 3.0 / (s - np.conj(pole)) + 0.02   # noqa: E731
    sig = 60.0 * np.array([1.0, 1.5, 2.0])                    # the windows smear it badly (sigma >> 2 pi 8)
    ys = np.array([H(a + 1j * w) for a in sig])
    val, ok = continue_to_axis(ys, sig)
    exact = H(1j * w)
    near = np.abs(w / 2 / np.pi - 400) < 60                   # one pole dominates near the resonance
    assert ok[near].all()
    assert np.max(np.abs(val[near] - exact[near]) / np.abs(exact[near])) < 0.02
    assert np.max(np.abs(ys[0][near] - exact[near]) / np.abs(exact[near])) > 0.2   # window 1 alone is well off


def test_continuation_falls_back_where_the_fit_is_unphysical():
    from speakersim.fdtd.engine import continue_to_axis
    sig = np.array([10.0, 15.0, 20.0])
    ys = np.array([1.0, 2.0, 0.5])[:, None] * np.ones((3, 4))   # no single-pole shape
    val, ok = continue_to_axis(ys.astype(complex), sig)
    assert np.allclose(val[~ok], ys[0][~ok])


# ------------------------------------------------------------------ dispersion correction
def test_warped_frequency_tracks_the_grid_dispersion():
    from speakersim.fdtd.engine import warped_omega
    h = 0.002
    dt = 0.98 / np.sqrt(3) * h / C0
    w = 2 * np.pi * np.array([100.0, 18000.0])
    W = warped_omega(w, h, dt)
    assert abs(W[0] / w[0] - 1) < 1e-5                        # nothing to correct in the bass
    assert 0.0005 < 1 - W[1] / w[1] < 0.02                     # waves run slow on the cubes at the top


# ------------------------------------------------------------------ porous cubes
def test_porous_fit_is_stable_and_follows_the_material():
    from speakersim.fdtd.media import fit_medium
    from speakersim.materials.porous import BUILTIN_FOAMS
    for m in BUILTIN_FOAMS:
        md = fit_medium(m, 300.0, 18000.0)
        assert md["rho"] >= RHO0 and md["sigma"] >= 0
        assert md["K"] <= md["rho"] * C0 * C0 * (1 + 1e-9)      # local sound speed <= c0 keeps the scheme stable
        f = np.geomspace(300, 1500, 8)
        rho, _ = m.rho_k(f)
        model = md["rho"] + md["sigma"] / (1j * 2 * np.pi * f)
        assert np.median(np.abs(model - rho) / np.abs(rho)) < 0.35


def test_porous_update_tables():
    from types import SimpleNamespace
    from speakersim.fdtd.media import tables
    g = SimpleNamespace(h=0.004, media=[{"rho": 1.5, "sigma": 8000.0, "K": 1.0e5}])
    dt = 0.98 / np.sqrt(3) * g.h / C0
    A, Bv, Kc = tables(g, dt)
    assert len(A) == 3 and 0 < A[2] < 1                          # flow resistance damps the velocity
    assert Bv[2] < Bv[0] and Kc[2] < Kc[0]


# ------------------------------------------------------------------ compiled CPU kernels
def _small_grid():
    from test_fdtd import _sealed_doc
    from speakersim.fdtd.grid import build_grid
    from speakersim.project.pipeline import resolve_drivers
    doc = _sealed_doc()
    pls, _ = resolve_drivers(doc.project)
    return build_grid(doc, pls, 0.008)


def test_compiled_cpu_kernels_match_numpy_including_porous_cubes():
    from speakersim.fdtd import cpu
    if not cpu.available():
        pytest.skip("numba not available")
    from speakersim.fdtd.engine import _Stepper
    g = _small_grid()
    # a porous block inside the box
    inner = np.argwhere(~g.solid)
    c = inner[len(inner) // 2]
    blk = g.mat.reshape(g.shape)
    sl = tuple(slice(max(k - 3, 0), k + 3) for k in c)
    blk[sl] = np.where(blk[sl] == 1, 1, 2)
    g.media.append({"name": "test", "rho": 1.6, "sigma": 9000.0, "K": 1.1e5})
    dt = 0.98 / np.sqrt(3) * g.h / C0
    a, b = _Stepper(g, dt, False), _Stepper(g, dt, False, compiled=False)
    assert a.ck is not None and b.ck is None
    sides = [g.cones[0]["front"], g.cones[0]["back"]]
    a.set_sources(sides)
    b.set_sources(sides)
    for n in range(60):
        u = np.sin(n * 0.2)
        a.step(u)
        b.step(u)
    assert np.abs(b.p).max() > 0
    assert np.allclose(a.p, b.p, atol=1e-5 * np.abs(b.p).max())


# ------------------------------------------------------------------ displaced-air lining correction
def test_lining_correction_removes_the_displaced_air_exactly():
    """A 'lining' made of air must change nothing: its admittance cancels the displaced air layer."""
    from speakersim.materials import damping as dmp

    class Air:
        name = "air"

        def rho_k(self, f):
            f = np.asarray(f, float)
            return np.full(f.shape, RHO0, complex), np.full(f.shape, RHO0 * C0 * C0, complex)

    f = np.geomspace(20, 2000, 30)
    y = dmp.wall_admittance(Air(), 0.025, f)
    assert np.max(np.abs(y)) * RHO0 * C0 < 1e-9
    # a real lining still absorbs: positive real admittance (energy into the wall)
    from speakersim.materials.porous import BUILTIN_FOAMS
    y = dmp.wall_admittance(BUILTIN_FOAMS[0], 0.025, f)
    assert np.all(y.real > 0)


# ------------------------------------------------------------------ smart seam
def test_smart_seam_finds_where_the_engines_agree():
    from types import SimpleNamespace
    from speakersim.project import engines as E
    f = np.geomspace(150, 600, 25)
    cut = float(f[-6])
    fem_H = np.ones((len(f), 1, 1), complex)
    an_H = fem_H.copy()
    err = 1 + 0.3 * np.abs(np.log(f / f[8]))           # the transient result is best near f[8]
    an_H[:, 0, 0] = err
    Za = np.ones((len(f), 1, 1), complex)
    sweep = SimpleNamespace(freqs=f, H=fem_H, Za=Za)
    seam, info = E.smart_seam(sweep, f, an_H, Za.copy(), cut, [0])
    assert cut / E.SEAM_RANGE <= seam <= cut
    assert abs(np.log(seam / f[8])) < np.log(1.25) or seam == pytest.approx(min(f[f >= cut / E.SEAM_RANGE]))
    assert info["seam_db"] <= info["overlap_db"] + 1e-9


# ------------------------------------------------------------------ Instant preset and plans
def _example(name):
    from pathlib import Path
    from speakersim.project.io import ProjectDocument
    root = Path(__file__).resolve().parents[2] / "app" / "speakersim_app" / "examples"
    return ProjectDocument.open(root / name / f"{name}.ssim")


def test_instant_preset_runs_without_a_3d_sweep():
    import time
    from speakersim.fem.simulation import SweepResult
    from speakersim.project import pipeline
    doc = _example("ported_12")
    doc.project.sweep.engines = {"preset": "instant"}
    t = time.time()
    rec = pipeline.run(doc, name="instant")
    assert time.time() - t < 60
    res = SweepResult.load(doc.results_dir(rec.id))
    assert len(res.freqs) > 20 and np.all(np.isfinite(np.abs(res.H)))


def test_plans_rank_practical_and_respect_the_budget():
    from speakersim.drivers import DriverLibrary
    from speakersim.project import simplan as SP
    doc = _example("ported_12")
    mach = {"os": "Darwin", "mac": True, "gpu": False, "gpu_name": "", "gpu_mem_gb": 0.0, "gpu_reason": "no GPU",
            "cpu_threads": 8, "cpu_compiled": True, "ram_gb": 16.0, "fdtd_rate": 0.5e9}
    plans = SP.candidates(doc.project, DriverLibrary(), mach=mach)
    assert plans and all(0 <= p.score <= 100 and p.seconds > 0 for p in plans)
    presets = {p.preset for p in plans}
    assert {"instant", "fast", "fdtd"} <= presets
    front = SP.pareto(plans)
    assert front and all(p.practical for p in front)
    quick = SP.recommend(plans, 30.0)
    slow = SP.recommend(plans, 3 * 3600.0)
    assert quick is not None and slow is not None and slow.score >= quick.score
    # on a Mac without NVIDIA the transient plans run on the CPU and say so
    assert all(p.where == "CPU" for p in plans if p.preset == "fdtd")
    SP.apply(doc.project, slow)
    assert doc.project.sweep.engines["preset"] == slow.preset
