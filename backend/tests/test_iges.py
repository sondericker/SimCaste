"""IGES import (geometry/occ_builder.load_step reads STEP and IGES): the same box as STEP and as IGES surfaces
gives the same solid, and (slow) the same sealed-box resonance."""
import numpy as np
import pytest

from iges_writer import box_faces, write_iges
from speakersim.geometry import occ_builder as ob

W, H, D, T = 290.0, 390.0, 340.0, 20.0          # outer box (mm) and wall


def _step_box(path):
    import netgen.occ as occ
    outer = occ.Box(occ.Pnt(0, 0, 0), occ.Pnt(W, H, D))
    cav = occ.Box(occ.Pnt(T, T, T), occ.Pnt(W - T, H - T, D - T))
    (outer - cav).WriteStep(str(path))


def _iges_box(path, brace=False, suffix=None):
    quads = box_faces(0, 0, 0, W, H, D) + box_faces(T, T, T, W - T, H - T, D - T)
    if brace:                                      # a free brace block inside the cavity
        quads += box_faces(100, 150, 100, 140, 190, 200)
    write_iges(path, quads)


def test_iges_surfaces_load_as_the_same_solid_as_step(tmp_path):
    _step_box(tmp_path / "box.step")
    _iges_box(tmp_path / "box.iges")
    a = ob.load_step(str(tmp_path / "box.step"), "mm")
    b = ob.load_step(str(tmp_path / "box.iges"), "mm")
    walls = (W * H * D - (W - 2 * T) * (H - 2 * T) * (D - 2 * T)) * 1e-9      # m^3
    assert a.mass == pytest.approx(walls, rel=1e-6)
    assert b.mass == pytest.approx(a.mass, rel=1e-3)                          # the plan's gate: 0.1 %
    for x, y in zip(ob.shape_bounds(a), ob.shape_bounds(b)):
        assert np.allclose(x, y, atol=1e-6)


def test_igs_ending_and_a_brace_in_the_cavity(tmp_path):
    _iges_box(tmp_path / "box.igs", brace=True)              # netgen only knows ".iges": read through a copy
    s = ob.load_step(str(tmp_path / "box.igs"), "mm")
    walls = (W * H * D - (W - 2 * T) * (H - 2 * T) * (D - 2 * T)) * 1e-9
    brace = 40 * 40 * 100 * 1e-9
    assert s.mass == pytest.approx(walls + brace, rel=1e-3)                    # kept as a body, not cut away
    assert (tmp_path / "box.igs").exists() and not list(tmp_path.glob("*.iges"))


def test_inch_iges_is_converted(tmp_path):
    write_iges(tmp_path / "in.iges", box_faces(0, 0, 0, 10, 8, 6), units="in")
    s = ob.load_step(str(tmp_path / "in.iges"), "mm")        # OpenCASCADE hands IGES over in mm
    assert s.mass == pytest.approx(10 * 8 * 6 * 0.0254 ** 3, rel=1e-6)


def test_open_surfaces_are_refused(tmp_path):
    write_iges(tmp_path / "open.iges", box_faces(0, 0, 0, 100, 100, 100)[:5])
    with pytest.raises(ValueError, match="no solids"):
        ob.load_step(str(tmp_path / "open.iges"), "mm")


@pytest.mark.slow
def test_step_and_iges_give_the_same_sealed_fc(tmp_path):
    """The same sealed box from STEP and from IGES: the impedance peak of the 3D solve agrees within 0.5 %."""
    from speakersim.drivers import DriverLibrary
    from speakersim.fem.simulation import Observation, run_sweep
    from speakersim.fem.solver import FEMModel, Source
    from speakersim.geometry.scene import DriverPlacement, MeshSettings
    from speakersim.post.response import Drive, evaluate
    _step_box(tmp_path / "box.step")
    _iges_box(tmp_path / "box.iges")
    drv = DriverLibrary().get("lavoce-wan102.50-8")
    cx, cy, zb = W / 2000, H / 2000, (D - T / 2) / 1000
    f = np.geomspace(70, 160, 25)
    peaks = []
    for name in ("box.step", "box.iges"):
        solid = ob.cut_hole(ob.load_step(str(tmp_path / name), "mm"), (cx, cy, zb), (0, 0, 1), 0.115, 0.1)
        pl = DriverPlacement("woofer", drv.id, (cx, cy, zb), (0, 0, 1), drv.piston_radius, 0.125, thickness=0.01)
        mesh = ob.build_air_mesh(solid, [pl], MeshSettings(f_max=250.0))
        model = FEMModel(mesh, [Source(pl, drv, 0)], order=2)
        obs = Observation(np.array([cx, cy, D / 1000]), np.array([0, 0, 1.0]), np.array([0, 1.0, 0]),
                          r_eval=max(3.0, 2 * mesh.domain_radius))
        z = np.abs(evaluate(run_sweep(model, f, obs), [drv], [Drive(voltage=2.83)])["drivers"]["woofer"]["impedance"])
        k = int(np.argmax(z))
        a, b, _ = np.polyfit(np.log(f[k - 1:k + 2]), z[k - 1:k + 2], 2)
        peaks.append(float(np.exp(-b / (2 * a))))
    print("impedance peaks (STEP, IGES):", peaks, "Hz")
    assert 80 < peaks[0] < 150
    assert peaks[1] == pytest.approx(peaks[0], rel=0.005), peaks
