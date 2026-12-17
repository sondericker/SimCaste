"""Conformal (cut-cell) walls in the transient solver (fdtd/conformal.py): geometry, the stepper's cut-cell pass on
every backend, stability, and the accuracy gates (cavity modes, a compression driver's throat load)."""
import os
import sys

import numpy as np
import pytest

from speakersim.constants import C0
from speakersim.fdtd import conformal as cf


def _sphere(a=0.1, h=0.01, conformal=True):
    ctr = np.zeros(3) + 0.37 * h                       # off the lattice's symmetry
    orc = lambda P: np.linalg.norm(P - ctr, axis=-1) > a   # noqa: E731
    return cf.grid_from_oracle(orc, ctr - a - h, ctr + a + h, h, conformal=conformal), ctr


def _duct(L=0.3, w=0.05, h=0.01, conformal=True, rot=(0.35, 0.2)):
    """A closed rectangular duct tilted against the grid (about z, then y)."""
    c1, s1, c2, s2 = np.cos(rot[0]), np.sin(rot[0]), np.cos(rot[1]), np.sin(rot[1])
    R = np.array([[c1, -s1, 0], [s1, c1, 0], [0, 0, 1]]) @ np.array([[c2, 0, s2], [0, 1, 0], [-s2, 0, c2]])
    ctr = np.array([0.011, 0.007, 0.003])
    half = np.array([L / 2, w / 2, w / 2])
    orc = lambda P: np.any(np.abs((P - ctr) @ R) > half, axis=-1)   # noqa: E731
    ext = np.abs(R) @ half
    return cf.grid_from_oracle(orc, ctr - ext - h, ctr + ext + h, h, conformal=conformal), ctr, R


def _blob(g, at, width):
    X = g.centers(np.array(np.unravel_index(np.arange(g.ncells), g.shape)).T)
    p = np.exp(-np.sum((X - at) ** 2, 1) / (2 * width ** 2)) * (~g.solid.ravel())
    return p.astype(np.float32)


def _cells(g, pts):
    return [int(np.ravel_multi_index(tuple(np.floor((p - g.origin) / g.h).astype(int)), g.shape)) for p in pts]


def _modes(g, p0, probes, targets, nsteps):
    from speakersim.fdtd.engine import warped_omega
    x, dt = cf.ring_down(g, p0, probes, nsteps)
    out = []
    for fe in targets:     # the discrete scheme's own dispersion moves every mode a little: compare with that
        fd = warped_omega(np.array([2 * np.pi * fe]), g.h, dt)[0] / (2 * np.pi)
        out.append(cf.peak_near(x, dt, fd) / fd - 1)
    return np.array(out)


def test_mesh_oracle_matches_the_voxels():
    """The cabinet's sub-sample test is the voxelizer's own rule: at the cube centres it gives the same cubes."""
    sys.path.insert(0, os.path.dirname(__file__))
    from test_fdtd import _sealed_doc
    from speakersim.fdtd import grid as G
    from speakersim.project.pipeline import resolve_drivers
    doc = _sealed_doc()
    pls, _ = resolve_drivers(doc.project)
    solid, o, m = G._cabinet_voxels(doc, pls, 0.006, [])
    cand = cf.candidates(solid, 1)
    mo = cf.mesh_oracle(m, o, 0.006, 1, cand, solid.shape)
    ijk = np.array(np.unravel_index(cand, solid.shape)).T
    assert np.array_equal(mo(o + (ijk + 0.5) * 0.006), solid.reshape(-1)[cand])


def test_grid_aligned_walls_have_no_cut_cells():
    """A box whose walls lie on cube faces is a plain staircase: no cut cells, the same grid as without."""
    h = 0.01
    lo, hi = np.array([0.0, 0.0, 0.0]), np.array([0.2, 0.1, 0.15])
    orc = lambda P: np.any((P < lo) | (P > hi), axis=-1)   # noqa: E731
    g = cf.grid_from_oracle(orc, lo, hi, h, conformal=True)
    g0 = cf.grid_from_oracle(orc, lo, hi, h, conformal=False)
    assert len(g.cut["idx"]) == 0
    assert np.array_equal(g.solid, g0.solid)


def test_cut_fractions_and_time_step_bound():
    """A sphere's cut cells: the air volume is the sphere's to 0.2 % (the staircase: 0.8 %), and every cube or
    linked group keeps sum(alpha) / Phi <= 6 over its outer faces to other air (the uniform grid's time step)."""
    a, h = 0.1, 0.01
    g, _ = _sphere(a, h)
    c = g.cut
    sf = g.solid.reshape(-1)
    grp = c["group"]
    gphi = dict(zip(grp.tolist(), c["phi"].tolist()))
    air = (~g.solid).sum() - len(c["idx"]) + sum(gphi.values())
    assert air * h ** 3 == pytest.approx(4 / 3 * np.pi * a ** 3, rel=0.002)
    g0, _ = _sphere(a, h, conformal=False)
    assert abs((~g0.solid).sum() * h ** 3 / (4 / 3 * np.pi * a ** 3) - 1) > 0.005
    assert c["linked"] > 0
    st = np.array([g.shape[1] * g.shape[2], g.shape[2], 1])
    S = {m: 0.0 for m in gphi}
    for k in range(3):
        for j, sgn in ((2 * k, -1), (2 * k + 1, 1)):
            nb_air = ~sf[c["idx"] + sgn * st[k]]
            add = np.where(nb_air & ~c["same"][:, j], c["alpha"][:, j], 0.0)
            for m, v in zip(grp.tolist(), add.tolist()):
                S[m] += v
    assert all(S[m] <= 6 * gphi[m] + 1e-5 for m in S)
    assert min(gphi.values()) >= cf.PHI_MIN * 0.999


def test_time_step_bound_next_to_porous_cubes():
    """Lining or fill next to cut cells: their shared faces count whole, and every group still keeps
    sum(alpha) / Phi <= 6; both sides of every face between air cubes agree on its open area."""
    a, h = 0.1, 0.01
    g0, ctr = _sphere(a, h, conformal=False)
    orc = lambda P: np.linalg.norm(P - ctr, axis=-1) > a   # noqa: E731
    cut = cf.fractions(orc, g0.solid, g0.origin, h, margin=6)
    X = g0.centers(np.array(np.unravel_index(np.arange(g0.ncells), g0.shape)).T)
    for normal in ([1, 0, 0], [1, 0.6, -0.3]):
        mat = (g0.solid.reshape(-1)).astype(np.uint8)
        mat[(mat == 0) & ((X - ctr) @ np.array(normal) > 0.02)] = 2
        g0.mat = mat.reshape(g0.shape)
        c = cf.table(g0, cut)
        st = np.array([g0.shape[1] * g0.shape[2], g0.shape[2], 1])
        row = {int(i): t for t, i in enumerate(c["idx"])}
        S, porous = {}, 0
        for k in range(3):
            for j, sgn in ((2 * k, -1), (2 * k + 1, 1)):
                for t, i in enumerate(c["idx"]):
                    nb = int(i + sgn * st[k])
                    if mat[nb] == 1 or c["same"][t, j]:
                        continue
                    al = c["alpha"][t, j]
                    porous += mat[nb] == 2
                    assert al == pytest.approx(c["alpha"][row[nb], j ^ 1] if nb in row else 1.0)
                    S[int(c["group"][t])] = S.get(int(c["group"][t]), 0.0) + al
        phi = dict(zip(c["group"].tolist(), c["phi"].tolist()))
        assert porous > 10
        assert all(S[m] <= 6 * phi[m] + 1e-4 for m in S)


@pytest.mark.parametrize("gpu", [False, True])
def test_cut_cell_pass_is_the_same_on_every_backend(gpu):
    """NumPy, the compiled CPU kernels and the GPU (CUDA or Metal) step a grid with cut cells identically."""
    from speakersim.fdtd import backend as FB
    from speakersim.fdtd import cpu
    from speakersim.fdtd.engine import COURANT, _Stepper, stepper
    if gpu and not FB.available():
        pytest.skip("no usable GPU (NVIDIA or Apple Silicon)")
    if not gpu and not cpu.available():
        pytest.skip("numba not available")
    g, ctr = _sphere(0.08, 0.01)
    assert len(g.cut["idx"]) > 100
    dt = COURANT * g.h / C0
    a = stepper(g, dt, True) if gpu else _Stepper(g, dt, False, compiled=None)
    b = _Stepper(g, dt, False, compiled=False)
    p0 = _blob(g, ctr + [0.03, -0.02, 0.04], 0.012)
    for s in (a, b):
        s.set_sources([])
        s.set_p(p0)
    for _ in range(300):
        a.step(0.0)
        b.step(0.0)
    pa = a.host_p()
    assert np.abs(b.p).max() > 0.01
    assert np.allclose(pa, b.p, atol=2e-5 * np.abs(b.p).max())
    assert len(g.cut["slave"]) and np.array_equal(pa[g.cut["slave"]], pa[g.cut["slave_of"]])
    # and the pass does something: without it the field differs
    g.cut = None
    c = _Stepper(g, dt, False, compiled=False)
    c.set_sources([])
    c.set_p(p0)
    for _ in range(300):
        c.step(0.0)
    assert not np.allclose(c.p, b.p, atol=1e-3 * np.abs(b.p).max())


def test_cut_cells_stay_bounded():
    """White noise in a cut-cell sphere (every mode up to the grid's highest at once) neither grows nor blows up
    over 20 000 steps, and linked cubes keep exactly their master's pressure (a rounding difference between them grows
    and takes over after ~10^5 steps); the 10^6-step run is test_cut_cells_stable_for_a_million_steps."""
    from speakersim.fdtd.engine import COURANT, _Stepper
    g, _ = _sphere(0.06, 0.01)
    rng = np.random.default_rng(1)
    p0 = (rng.standard_normal(g.ncells) * (~g.solid.ravel())).astype(np.float32)
    st = _Stepper(g, COURANT * g.h / C0, False)
    st.set_sources([])
    st.set_p(p0)
    e0 = float(np.abs(p0).max())
    for _ in range(20_000):
        st.step(0.0)
    assert len(g.cut["slave"]) and np.array_equal(st.p[g.cut["slave"]], st.p[g.cut["slave_of"]])
    assert np.isfinite(st.p).all() and np.abs(st.p).max() < 3 * e0


@pytest.mark.slow
def test_cut_cells_stable_for_a_million_steps():
    """10^6 steps of white noise in a small cut-cell sphere: no growth (gate: no instability in 10^6-step runs)."""
    from speakersim.fdtd.engine import COURANT, _Stepper
    g, _ = _sphere(0.04, 0.01)
    rng = np.random.default_rng(2)
    p0 = (rng.standard_normal(g.ncells) * (~g.solid.ravel())).astype(np.float32)
    st = _Stepper(g, COURANT * g.h / C0, False)
    st.set_sources([])
    st.set_p(p0)
    e0 = float(np.abs(p0).max())
    peak = []
    for n in range(1_000_000):
        st.step(0.0)
        if n % 100_000 == 99_999:
            peak.append(float(np.abs(st.p).max()))
    assert np.isfinite(st.p).all()
    assert max(peak) < 3 * e0
    assert peak[-1] < 1.5 * max(peak[:3])           # no slow growth


@pytest.mark.slow
def test_sphere_and_tilted_duct_modes():
    """Gate: a rigid sphere's first three resonances (k a = 2.0816, 3.3421, 4.4934) and a tilted closed duct's first
    three (n c / 2 L) within 1 % on coarse 10 mm cubes (20 across the sphere, 5 across the duct); the staircase is
    off by more."""
    a = 0.1
    g, ctr = _sphere(a)
    pts = [ctr + np.array(v) * a for v in ([-0.5, 0.4, -0.3], [0.6, 0.1, 0.2], [0.0, -0.6, -0.4], [0.2, 0.5, 0.6])]
    tgt = [x * C0 / (2 * np.pi * a) for x in (2.0816, 3.3421, 4.4934)]
    p0 = _blob(g, ctr + np.array([0.3, -0.45, 0.55]) * a, 0.012)
    err = _modes(g, p0, _cells(g, pts), tgt, 30_000)
    assert np.all(np.abs(err) < 0.01), err
    L = 0.3
    g, ctr, R = _duct(L)
    pts = [ctr + R @ np.array([f * L, 0, 0]) for f in (-0.41, -0.13, 0.22, 0.45)]
    p0 = _blob(g, ctr + R @ np.array([0.33 * L, 0.005, -0.005]), 0.012)
    err = _modes(g, p0, _cells(g, pts), [m * C0 / (2 * L) for m in (1, 2, 3)], 30_000)
    assert np.all(np.abs(err) < 0.01), err


@pytest.mark.slow
def test_throat_radiation_mass_with_conformal_walls():
    """Gate: a 1 in compression driver's throat on a baffle (the transient solver's throat load against the 3D FEM's,
    300-800 Hz): its radiation mass within 5 % at 5, 3.3 and 2.5 mm cubes (the staircase was off by +-20 %:
    1.21 / 1.19 / 0.94) and the throat pressure within 5 %."""
    sys.path.insert(0, os.path.dirname(__file__))
    from test_fdtd import _sealed_doc
    from speakersim.constants import RHO0
    from speakersim.fdtd import backend as FB
    from speakersim.fdtd import engine
    from speakersim.fdtd.grid import build_grid
    from speakersim.fem.simulation import SweepResult
    from speakersim.project import pipeline as pp
    from speakersim.project.model import DriverInstance
    doc = _sealed_doc(800.0)
    p = doc.project
    p.sweep.f_min = 300.0
    w = p.drivers[0]
    p.drivers.append(DriverInstance(label="CD", driver_id="generic-1in-cd",
                                    center=list(np.array(w.center, float) - [0, 0.12, 0]), axis=list(w.axis)))
    rec = pp.run(doc, "FEM")
    fem = SweepResult.load(doc.results_dir(rec.id))
    pls, drv = pp.resolve_drivers(p)
    rc = RHO0 * C0
    zf = rc * fem.Pt[:, 0] / (1 - fem.Pt[:, 0])
    for h in (0.005, 0.0033, 0.0025):
        g = build_grid(doc, pls, h)
        res = engine.run(g, pls, drv, fem.freqs, fem.obs, f_top=2500.0, window=0.02, use_gpu=FB.available())
        zt = rc * res.Pt[:, 0] / (1 - res.Pt[:, 0])
        mass = np.median(zt.imag / zf.imag)
        assert abs(mass - 1) < 0.05, (h, mass)
        assert np.max(np.abs(res.Pt[:, 0] - fem.Pt[:, 0]) / np.abs(fem.Pt[:, 0])) < 0.05
