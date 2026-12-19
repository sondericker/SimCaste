"""Openings on imported models (`geometry.openings`) and seating a driver from outside
(`placement.seat_from_outside`): a hollow box with a round hole in its front wall, and a slanted inner wall with two
slots that fires into a horn-like space open at the front."""
import numpy as np
import pytest

trimesh = pytest.importorskip("trimesh")
pytest.importorskip("manifold3d")

from speakersim.geometry import openings as op  # noqa: E402
from speakersim.geometry import placement  # noqa: E402
from speakersim.geometry.tessellate import tessellate_trimesh  # noqa: E402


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
    spots = op.holes(s)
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
    spots = [sp for sp in op.holes(s) if sp["count"] >= 2 and abs(sp["fire"][1]) < 0.1]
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


def _two_way(kind):
    """A 0.2 x 0.4 x 0.25 m box, 18 mm walls; a 140 mm hole and, 150 mm above it, a 50 mm hole in the front (+z).
    "rebate": 3 mm deep rings around them; "marked": 1 mm recesses in a solid front instead of holes."""
    cuts = [_box([0.018, 0.018, 0.018], [0.182, 0.382, 0.232])]
    for y, r in ((0.12, 0.07), (0.27, 0.025)):
        rings = [(r, 0.001 if kind == "marked" else 0.05)] + ([(r + 0.01, 0.003)] if kind == "rebate" else [])
        for rad, depth in rings:
            c = trimesh.creation.cylinder(radius=rad, height=2 * depth, sections=64)
            c.apply_translation([0.1, y, 0.25])
            cuts.append(c)
    return tessellate_trimesh(trimesh.boolean.difference([_box([0, 0, 0], [0.2, 0.4, 0.25]), *cuts],
                                                         engine="manifold"))


@pytest.mark.parametrize("kind", ["plain", "rebate", "marked"])
def test_woofer_and_tweeter_holes_stay_apart_at_their_real_size(kind):
    hs = op.holes(_two_way(kind))
    assert [round(h["diameter"], 2) for h in hs] == [0.14, 0.05]       # not one hole between them, rebate not added
    for h, y in zip(hs, (0.12, 0.27)):
        assert h["round"] and h["outside"] and h["fire"][2] > 0.99
        assert np.allclose(h["center"], [0.1, y, 0.241], atol=0.003)
        assert h["through"] == (kind != "marked")


def test_match_picks_the_hole_that_fits():
    big, small = op.holes(_two_way("plain"))
    assert op.match(big, 0.145) < 0.1 and op.match(small, 0.145) is None
    assert op.match(small, 0.07) is not None and op.match(big, 0.07) is None
    assert op.match(big, 0.145, fire=[0, 0, -1.0]) is None             # the speaker fires the other way


def test_every_wall_of_a_box_is_a_panel_once():
    s = tessellate_trimesh(trimesh.boolean.difference([_box([0, 0, 0], [0.3, 0.4, 0.5]),
                                                       _box([0.02] * 3, [0.28, 0.38, 0.48])], engine="manifold"))
    ps = op.panels(s)
    assert len(ps) == 6 and all(p["outside"] and abs(p["wall"] - 0.02) < 1e-3 for p in ps)
    assert len({tuple(int(x) for x in np.round(p["fire"])) for p in ps}) == 6        # each once, each firing out


def test_clicking_reaches_the_wall_behind():
    s = tessellate_trimesh(_hollow_with_hole())
    hs = op.holes(s)
    o, d = [0.08, 0.08, 1.0], [0, 0, -1.0]
    near, far = op.click(s, o, d, hs), op.click(s, o, d, hs, skip=1)
    assert abs(near["center"][2] - 0.39) < 2e-3 and near["fire"][2] > 0.99
    assert abs(far["center"][2] - 0.01) < 2e-3 and far["fire"][2] > 0.99      # facing the click
    assert op.click(s, o, d, hs, skip=2) is None
    assert op.click(s, [0.21, 0.2, 1.0], d, hs) is hs[0]                      # inside a rim: that hole
    assert op.click(s, [2.0, 2.0, 1.0], d, hs) is None


def test_moving_and_flipping_a_place():
    p = op.surface_place(tessellate_trimesh(_hollow_with_hole()), [0.08, 0.08, 0.4], [0, 0, 1.0])
    q = op.moved(p, 0.01, 0.02, flip=True)
    assert np.allclose(q["center"] - p["center"], [0.01, 0.02, 0], atol=1e-6)
    assert q["fire"][2] < -0.99 and q["front"][2] < q["back"][2]
