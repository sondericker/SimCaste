"""Gates of improvement plan Phase 2, C4: Helmholtz band-stop cavities on line enclosures.

- the 1D box & line model notches the line's output at the cavity's lumped Helmholtz frequency within 2 %;
- tuning helpers, the suggested position (2L/m), build checks, the solid and the cut list (five pod boards, a neck
  hole, board volumes consistent);
- (slow) the 3D FEM vs the 1D model on a TL with a cavity: notch frequency within 3 % (0.5 % seen: 199 / 199.9 Hz);
  the 1D notch is deeper (-36 vs -18 dB: its side branch has no neck losses), so depth is only checked as at least
  10 dB in 3D and no shallower in 1D."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from speakersim.geometry import cavity, cutlist, wizard
from speakersim.project import pipeline
from speakersim.project.model import DriverInstance, EnclosureSpec, Project


def _tl(cav=None, harmonic=3):
    params, mounts = wizard.tl_example()
    if cav is None:
        sg = cavity.suggest(params, harmonic)
        tu = cavity.tune(sg["f"], 0.02, 0.003, params["wall"])
        cav = {"line": "main", "s": sg["s"], "volume": tu["volume"], "neck_radius": 0.02,
               "neck_length": tu["neck_length"]}
    p2 = copy.deepcopy(params)
    p2["cavities"] = [cav]
    return params, p2, mounts


def _mouth(pp, f):
    from speakersim.lumped.boxmodel import BoxNetwork
    m = wizard.mounts(pp)[0]
    P = Project(name="x", enclosure=EnclosureSpec(kind="wizard", params=pp),
                drivers=[DriverInstance(label="W", driver_id="generic-10-woofer", center=list(m["center"]),
                                        axis=list(m["axis"]))])
    pl, _ = pipeline.resolve_drivers(P)
    net = BoxNetwork(P, pl)
    return np.array([abs(net.solve(x)["Q"][0, 0]) for x in f])


@pytest.mark.parametrize("harmonic", [3, 5])
def test_notch_at_the_helmholtz_frequency(harmonic):
    plain, p2, _ = _tl(harmonic=harmonic)
    c = p2["cavities"][0]
    fh = cavity.layout(p2, c)["f"]
    f = np.geomspace(fh / 1.5, fh * 1.5, 1200)
    d = 20 * np.log10(_mouth(p2, f) / _mouth(plain, f))
    q = int(np.argmin(d))
    assert abs(f[q] / fh - 1) < 0.02, (f[q], fh)
    assert d[q] < -15


def test_tuning_helpers():
    t = 0.018
    tu = cavity.tune(150.0, 0.02, 0.02, t)           # so big a neck would be shorter than the wall: wall hole
    assert abs(tu["f"] - 150) < 0.01 and tu["neck_length"] == t
    tu2 = cavity.tune(150.0, 0.02, tu["volume"] / 3, t)   # a third of that: a tube
    assert abs(tu2["f"] - 150) < 0.01 and tu2["neck_length"] > t
    assert abs(cavity.frequency(tu2["volume"], 0.02, tu2["neck_length"], t) - 150) < 0.01
    params, _ = wizard.tl_example()
    sg = cavity.suggest(params, 3)
    assert abs(sg["s"] - 2 * sg["line_length"] / 3) < 1e-9
    with pytest.raises(ValueError):
        cavity.suggest(params, 4)


def test_checks_solid_and_cutlist():
    from speakersim.drivers.library import DriverLibrary
    _, p2, mounts = _tl()
    assert cavity.check(p2) == []
    info = wizard.describe(p2)
    assert len(info["cavities"]) == 1 and info["cavity_problems"] == []
    wizard.build_solid(p2)                          # builds (pod + neck)
    d = DriverLibrary().get(mounts[0]["driver_id"])
    cl = cutlist.build_cutlist(p2, [(mounts[0], d)])
    pod = [b for b in cl.boards if b.role == "cavity"]
    assert len(pod) == 5
    assert any(h.what == "cavity neck" for b in cl.boards for h in b.holes)
    assert abs(cutlist.wall_volume_check(p2, cl)) < 1e-9
    # the pod holds the volume it is tuned with
    L = cavity.layout(p2, p2["cavities"][0])
    lo, hi = np.array(L["inner"][0]), np.array(L["inner"][1])
    assert abs(np.prod(hi - lo) / p2["cavities"][0]["volume"] - 1) < 1e-6
    # a cavity on a sealed box is refused
    bad = {"type": "sealed", "inner": [0.3, 0.3, 0.3], "wall": 0.018, "cavities": p2["cavities"]}
    assert cavity.check(bad)


def test_wizard_choice_adds_cavities():
    from speakersim.drivers.library import DriverLibrary
    from speakersim.geometry import wizard_design as wd
    d = DriverLibrary().get("generic-10-woofer").complete()
    c = wd.recommended("tl", d)
    c.cavities = [3, 5]
    p, _, info = wd.build(c, d)
    assert len(p["cavities"]) == 2 and {x["side"] for x in p["cavities"]} == {"left", "right"}
    assert info["cavity_problems"] == []


@pytest.mark.slow
def test_fem_vs_duct_model_notch(tmp_path):
    """A TL with a cavity tuned to its 3rd harmonic, 3D FEM vs the 1D model: the change the cavity makes to the
    mouth's air speed has its notch at the same frequency (3 %); 3D at least 10 dB deep, 1D no shallower. ~40 min
    (the 20 mm neck needs a fine mesh)."""
    import shutil
    from pathlib import Path
    from speakersim.lumped.boxmodel import BoxNetwork
    from speakersim.project.io import ProjectDocument
    ex = Path(__file__).resolve().parents[2] / "app" / "speakersim_app" / "examples" / "tl_10" / "tl_10.ssim"
    out = {}
    for with_cav in (False, True):
        p = tmp_path / f"tl_{with_cav}.ssim"
        shutil.copy(ex, p)
        doc = ProjectDocument.open(p)
        P = doc.project
        pp = copy.deepcopy(P.enclosure.params)
        if with_cav:
            sg = cavity.suggest(pp, 3)
            tu = cavity.tune(sg["f"], 0.02, 0.003, pp.get("wall", 0.019))
            pp["cavities"] = [{"line": "main", "s": sg["s"], "volume": tu["volume"], "neck_radius": 0.02,
                               "neck_length": tu["neck_length"]}]
        P.enclosure.params = pp
        fh = cavity.suggest(pp, 3)["f"]
        P.sweep.f_min, P.sweep.f_max, P.sweep.points_per_octave, P.sweep.fem_fmax = 0.88 * fh, 1.15 * fh, 48, 0
        P.sweep.engines = {"preset": "all3d", "modes": {"on": False}}     # both runs on the same engine
        rec = pipeline.run(doc, name="x")
        sw = doc.load_run(rec.id)
        f = np.asarray(sw.freqs)
        pm = next(m for m in sw.probes if m["name"] == "Line mouth" and m.get("valid"))
        a = pm["rows"][0]
        pl, _ = pipeline.resolve_drivers(doc.project)
        net = BoxNetwork(doc.project, pl)
        u_net = np.array([abs(net.probe_rows(sw.probes, net.solve(x), x, sw.G.shape[1])[a + 1, 0]) for x in f])
        out[with_cav] = (f, np.abs(sw.G[:, a + 1, 0]), u_net)
        doc.close()
    # the cavity run refines its grid near the new resonances: compare on its samples
    f = out[True][0]
    base = lambda k: np.exp(np.interp(np.log(f), np.log(out[False][0]), np.log(out[False][k])))  # noqa: E731
    fem = 20 * np.log10(out[True][1] / base(1))
    net = 20 * np.log10(out[True][2] / base(2))
    qf, qn = int(np.argmin(fem)), int(np.argmin(net))
    assert abs(f[qf] / f[qn] - 1) < 0.03, (f[qf], f[qn])
    assert fem[qf] < -10 and net[qn] <= fem[qf] + 1.0, (fem[qf], net[qn])
