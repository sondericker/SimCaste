"""Import/setup layer: orientation, opening detection (snapping), preflight (fast, no FEM)."""
import numpy as np
import pytest

from speakersim.geometry import occ_builder as ob
from speakersim.geometry import wizard
from speakersim.geometry.orient import orient_points, rotation_matrix
from speakersim.geometry.tessellate import nearest_opening, tessellate_occ
from speakersim.project import DriverInstance, EnclosureSpec, Project, example_ported_sub, preflight


def test_z_up_export_becomes_y_up():
    R = rotation_matrix([["x", -90]])
    assert np.allclose(R @ [0, 0, 1], [0, 1, 0])
    pts = orient_points([[0, 0, 0], [1, 2, 3]], [["x", -90]], recenter=True)
    assert np.allclose(pts.min(axis=0), 0)
    assert np.allclose(np.ptp(pts, axis=0), [1, 3, 2])


def test_snap_to_existing_cutout():
    p, drivers = wizard.ported_sub_example()
    c = drivers[0]["center"]
    solid = ob.cut_hole(wizard.build_solid(p), c, (0, 0, 1), 0.14, 0.06)
    s = tessellate_occ(solid)
    click = np.array([c[0] + 0.05, c[1] - 0.03, wizard.frame(p)["baffle_z_outer"]])
    op = nearest_opening(s, click)
    assert op is not None and op["circular"]
    assert op["radius"] == pytest.approx(0.14, rel=0.03)
    assert np.allclose(op["center"][:2], c[:2], atol=2e-3)
    assert abs(op["normal"][2]) > 0.99


def test_preflight_blocks_until_ready():
    p = Project()
    items = preflight.checks(p)
    assert preflight.blocking(items)
    assert any(fix == "new_enclosure" for _, _, fix in items)
    ok = example_ported_sub()
    assert not preflight.blocking(preflight.checks(ok))
    # overlapping drivers are an error
    d = ok.drivers[0]
    ok.drivers.append(DriverInstance("Second", d.driver_id, list(d.center), list(d.axis)))
    assert preflight.blocking(preflight.checks(ok))


def test_listening_axis_sources():
    p = example_ported_sub()
    assert preflight.listening_axis(p)[3].startswith("from")
    p.sweep.forward, p.sweep.ref = [1.0, 0.0, 0.0], [0.0, 0.0, 0.0]
    assert preflight.listening_axis(p)[3] == "custom"


def test_imported_enclosure_warns_without_port_probe():
    p = Project(enclosure=EnclosureSpec(kind="stl", asset="box.stl", units="in"))
    p.drivers.append(DriverInstance("D", "generic-12-woofer", [0.1, 0.1, 0.1], [0, 0, 1]))
    assert any(fix == "add_port_probe" for _, _, fix in preflight.checks(p))
