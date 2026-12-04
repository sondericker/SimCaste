"""STL check and rebuild (geometry/stl_repair.py): SketchUp-style meshes become clean, closed, mesher-ready surfaces."""
import numpy as np
import pytest
import trimesh

from speakersim.geometry import stl_builder as sb
from speakersim.geometry import stl_repair as sr
from speakersim.geometry.scene import DriverPlacement, MeshSettings


def hollow_box(outer=(0.40, 0.30, 0.25), wall=0.019):
    """A sealed box: outer shell plus an inward-facing inner shell (the cavity)."""
    o = trimesh.creation.box(extents=outer)
    i = trimesh.creation.box(extents=[e - 2 * wall for e in outer])
    i.invert()
    return trimesh.util.concatenate([o, i])


def needle_split(m, n=40, t=1e-3, seed=0):
    """Split n edges very near one end (keeps the surface closed, adds needle triangles like SketchUp exports)."""
    rng = np.random.default_rng(seed)
    V = [v for v in m.vertices]
    F = [list(f) for f in m.faces]
    for _ in range(n):
        fi = int(rng.integers(len(F)))
        f = F[fi]
        a, b = f[0], f[1]
        other = [j for j, g in enumerate(F) if j != fi and a in g and b in g]
        if len(other) != 1:
            continue
        V.append(V[a] + t * (V[b] - V[a]))
        x = len(V) - 1
        for j in (fi, other[0]):
            g = F[j]
            k = [q for q in range(3) if {g[q], g[(q + 1) % 3]} == {a, b}][0]
            p, q, r = g[k], g[(k + 1) % 3], g[(k + 2) % 3]
            F[j] = [p, x, r]
            F.append([x, q, r])
    return trimesh.Trimesh(np.array(V), np.array(F), process=False)


def test_check_finds_slivers():
    m = needle_split(hollow_box())
    r = sr.check(m)
    assert r["watertight"] and r["slivers"] > 10
    assert any("thin triangles" in p for p in r["problems"])
    assert sr.check(hollow_box())["ok"]


def test_rebuild_sliver_box():
    m = needle_split(hollow_box())
    out, log = sr.rebuild(m, h=0.03, pitch=0.006)
    k = sr.check(out)
    assert out.is_watertight and k["non_manifold_edges"] == 0
    assert k["worst_aspect"] < 15
    # axis-aligned walls are snapped back onto the model: the volume is (nearly) exact
    assert abs(out.volume) == pytest.approx(abs(hollow_box().volume), rel=0.01)
    assert out.volume > 0                                  # outward normals
    assert any("snap" in s or "moved" in s for s in log)


def test_rebuild_merges_overlapping_bodies():
    a = trimesh.creation.box(extents=(0.3, 0.2, 0.2))
    b = trimesh.creation.box(extents=(0.2, 0.3, 0.2))
    m = trimesh.util.concatenate([a, b])                   # two closed bodies that overlap
    out, _log = sr.rebuild(m, h=0.03, pitch=0.005)
    union = 0.3 * 0.2 * 0.2 + 0.2 * 0.3 * 0.2 - 0.2 * 0.2 * 0.2
    assert out.is_watertight
    assert abs(out.volume) == pytest.approx(union, rel=0.02)


def test_rebuild_model_with_a_gap():
    m = hollow_box()
    big = np.argsort(-m.area_faces)[:1]                   # cut one triangle out of an outer face
    keep = np.setdiff1d(np.arange(len(m.faces)), big)
    gap = trimesh.Trimesh(m.vertices.copy(), m.faces[keep].copy(), process=False)
    out, log = sr.rebuild(gap, h=0.03, pitch=0.006)
    assert out.is_watertight
    assert sr.check(out)["worst_aspect"] < 15


def test_voxel_surface_is_manifold_for_diagonal_cubes():
    s = np.zeros((4, 4, 4), bool)
    s[1, 1, 1] = s[2, 2, 1] = True                         # touch along an edge only
    s[1, 2, 2] = True                                      # and at a corner
    s = sr.make_manifold(s)
    V, F = sr.voxel_surface(s, np.zeros(3), 0.01)
    m = trimesh.Trimesh(V, F, process=False)
    k = sr.check(m)
    assert m.is_watertight and k["non_manifold_edges"] == 0
    assert m.volume == pytest.approx(s.sum() * 1e-6)


def test_voxelize_keeps_wall_thickness():
    m = hollow_box()
    solid, _origin = sr.voxelize(m, 0.005)
    assert solid.sum() * 0.005 ** 3 == pytest.approx(abs(m.volume), rel=0.06)


def test_stl_air_mesh_with_driver():
    m = needle_split(hollow_box())
    pl = DriverPlacement(label="W", driver_id="x", center=np.array([0.0, 0.0, 0.125 - 0.005]),
                         axis=np.array([0.0, 0.0, 1.0]), radius=0.06, seal_radius=0.075)
    log = []
    mesh = sb.build_air_mesh(m, [pl], MeshSettings(f_max=300.0), log=log,
                             holes=[(pl.center, pl.axis, pl.seal_radius - 0.005, 0.06)])
    sd = np.pi * 0.06 ** 2
    assert mesh.tag_area("cone_front_0") == pytest.approx(sd, rel=0.05)
    assert mesh.tag_area("cone_back_0") == pytest.approx(sd, rel=0.05)
    assert mesh.info["route"] == "stl-rebuild" and log


def test_rebuild_rejects_an_empty_model():
    with pytest.raises(sr.RepairError):
        sr.rebuild(trimesh.Trimesh(np.zeros((0, 3)), np.zeros((0, 3), int), process=False), pitch=0.005)


def test_cavity_shell_keeps_its_orientation():
    m = hollow_box()
    m.faces = m.faces[:, ::-1]                             # everything inside out
    c = sr._clean(m)
    assert c.volume == pytest.approx(abs(hollow_box().volume), rel=1e-6)


def _rot(deg):
    a = np.radians(deg)
    return np.array([[np.cos(a), -np.sin(a), 0, 0], [np.sin(a), np.cos(a), 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])


def test_tilted_driver_gets_exact_cone_faces():
    """A driver at 45 degrees (not along a grid axis): its cone faces are put in exactly, with the true Sd."""
    m = needle_split(hollow_box())
    m.apply_transform(_rot(45))
    a = np.array([np.cos(np.radians(45)), np.sin(np.radians(45)), 0.0])          # the +x wall, turned 45 degrees
    pl = DriverPlacement(label="W", driver_id="x", center=a * (0.2 - 0.0095), axis=a, radius=0.06,
                         seal_radius=0.075)
    out, log = sr.rebuild(m, h=0.03, pitch=0.006, placements=[pl])
    cls = out.metadata["cls"]
    sd = np.pi * 0.06 ** 2
    assert out.area_faces[cls == 1].sum() == pytest.approx(sd, rel=0.005)
    assert out.area_faces[cls == 2].sum() == pytest.approx(sd, rel=0.005)
    assert out.is_watertight and any("gap" in s for s in log)


def test_driver_behind_slotted_panel():
    """A driver against the back of a panel with slots fires through them: the air gap in front of the cone links
    it to the slots, and the cone keeps its full area."""
    box = hollow_box()
    panel = trimesh.creation.box(extents=(0.019, 0.26, 0.21))                    # inner baffle across the box
    slots = [trimesh.creation.box(extents=(0.05, 0.02, 0.10), transform=trimesh.transformations.translation_matrix(
        (0, y, 0))) for y in (-0.03, 0.03)]
    import manifold3d as mf

    def M(t):
        return mf.Manifold(mf.Mesh64(vert_properties=np.asarray(t.vertices, float),
                                     tri_verts=np.asarray(t.faces, np.uint64)))
    p = M(panel) - M(slots[0]) - M(slots[1])
    mm = p.to_mesh64()
    model = trimesh.util.concatenate([box, trimesh.Trimesh(mm.vert_properties[:, :3], mm.tri_verts)])
    t = sr.plug_thickness(DriverPlacement("W", "x", np.zeros(3), np.array([1.0, 0, 0]), 0.05, 0.065), 0.005)
    from speakersim.geometry.placement import mount_on_surface
    c, ax = mount_on_surface([-0.0095, 0, 0], [-1, 0, 0], "behind", t)
    pl = DriverPlacement("W", "x", np.array(c), np.array(ax), radius=0.05, seal_radius=0.065)
    fit = sr.driver_fit(model, [pl], pitch=0.005)
    assert all(ok for _l, ok, _m in fit) and "slots" in fit[0][2]
    out, _log = sr.rebuild(model, h=0.03, pitch=0.005, placements=[pl])
    sd = np.pi * 0.05 ** 2
    assert out.area_faces[out.metadata["cls"] == 1].sum() == pytest.approx(sd, rel=0.005)


def _slotted_model():
    import manifold3d as mf
    box = hollow_box()
    panel = trimesh.creation.box(extents=(0.019, 0.26, 0.21))
    slots = [trimesh.creation.box(extents=(0.05, 0.02, 0.10), transform=trimesh.transformations.translation_matrix(
        (0, y, 0))) for y in (-0.03, 0.03)]

    def M(t):
        return mf.Manifold(mf.Mesh64(vert_properties=np.asarray(t.vertices, float),
                                     tri_verts=np.asarray(t.faces, np.uint64)))
    mm = (M(panel) - M(slots[0]) - M(slots[1])).to_mesh64()
    return trimesh.util.concatenate([box, trimesh.Trimesh(mm.vert_properties[:, :3], mm.tri_verts)])


def test_driver_mounted_behind_panel_keeps_the_slots():
    """Mounted behind a panel: the driver placed in the middle of the panel is seated against its back, the panel
    and its slots are left as modelled (not replaced by the driver disc), and the cone keeps its full area."""
    from speakersim.geometry.placement import seat_behind_panel
    model = _slotted_model()
    pl = DriverPlacement("W", "x", np.array([0.002, 0, 0]), np.array([1.0, 0, 0]), radius=0.05, seal_radius=0.065,
                         behind=True)
    c = seat_behind_panel(model.vertices, model.faces, pl.center, pl.axis, pl.radius, pl.thickness)
    assert c is not None and c[0] + pl.thickness / 2 == pytest.approx(-0.0095, abs=1e-6)   # front face on the back
    pl.center = np.array(c)
    fit = sr.driver_fit(model, [pl], pitch=0.005)
    assert all(ok for _l, ok, _m in fit) and "openings" in fit[0][2]
    out, _log = sr.rebuild(model, h=0.03, pitch=0.005, placements=[pl])
    sd = np.pi * 0.05 ** 2
    cls = out.metadata["cls"]
    assert out.area_faces[cls == 1].sum() == pytest.approx(sd, rel=0.005)
    assert out.area_faces[cls == 2].sum() == pytest.approx(sd, rel=0.005)
    bar, slot = [0.004, 0.0, 0.0], [0.004, 0.03, 0.0]     # in the panel's front half: wood between the slots, a slot
    assert list(out.contains([bar, slot])) == [True, False]


def test_behind_panel_driver_away_from_the_panel_is_reported():
    model = _slotted_model()
    pl = DriverPlacement("W", "x", np.array([-0.045, 0, 0]), np.array([1.0, 0, 0]), radius=0.05, seal_radius=0.065,
                         behind=True)
    fit = sr.driver_fit(model, [pl], pitch=0.005)
    assert not fit[0][1] and "Seat against the panel" in fit[0][2]


def test_buried_driver_is_reported():
    m = trimesh.creation.box(extents=(0.3, 0.3, 0.3))                            # a solid block: no air inside
    pl = DriverPlacement("W", "x", np.zeros(3), np.array([0, 0, 1.0]), 0.05, 0.065)
    assert not all(ok for _l, ok, _m in sr.driver_fit(m, [pl], pitch=0.006))
    with pytest.raises(sr.RepairError, match="no air"):
        sr.rebuild(m, pitch=0.006, placements=[pl])


def test_hollow_board_is_filled():
    """A board the outside-in flood got into (through a gap in a SketchUp model) comes back as solid wood: rays in
    six directions vote its inside back in; a big chamber is never filled this way."""
    pitch = 0.004
    board = trimesh.creation.box(extents=(0.30, 0.20, 0.0254))
    lo = board.bounds[0] - 3 * pitch
    shape = tuple(np.ceil((board.bounds[1] + 3 * pitch - lo) / pitch).astype(int))
    from speakersim.geometry.stl_builder import _grid_centers
    ax = _grid_centers(lo, pitch, shape)
    X, Y, Z = np.meshgrid(*ax, indexing="ij")
    inside = (np.abs(X) < 0.15) & (np.abs(Y) < 0.10) & (np.abs(Z) < 0.0127)
    from scipy import ndimage
    hollow = inside & ~ndimage.binary_erosion(inside)            # skins only: the flood got inside
    assert not hollow[shape[0] // 2, shape[1] // 2, shape[2] // 2]
    out = sr.fill_hollow_boards(board, hollow, lo, pitch, max_wall=0.03)
    assert out[shape[0] // 2, shape[1] // 2, shape[2] // 2]
    assert out.sum() >= inside.sum() * 0.95
    box = hollow_box()                                            # a sealed chamber: thick air, never filled
    lo2 = box.bounds[0] - 3 * pitch
    sh2 = tuple(np.ceil((box.bounds[1] + 3 * pitch - lo2) / pitch).astype(int))
    walls, o2 = sr.voxelize(box, pitch, pad_cells=0, bounds=(box.bounds[0] - 3 * pitch, box.bounds[1] + 3 * pitch))
    out2 = sr.fill_hollow_boards(box, walls, o2, pitch, max_wall=0.03)
    assert out2.sum() == pytest.approx(walls.sum(), rel=0.05)
