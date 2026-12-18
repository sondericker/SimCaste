"""Openings on imported models (`tessellate.opening_spots`) and seating a driver from outside
(`placement.seat_from_outside`): a hollow box with a round hole in its front wall, and a slanted inner wall with two
slots that fires into a horn-like space open at the front."""
import numpy as np
import pytest

trimesh = pytest.importorskip("trimesh")
pytest.importorskip("manifold3d")

from speakersim.geometry import placement  # noqa: E402
from speakersim.geometry.tessellate import opening_spots, tessellate_trimesh  # noqa: E402


def _box(lo, hi):
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    b = trimesh.creation.box(extents=hi - lo)
    b.apply_translation((lo + hi) / 2)
    return b


def _hollow_with_hole():
    """0.4 m cube, 20 mm walls, a 100 mm hole in the front (+z) wall at (0.2, 0.2)."""
    outer = _box([0, 0, 0], [0.4, 0.4, 0.4])
    inner = _box([0.02, 0.02, 0.02], [0.38, 0.38, 0.38])
    hole = trimesh.creation.cylinder(radius=0.05, height=0.1, sections=48)
    hole.apply_translation([0.2, 0.2, 0.39])
    return trimesh.boolean.difference([outer, inner, hole], engine="manifold")


def _slanted_wall_with_slots():
    """A closed back box with a 45° wall in front of it holding two slots; the wall faces a space open at +z."""
    back = trimesh.boolean.difference([_box([0, 0, 0], [0.4, 0.3, 0.2]), _box([0.02, 0.02, 0.02], [0.38, 0.28, 0.18])],
                                      engine="manifold")
    wall = _box([-0.15, 0, -0.009], [0.15, 0.3, 0.009])
    for y in (0.11, 0.19):
        slot = _box([-0.06, y - 0.02, -0.05], [0.06, y + 0.02, 0.05])
        wall = trimesh.boolean.difference([wall, slot], engine="manifold")
    rot = trimesh.transformations.rotation_matrix(np.radians(-45), [0, 1, 0])
    wall.apply_transform(rot)
    wall.apply_translation([0.2, 0, 0.35])
    return trimesh.util.concatenate([back, wall])


def test_a_round_hole_in_a_front_wall_fires_out_of_the_box():
    s = tessellate_trimesh(_hollow_with_hole())
    spots = opening_spots(s)
    assert spots, "the hole was not found"
    sp = spots[0]
    assert np.allclose(sp["center"][:2], [0.2, 0.2], atol=0.005)
    assert abs(sp["center"][2] - 0.39) < 0.004                 # middle of the 20 mm wall
    assert sp["fire"][2] > 0.99                                # out of the box, not into it
    assert abs(sp["wall"] - 0.02) < 0.003
    assert abs(sp["diameter"] - 0.1) < 0.006
    assert not sp["slots"]


def test_slots_in_a_slanted_wall_make_one_spot_centred_between_them():
    s = tessellate_trimesh(_slanted_wall_with_slots())
    spots = [sp for sp in opening_spots(s) if sp["count"] >= 2 and abs(sp["fire"][1]) < 0.1]
    assert spots, "the slot pair was not grouped"
    sp = spots[0]
    assert sp["slots"]
    assert abs(sp["center"][1] - 0.15) < 0.005                 # between the two slots
    f = sp["fire"]
    assert abs(abs(f[0]) - np.sqrt(0.5)) < 0.03 and abs(f[2] - np.sqrt(0.5)) < 0.03   # 45°, toward the open side


def test_seat_from_outside_ignores_face_winding():
    m = _hollow_with_hole()
    flipped = m.copy()
    flipped.faces = flipped.faces[:, ::-1]                     # every face wound the wrong way
    for mesh in (m, flipped):
        got = placement.seat_from_outside(mesh.vertices, mesh.faces, [0.1, 0.1, 0.5], [0, 0, 1.0])
        assert got is not None
        c, depth = got
        assert abs(c[2] - 0.39) < 0.002                        # middle of the front wall
        assert abs(depth - 0.1) < 0.002
