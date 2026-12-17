"""Mirror symmetry (improvement plan A1): mirrored meshes and the split solve give the whole model's answer."""
import numpy as np
import pytest

from speakersim.drivers import DriverLibrary
from speakersim.fem import symmetry
from speakersim.fem.simulation import Observation, log_frequencies, release_reduced, run_sweep
from speakersim.fem.solver import FEMModel, Source
from speakersim.geometry import occ_builder as ob
from speakersim.geometry.scene import DriverPlacement, MeshSettings

W, H, D, T = 0.40, 0.30, 0.25, 0.019


def _box(xs, brace=None, f_max=250.0):
    """A sealed box with a 10 cm woofer at each x (from the centre), high on the baffle (left / right symmetry
    only); brace: a post off the centre plane."""
    import netgen.occ as occ
    drv = DriverLibrary().get("lavoce-wan102.50-8")
    solid = ob.sealed_box((W, H, D), T)
    cx, cy, zb = W / 2 + T, H / 2 + T + 0.04, D + 1.5 * T
    pls = []
    for i, dx in enumerate(xs):
        c = (cx + dx, cy, zb)
        solid = ob.cut_hole(solid, c, (0, 0, 1), 0.06, 0.1)
        pls.append(DriverPlacement(f"w{i}", drv.id, c, (0, 0, 1), 0.05, 0.068, thickness=0.01))
    if brace is not None:
        solid = solid + occ.Box(occ.Pnt(cx + brace, T, 0.1), occ.Pnt(cx + brace + 0.03, T + 0.12, 0.13))
    mesh = ob.build_air_mesh(solid, pls, MeshSettings(f_max=f_max))
    obs = Observation(np.array([cx, cy, D + 2 * T]), np.array([0, 0, 1.0]), np.array([0, 1.0, 0]),
                      r_eval=max(3.0, 2 * mesh.domain_radius))
    return mesh, [Source(pl, drv, i) for i, pl in enumerate(pls)], obs


def _volume(mesh):
    v = mesh.points[mesh.tets]
    return np.abs(np.einsum("ij,ij->i", np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0]), v[:, 3] - v[:, 0])).sum() / 6


def _compare(model, obs, freqs, tol_db=1e-6, tol_z=1e-7, method="cluster"):
    """The split solve against the whole solve on the same mesh; returns the split run."""
    a = run_sweep(model, freqs, obs, method=method)
    release_reduced(model)
    ps, model._sym_parts = model._sym_parts, None         # the same model, solved whole
    b = run_sweep(model, freqs, obs, method=method)
    release_reduced(model)
    model._sym_parts = ps
    assert "symmetry" in a.timings and "symmetry" not in b.timings
    assert np.abs(20 * np.log10(np.abs(a.H) / np.abs(b.H))).max() < tol_db
    assert (np.abs(a.Za - b.Za) / np.abs(b.Za)).max() < tol_z
    return a


def test_mirrored_mesh_matches_the_geometry(monkeypatch):
    mesh, _src, _obs = _box([0.0])
    assert [a for a, _c in mesh.info["mirror"]] == [0]
    monkeypatch.setenv("SIMCASTE_SYMMETRY", "off")
    whole, _src, _obs = _box([0.0])
    assert "mirror" not in whole.info
    assert _volume(mesh) == pytest.approx(_volume(whole), rel=0.03)        # both inscribe the same sphere
    assert sorted(mesh.tag_names) == sorted(whole.tag_names)
    for t in ("wall", "cone_front_0", "cone_back_0"):
        assert mesh.tag_area(t) == pytest.approx(whole.tag_area(t), rel=0.01)


@pytest.mark.parametrize("exterior", ["dtn", "sphere"])
def test_driver_on_the_plane_needs_one_half(exterior):
    mesh, src, obs = _box([0.0])
    model = FEMModel(mesh, src, boundary_losses=True, exterior=exterior, f_top=250.0)
    r = _compare(model, obs, log_frequencies(30.0, 250.0, 8))
    (part,) = model._sym_parts
    assert part.signs == (1,)
    assert part.ndofs < 0.56 * model.ndofs
    assert r.timings["symmetry"] == [part.ndofs]


def test_mirrored_pair_is_solved_as_even_and_odd():
    mesh, src, obs = _box([-0.1, 0.1])
    model = FEMModel(mesh, src, boundary_losses=True, exterior="dtn", f_top=250.0)
    r = _compare(model, obs, log_frequencies(30.0, 250.0, 8))
    even, odd = model._sym_parts
    assert (even.signs, odd.signs) == ((1,), (-1,))
    assert len(even.active) == len(odd.active) == 1           # one right-hand side each serves both drivers
    assert even.ndofs + odd.ndofs == model.ndofs
    assert np.allclose(r.Za[:, 0, 0], r.Za[:, 1, 1], rtol=1e-6)
    _compare(model, obs, log_frequencies(30.0, 250.0, 8), 0.005, 1e-5, "reduced")      # within the sweep's tolerance


def test_two_planes_give_a_quarter():
    import validate_sealed_box as v
    _drv, mesh, model, obs, _Vb, _t = v.build(f_max=250.0)
    assert len(mesh.info["mirror"]) == 2
    _compare(model, obs, np.array([40.0, 100.0, 180.0]))
    (part,) = model._sym_parts
    assert part.ndofs < 0.32 * model.ndofs


def test_asymmetric_parts_are_solved_whole():
    mesh, _src, _obs = _box([0.0], brace=0.05)
    assert "mirror" not in mesh.info                          # a brace on one side
    mesh, _src, _obs = _box([0.06])
    assert "mirror" not in mesh.info                          # a driver off the centre


def test_fill_on_one_side_is_solved_whole():
    from speakersim.materials.damping import polyester_fill
    mesh, src, obs = _box([0.0])
    cen = mesh.points[mesh.tets].mean(axis=1)
    inside = np.all((cen > T) & (cen < [W + T, H + T, D + T]), axis=1)
    mesh.foam_materials = [polyester_fill(10.0)]
    mesh.tet_region = np.where(inside & (cen[:, 0] < W / 2 + T), 1, 0)
    model = FEMModel(mesh, src, exterior="dtn", f_top=250.0)
    assert symmetry.parts(model) is None
    mesh.tet_region = np.where(inside, 1, 0)                  # the same fill on both sides splits again
    assert symmetry.parts(FEMModel(mesh, src, exterior="dtn", f_top=250.0)) is not None


def test_bem_splits_every_box_into_eighths():
    """The BEM on a box separates about its three centre planes, wherever the drivers sit: same answer, N / 8
    unknowns per system. A surface without the symmetry is solved whole."""
    from speakersim.fem import bem as B
    pat = [{"center": [0.13, 0.25, 0.28], "normal": [0, 0, 1], "kind": "disc", "radius": 0.06, "area": np.pi * 0.06 ** 2},
           {"center": [0.0, 0.1, 0.1], "normal": [-1, 0, 0], "kind": "rect", "half": (0.03, 0.02), "axes": (1, 2),
            "area": 0.0024}]
    s = B.box_surface([0, 0, 0], [0.22, 0.36, 0.28], B.mesh_size(1000.0), pat)
    vn = np.zeros((s.N, 2), complex)
    for k in (0, 1):
        vn[s.patch == k, k] = s.scale[k]
    assert len(B.mirror_maps(s)) == 3
    a = B.solve_surface(s, 900.0, vn)
    s._mirror = []
    b = B.solve_surface(s, 900.0, vn)
    assert np.abs(a - b).max() < 1e-10 * np.abs(b).max()
    del s._mirror
    s2 = B.Surface(s.V * (1 + 0.05 * s.V[:, :1]), s.F, s.patch)           # tapered along x: no x plane
    assert len(B.mirror_maps(s2)) < 3
