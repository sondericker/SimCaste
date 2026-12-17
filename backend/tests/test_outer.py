"""The outside of imported cabinets for the BEM (geometry/outer.py)."""
import numpy as np
import pytest
import trimesh

from speakersim.fem import bem as B
from speakersim.geometry import outer


def _cabinet(slope=0.0, hole=0.06, extra=None):
    """A hollow 0.22 x 0.40 x 0.28 m cabinet (18 mm walls, the top tilted by slope) with a round hole in the front."""
    W, H, D, t = 0.22, 0.40, 0.28, 0.018

    def block(i):
        b = trimesh.creation.box(bounds=[[i, i, i], [W - i, H - i, D - i]])
        V = b.vertices.copy()
        top = V[:, 1] > H / 2
        V[top, 1] -= slope * V[top, 2]
        return trimesh.Trimesh(V, b.faces, process=False)
    cyl = trimesh.creation.cylinder(hole, 0.1, sections=48)
    cyl.apply_translation([W / 2, 0.15, D])
    m = trimesh.boolean.difference([block(0.0), block(t), cyl], engine="manifold")
    if extra is not None:
        m = trimesh.boolean.union([m, extra], engine="manifold")
    return m, np.array([W / 2, 0.15, D - 0.005]), hole


@pytest.mark.parametrize("slope", [0.0, 0.25])
def test_hull_closes_the_openings_and_carries_the_driver(slope):
    m, c, r = _cabinet(slope)
    hull = outer.outer_hull(m)
    p = outer.driver_patch(hull, c, [0, 0, 1], r)
    assert p["center"][2] == pytest.approx(0.28, abs=1e-6)
    s = outer.bem_surface(hull, 0.03, [p])
    vol = np.einsum("ij,ij->i", s.c, s.n * s.A[:, None]).sum() / 3             # outward normals, closed
    assert vol == pytest.approx(0.22 * 0.28 * (0.40 - 0.5 * slope * 0.28), rel=1e-3)
    assert np.abs((s.n * s.A[:, None]).sum(0)).max() < 1e-9
    assert s.A[s.patch == 0].sum() * s.scale[0] == pytest.approx(np.pi * r * r)
    assert np.sqrt(2 * s.A).max() < 2 * 0.03


def test_outsides_that_are_not_convex_are_refused():
    m, _c, _r = _cabinet(extra=trimesh.creation.box(bounds=[[0.05, 0.39, 0.05], [0.17, 0.55, 0.2]]))
    with pytest.raises(outer.OuterError):
        outer.outer_hull(m)
    m, c, r = _cabinet()
    with pytest.raises(outer.OuterError):                   # a driver firing sideways inside the box
        outer.driver_patch(outer.outer_hull(m), [0.11, 0.2, 0.14], [1, 0, 0], r)


def test_hull_surface_radiates_like_the_box_surface():
    """The same box through the import route and through box_surface: the same far field."""
    m, c, r = _cabinet()
    hull = outer.outer_hull(m)
    h, f = 0.022, 900.0
    p = outer.driver_patch(hull, c, [0, 0, 1], r)
    pts = 2.0 * np.array([[0, 0, 1], [1, 0, 1] / np.sqrt(2), [1, 0, 0], [0, 0, -1], [0, 1, 0.0]]) + [0.11, 0.2, 0.14]
    lev = []
    for s in (outer.bem_surface(hull, h, [p]), B.box_surface([0, 0, 0], [0.22, 0.40, 0.28], h, [p])):
        vn = (s.patch == 0)[:, None] * s.scale[0] + 0j
        lev.append(20 * np.log10(np.abs(B.field(s, f, B.solve_surface(s, f, vn), vn, pts)[:, 0])))
    assert np.abs(lev[0] - lev[1]).max() < 0.2, lev


def _import_project(tmp_path):
    from speakersim.project.io import ProjectDocument
    from speakersim.project.model import EnclosureSpec
    m, c, r = _cabinet(0.25)
    doc = ProjectDocument()
    f = tmp_path / "wedge.stl"
    m.export(f)
    doc.project.enclosure = EnclosureSpec(kind="stl", asset=doc.add_asset(f), units="m", recenter=False)
    return doc, c, r


def test_the_plan_offers_bem_for_an_imported_convex_cabinet(tmp_path):
    from types import SimpleNamespace

    from speakersim.project import engines, estimate
    doc, c, r = _import_project(tmp_path)
    p = doc.project
    p.sweep.f_max, p.sweep.fem_fmax = 2000.0, 300.0
    p.sweep.engines = {"preset": "detail"}
    pl = SimpleNamespace(front_center=c, axis=np.array([0, 0, 1.0]), radius=r)
    assert "hasn't been checked" in engines.plan(p)["bem"]["reason"]
    got = engines.outside(doc, [pl])
    assert "reason" not in got, got
    b = engines.plan(p)["bem"]
    assert b["available"] and b["on"] and b["cap"] > 2000
    assert b["area"] == pytest.approx(outer.hull_of(got).area)
    assert estimate.bem_seconds([1000.0], b["area"], box=b["box"]) > 0
    p.enclosure.recenter = True                              # another geometry: the old answer no longer counts
    assert not engines.plan(p)["bem"]["available"]
    engines.set_outside(p, {"reason": "a step stands out"})
    assert engines.plan(p)["bem"]["reason"] == "a step stands out"
    doc.close()
