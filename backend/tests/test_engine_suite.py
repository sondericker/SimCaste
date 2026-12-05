"""The advanced engine suite: resonance continuation, dispersion correction, porous cubes, compiled CPU kernels,
displaced-air lining correction, smart seam and the Instant preset."""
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


def test_continuation_stops_at_the_wall_loss():
    """A lossless box resonance (pole on the axis, as on the grid of cubes) continued to s0 = the walls' loss rate
    gives the resonance with exactly that damping, not the lossless spike."""
    from speakersim.fdtd.engine import continue_to_axis, wall_loss_rate
    w = 2 * np.pi * np.linspace(600, 800, 41)
    w0 = 2 * np.pi * 693
    H = lambda s: 3.0 / (s - 1j * w0) + 3.0 / (s + 1j * w0) + 0.02   # noqa: E731  (lossless)
    sig = 67.0 * np.array([1.0, 1.5, 2.0])
    ys = np.array([H(a + 1j * w) for a in sig])
    s0 = wall_loss_rate(w, 0.0144, 0.375)                    # 16 L box, 0.375 m2 of wall
    q = w0 / (2 * np.interp(w0, w, s0))
    assert 550 < q < 720                                     # the 3D eigenmode solver finds Q 634 for this box
    val, ok = continue_to_axis(ys, sig, s0)
    exact = H(s0 + 1j * w)
    near = np.abs(w - w0) < 2 * np.pi * 60
    assert ok[near].all()
    assert np.max(np.abs(val[near] - exact[near]) / np.abs(exact[near])) < 0.02


def test_outputs_share_the_cone_loads_resonance():
    """A far-field transfer where the box resonance is a small ripple on the direct sound: fitted on its own the
    pole lands elsewhere; with the pole from the cone load the transfer is right, so cone velocity x transfer does
    not spike where the two would disagree."""
    from speakersim.fdtd.engine import continue_to_axis, continue_with_pole
    w = 2 * np.pi * np.linspace(670, 730, 121)
    p0 = -3.5 + 1j * 2 * np.pi * 693
    za = lambda s: 40.0 / (s - p0) + 40.0 / (s - np.conj(p0)) + 1.0 + 40j   # noqa: E731  (resonance dominates)
    tau = 0.8e-3                                                             # direct sound with a little delay
    hf = lambda s: 5.0 * np.exp(-s * tau) + 2.0 / (s - p0) + 2.0 / (s - np.conj(p0))   # noqa: E731
    sig = 67.0 * np.array([1.0, 1.5, 2.0])
    _v, ok, C = continue_to_axis(np.array([za(a + 1j * w) for a in sig]), sig, pole=True)
    hs = np.array([hf(a + 1j * w) for a in sig])
    shared, ok2 = continue_with_pole(hs, sig, C, ok)
    exact = hf(1j * w)
    near = np.abs(w / 2 / np.pi - 693) < 25
    assert ok2[near].all()
    err = np.abs(shared - exact) / np.abs(exact)
    assert err[near].max() < 0.1 and err[near & (np.abs(w / 2 / np.pi - 693) > 3)].max() < 0.02


def test_interior_volume_and_wall_area_of_a_voxel_box():
    from speakersim.fdtd.grid import Grid, interior
    solid = np.zeros((12, 14, 16), bool)
    solid[1:11, 1:13, 1:15] = True
    solid[2:10, 2:12, 2:14] = False                          # 8 x 10 x 12 cubes of air inside, walls 1 cube thick
    g = Grid(solid, np.zeros(3), 0.01, 0, [])
    V, S = interior(g)
    assert V == pytest.approx(8 * 10 * 12 * 1e-6)
    assert S == pytest.approx(2 * (8 * 10 + 8 * 12 + 10 * 12) * 1e-4)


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


# ------------------------------------------------------------------ progress and movie bookkeeping
def test_progress_bar_gives_the_solvers_above_3d_their_share():
    from speakersim_app.jobs import stage_weights
    w = stage_weights(0.6)                      # the transient solver takes 60 % of the solving time
    assert w["solve"][0] == pytest.approx(0.15) and w["extend"][1] == pytest.approx(0.98)
    assert w["solve"][1] == pytest.approx(w["extend"][0]) == pytest.approx(0.15 + 0.83 * 0.4)
    assert stage_weights(None)["solve"] == (0.15, 0.98)


def test_older_movies_without_frame_times_still_load(tmp_path):
    from speakersim.post.field import FdtdMovie
    fr = np.zeros((1, 5, 2, 2, 2), np.float16)
    fr[0, 2] = 1
    np.savez(tmp_path / "old.npz", frames=fr, dt=1e-4, origin=np.zeros(3), spacing=0.01,
             solid=np.zeros((2, 2, 2), bool), t0=0.0, tau=0.0)
    m = FdtdMovie(tmp_path / "old.npz")
    assert m.time_ms(3) == pytest.approx(0.3)
    np.savez(tmp_path / "new.npz", frames=fr, dt=1e-4, times=np.array([0, 1, 2, 5, 9]) * 1e-3,
             origin=np.zeros(3), spacing=0.01, solid=np.zeros((2, 2, 2), bool), t0=0.0, tau=0.0)
    assert FdtdMovie(tmp_path / "new.npz").time_ms(4) == pytest.approx(9.0)
