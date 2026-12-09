"""Speaker role (project/role.py): inference, passband edges, role-dependent analysis metrics, the cone load."""
import numpy as np

from speakersim.drivers import DriverLibrary
from speakersim.post.analysis import AnalysisOptions, band_metrics, corner_frequencies, default_ref_band
from speakersim.project import DriverInstance, Project, ProjectDocument, example_ported_sub
from speakersim.project import role as R
from speakersim.project.estimate import suggested

LIB = DriverLibrary()


def _proj(*ids, **kw):
    p = Project(drivers=[DriverInstance(label=f"D{i}", driver_id=d, center=[0, 0, 0], axis=[0, 0, 1])
                         for i, d in enumerate(ids)])
    for k, v in kw.items():
        setattr(p, k, v)
    return p


def test_inference_from_drivers_and_filters():
    assert R.infer_role(example_ported_sub(), LIB)[0] == "sub"
    assert R.infer_role(_proj("generic-10-woofer", "sb-sb26stc-c000-4"), LIB)[0] == "full"
    assert R.infer_role(_proj("bms-4550"), LIB)[0] == "top"
    assert R.infer_role(_proj("sb-sb26stc-c000-4"), LIB)[0] == "top"
    # two 10" woofers on a horn, no crossover (the user's horn): a mid-bass, not a top
    assert R.infer_role(_proj("lavoce-wan102.50-8", "lavoce-wan102.50-8"), LIB)[0] == "bassmid"
    p = _proj("generic-6.5-mid")
    p.drivers[0].drive.hp = ["lr", 4, 300.0]
    assert R.infer_role(p, LIB)[0] == "mid"
    p.drivers[0].drive.hp = None
    p.drivers[0].drive.lp = ["lr", 4, 90.0]
    assert R.infer_role(p, LIB) == ("sub", "low-passed at 90 Hz")
    p.role = "top"                                   # the user's choice wins
    assert R.effective_role(p, LIB) == "top"
    p.role = "nonsense"
    assert R.effective_role(p, LIB) == "sub"


def test_passband_edges_need_every_channel_filtered():
    p = _proj("generic-10-woofer", "sb-sb26stc-c000-4")
    ids = [d.id for d in p.drivers]
    p.crossover = {"enabled": True, "type": "active", "channels": [
        {"name": "Low", "drivers": [ids[0]], "hp": None, "lp": ["lr", 4, 2000.0]},
        {"name": "High", "drivers": [ids[1]], "hp": ["lr", 4, 2000.0], "lp": None}]}
    assert R.filter_edges(p) == (None, None)           # a 2-way is open at both ends
    p.crossover["channels"][0]["hp"] = ["bw", 2, 35.0]
    assert R.filter_edges(p) == (35.0, None)
    p.band = [None, 18000.0]                           # the user pins the top
    assert R.passband(p) == (35.0, 18000.0)
    p.band = [500.0, 400.0]                            # nonsense band: ignored
    assert R.passband(p) == (35.0, None)
    # passive: the network's shape at the crossover frequency
    p.crossover = {"enabled": True, "type": "passive", "fc": 2500.0, "channels": [
        {"name": "Low", "drivers": [ids[0]], "network": [{"type": "series_L", "L": 1e-3}]}]}
    p.band = [None, None]
    assert R.filter_edges(p) == (None, 2500.0)


def test_role_and_band_round_trip(tmp_path):
    p = example_ported_sub()
    p.role, p.band = "bassmid", [40.0, None]
    ProjectDocument(p).save(tmp_path / "r.ssim")
    q = ProjectDocument.open(tmp_path / "r.ssim").project
    assert (q.role, q.band) == ("bassmid", [40.0, None])
    d = p.to_dict()
    del d["role"], d["band"]                           # files from before roles: automatic
    q = Project.from_dict(d)
    assert (q.role, q.band) == ("auto", [None, None])


def test_band_edges_and_reference_band():
    f = np.geomspace(20, 20000, 400)
    # a band-pass response: 2nd-order high-pass at 100 Hz, low-pass at 5 kHz
    s = 1j * f
    h = (s / 100) ** 2 / ((s / 100) ** 2 + np.sqrt(2) * s / 100 + 1) / ((s / 5000) ** 2 + np.sqrt(2) * s / 5000 + 1)
    spl = 90 + 20 * np.log10(np.abs(h))
    A = {"drivers": {}}
    band = default_ref_band(f, A, "mid", (100.0, 5000.0))
    assert np.isclose(band[0], 150.0) and np.isclose(band[1], 5000 / 1.5)
    cf = corner_frequencies(f, spl, band)
    assert abs(cf["F3"] - 100) < 8 and abs(cf["F3_hi"] - 5000) < 400
    # sub / no role: the old behaviour, an octave from 2.5x the lowest impedance peak
    A = {"drivers": {"W": {"impedance_peaks": [{"f": 30.0}]}}}
    assert default_ref_band(f, A, "", (None, None)) == (75.0, 150.0)
    assert default_ref_band(f, A, "sub", (None, 90.0)) == (30.0, 60.0)
    # band metrics: coverage and DI medians inside the usable band
    D = {"beamwidth_h": np.where(f < 1000, 360.0, 90.0), "beamwidth_v": np.full(len(f), 60.0),
         "di": np.full(len(f), 9.0)}
    A = {"directivity": D, "limits": {"spl_max": np.full(len(f), 120.0)},
         "frequency": {"group_delay_ms": np.ones(len(f))}}
    m = band_metrics(f, A, {"F3": 1200.0, "F3_hi": 15000.0}, (1500.0, 12000.0))
    assert m["coverage_h"] == 90.0 and m["coverage_v"] == 60.0 and m["di_avg"] == 9.0
    assert m["max_spl_band"] == 120.0 and m["usable_band"] == (1200.0, 15000.0)


def test_suggested_range_follows_role():
    p = example_ported_sub()
    assert suggested(p, LIB)["f_max"] == 1000.0
    p.role = "full"
    assert suggested(p, LIB)["f_max"] == 20000.0
    t = _proj("sb-sb26stc-c000-4")
    assert suggested(t, LIB)["f_min"] >= 300.0


def test_cone_load_is_reported():
    from speakersim.post.analysis import analyze
    from speakersim.post.response import Drive, evaluate
    from test_compression import _sweep_with_cd
    w = next(LIB.get(r["id"]) for r in LIB.records() if r.get("kind", "woofer") == "woofer" and not r.get("generic"))
    cd = LIB.get("generic-1in-cd")
    res = evaluate(_sweep_with_cd(), [w, cd], [Drive(), Drive()])
    assert np.allclose(res["drivers"]["W"]["Za_self"], 10 + 5j)
    assert np.allclose(res["drivers"]["W"]["Za_eff"], 10 + 5j)     # one cone: effective = self
    A = analyze(res, [w, cd], ["W", "CD"], AnalysisOptions(role="full"))
    assert np.allclose(A["drivers"]["W"]["load_R"], 10 / (1.2 * 343 * w.Sd ** 2), rtol=0.02)
    assert A["metrics"]["role"] == "full" and "F3_hi" in A["metrics"]
