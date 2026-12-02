"""Box damping: lining surface impedance, where lining and fill go, and their effect on the FEM."""
import numpy as np

from speakersim.materials import damping as D


def test_lining_impedance_physics():
    foam = D._material("pu-foam-light")
    f = np.array([50.0, 300.0, 1000.0, 3000.0])
    a1 = D.absorption(foam, 0.0254, f)
    a2 = D.absorption(foam, 0.0508, f)
    assert np.all(np.diff(a1) > 0) and np.all(a2[:3] > a1[:3])      # thicker and higher = more absorption
    assert a1[0] < 0.05 and 0.6 < a2[2] < 0.95                       # thin layers do little in the bass
    zs = D.surface_impedance(foam, 0.0254, 20.0)
    assert abs(zs) > 50 * 413 and zs.imag < 0                        # nearly rigid (compliant) at low frequency


def test_fill_material_from_packing():
    s = [D.polyester_fill(D.FILLS[k][1]).sigma for k in ("loose", "medium", "tight")]
    assert s[0] < s[1] < s[2]
    assert abs(s[1] - 25.989 * 16 ** 1.404) < 1e-6                   # Garai & Pompoli (2005)


def test_zones_on_wizard_designs():
    from speakersim.geometry import wizard
    p, _ = wizard.ported_sub_example()
    fr = wizard.frame(p)
    lo, hi = np.array(fr["inner_min"]), np.array(fr["inner_max"])
    rng = np.random.default_rng(1)
    X = lo + rng.random((4000, 3)) * (hi - lo)
    m = D.fill_zone(p, X)
    assert 0.8 < m.mean() < 1.0                                      # the box is filled ...
    port = D._port_zones(p)[0](X)
    assert port.any() and not (m & port).any()                       # ... the port is kept clear
    tl = wizard.tl_example()[0]
    fr = wizard.frame(tl)
    lo, hi = np.array(fr["inner_min"]), np.array(fr["inner_max"])
    X = lo + rng.random((4000, 3)) * (hi - lo)
    third, half = D.fill_zone(tl, X, 1 / 3).mean(), D.fill_zone(tl, X, 0.5).mean()
    assert 0.2 < third < half < 0.7


def test_project_defaults_and_summary():
    from speakersim.project import Project
    p = Project()
    assert D.settings(p) == D.DEFAULT and not D.is_active(p) and D.summary(p) == "none"
    p.sweep.damping = {"lining": "foam2", "fill": "medium"}
    assert D.summary(p) == "2 in foam"                               # no fill without a wizard design
    q = Project.from_dict(p.to_dict())
    assert q.sweep.damping["lining"] == "foam2"
