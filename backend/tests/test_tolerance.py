"""Driver tolerance study (post/tolerance.py): Monte Carlo over the T/S data of a stored run."""
import math
import warnings

import numpy as np
import pytest

from speakersim.drivers import DriverLibrary
from speakersim.geometry import wizard, wizard_design as wd
from speakersim.post import tolerance as tol

LIB = DriverLibrary()


@pytest.fixture(scope="module")
def sealed():
    """A sealed box with the generic 12" woofer, run in the Instant engine on a fine grid (48 per octave)."""
    from speakersim.project import ProjectDocument, pipeline
    from speakersim.project.model import DriverInstance, EnclosureSpec, Project
    d = LIB.get("generic-12-woofer")
    c = wd.recommended("sealed", d)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        params, insts, _ = wd.build(c, d)
    p = Project(name="tol", enclosure=EnclosureSpec(kind="wizard", params=params),
                drivers=[DriverInstance(**i) for i in insts])
    p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave = 15, 400, 48
    p.sweep.engines = {**p.sweep.engines, "preset": "instant"}
    doc = ProjectDocument(p)
    rec = pipeline.run(doc, name="t", lib=LIB)
    return doc, rec.id, d, wizard.describe(params)["net_volume"]


def _peak(f, z):
    """Frequency of the impedance maximum, refined by a parabola in log f."""
    k = int(np.argmax(z))
    x = np.log(f[k - 1:k + 2])
    a, b, _ = np.polyfit(x, z[k - 1:k + 2], 2)
    return float(np.exp(-b / (2 * a)))


def test_zero_spread_is_the_nominal_response(sealed):
    doc, rid, _, _ = sealed
    spec = tol.ToleranceSpec(spread={k: 0.0 for k in tol.SPREAD}, n=3)
    r = tol.study(doc, rid, spec, lib=LIB)
    assert r["n"] == 3
    for k, nom in r["nominal"].items():
        assert np.allclose(r["samples"][k], nom[None, :], rtol=1e-9, atol=1e-9, equal_nan=True), k
        lo, mid, hi = r["bands"][k]
        assert np.allclose(lo, nom, equal_nan=True) and np.allclose(hi, nom, equal_nan=True)


def test_perturb_keeps_the_driver_consistent():
    d = LIB.get("generic-12-woofer")
    fac = {"Fs": 1.1, "Vas": 0.9, "Qms": 1.15, "Qes": 0.92, "Re": 1.05, "Le": 1.0}
    q = tol.perturb(d, fac)
    w = 2 * math.pi
    Fs0 = 1 / (w * math.sqrt(d.Mms * d.Cms))
    assert 1 / (w * math.sqrt(q.Mms * q.Cms)) == pytest.approx(1.1 * Fs0, rel=1e-12)
    assert q.Cms == pytest.approx(0.9 * d.Cms, rel=1e-12)
    assert w * q.Fs * q.Mms / q.Rms == pytest.approx(1.15 * w * Fs0 * d.Mms / d.Rms, rel=1e-12)
    assert w * q.Fs * q.Mms * q.Re / q.Bl ** 2 == pytest.approx(0.92 * w * Fs0 * d.Mms * d.Re / d.Bl ** 2, rel=1e-12)
    assert q.Sd == d.Sd and q.Mmd - d.Mmd == pytest.approx(q.Mms - d.Mms)
    assert d.Fs != q.Fs                                        # the library's driver is untouched


def test_sealed_fc_spread_matches_the_analytic_propagation(sealed):
    """Spread only Fs (+-10 %) and Vas (+-15 %): each sample's resonance follows the lumped sealed box,
    fc = sqrt((1/Cms + 1/Cab) / (Mms - D)) / 2 pi, Cab = Vb / (rho c^2 Sd^2). D is the air-load mass the box takes
    away (the cone's back no longer radiates into free air): one number, from the NOMINAL fc only. The textbook
    Fs sqrt(1 + Vas/Vb) leaves D out and so under-predicts the spread (here by 9 %: d ln fc / d ln Fs is Mms /
    (Mms - D) = 1.08, not 1). Gate: the spread of fc agrees within 3 %, every sample within 0.5 %."""
    from speakersim.constants import C0, RHO0
    doc, rid, d, vb = sealed
    spec = tol.ToleranceSpec(spread={"Fs": 0.10, "Vas": 0.15}, n=150, seed=7)
    r = tol.study(doc, rid, spec, lib=LIB)
    f = r["f"]
    zkey = next(k for k in r["samples"] if k.startswith("Impedance"))
    fc0 = _peak(f, r["nominal"][zkey])
    sim = np.array([_peak(f, z) for z in r["samples"][zkey]]) / fc0
    lab = next(iter(r["factors"][0]))
    w = 2 * math.pi
    cab = vb / (RHO0 * C0 ** 2 * d.Sd ** 2)
    fs0 = 1 / (w * math.sqrt(d.Mms * d.Cms))
    D = d.Mms - (1 / d.Cms + 1 / cab) / (w * fc0) ** 2
    assert 0 < D < 2 * d.air_load_mass()                    # a plausible air-load mass, not a fudge factor

    def fc_an(fs_f, vas_f):
        cms = d.Cms * vas_f
        mms = 1 / ((w * fs0 * fs_f) ** 2 * cms)
        return math.sqrt((1 / cms + 1 / cab) / (mms - D)) / w
    an = np.array([fc_an(x[lab]["Fs"], x[lab]["Vas"]) for x in r["factors"]]) / fc_an(1.0, 1.0)
    assert np.std(sim) == pytest.approx(np.std(an), rel=0.03)
    assert np.max(np.abs(sim - an)) < 0.005
    lo, mid, hi = r["bands"][zkey]
    assert np.all(lo <= mid + 1e-12) and np.all(mid <= hi + 1e-12)


def test_batch_draw_is_shared_and_parts_vary(sealed):
    rng = np.random.default_rng(3)
    spec = tol.ToleranceSpec(parts=True)
    ch = [{"name": "Low", "network": [{"type": "series_L", "L": 2e-3, "dcr": 0.3}, {"type": "shunt_C", "C": 30e-6}]}]
    out = tol.perturb_parts(ch, rng, spec)
    assert ch[0]["network"][0]["L"] == 2e-3                 # the original stays
    L, C = out[0]["network"][0]["L"], out[0]["network"][1]["C"]
    assert 0.95 * 2e-3 <= L <= 1.05 * 2e-3 and 0.95 * 30e-6 <= C <= 1.05 * 30e-6 and L != 2e-3
    assert out[0]["network"][0]["dcr"] == 0.3
    f = [tol.draw(np.random.default_rng(5), tol.ToleranceSpec(distribution="normal")) for _ in range(2)]
    assert f[0] == f[1]                                        # same seed, same draw
    assert all(abs(v - 1) <= 1.5 * tol.SPREAD[k] + 1e-12 for k, v in f[0].items())
