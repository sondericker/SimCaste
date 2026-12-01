"""Wizard engine: every type sizes, builds, and reports sane numbers (fast, no FEM)."""
import numpy as np
import pytest

from speakersim.drivers import DriverLibrary
from speakersim.geometry import wizard, wizard_design as wd
from speakersim.lumped import preview as pv

LIB = DriverLibrary()


@pytest.mark.parametrize("kind,did", [("sealed", "generic-12-woofer"), ("ported", "generic-12-woofer"),
                                      ("tl", "generic-15-sub"), ("tl", "lavoce-wan102.50-8"),
                                      ("bandpass4", "generic-10-woofer")])
def test_recommended_design_builds(kind, did):
    d = LIB.get(did)
    c = wd.recommended(kind, d)
    if kind in ("ported", "bandpass4"):
        wd.fit_port(c, d)
    p, insts, info = wd.build(c, d)
    assert info["driver_fits"] and len(insts) == 1
    if kind in ("sealed", "ported"):
        assert info["net_volume"] == pytest.approx(c.volume, rel=0.02)
    if kind == "ported":
        assert info["fb"] == pytest.approx(c.fb, rel=0.01) and info["port_fits"]
    if kind == "tl":
        assert info["line_length"] == pytest.approx(c.line_length, rel=0.03)
    solid = wizard.build_solid(p)
    assert len(list(solid.solids)) >= 1
    probes = wizard.default_probes(p)
    assert probes
    pr = wd.predict(c, d)
    assert np.all(np.isfinite(pr["spl"])) and pr["f3"] is not None


def test_alignment_formulas():
    d = LIB.get("generic-12-woofer")
    s = pv.suggest("sealed", d)
    # Qtc = Qts * sqrt(1 + Vas/Vb) must come out at 0.707
    assert d.Qts * np.sqrt(1 + d.Vas / s["volume"]) == pytest.approx(0.707, rel=1e-3)
    t = pv.suggest("tl", d)
    assert t["line_length"] == pytest.approx(343.2 / (4 * d.Fs), rel=1e-6)


def test_preview_sealed_matches_reference_model():
    from speakersim.lumped.reference import closed_box
    d = LIB.get("generic-12-woofer")
    r = pv.predict("sealed", d, {"volume": 0.03})
    ref = closed_box(d, 0.03, r["f"])
    assert np.allclose(r["spl"], 20 * np.log10(np.abs(ref["p"]) / 20e-6))


def test_tl_quarter_wave_reinforcement():
    # the line mouth output must peak near the quarter-wave frequency of the line
    d = LIB.get("generic-15-sub")
    L = 2.0
    r = pv.predict("tl", d, {"line_length": L, "line_area": d.Sd, "line_loss": 0.01})
    f = r["f"]
    m = (f > 20) & (f < 80)
    fq = 343.2 / (4 * L)
    v = r["port_v_peak"]
    assert abs(f[m][np.argmax(v[m])] - fq) / fq < 0.25


@pytest.mark.parametrize("fold", ["horizontal", "vertical"])
@pytest.mark.parametrize("orient", ["down", "up"])
def test_paraflex_wizard_sizes_both_tunings(fold, orient):
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry import wizard, wizard_design as wd
    drv = DriverLibrary().get("hovorka-thesis-15")
    c = wd.recommended("paraflex", drv)
    c.pf_fold, c.pf_orientation = fold, orient
    p, insts, info = wd.build(c, drv)
    inst = insts[0]
    assert abs(info["fb"] / c.fb - 1) < 0.03 and abs(info["f_quarter"] / c.f_htr - 1) < 0.05
    assert info["ltr_length"] > info["htr_length"] > info["shared_length"]
    assert info["driver_fits"] and wizard._pf_geom(p)["ok"]
    assert inst["axis"][1] == (1 if orient == "up" else -1)
    assert len(list(wizard.build_solid(p).solids)) >= 1
    pr = wd.predict(c, drv, info=info)
    f, spl = pr["f"], pr["spl"]
    band = (f > 0.7 * c.fb) & (f < 1.5 * c.fb)
    assert spl[band].max() > spl[f < 0.4 * c.fb].max() + 10  # the low line resonance lifts the bass


@pytest.mark.parametrize("kind", ["sealed", "ported"])
def test_outer_dimensions_are_exact_and_keep_the_tuning(kind):
    import warnings
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry import wizard_design as wd
    d = DriverLibrary().get("generic-12-woofer")
    c = wd.recommended(kind, d)
    fb = c.fb
    for want in ((0.40, 0.60, 0.45), (0.50, 0.50, 0.50), (0.38, 0.90, 0.40)):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            wd.set_outer_dims(c, d, None, want)
            got = wd.outer_dims(c, d)
            _, _, info = wd.build(c, d)
        assert np.allclose(got, want, atol=5e-4) and c.fixed_dims
        assert abs(info["net_volume"] - c.volume) / c.volume < 0.01
        if kind == "ported":
            assert abs(info["fb"] - fb) < 0.5
