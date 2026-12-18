"""Physics checks of the analysis layer on the ported-sub example (one shared FEM run)."""
import numpy as np
import pytest

from speakersim.constants import C0, RHO0
from speakersim.drivers import DriverLibrary
from speakersim.geometry import wizard
from speakersim.lumped.reference import vented_box
from speakersim.post.analysis import AnalysisOptions, find_resonances, minimum_phase, smooth_oct
from speakersim.project import ProjectDocument, example_ported_sub
from speakersim.project.pipeline import analyze_run, run


@pytest.fixture(scope="module")
def analysed():
    p = example_ported_sub()
    p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave = 15.0, 200.0, 8
    p.mesh.f_max = 200.0
    p.sweep.damping = {"walls": "rigid"}   # the lumped references are lossless
    doc = ProjectDocument(p)
    rec = run(doc, workers=8)
    res, A = analyze_run(doc, rec.id, AnalysisOptions())
    info = wizard.describe(p.enclosure.params)
    drv = DriverLibrary().get("generic-12-woofer")
    ref = vented_box(drv, info["net_volume"], p.enclosure.params["port"]["radius"], info["port_length"],
                     res["freqs"], V=2.83)
    return res, A, ref, info


@pytest.mark.slow
def test_port_velocity_matches_lumped(analysed):
    res, A, ref, info = analysed
    f = res["freqs"]
    u_fem = A["ports"]["Port"]["velocity_peak_ms"]
    area = np.pi * 0.05 ** 2
    u_ref = np.abs(ref["Up"]) / area * np.sqrt(2)
    near = (f > 25) & (f < 60)  # where the port dominates
    assert np.allclose(u_fem[near], u_ref[near], rtol=0.12)
    # port velocity peaks near tuning
    assert abs(f[np.argmax(u_fem)] - 38) < 6


@pytest.mark.slow
def test_sound_power_matches_monopole_at_low_frequency(analysed):
    res, A, ref, info = analysed
    f = res["freqs"]
    lo = f < 30
    # small source: W = rho w^2 |Q_net|^2 / (4 pi c), with rms Q_net = Uc + Up
    Qn = ref["p"] * (4 * np.pi) / (1j * 2 * np.pi * f * RHO0)  # back out net Q from the 1 m pressure
    W_ref = RHO0 * (2 * np.pi * f) ** 2 * np.abs(Qn) ** 2 / (4 * np.pi * C0)
    dB = 10 * np.log10(A["acoustic"]["power_W"][lo] / W_ref[lo])
    assert np.all(np.abs(dB) < 1.0)
    # omnidirectional at low frequency
    assert np.all(np.abs(A["directivity"]["di"][lo]) < 1.0)
    assert np.all(np.abs(A["directivity"]["listening_window"][lo] - A["frequency"]["spl"][lo]) < 0.5)


@pytest.mark.slow
def test_metrics_and_limits(analysed):
    res, A, ref, info = analysed
    m = A["metrics"]
    assert 30 < m["fb_Woofer"] < 45
    assert m["F3"] is not None and 25 < m["F3"] < 50
    lim = A["limits"]
    assert set(lim["voltage_limits"]) >= {"excursion", "port_velocity"}
    # below tuning the cone excursion limits output (vented-box unloading)
    assert lim["limiting"][0] == "excursion"
    assert np.all(np.isfinite(lim["spl_max"]))
    t = A["time"]
    assert t["impulse"].max() == pytest.approx(1.0, abs=1e-6) or t["impulse"].min() == pytest.approx(-1.0, abs=1e-6)
    assert t["csd"].shape[0] == 40


def test_minimum_phase_of_known_system():
    # 2nd-order high-pass (minimum phase): recovered phase must match the analytic one in-band
    f = np.geomspace(10, 2000, 400)
    s = 1j * f / 100.0
    H = s ** 2 / (s ** 2 + np.sqrt(2) * s + 1)
    mp = minimum_phase(f, np.abs(H))
    band = (f > 40) & (f < 500)
    assert np.allclose(np.degrees(mp[band]), np.degrees(np.unwrap(np.angle(H)))[band], atol=6)


def test_resonance_finder_q():
    f = np.geomspace(10, 1000, 2000)
    f0, Q = 100.0, 5.0
    y = 1 / np.abs(1 + 1j * Q * (f / f0 - f0 / f))
    r = find_resonances(f, y + 0.01, "max")
    assert r and r[0]["f"] == pytest.approx(f0, rel=0.01) and r[0]["Q"] == pytest.approx(Q, rel=0.08)


def test_smoothing_preserves_flat():
    f = np.geomspace(20, 20000, 300)
    assert np.allclose(smooth_oct(f, np.full(300, 80.0), 1 / 3), 80.0)


def test_resonance_finder_survives_bad_axes():
    # non-frequency axes (time, resistance) and NaNs must not raise
    t = np.linspace(-0.01, 0.2, 400)
    assert isinstance(find_resonances(t, np.abs(np.sin(80 * t)) + 0.1, "max"), list)
    f = np.geomspace(10, 100, 50)
    y = np.ones(50); y[10] = np.nan
    assert isinstance(find_resonances(f, y, "max"), list)


def test_low_corner_steps_over_a_notch():
    """A transmission line's half-wave notch (17 dB deep, 2/3 octave wide, above the bass roll-off) is ripple: F3
    is the bass roll-off below it, in the wizard's preview and in the run's metrics alike. The wizard said 'Bass
    extends to about 267 Hz' for a TL that reaches 49 Hz."""
    from speakersim.lumped import preview as pv
    from speakersim.post.analysis import corner_frequencies
    f = np.geomspace(20, 2000, 600)
    x = f / 50.0
    spl = 90 + 20 * np.log10(np.abs(x ** 2 / (1 - x ** 2 + 1j * np.sqrt(2) * x)))   # 2nd-order high-pass, 50 Hz
    notch = 17 * np.exp(-0.5 * (np.log(f / 150) / 0.17) ** 2)
    y = spl - notch
    f3, _ref = pv.f3(f, y, 78.0)
    assert 45 < f3 < 56
    cf = corner_frequencies(f, y, (300, 1000))
    assert 45 < cf["F3"] < 56 and cf["F6"] < cf["F3"]
    # a real roll-off is still found where it is
    assert 45 < pv.f3(f, spl, 78.0)[0] < 56
