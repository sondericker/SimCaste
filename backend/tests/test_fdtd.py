"""Transient (FDTD) solver: grid, GPU = CPU, and agreement with the 3D FEM on a small sealed box."""
import numpy as np
import pytest

from speakersim.fdtd import plan as FP


def _sealed_doc(f_max=500.0):
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry import wizard_design as wd
    from speakersim.project.io import ProjectDocument
    from speakersim.project.model import DriverInstance, EnclosureSpec, Project
    lib = DriverLibrary()
    w = lib.get("sbacoustics-sb17nrx2c35-8")
    c = wd.recommended("sealed", w)
    params, insts, _ = wd.build(c, w)
    p = Project(name="sealed test", enclosure=EnclosureSpec(kind="wizard", params=params),
                drivers=[DriverInstance(**i) for i in insts])
    p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave = 150.0, f_max, 6
    p.mesh.f_max = f_max
    p.mesh.cone_model = "flat"  # solver agreement on one geometry (the real cone's staircase is tested elsewhere)
    p.sweep.fem_fmax = 0.0
    p.sweep.snap_freqs = []
    return ProjectDocument(p)


def test_cell_size_and_estimate():
    assert FP.cell_size(18000) == pytest.approx(0.002, rel=0.03)
    e = FP.estimate([0.25, 0.4, 0.3], 18000, 2, 60, True)
    assert e["cells"] > 1e6 and e["steps"] > 1e4 and e["seconds"] > 0


def test_grid_cone_faces_give_exact_area():
    from speakersim.fdtd.grid import build_grid
    from speakersim.project.pipeline import resolve_drivers
    doc = _sealed_doc()
    doc.project.mesh.cone_model = "flat"                 # the flat disc's cube faces (real cones: their own test)
    pls, _ = resolve_drivers(doc.project)
    g = build_grid(doc, pls, 0.006)
    c = g.cones[0]
    sd = np.pi * pls[0].radius ** 2
    for side, sign in ((c["front"], 1), (c["back"], -1)):
        assert side.wf.sum() == pytest.approx(sign * sd, rel=1e-9)          # force weights integrate to +-Sd
        assert abs(side.area_vox - sd) / sd < 0.15                          # the voxel disc is close to the cone


def test_gpu_steps_match_cpu():
    from speakersim.fdtd import backend as FB
    if not FB.available():
        pytest.skip("no usable NVIDIA GPU")
    from speakersim.fdtd.engine import _Stepper
    from speakersim.fdtd.grid import build_grid
    from speakersim.project.pipeline import resolve_drivers
    doc = _sealed_doc()
    pls, _ = resolve_drivers(doc.project)
    g = build_grid(doc, pls, 0.008)
    dt = 0.98 / np.sqrt(3) * g.h / 343.0
    a, b = _Stepper(g, dt, True), _Stepper(g, dt, False)
    sides = [g.cones[0]["front"], g.cones[0]["back"]]
    a.set_sources(sides)
    b.set_sources(sides)
    for n in range(60):
        u = np.sin(n * 0.2)
        a.step(u)
        b.step(u)
    pa = a.p.get()
    assert np.abs(pa).max() > 0
    assert np.allclose(pa, b.p, atol=1e-5 * np.abs(pa).max())


@pytest.mark.slow
def test_fdtd_matches_fem_on_a_sealed_box():
    """Woofer on-axis response and cone load from the transient solver agree with the 3D FEM (150-500 Hz)."""
    from speakersim.fdtd import engine
    from speakersim.fdtd.grid import build_grid
    from speakersim.fem.simulation import SweepResult
    from speakersim.project import pipeline as pp
    doc = _sealed_doc()
    rec = pp.run(doc, "FEM")
    fem = SweepResult.load(doc.results_dir(rec.id))
    pls, drv = pp.resolve_drivers(doc.project)
    g = build_grid(doc, pls, 0.006)
    res = engine.run(g, pls, drv, fem.freqs, fem.obs, f_top=2000.0, window=0.02)
    db = lambda x: 20 * np.log10(np.abs(x))   # noqa: E731
    assert np.max(np.abs(db(res.H[:, 0, 0]) - db(fem.H[:, 0, 0]))) < 0.5
    rel = np.abs(res.Za[:, 0, 0] - fem.Za[:, 0, 0]) / np.abs(fem.Za[:, 0, 0])
    assert np.median(rel) < 0.08


def _tube(nx=160, pml=4, h=0.01):
    """A 2 x 2-cube duct along x on a bare grid: a compression driver's throat at its start (the plug is the solid
    cube before it), the far end running into the absorbing layer. Returns (grid, throat side, duct cells)."""
    from speakersim.fdtd.grid import ConeSide, Grid
    n = 2 * pml + 4
    solid = np.ones((nx, n, n), bool)
    js = [pml + 1, pml + 2]
    for j in js:
        for k in js:
            solid[pml + 2:, j, k] = False
    g = Grid(solid, np.zeros(3), h, pml, [])
    i0 = pml + 2                                       # first air cell; its lower face is the throat
    cells = np.array([np.ravel_multi_index((i0, j, k), solid.shape) for j in js for k in js])
    side = ConeSide(np.zeros(4, int), cells, np.ones(4), cells, np.full(4, h * h), 4 * h * h)
    return g, side, i0


@pytest.mark.parametrize("gpu", [False, True])
def test_compression_driver_throat_is_a_matched_source(gpu):
    """A matched source p_s into a reflection-free duct gives the plane wave p_s / 2 (rho c behind it, rho c in front),
    and the throat soaks up a wave coming back down the duct (no echo off the driver)."""
    from speakersim.fdtd import backend as FB
    from speakersim.fdtd.engine import COURANT, _Stepper
    if gpu and not FB.available():
        pytest.skip("no usable NVIDIA GPU")
    g, side, i0 = _tube()
    dt = COURANT * g.h / 343.0
    st = _Stepper(g, dt, gpu, compiled=False)
    st.set_sources([])
    st.set_throats([side], 0)
    f = 150.0                                          # 15 cubes per wavelength x 15
    probe = np.ravel_multi_index((i0 + 40, 5, 5), g.shape)
    nsteps = int(0.04 / dt)
    rec = []
    for n in range(nsteps):
        t = (n + 0.5) * dt
        ramp = min(1.0, t / 0.01) ** 2
        st.step(ramp * np.sin(2 * np.pi * f * t))
        if t > 0.025:
            p = st.p.get() if gpu else st.p
            rec.append(float(p[probe]))
    assert max(np.abs(rec)) == pytest.approx(0.5, rel=0.03)
    # an echo test: a passive throat (not driven) under a pulse sent from inside the duct must return almost nothing
    st2 = _Stepper(g, dt, gpu, compiled=False)
    st2.set_sources([])
    st2.set_throats([side], None)
    p0 = np.zeros(g.ncells, np.float32)
    x = np.arange(g.shape[0])
    blob = np.exp(-0.5 * ((x - (i0 + 30)) / 4.0) ** 2).astype(np.float32)
    p3 = p0.reshape(g.shape)
    p3[:, 5:7, 5:7] = blob[:, None, None]
    p3[g.solid] = 0
    st2.p[...] = st2.xp.asarray(p0) if gpu else p0
    peak, late = 0.0, 0.0
    mon = np.ravel_multi_index((i0 + 10, 5, 5), g.shape)
    for n in range(int(0.012 / dt)):
        st2.step(0.0)
        v = abs(float((st2.p.get() if gpu else st2.p)[mon]))
        t = (n + 1) * dt
        if t < 0.002:
            peak = max(peak, v)
        elif t > 0.004:                                 # after the outgoing half has passed back over the monitor
            late = max(late, v)
    assert late < 0.03 * peak


@pytest.mark.slow
def test_fdtd_matches_fem_with_a_compression_driver():
    """Woofer + compression driver on one baffle: the transient solver's throat source (and its rho c load in the
    woofer's run) agrees with the 3D FEM: both drivers' on-axis response, the woofer's cone load, and D (the force
    the compression driver puts on the woofer cone)."""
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
    c = np.array(w.center, float)
    p.drivers.append(DriverInstance(label="CD", driver_id="generic-1in-cd", center=list(c - [0, 0.12, 0]),
                                    axis=list(w.axis)))
    rec = pp.run(doc, "FEM")
    fem = SweepResult.load(doc.results_dir(rec.id))
    pls, drv = pp.resolve_drivers(p)
    g = build_grid(doc, pls, 0.005)
    res = engine.run(g, pls, drv, fem.freqs, fem.obs, f_top=2500.0, window=0.02, use_gpu=FB.available())
    assert res.Za.shape == fem.Za.shape and res.D.shape == fem.D.shape == (len(fem.freqs), 1, 1)
    db = lambda x: 20 * np.log10(np.abs(x))   # noqa: E731
    for j in range(2):
        assert np.max(np.abs(db(res.H[:, 0, j]) - db(fem.H[:, 0, j]))) < 0.6
    # the throat pressure of the compression driver's own solve (the source module's throat load) agrees to the
    # staircase of a 5-cube throat: its radiation mass follows the cube disc's effective radius (ratio 1.21 / 1.19 /
    # 0.94 at 5 / 3.3 / 2.5 mm cubes, flat over frequency)
    assert fem.Pt.shape == res.Pt.shape == (len(fem.freqs), 1)
    assert np.max(np.abs(res.Pt[:, 0] - fem.Pt[:, 0]) / np.abs(fem.Pt[:, 0])) < 0.25
    assert np.median(np.abs(res.Za[:, 0, 0] - fem.Za[:, 0, 0]) / np.abs(fem.Za[:, 0, 0])) < 0.08
    assert np.max(np.abs(res.D[:, 0, 0] - fem.D[:, 0, 0]) / np.abs(fem.D[:, 0, 0])) < 0.1


def test_grid_real_cone_shape():
    """Real cone shapes on the FDTD grid: shell + motor as cubes, force weights still integrate to +-Sd, and the
    cone's cavity is air in front of the frame plane."""
    from speakersim.fdtd.grid import build_grid
    from speakersim.project.pipeline import resolve_drivers
    doc = _sealed_doc()
    doc.project.mesh.cone_model = "real"
    pls, _ = resolve_drivers(doc.project)
    assert pls[0].cone is not None
    g = build_grid(doc, pls, 0.004)
    assert any("real cone shape" in x for x in g.log)
    c = g.cones[0]
    sd = np.pi * pls[0].radius ** 2
    for side, sign in ((c["front"], 1), (c["back"], -1)):
        assert side.wf.sum() == pytest.approx(sign * sd, rel=1e-9)
        assert abs(side.area_vox - sd) / sd < 0.2
    # a cube on the axis halfway down the cone cavity is air; one in the magnet is solid
    pl, geo = pls[0], pls[0].cone
    front = pl.center + 0.5 * max(float(pl.thickness), 2 * g.h) * pl.axis
    cav = front + 0.5 * geo.z_inner * pl.axis + 0.5 * geo.r_cone * np.cross(pl.axis, [1, 0, 0] if abs(pl.axis[0]) < 0.9 else [0, 1, 0])
    mag = front + 0.5 * (geo.z_back + geo.z_mag_top) * pl.axis
    ijk = lambda x: tuple(np.floor((x - g.origin) / g.h).astype(int))   # noqa: E731
    assert not g.solid[ijk(cav)] and g.solid[ijk(mag)]


@pytest.mark.slow
def test_fdtd_matches_fem_with_real_cones():
    """Real cone shapes: the transient solver's staircase cone agrees with the 3D FEM's curved one (150-500 Hz)."""
    from speakersim.fdtd import engine
    from speakersim.fdtd.grid import build_grid
    from speakersim.fem.simulation import SweepResult
    from speakersim.project import pipeline as pp
    doc = _sealed_doc()
    doc.project.mesh.cone_model = "real"
    rec = pp.run(doc, "FEM")
    fem = SweepResult.load(doc.results_dir(rec.id))
    pls, drv = pp.resolve_drivers(doc.project)
    g = build_grid(doc, pls, 0.004)
    res = engine.run(g, pls, drv, fem.freqs, fem.obs, f_top=2000.0, window=0.02)
    db = lambda x: 20 * np.log10(np.abs(x))   # noqa: E731
    assert np.max(np.abs(db(res.H[:, 0, 0]) - db(fem.H[:, 0, 0]))) < 0.5
    rel = np.abs(res.Za[:, 0, 0] - fem.Za[:, 0, 0]) / np.abs(fem.Za[:, 0, 0])
    assert np.median(rel) < 0.05


@pytest.mark.slow
def test_fdtd_matches_fem_with_cone_flex(monkeypatch):
    """Cone flex: with a slow cone material (flex from ~550 Hz, inside the 3D range) the transient solver's ring
    drives and the 3D solver's ring loads agree (< 0.6 dB), while flex itself moves the response by several dB."""
    from speakersim.fdtd import engine
    from speakersim.fdtd.grid import build_grid
    from speakersim.fem.simulation import SweepResult
    from speakersim.geometry import cone
    from speakersim.project import pipeline as pp
    monkeypatch.setitem(cone.MATERIALS, "paper", 300.0)
    doc = _sealed_doc(f_max=700.0)
    doc.project.mesh.cone_model = "real"
    doc.project.sweep.engines = {"preset": "fast"}
    doc.project.sweep.fem_fmax = 700.0
    rec = pp.run(doc, "FEM")
    fem = SweepResult.load(doc.results_dir(rec.id))
    assert fem.flex and fem.flex[0]["onset"] < 700
    pls, drv = pp.resolve_drivers(doc.project)
    g = build_grid(doc, pls, 0.004)
    res = engine.run(g, pls, drv, fem.freqs, fem.obs, f_top=2000.0, window=0.02)
    pls[0].cone.shape.wave_speed = 1e6                                   # the same cone, rigid
    rig = engine.run(g, pls, drv, fem.freqs, fem.obs, f_top=2000.0, window=0.02)
    db = lambda x: 20 * np.log10(np.abs(x))   # noqa: E731
    assert np.max(np.abs(db(res.H[:, 0, 0]) - db(fem.H[:, 0, 0]))) < 0.6
    assert np.median(np.abs(res.Za[:, 0, 0] - fem.Za[:, 0, 0]) / np.abs(fem.Za[:, 0, 0])) < 0.07
    assert db(res.H[-1, 0, 0]) - db(rig.H[-1, 0, 0]) < -3.0
