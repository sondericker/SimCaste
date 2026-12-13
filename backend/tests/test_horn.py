"""Round horns / waveguides: profiles, records, the axisymmetric solve against exact and 1-D references."""
import math
from dataclasses import replace

import numpy as np
import pytest

from speakersim.constants import C0, RHO0
from speakersim.fem import axisym
from speakersim.geometry import horn as hm


def test_profiles_record_and_shape():
    h = hm.Horn(profile="os", throat_radius=0.0127, mouth_radius=0.08, length=0.06, rim=0.01, roundover=0.005)
    assert hm.Horn.from_record(h.to_record()) == h
    for prof in hm.PROFILES:
        g = replace(h, profile=prof)
        z = np.linspace(0, g.depth, 50)
        r = g.radius_at(z)
        assert r[0] == pytest.approx(g.throat_radius, rel=1e-3) and r[-1] == pytest.approx(g.mouth_radius, rel=1e-3)
        assert np.all(np.diff(r) >= -1e-12)                             # flares out
        P = np.array(g.polygon())
        area = 0.5 * np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])
        assert area > 0 and P[:, 1].min() == pytest.approx(0.0) and P[:, 1].max() == pytest.approx(g.depth)
    t = replace(h, profile="tractrix")                                 # length follows from the radii
    s = math.sqrt(t.mouth_radius ** 2 - t.throat_radius ** 2)
    assert t.depth == pytest.approx(t.mouth_radius * math.log((t.mouth_radius + s) / t.throat_radius) - s)
    assert t.cutoff() == pytest.approx(343.0 / (2 * math.pi * t.mouth_radius))
    st = hm.starting_horn(0.0127, 90.0)
    assert st.coverage() == pytest.approx(90.0, abs=4.0) and not st.fit(0.0127)
    assert st.fit(0.03)                                                # throat narrower than the driver
    with pytest.raises(ValueError):
        hm.Horn(throat_radius=0.05, mouth_radius=0.04).check_values()


def _flush(h, R=0.3):
    """The horn sunk into an infinite baffle (mouth in the baffle plane), driven by a piston filling the throat,
    lossless: the case Webster's equation describes."""
    L = h.depth
    pieces = [[(0.0, -L), (h.throat_radius, -L)], [(float(h.radius_at(z)), z - L) for z in np.linspace(0, L, 81)]]
    return axisym.AxiDesign(axisym.profile_in_baffle(pieces, R, 0, fixed=(1,), spline=False), R, True,
                            [axisym.AxiSource(0)], wall_losses=False)


class _Tube(hm.Horn):
    def radius_at(self, z):
        return np.full_like(np.asarray(z, float), self.throat_radius)


def test_tube_resonance_matches_the_exact_line():
    """A flanged tube driven by a piston: the first impedance peak at c / 4 L' (Webster is exact for a tube), the
    same for two outer radii (the mesh resolves the tube however coarse the wavelength allows)."""
    a, L = 0.0127, 0.25
    t = _Tube(profile="conical", throat_radius=a, mouth_radius=a * 1.001, length=L)
    f = np.linspace(310, 350, 41)
    ref = f[np.argmax(hm.webster_throat_impedance(t, f).real)]
    for R in (0.3, 0.6):
        za = axisym.sweep(_flush(t, R), f, ppw=10).Za[:, 0, 0]
        assert f[np.argmax(za.real)] == pytest.approx(ref, abs=2.0)     # 1 Hz steps; flanged vs piston end


def test_exponential_horn_against_webster():
    h = hm.Horn(profile="exponential", throat_radius=0.0127, mouth_radius=0.1, length=0.25)
    f = np.array([250.0, 300.0, 3000.0, 4000.0])
    z = axisym.sweep(_flush(h), f, ppw=8).Za[:, 0, 0] / (RHO0 * C0 * math.pi * h.throat_radius ** 2)
    w = hm.webster_throat_impedance(h, f)
    assert np.all(z[:2].real < 0.05) and np.all(w[:2].real < 0.05)    # below the 451 Hz cut-off: no load
    assert np.allclose(z[2:], w[2:], rtol=0.1)                          # well above: rho c / S, both


def test_waveguide_gives_on_axis_gain():
    """A 90-degree OS waveguide on a 1" exit: more level on axis than the bare exit in the baffle, from where the
    mouth takes control up, and a narrower beam (45 degrees down relative to on axis)."""
    h = hm.starting_horn(0.0127, 90.0)
    f = np.array([4000.0, 8000.0])
    ang = (0.0, 60.0)
    wg = axisym.sweep(axisym.horn_in_baffle(h), f, angles_deg=ang).H[:, :, 0]
    flat = replace(h, mouth_radius=0.0128, length=1e-3, rim=0.001)        # no horn: the exit in the baffle
    bare = axisym.sweep(axisym.horn_in_baffle(flat, R=0.12), f, angles_deg=ang).H[:, :, 0]
    gain = 20 * np.log10(np.abs(wg[:, 0]) / np.abs(bare[:, 0]))
    assert np.all(gain > 3.0)
    off_wg = 20 * np.log10(np.abs(wg[:, 1]) / np.abs(wg[:, 0]))
    off_bare = 20 * np.log10(np.abs(bare[:, 1]) / np.abs(bare[:, 0]))
    assert np.all(off_wg < off_bare)
