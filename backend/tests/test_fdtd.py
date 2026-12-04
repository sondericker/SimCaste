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
