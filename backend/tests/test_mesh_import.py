"""Volume mesh import (geometry/mesh_import.py). The gate: a sealed box meshed OUTSIDE SimCaste
(tools/make_mesh_import_sample.py: netgen's own geometry and mesher, written as gmsh 2.2) gives the same box
resonance as SimCaste's built-in exact-geometry route within 0.5 %, whole and as a mirrored half."""
from pathlib import Path

import numpy as np
import pytest

from speakersim.drivers import DriverLibrary
from speakersim.geometry import mesh_import as mi

DATA = Path(__file__).parent / "data" / "mesh_import"
LIB = DriverLibrary()
F = np.linspace(85, 125, 41)


def _peak(f, z):
    a = np.abs(z)
    i = int(np.argmax(a))
    y0, y1, y2 = a[i - 1], a[i], a[i + 1]
    return f[i] + 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2) * (f[1] - f[0])


def _fc(mesh, pl, drv):
    from speakersim.fem.simulation import Observation, run_sweep
    from speakersim.fem.solver import FEMModel, Source
    from speakersim.post.response import Drive, evaluate
    model = FEMModel(mesh, [Source(pl, drv, 0)], order=2)
    obs = Observation(pl.front_center, pl.axis, np.array([0, 1.0, 0]), r_eval=max(3.0, 2 * mesh.domain_radius))
    res = evaluate(run_sweep(model, F, obs), [drv], [Drive(voltage=2.83)])
    return _peak(F, res["drivers"][pl.label]["impedance"])


@pytest.fixture(scope="module")
def builtin_fc():
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from validate_sealed_box import build
    from speakersim.geometry.scene import DriverPlacement
    drv, mesh, _model, _obs, _vb, _t = build()
    w, h, d, wall = 0.25, 0.35, 0.30, 0.019
    pl = DriverPlacement("woofer", drv.id, (w / 2 + wall, h / 2 + wall, d + wall + wall / 2), (0, 0, 1),
                         drv.piston_radius, 0.125, thickness=0.01)
    return _fc(mesh, pl, drv)


def test_groups_and_suggested_roles():
    mf = mi.read(DATA / "sealed_box.msh")
    roles = {g.name: g.role for g in mf.groups}
    assert roles == {"air": "air", "outer sphere": "exterior", "cabinet walls": "wall",
                     "woofer front": "driver_front", "woofer back": "driver_back"}
    air = mf.group("air")
    # air volume = sphere - cabinet solid - plug + the open hole; the cabinet's inner volume is 26.25 L
    assert air.dim == 3 and 0.8 < air.size < 0.9
    assert mf.group("woofer front").size == pytest.approx(350e-4, rel=0.02)


@pytest.mark.parametrize("name", ["sealed_box.msh", "sealed_box_half.msh"])
def test_gate_same_fc_as_builtin_route(builtin_fc, name):
    from speakersim.geometry.scene import DriverPlacement
    drv = LIB.get("lavoce-wan102.50-8")
    mf = mi.read(DATA / name)
    roles = {g.name: g.role for g in mf.groups}
    whole, twin = mi.mirror_symmetry(mf, roles)
    drivers = {"woofer front": 0, "woofer back": 0}
    assert twin == ({} if "half" not in name else twin) and twin.get("woofer front", "woofer front") == "woofer front"
    err, warn = mi.check(whole, roles, drivers)
    assert err == [] and warn == []
    mesh = mi.to_acoustic_mesh(whole, roles, drivers)
    A, cf, axis = mi.driver_faces(whole, "woofer front")
    _A, cb, _n = mi.driver_faces(whole, "woofer back")
    assert np.allclose(axis, [0, 0, 1], atol=1e-6) and A == pytest.approx(350e-4, rel=0.02)
    t = abs(float((cf - cb) @ axis))
    pl = DriverPlacement("woofer", drv.id, cf - 0.5 * t * axis, axis, drv.piston_radius, 0.125, thickness=t)
    fc = _fc(mesh, pl, drv)
    assert fc == pytest.approx(builtin_fc, rel=0.005)


def test_project_route_and_save(tmp_path):
    """Import into a project, run the normal pipeline, save and reopen."""
    from speakersim.project import ProjectDocument, pipeline
    from speakersim.project.model import Project
    from speakersim.project import engines
    doc = ProjectDocument(Project(name="imported"))
    mf = mi.read(DATA / "sealed_box_half.msh")
    roles = {g.name: g.role for g in mf.groups}
    warn = mi.setup_project(doc, DATA / "sealed_box_half.msh", "m", roles,
                            {"woofer front": ("Woofer", "lavoce-wan102.50-8"),
                             "woofer back": ("Woofer", "lavoce-wan102.50-8")}, lib=LIB)
    assert warn == [] and len(doc.project.drivers) == 1
    p = doc.project
    assert p.enclosure.kind == "mesh"
    assert engines.settings(p)["preset"] == "all3d" and engines.exterior(p) == "dtn"
    p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave = 60, 200, 24
    p.sweep.sphere_points = 0
    rec = pipeline.run(doc, name="r", lib=LIB)
    res = pipeline.evaluate_run(doc, rec.id, LIB)
    z = res["drivers"]["Woofer"]["impedance"]
    f = res["freqs"]
    assert f[np.argmax(np.abs(z))] == pytest.approx(107.3, rel=0.03)
    path = tmp_path / "imp.ssim"
    doc.save(path)
    doc2 = ProjectDocument.open(path)
    assert doc2.project.enclosure.kind == "mesh"
    kind, surf = pipeline.enclosure_geometry(doc2)
    assert kind == "stl" and len(surf.faces) > 100
    m2 = pipeline.build_mesh(doc2, pipeline.resolve_drivers(doc2.project, LIB)[0])
    assert m2.info["mirrored"] and m2.tag_area("cone_front_0") == pytest.approx(350e-4, rel=0.02)


def test_other_formats_read_the_same(tmp_path):
    import meshio
    mf = mi.read(DATA / "sealed_box.msh")
    m = meshio.read(DATA / "sealed_box.msh")
    tag = m.cell_data["gmsh:physical"]
    cells = [(b.type, b.data) for b in m.cells]
    vtu = tmp_path / "box.vtu"
    meshio.write(vtu, meshio.Mesh(m.points, cells, cell_data={"region": tag}))
    nas = tmp_path / "box.bdf"
    meshio.write(nas, meshio.Mesh(m.points, cells, cell_data={"nastran:ref": tag}))
    unv = tmp_path / "box.unv"
    _write_unv(unv, m.points, cells, tag, {v[0]: k for k, v in m.field_data.items()})
    sizes = sorted(round(g.size, 6) for g in mf.groups)
    for p in (vtu, nas, unv):
        got = mi.read(p)
        assert sorted(round(g.size, 6) for g in got.groups) == sizes, p.suffix
        assert len(got.tets) == len(mf.tets)
    names = {g.name for g in mi.read(unv).groups}
    assert "woofer front" in names and "air" in names


def _write_unv(path, pts, cells, tags, names):
    """Minimal I-DEAS universal file (2411 nodes, 2412 elements, 2467 groups) for the reader test."""
    L = ["    -1", "  2411"]
    for i, p in enumerate(pts):
        L += [f"{i + 1:10d}         1         1        11", "".join(f"{v:25.16E}" for v in p)]
    L += ["    -1", "    -1", "  2412"]
    groups, k = {}, 0
    for (t, data), tg in zip(cells, tags):
        fe = {"triangle": 91, "tetra": 111}[t]
        for row, g in zip(data, tg):
            k += 1
            L += [f"{k:10d}{fe:10d}         1         1         7{len(row):10d}",
                  "".join(f"{v + 1:10d}" for v in row)]
            groups.setdefault(int(g), []).append(k)
    L += ["    -1", "    -1", "  2467"]
    for g, els in groups.items():
        L += [f"{g:10d}         0         0         0         0         0         0{len(els):10d}", names[g]]
        items = [f"{8:10d}{e:10d}{0:10d}{0:10d}" for e in els]
        L += ["".join(items[i:i + 2]) for i in range(0, len(items), 2)]
    L += ["    -1"]
    Path(path).write_text("\n".join(L) + "\n")


def test_explains_bad_mappings():
    mf = mi.read(DATA / "sealed_box.msh")
    roles = {g.name: g.role for g in mf.groups}
    roles["outer sphere"] = "wall"
    err, _w = mi.check(mf, roles, {"woofer front": 0, "woofer back": 0})
    assert any("exterior boundary" in e for e in err)
    roles = {g.name: g.role for g in mf.groups}
    err, _w = mi.check(mf, roles, {"woofer front": 0})
    assert any("'woofer back' has no driver" in e for e in err)
    with pytest.raises(ValueError, match="tetrahedra|volume mesh"):
        mi.read(DATA / "nothing.stl")
