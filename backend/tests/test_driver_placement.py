"""Driver placement helpers: rotation about X/Y/Z and seating a driver in a wall."""
import numpy as np
import pytest
import trimesh

from speakersim.geometry.orient import direction_text, rotate_about
from speakersim.geometry.placement import seat_on_wall


def test_rotate_about_axes():
    assert np.allclose(rotate_about([0, 0, 1], "y", 90), [1, 0, 0])
    assert np.allclose(rotate_about([0, 0, 1], "x", 90), [0, -1, 0])
    assert np.allclose(rotate_about([1, 0, 0], "z", 90), [0, 1, 0])
    v = rotate_about(rotate_about([0, 0, 1], "x", 15), "x", -15)
    assert np.allclose(v, [0, 0, 1])


def test_direction_text():
    assert direction_text([0, 0, 1]) == "straight to the front"
    assert direction_text([0, 1, 0]) == "straight up"
    assert "tilted +15°" in direction_text(rotate_about([0, 0, 1], "x", -15))


def _box():
    o = trimesh.creation.box(extents=(0.4, 0.3, 0.25))
    i = trimesh.creation.box(extents=(0.362, 0.262, 0.212))
    i.invert()
    return trimesh.util.concatenate([o, i])


def test_seat_on_wall_middle_of_front_panel():
    m = _box()
    for z0 in (0.02, 0.3):                                  # from inside the box or from in front of it
        c = seat_on_wall(m.vertices, m.faces, [0.05, 0.02, z0], [0, 0, 1])
        assert c == pytest.approx([0.05, 0.02, (0.125 + 0.106) / 2], abs=1e-6)


def test_seat_on_wall_none_when_pointing_at_nothing():
    m = _box()
    assert seat_on_wall(m.vertices, m.faces, [1.0, 1.0, 1.0], [0, 0, 1]) is None


def test_mount_on_surface_behind_and_front():
    from speakersim.geometry.placement import mount_on_surface
    c, a = mount_on_surface([0, 0, 0.1], [0, 0, 1], "behind", 0.02)
    assert np.allclose(a, [0, 0, -1]) and np.allclose(c, [0, 0, 0.11])     # cone face on the surface, firing in
    box = trimesh.creation.box(extents=(0.4, 0.4, 0.2))
    c, a = mount_on_surface([0, 0, 0.1], [0, 0, 1], "front", 0.02, box.vertices, box.faces, default_wall=0.018)
    assert np.allclose(a, [0, 0, 1]) and abs(c[2] - 0.091) < 1e-6           # middle of an 18 mm wall by default


def test_stl_mesh_cache_key_follows_the_inputs(tmp_path):
    """The cached STL air mesh is reused only while the model, the drivers and the mesh settings are unchanged."""
    from dataclasses import replace

    from speakersim.geometry.scene import DriverPlacement, MeshSettings
    from speakersim.project import pipeline as pp
    from speakersim.project.io import ProjectDocument
    box = trimesh.creation.box(extents=(0.3, 0.3, 0.3))
    f = tmp_path / "b.stl"
    box.export(f)
    doc = ProjectDocument()
    doc.project.enclosure.kind = "stl"
    doc.project.enclosure.asset = doc.add_asset(f)
    pl = DriverPlacement("W", "x", np.zeros(3), np.array([0, 0, 1.0]), 0.05, 0.065)
    s = MeshSettings(f_max=300.0)
    k0 = pp._stl_mesh_key(doc, [pl], s, [])
    assert k0 == pp._stl_mesh_key(doc, [pl], s, [])
    moved = DriverPlacement("W", "x", np.array([0.001, 0, 0]), np.array([0, 0, 1.0]), 0.05, 0.065)
    assert pp._stl_mesh_key(doc, [moved], s, []) != k0
    assert pp._stl_mesh_key(doc, [pl], replace(s, voxel_pitch=0.004), []) != k0
