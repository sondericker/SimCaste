"""The collision check (geometry/collide.py) and the shape fixes that keep netgen meshing: plug outlines as splines
with blunted needle tips, mounting holes clear of covers and of slivers."""
import math

import numpy as np
import pytest

from speakersim.geometry import collide
from speakersim.geometry import device as dv
from speakersim.geometry import horn as hm
from speakersim.geometry import occ_builder as ob
from speakersim.geometry.scene import DriverPlacement


def _box():
    """A 30 x 40 x 25 cm box, wall 19 mm (front panel at z = 0.25 + 2 * 0.019)."""
    return ob.sealed_box((0.30, 0.40, 0.25)), 0.25 + 2 * 0.019


def _holes(box, pls):
    for pl in pls:
        box = ob.cut_hole(box, pl.center, pl.axis, pl.seal_radius - 0.005, 0.06)
    return box


def _tweeter(label, x, y, z_front, horn=None):
    a = 0.0127
    return DriverPlacement(label=label, driver_id="x", center=np.array([x, y, z_front - 0.0095]),
                           axis=np.array([0.0, 0.0, 1.0]), radius=a, seal_radius=a + 0.015, one_sided=True,
                           horn=horn)


def test_overlapping_horns_and_off_panel_driver():
    box, zf = _box()
    h = hm.starting_horn(0.0127, 90.0)
    R = hm.outer_radius(h)
    pls = [_tweeter("T1", 0.169, 0.2, zf, h), _tweeter("T2", 0.169 + 1.5 * R, 0.2, zf, h)]
    issues = collide.check(pls, _holes(box, pls), units="mm")
    ov = [i for i in issues if i.kind == "overlap"]
    assert ov and "T1's horn runs into T2's horn" in ov[0].message and "cm³" in ov[0].message
    # a driver floating off the cabinet: an error that names it, in the user's units
    lost = _tweeter("Lost", 0.169, 1.0, zf)
    issues = collide.check([pls[0], lost], _holes(box, pls), units="in")
    err = [i for i in issues if i.level == "error"]
    assert err and err[0].kind == "off_panel" and "Lost isn't mounted" in err[0].message and " in " in err[0].message


def test_frames_close_together_are_not_a_sliver_but_horns_are_nudged():
    box, zf = _box()
    a = 0.0127
    pls = [_tweeter("T1", 0.10, 0.2, zf), _tweeter("T2", 0.10 + 2 * (a + 0.015) + 0.001, 0.2, zf)]
    assert not [i for i in collide.check(pls, box) if i.kind == "near"]       # solid wall between two frames
    h = hm.starting_horn(a, 90.0)
    R = hm.outer_radius(h)
    pls = [_tweeter("T1", 0.169, 0.2, zf, h), _tweeter("T2", 0.169 + 2 * R + 0.0007, 0.2, zf, h)]
    near = [i for i in collide.check(pls, box) if i.kind == "near"]
    assert near and near[0].nudge
    moved = collide.apply_nudges(pls, near)
    assert moved and pls[0].center[0] < 0.169                                  # pushed away from T2
    # a horn a hair past the cabinet's side edge: nudged clear (outward, the smaller move)
    edge = _tweeter("E", R - 0.0003, 0.2, zf, h)
    ed = [i for i in collide.check([edge], box) if i.kind == "edge"]
    assert ed and abs(ed[0].nudge[0][0]) < 0.003


def test_vanes_at_the_throat_cover_part_of_the_exit():
    box, zf = _box()
    r = hm.starting_rect_horn(0.0127)
    r.cells_w, r.cells_h, r.vane_start = 2, 2, 0.0
    pl = _tweeter("T", 0.169, 0.2, zf, r)
    issues = collide.check([pl], _holes(box, [pl]))
    b = [i for i in issues if i.kind == "blocked"]
    assert b and "start the vanes deeper" in b[0].message


def test_plug_outline_needle_blunted_and_volume_kept():
    # a needle: base 13 mm radius, tip on the axis 110 mm up
    P = [(0.0, 0.0), (0.013, 0.0)] + [(0.013 * (1 - (z / 0.11) ** 2), z) for z in np.linspace(0.005, 0.11, 30)]
    Q = dv.blunt_apexes(P)
    assert Q[-1][0] == 0.0 and Q[-1][1] < 0.11 and abs(Q[-1][1] - Q[-2][1]) < 1e-12    # flat top at the neighbour
    import netgen.occ as occ
    s = dv.revolve_outline(occ, P)
    assert s.mass == pytest.approx(dv.revolved_volume(Q), rel=0.01)
    assert len(s.faces) <= 6                              # splines, not a stack of thin conical bands
    # near-duplicate points are merged (a micrometre step makes a face netgen can't mesh)
    R = dv.blunt_apexes([(0.0, 0.0), (0.01, 0.0), (0.01, 0.005), (0.010003, 0.005002), (0.0, 0.006)])
    assert len(R) == 4


def test_hole_kept_clear_of_a_cover_chamber():
    from speakersim.geometry import cover as cv
    from speakersim.project.pipeline import hole_radius
    a = 0.0825
    pl = DriverPlacement(label="W", driver_id="x", center=np.zeros(3), axis=np.array([0, 0, 1.0]), radius=a,
                         seal_radius=a + 0.015)
    pl.cover = cv.starting_cover(a)
    pl.cover.chamber_radius = pl.seal_radius - 0.005 + 0.0001          # 0.1 mm from the hole's wall
    r = hole_radius(pl)
    assert abs(r - pl.cover.chamber_radius) >= 0.00075 - 1e-9 and r < pl.seal_radius


def test_bare_piston_wider_than_the_default_ball():
    from speakersim.fem import axisym
    d = axisym.horn_in_baffle(None, a=0.0825)
    assert d.R > 0.0825


def test_shaped_horn_is_seated_on_the_baffle_face():
    """A horn-shaped shell starting inside the panel (the wizard seats drivers mid-wall) crashed netgen where the
    panel's face cut it at a glancing angle: it is moved out onto the face; a block horn is left where it is."""
    import dataclasses
    box, zf = _box()
    h = hm.starting_horn(0.0127, 90.0)
    shaped = dataclasses.replace(h, shell=0.004)
    assert shaped.shaped and not h.shaped
    pl = _tweeter("T", 0.15, 0.2, zf - 0.0045, shaped)
    sink = zf - float(pl.front_center[2])
    assert 1e-4 < sink < 0.01
    seat = [i for i in collide.check([pl], _holes(box, [pl])) if i.kind == "seat"]
    assert seat and seat[0].nudge
    collide.apply_nudges([pl], seat)
    assert abs(float(pl.front_center[2]) - zf) < 1e-6          # (OCC boxes are 0.1 µm loose)
    block = _tweeter("B", 0.15, 0.2, zf - 0.0045, h)
    assert not [i for i in collide.check([block], _holes(box, [block])) if i.kind == "seat"]
