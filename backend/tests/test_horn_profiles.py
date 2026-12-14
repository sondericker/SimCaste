"""R-OSSE and free-form waveguide profiles (geometry/horn.py)."""
import numpy as np
import pytest

from speakersim.geometry import horn as hm


def test_rosse_reproduces_the_published_example():
    """Batik, "R-OSSE Acoustic Waveguide" rev. 6, p. 7: R 130, r0 12.7, a0 7.5, a 39, k 1.8, r 0.3, b 0.3, m 0.8,
    q 3.7 gives a waveguide 260 mm wide and "slightly less than 80 mm long". The profile starts at the throat
    radius, ends at R (the auxiliary length L is defined so that it does) and rolls back towards the baffle."""
    x, y, L = hm.rosse_curve(130, 12.7, 39, 7.5, 1.8, 0.3, 0.8, 0.3, 3.7, np.linspace(0, 1, 4001))
    assert y[0] == pytest.approx(12.7, abs=1e-9) and x[0] == pytest.approx(0.0, abs=1e-9)
    assert y[-1] == pytest.approx(130.0, abs=1e-9) and 2 * y.max() == pytest.approx(260.0, abs=1e-6)
    assert 75.0 < x.max() < 80.0                       # 77.7 mm
    assert x[-1] < x.max() - 10                       # the mouth curls back
    # the paper's y1(1) = R condition that defines L
    k1, k2, k3 = (1.8 * 12.7) ** 2, 2 * 1.8 * 12.7 * np.tan(np.radians(7.5)), np.tan(np.radians(39)) ** 2
    assert np.sqrt(k1 + k2 * L + k3 * L * L) - 12.7 * 0.8 == pytest.approx(130.0, abs=1e-9)
    h = hm.Horn(profile="rosse", throat_radius=0.0127, mouth_radius=0.130, rim=0.0)
    assert h.depth == pytest.approx(x.max() / 1000, abs=1e-5) and h.folds_back and h.coverage() == 78.0
    back = hm.Horn.from_record(h.to_record())
    assert back.rosse == h.rosse and back.depth == pytest.approx(h.depth, abs=1e-9)
    # the body's half-section is closed, counter-clockwise and the roll-back is inside it
    P = np.asarray(h.polygon(), float)
    assert 0.5 * np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1]) > 0
    assert not hm.contains(h, np.array([0.015]), np.array([0.02]))[0]         # air inside the waveguide
    assert hm.contains(h, np.array([0.05]), np.array([0.02]))[0]              # solid behind its wall
    assert hm.contains(h, np.array([0.128]), np.array([0.01]))[0]             # body under the rolled-back lip


def test_freeform_profile_csv_round_trip(tmp_path):
    h = hm.Horn(profile="rosse", throat_radius=0.0127, mouth_radius=0.130)
    path = hm.write_profile_csv(h, tmp_path / "profile.csv")
    pts = hm.read_profile_csv(path)
    ff = hm.Horn(profile="freeform", points=pts, rim=0.005)
    assert ff.throat_radius == pytest.approx(0.0127, abs=1e-9) and ff.mouth_radius == pytest.approx(0.130, abs=1e-9)
    assert ff.depth == pytest.approx(h.depth, abs=2e-5) and ff.folds_back
    a, b = np.asarray(h.inner(201)), np.asarray(ff.inner())
    assert np.max(np.abs(a - b)) < 1e-8
    back = hm.Horn.from_record(ff.to_record())
    assert np.max(np.abs(np.asarray(back.points) - np.asarray(ff.points))) < 1e-7
    # a plain monotonic profile in inches with a header and semicolons
    (tmp_path / "in.txt").write_text("x;r\n0;0.5\n1;0.7\n2;1.2\n3;2.5\n", encoding="utf-8")
    g = hm.Horn(profile="freeform", points=hm.read_profile_csv(tmp_path / "in.txt", scale=0.0254))
    assert g.depth == pytest.approx(3 * 0.0254) and not g.folds_back
    assert g.radius_at(np.array([0.0254]))[0] == pytest.approx(0.7 * 0.0254)
    with pytest.raises(ValueError):
        hm.read_profile_csv(tmp_path / "profile.csv", scale=1e-3) and hm.Horn.from_record(
            {"profile": "freeform", "points_mm": [[0, 5], [1, 6]]})


@pytest.mark.slow
def test_rosse_meshes_in_the_2d_solver_and_controls_directivity():
    """The rolled-back body meshes in the 2D solver, and the waveguide narrows the pattern where it should: open
    below its mouth frequency (~420 Hz), then a -6 dB beamwidth held near its 78-degree nominal coverage from
    1 to 12 kHz (computed: 80-110 degrees). Qualitative: the paper's BEM is free-standing, here it is on a baffle."""
    from speakersim.fem import axisym
    h = hm.Horn(profile="rosse", throat_radius=0.0127, mouth_radius=0.130, rim=0.0)
    ang = np.arange(0, 91, 5.0)
    F = np.array([300.0, 1000.0, 4000.0, 12000.0])
    sw = axisym.sweep(axisym.horn_in_baffle(h, None), F, angles_deg=ang)
    lv = 20 * np.log10(np.abs(sw.H[:, :, 0]) / np.abs(sw.H[:, :1, 0]))
    bw = [2 * ang[np.argmax(row < -6)] if (row < -6).any() else 180 for row in lv]
    assert bw[0] == 180
    assert all(60 <= b <= 115 for b in bw[1:]), bw
