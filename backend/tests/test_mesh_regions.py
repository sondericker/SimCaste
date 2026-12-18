"""Air regions of a mesh: a driver closed in by the cabinet is caught before the solve (mesh.sealed_in)."""
import numpy as np
import pytest


def _mesh(inside: bool):
    pytest.importorskip("netgen.occ")
    from speakersim.geometry import occ_builder as ob
    from speakersim.geometry.scene import DriverPlacement, MeshSettings
    W, H, D, t = 0.2, 0.3, 0.2, 0.019
    a = 0.05
    if inside:      # a piston floating in the middle of the sealed box: both of its sides face the box air
        c = np.array([W / 2 + t, H / 2 + t, D / 2 + t])
        box = ob.sealed_box((W, H, D), t)
    else:           # mounted in the front panel through a hole
        c = np.array([W / 2 + t, H / 2 + t, D + 1.5 * t])
        box = ob.cut_hole(ob.sealed_box((W, H, D), t), c, [0, 0, 1], a + 0.01, 0.06)
    pl = DriverPlacement("w", "x", c, [0, 0, 1], a, a + 0.015, 0.01)
    return ob.build_air_mesh(box, [pl], MeshSettings(f_max=300))


def test_a_driver_closed_in_by_the_cabinet_is_found():
    m = _mesh(inside=True)
    assert len(set(m.air_regions().tolist())) == 2
    assert m.sealed_in(1) == [0]


def test_a_mounted_driver_reaches_the_outside():
    m = _mesh(inside=False)
    assert m.sealed_in(1) == []
