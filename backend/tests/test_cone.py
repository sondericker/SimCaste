"""Real cone shapes (geometry/cone.py): Sd-exact geometry, records, the OCC body and the solver's weighted cone loads."""
import math

import numpy as np
import pytest

from speakersim.geometry import cone


@pytest.mark.parametrize("cap", cone.CAP_TYPES)
@pytest.mark.parametrize("profile", cone.PROFILES)
def test_weighted_area_is_sd(cap, profile):
    Sd = 0.0133
    s = cone.estimate(Sd)
    s.cap, s.profile = cap, profile
    g = cone.resolve(s, Sd)
    assert g.weighted_area() == pytest.approx(Sd, rel=1e-9)
    # taper: 1 on the cone, 0 at the frame, 0 in an open centre
    assert g.taper(g.r_cone * 0.99) == 1.0
    assert g.taper(g.r_sur) == pytest.approx(0.0)
    if cap == "none":
        assert g.taper(0.0) == 0.0
    # the profile runs from the axis out to the frame without gaps
    pts = [p for _n, seg in g.segments() for p in seg]
    assert pts[0][0] == 0.0 and pts[-1][0] == pytest.approx(g.r_sur)
    assert g.cavity_volume() > 0


def test_surround_fits_inside_the_frame():
    Sd = 0.0350
    g = cone.resolve(cone.estimate(Sd), Sd, max_outer=math.sqrt(Sd / math.pi) + 0.004)
    assert g.r_sur <= math.sqrt(Sd / math.pi) + 0.004 + 1e-9
    assert g.weighted_area() == pytest.approx(Sd, rel=1e-9)


def test_record_round_trip_and_checks():
    s = cone.estimate(0.02)
    s.source = "measured"
    rec = s.to_record()
    assert "depth_mm" in rec and rec["source"] == "measured"
    back = cone.ConeShape.from_record(rec)
    assert back.depth == pytest.approx(s.depth, abs=1e-6) and back.cap == s.cap
    with pytest.raises(ValueError):
        cone.ConeShape.from_record({**rec, "cap": "banana"})


def test_driver_cone_shape_estimated_or_from_record():
    from speakersim.drivers.model import Driver
    d = Driver(id="x", manufacturer="m", model="x", Sd=0.0133, Fs=40, Qms=4, Qes=0.4, Re=6, Vas=0.03)
    assert d.cone_shape().source == "estimated"
    d.cone = {**cone.estimate(0.0133).to_record(), "source": "datasheet"}
    assert d.cone_shape().source == "datasheet"


def test_occ_body_faces():
    pytest.importorskip("netgen.occ")
    g = cone.resolve(cone.estimate(0.0133), 0.0133)
    shell, motor = cone.occ_body(g, [0, 0, 0.1], [0, 0, 1], 3, 0.015, 0.004)
    names = [f.name for f in shell.faces]
    assert "cone_back_3" in names and "cone_front_3" in names
    assert shell.mass > 0 and motor.mass > 0                     # positive solids (subtracting them keeps the air)
    lo, hi = shell.bounding_box
    assert hi.z <= 0.1 + 1e-6                                    # nothing in front of the frame plane
    mlo, mhi = motor.bounding_box
    assert mlo.z == pytest.approx(0.1 - g.depth_total, abs=1e-6)
    assert mhi.z < 0.1 + g.z_pole_top + 1e-6


def test_air_load_flat_disc_and_real_cone():
    """The air-mass helper: a flat piston in a baffle matches 8/3 rho a^3 within 1 %, and a real cone (cavity in
    front, motor behind) carries more air than the flat disc."""
    pytest.importorskip("netgen.occ")
    from speakersim.fem import airload
    Sd = 0.0133
    a = np.sqrt(Sd / np.pi)
    flat = airload._side_mass([[(0.0, 0.0), (a, 0.0)]], lambda r: np.where(np.asarray(r) <= a * (1 + 1e-6), 1.0, 0.0),
                              Sd, a)
    assert flat == pytest.approx(8 / 3 * 1.2 * a ** 3, rel=0.01)       # curved elements: ~0.03 %
    dM = airload.mass_correction(cone.resolve(cone.estimate(Sd), Sd))
    assert 0.0 < dM < flat


def test_fem_weighted_cone_areas_equal_sd():
    """The solver's real-cone loads integrate to Sd on both sides (projected, taper-weighted), and the default
    stays the flat disc."""
    pytest.importorskip("netgen.occ")
    from speakersim.drivers import DriverLibrary
    from speakersim.fem.solver import FEMModel, Source
    from speakersim.geometry import occ_builder as ob
    from speakersim.geometry.scene import DriverPlacement, MeshSettings

    drv = DriverLibrary().get("generic-6.5-mid")
    a = drv.piston_radius
    W, H, D, t = 0.2, 0.25, 0.18, 0.019
    c = np.array([W / 2 + t, H / 2 + t, D + 2 * t - 0.005])
    box = ob.cut_hole(ob.sealed_box((W, H, D), t), c, [0, 0, 1], a + 0.01, 0.06)
    assert MeshSettings().cone_model == "auto"
    pl = DriverPlacement("w", drv.id, c, [0, 0, 1], a, a + 0.015, 0.01)
    pl.cone = cone.resolve(drv.cone_shape(), drv.Sd, max_outer=a + 0.009, min_depth=0.01)
    mesh = ob.build_air_mesh(box, [pl], MeshSettings(f_max=500))
    fem = FEMModel(mesh, [Source(pl, drv, 0)])
    assert fem.areas["front_0"] == pytest.approx(drv.Sd, rel=0.01)
    assert fem.areas["back_0"] == pytest.approx(drv.Sd, rel=0.01)


@pytest.mark.parametrize("drv_id,box", [("bc-18sw115", (0.449, 0.449, 0.262)),
                                        ("dayton-rs180p-8", (0.17, 0.25, 0.155))])
def test_real_cone_seals_a_sealed_box(drv_id, box):
    """The inside air and the outside air must stay apart. B&C 18in: the frame ring reaches the frame face (its
    14.7 mm roll, mounted as the wizard mounts it, frame face 4.5 mm under the surface of a 19 mm baffle, left a
    0.2 mm slit under the panel). RS180P (open centre, fixed phase plug): the pole was narrower than the cone's
    inner rim, an open annulus to the back of the cone. Both made the sealed box leak like a port."""
    pytest.importorskip("netgen.occ")
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry import occ_builder as ob
    from speakersim.geometry.scene import DriverPlacement, MeshSettings

    drv = DriverLibrary().get(drv_id)
    a = drv.piston_radius
    (W, H, D), t = box, 0.019
    c = np.array([W / 2 + t, H / 2 + t, D + 2 * t - 0.0095])
    pl = DriverPlacement("w", drv.id, c, [0, 0, 1], a, a + 0.015, 0.01)
    box = ob.cut_hole(ob.sealed_box((W, H, D), t), c, [0, 0, 1], pl.seal_radius - 0.005, 0.06)
    pl.cone = cone.resolve(drv.cone_shape(), drv.Sd, max_outer=pl.seal_radius - 0.006, min_depth=0.01,
                           mounting_depth=drv.mounting_depth)
    mesh = ob.build_air_mesh(box, [pl], MeshSettings(f_max=200))
    T = np.asarray(mesh.tets)[:, :4]
    faces = np.sort(np.vstack([T[:, [0, 1, 2]], T[:, [0, 1, 3]], T[:, [0, 2, 3]], T[:, [1, 2, 3]]]), axis=1)
    owner = np.tile(np.arange(len(T)), 4)
    _u, inv, cnt = np.unique(faces, axis=0, return_inverse=True, return_counts=True)
    inv = inv.ravel()
    o = np.argsort(inv)
    k, ow = inv[o], owner[o]
    same = k[1:] == k[:-1]
    g = coo_matrix((np.ones(int(same.sum())), (ow[:-1][same], ow[1:][same])), shape=(len(T), len(T)))
    n, _lab = connected_components(g, directed=False)
    assert n == 2


def test_stl_route_builds_the_real_cone():
    """STL models: the rebuilt surface carries the curved cone (shell + motor) in a plain sealed box, and the tagged
    cone triangles, weighted by the surround taper and projected on the axis, add up to Sd on both sides."""
    pytest.importorskip("manifold3d")
    trimesh = pytest.importorskip("trimesh")
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry import stl_repair as sr
    from speakersim.geometry.scene import DriverPlacement

    drv = DriverLibrary().get("generic-6.5-mid")
    a = drv.piston_radius
    W, H, D, t = 0.22, 0.30, 0.20, 0.019
    outer = trimesh.creation.box((W + 2 * t, H + 2 * t, D + 2 * t))
    outer.apply_translation([W / 2 + t, H / 2 + t, D / 2 + t])
    inner = trimesh.creation.box((W, H, D))
    inner.apply_translation([W / 2 + t, H / 2 + t, D / 2 + t])
    inner.invert()
    box = trimesh.util.concatenate([outer, inner])
    c = np.array([W / 2 + t, H / 2 + t, D + 1.5 * t])
    pl = DriverPlacement("w", drv.id, c, [0, 0, 1], a, a + 0.015, t)
    pl.cone = cone.resolve(drv.cone_shape(), drv.Sd, max_outer=a + 0.009, min_depth=t)
    out, log = sr.rebuild(box, h=0.03, placements=[pl], holes=[(c, [0, 0, 1], pl.seal_radius - 0.005, 3 * t)])
    assert out.is_watertight
    assert any("real cone shape (front" in x for x in log)
    cls = out.metadata["cls"]
    cen, nrm, area = out.triangles_center, out.face_normals, out.area_faces
    r = np.linalg.norm((cen - c)[:, :2], axis=1)
    for k, sign in ((1, 1), (2, -1)):
        sel = cls == k
        weighted = float((area[sel] * (sign * nrm[sel, 2]) * pl.cone.taper(r[sel])).sum())
        assert weighted == pytest.approx(drv.Sd, rel=0.015)
    # the motor sits behind the cone, inside the box (a wall, untagged)
    deep = cen[:, 2] < c[2] - 0.6 * t + pl.cone.z_back + 0.002
    assert deep.any() and (cls[deep] == 0).all()


def test_curved_mesh_is_exact_on_a_ball():
    """Curved (second-order) elements from netgen: a ball's volume is right to ~0.1 % instead of ~9 % straight."""
    occ = pytest.importorskip("netgen.occ")
    from skfem import Basis, ElementTetP2, Functional
    from speakersim.fem.solver import _curved
    from speakersim.mesh.acoustic_mesh import from_netgen
    from skfem import MeshTet
    ng = occ.OCCGeometry(occ.Sphere(occ.Pnt(0, 0, 0), 1.0)).GenerateMesh(maxh=0.5)
    mesh = from_netgen(ng, np.zeros(3), 1.0, curved=True)
    assert mesh.edge_points is not None and len(mesh.edge_points)
    m1 = MeshTet(mesh.points.T.copy(), mesh.tets.T.copy())
    one = Functional(lambda w: 1.0 + 0 * w.x[0])
    vol = lambda m: one.assemble(Basis(m, ElementTetP2(), intorder=4)) / (4 / 3 * np.pi) - 1   # noqa: E731
    assert abs(vol(m1)) > 0.05
    assert abs(vol(_curved(m1, mesh))) < 0.005


def test_curved_mesh_folds_are_caught_in_both_mirror_halves():
    """netgen's tets are left-handed, a mirrored half's right-handed: _curved treats both alike, keeps well-curved
    boundary tets in both, and straightens a folded tet in either (a fold made the run stop in skfem's inverse map)."""
    occ = pytest.importorskip("netgen.occ")
    from types import SimpleNamespace
    from skfem import Basis, ElementTetP2, Functional, MeshTet
    from speakersim.fem.solver import _curved
    from speakersim.mesh.acoustic_mesh import from_netgen
    ng = occ.OCCGeometry(occ.Sphere(occ.Pnt(0, 0, 0), 1.0)).GenerateMesh(maxh=0.5)
    mesh = from_netgen(ng, np.zeros(3), 1.0, curved=True)
    one = Functional(lambda w: 1.0 + 0 * w.x[0])
    vol = lambda m: one.assemble(Basis(m, ElementTetP2(), intorder=4)) / (4 / 3 * np.pi) - 1   # noqa: E731
    flip = np.array([-1.0, 1.0, 1.0])
    mirrored = SimpleNamespace(edge_nodes=mesh.edge_nodes, edge_points=np.asarray(mesh.edge_points) * flip)
    for pts, src in ((mesh.points, mesh), (mesh.points * flip, mirrored)):
        m1 = MeshTet(pts.T.copy(), mesh.tets.T.copy())
        assert abs(vol(_curved(m1, src))) < 0.005
        # fold one boundary tet: pull a curved edge's midpoint far through the tet
        ep = np.asarray(src.edge_points, float).copy()
        a_, b_ = np.asarray(src.edge_nodes)[0]
        mid = 0.5 * (pts[a_] + pts[b_])
        ep[0] = mid - 3.0 * (ep[0] - mid) * 40
        mc = _curved(m1, SimpleNamespace(edge_nodes=src.edge_nodes, edge_points=ep))
        assert np.allclose(mc.doflocs[:, :m1.p.shape[1]], m1.p)
        Basis(mc, ElementTetP2())                   # assembles (the inverse map would fail on a fold)


def test_air_load_axisymmetric_matches_3d():
    """The air-mass helper's axisymmetric solve (what runs use) and its 3D solve agree on a real cone's front and
    on its back with the motor in front of it (within 1.5 %)."""
    pytest.importorskip("netgen.occ")
    from speakersim.fem import airload
    Sd = 0.0133
    g = cone.resolve(cone.estimate(Sd), Sd)
    ze, tau = g.z_edge, g.thickness
    front = [[(r, z - ze) for r, z in p] for n, p in g.segments(n_roll=5) if n != "pole"]
    back = [[(r, -(z - ze)) for r, z in p] for n, p in g.segments(n_roll=5) if n != "pole"]
    zp = lambda z: -(z - (ze - tau))     # noqa: E731
    motor = [(0.0, zp(g.z_back)), (g.r_mag, zp(g.z_back)), (g.r_mag, zp(g.z_mag_top)),
             (g.r_pole, zp(g.z_mag_top)), (g.r_pole, zp(g.z_pole_top)), (0.0, zp(g.z_pole_top))]
    for pieces, extra in ((front, None), (back, motor)):
        m2 = airload._side_mass_axi(pieces, g.taper, Sd, g.r_sur, extra=extra)
        m3 = airload._side_mass(pieces, g.taper, Sd, g.r_sur, extra=extra)
        assert m2 == pytest.approx(m3, rel=0.015)


def test_cone_model_auto_rule_and_migration():
    """Automatic cone model: the real shape when the 3D range reaches ka = 0.5 or the driver takes >= 2 % of a
    wizard box's air, else the flat disc; "real" / "flat" force it, a phase plug always gets the real shape; old
    files with real_cones on load as "real", others as automatic."""
    from speakersim.project import Project, pipeline as pp
    from speakersim.project.examples import sealed_bookshelf
    from speakersim.project.model import Project as P
    p = sealed_bookshelf()
    p = p if isinstance(p, Project) else p[0]
    p.sweep.engines = {"preset": "fast"}
    pls, drvs = pp.resolve_drivers(p)
    pl, drv = pls[0], drvs[0]
    f_shape = pp.shape_matters_from(drv.piston_radius)
    assert 290 < f_shape < 330                                 # 10" woofer: ka = 0.6 at ~310 Hz
    p.sweep.f_max, p.sweep.fem_fmax = 2000.0, 400.0
    g, why = pp.cone_choice(p, drv, pl)
    assert g is not None and "3D FEM range" in why
    p.sweep.fem_fmax = 120.0                                   # 3D range stops at ~134 Hz: volume share decides
    g, why = pp.cone_choice(p, drv, pl)
    share = pp.cone_choice(p, drv, pl, device=True)[0].displaced_volume() / pp._box_volume(p)
    assert (g is not None) == (share >= pp.CONE_VOLUME), (why, share)
    p.mesh.cone_model = "flat"
    assert pp.cone_choice(p, drv, pl)[0] is None
    assert pp.cone_choice(p, drv, pl, device=True)[0] is not None
    p.mesh.cone_model = "real"
    assert pp.cone_choice(p, drv, pl)[0] is not None
    d = p.to_dict()
    d["mesh"].pop("cone_model"); d["mesh"]["real_cones"] = True
    assert P.from_dict(d).mesh.cone_model == "real"
    d["mesh"]["real_cones"] = False
    assert P.from_dict(d).mesh.cone_model == "auto"


def test_cone_flex_ring_frequency_and_weights():
    """Cone flex: the ring frequency reproduces Adams (Audio 1981): a 16 cm, 60 deg paper cone flexes from ~1.8
    kHz, aluminium ~5 kHz; ring areas add up to Sd; below the onset the rings move with the coil, above it the
    edge falls off first and the coil carries less mass."""
    import math
    a = 0.08
    sh = cone.ConeShape(depth=(a - 0.02) / math.tan(math.radians(60)), cap_radius=0.02, cap_height=0.0, cap="flat",
                        vc_radius=0.02)
    assert abs(cone.resolve(sh, math.pi * a * a).flex_onset() - 1800) < 100
    sh.material = "aluminium"
    assert abs(cone.resolve(sh, math.pi * a * a).flex_onset() - 5000) < 500
    from speakersim.drivers.library import DriverLibrary
    drv = DriverLibrary().get("generic-6.5-mid")
    g = cone.resolve(drv.cone_shape(), drv.Sd)
    assert g.ring_areas().sum() == pytest.approx(drv.Sd, rel=1e-9)
    lo, hi = g.ring_weights(0.1 * g.flex_onset()), g.ring_weights(4 * g.flex_onset())
    assert np.all(np.abs(np.abs(lo) - 1) < 0.02) and np.all(np.abs(np.angle(lo)) < 0.15)    # rigid, a small lag
    assert abs(hi[-1]) < 0.1 and abs(hi[0]) == 1.0
    assert np.all(g.ring_weights(g.flex_onset()).imag <= 1e-12)                       # lags: the cone absorbs
    rec = g.flex_record()
    assert abs(cone.flex_mass_factor(rec, 50.0)[0] - 1) < 0.02                    # ~rigid at 50 Hz
    m_hi = cone.flex_mass_factor(rec, 4 * g.flex_full())[0]
    assert cone.FLEX_RIGID < abs(m_hi) < 0.5 and m_hi.imag < 0
    with pytest.raises(ValueError):
        cone.ConeShape(depth=0.01, cap_radius=0.01, cap_height=0, material="unobtainium").check()


def test_curved_profile_meets_the_surround_at_an_angle():
    from dataclasses import replace
    from speakersim.drivers import DriverLibrary
    d = DriverLibrary().get("generic-6.5-mid")
    s = d.cone_shape()
    gs = cone.resolve(s, d.Sd, max_outer=d.piston_radius + 0.009)
    gc = cone.resolve(replace(s, profile="curved"), d.Sd, max_outer=d.piston_radius + 0.009)
    pts = dict(gc.segments(n_cone=41))["cone"]
    z = [p[1] for p in pts]
    assert all(b >= a - 1e-12 for a, b in zip(z, z[1:]))              # rises monotonically to the rim
    cos_rim, cos_coil = gc._cone_slope(gc.r_cone - 1e-4), gc._cone_slope(gc.r_hole + gc.r_cap + 1e-4)
    assert cos_rim > 0.05 and cos_coil > cos_rim                       # steep at the coil, not flat at the rim
    assert 0.3 * gs.flex_onset() < gc.flex_onset() < gs.flex_onset()   # the flatter rim flexes earlier
    assert gc.cavity_volume() < gs.cavity_volume()
