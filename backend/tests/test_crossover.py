"""Crossover design: passive network maths, exact synthesis of the alignments, templates, the whole-speaker
evaluation (box model and 3D-style sweep), and the published-design templates."""
import json

import numpy as np
import pytest

from test_multiway import _drivers, _lib, _synthetic_sweep


ALIGN = [("bw", 1), ("bw", 2), ("bw", 3), ("bw", 4), ("lr", 2), ("lr", 4), ("lr", 8)]


@pytest.mark.parametrize("kind,order", ALIGN)
def test_passive_synthesis_matches_target_on_resistive_load(kind, order):
    from speakersim.crossover import design, network
    from speakersim.post.response import _filter
    f = np.geomspace(100, 40000, 400)
    for high in (False, True):
        net = design.passive_filter(kind, order, 2500.0, 6.0, high, dcr_per_mh=0.0)
        assert len(net) == order
        H = network.solve(net, f, np.full(len(f), 6.0, complex))["H"]
        T = _filter((kind, order, 2500.0), f, high)
        assert np.max(np.abs(20 * np.log10(np.abs(H / T)))) < 1e-6
        assert np.max(np.abs(np.angle(H / T))) < 1e-6
        json.dumps(net)    # plain floats: storable in the project file


def test_textbook_values():
    """The synthesis reproduces the classic tables (Dickason): 2nd-order LR and 3rd-order Butterworth at 8 ohm."""
    from speakersim.crossover import design
    lp = design.passive_filter("lr", 2, 1000.0, 8.0, False, 0.0)
    assert lp[0]["L"] == pytest.approx(8.0 / (np.pi * 1000), rel=1e-6)          # L = R / (pi f)
    assert lp[1]["C"] == pytest.approx(1 / (4 * np.pi * 1000 * 8.0), rel=1e-6)  # C = 1 / (4 pi f R)
    hp = design.passive_filter("bw", 3, 1000.0, 8.0, True, 0.0)
    assert hp[0]["C"] == pytest.approx(0.1061 / (8 * 1000), rel=2e-3)
    assert hp[1]["L"] == pytest.approx(0.1194 * 8 / 1000, rel=2e-3)
    assert hp[2]["C"] == pytest.approx(0.3183 / (8 * 1000), rel=2e-3)


def test_network_parts():
    from speakersim.crossover import design, network
    f = np.geomspace(20, 20000, 300)
    R = np.full(len(f), 8.0, complex)
    # L-pad: the cut as asked, and the network in front still sees R
    pad = design.lpad_for(6.0, 8.0)
    s = network.solve([pad], f, R)
    assert np.allclose(20 * np.log10(np.abs(s["H"])), -6.0, atol=1e-6)
    assert np.allclose(np.abs(s["Zin"]), 8.0, rtol=1e-6)
    # Zobel flattens Re + jwLe
    drv = _lib().get("sbacoustics-sb16pfcr25-4")
    Zvc = drv.Re + 2j * np.pi * f * drv.Le
    zin = network.solve([design.zobel_for(drv)], f, Zvc)["Zin"]
    hi = f > 2000
    assert np.max(np.abs(zin[hi])) < 1.35 * drv.Re < np.max(np.abs(Zvc[hi]))
    # bypassed parts do nothing
    off = [dict(p, on=False) for p in design.passive_filter("lr", 4, 2000, 8, False)]
    assert np.allclose(network.solve(off, f, R)["H"], 1.0)
    # standard values
    assert network.standard_value("C", 6.5e-6) == pytest.approx(6.8e-6)
    assert network.standard_value("R", 3.05) == pytest.approx(3.0)
    assert network.standard_value("L", 0.6123e-3) == pytest.approx(0.6e-3)
    for t in ("series_L", "series_C", "series_R", "shunt_C", "shunt_L", "shunt_R", "lpad", "zobel", "bsc", "notch"):
        p = design.new_part(t, drv, 4.0, 2000.0)
        assert network.solve([p], f, R)["H"].shape == f.shape
        assert network.describe(p)


def _tifa():
    from speakersim.project import published as pb
    return pb.project_for(pb.BY_ID["sb-tifa6"], _lib())


@pytest.mark.parametrize("tid", ["active_lr4", "active_lr2", "passive_lr2", "passive_lr4", "passive_hifi"])
def test_templates_on_box_model(tid):
    from speakersim.crossover import design as xd, system as xs
    lib = _lib()
    p = _tifa()
    chans = p.crossover["channels"]
    insts = {i.id: i for i in p.drivers}
    models = {c["name"]: lib.get(insts[c["drivers"][0]].driver_id) for c in chans}
    loads = {k: v.nominal_impedance for k, v in models.items()}
    xo = xd.apply_template(xd.XO_BY_ID[tid], 2000.0, chans, models, loads, xs.baffle_width(p))
    assert xo["type"] == xd.XO_BY_ID[tid].mode
    src = xs.sources_box_model(p, lib, xs.F_DEFAULT, xo["channels"])
    assert set(src) == {"Low (woofer)", "High (tweeter)"}
    res = xs.evaluate(xo, src, xs.F_DEFAULT)
    f = res["f"]
    lo, hi = res["channels"]["Low (woofer)"], res["channels"]["High (tweeter)"]
    # each way is filtered where it should be
    assert np.mean(lo["spl"][(f > 8000) & (f < 12000)]) < np.mean(lo["spl"][(f > 300) & (f < 600)]) - 15
    assert np.mean(hi["spl"][(f > 200) & (f < 400)]) < np.mean(hi["spl"][(f > 4000) & (f < 8000)]) - 20
    # the sum is a sensible speaker, with the template's polarity (the wrong one would cancel at fc)
    sm = xs.summary(res)
    assert sm["dev_db"][0] > -9 and sm["dev_db"][1] < 9
    if xo["type"] == "passive":
        # a bare 4th-order network on this inductive 4-ohm woofer really does dip low (the workspace warns);
        # the complete template's Zobel keeps it reasonable
        assert sm["zmin"][0] > (3.0 if tid == "passive_hifi" else 1.5)
        assert res["Zamp"] is not None
    # phase is referenced at 1 m: no 1 m travel-time wrap
    ph = np.unwrap(np.angle(lo["p_raw"]))
    m = (f > 100) & (f < 600)
    assert np.ptp(ph[m]) < 2 * np.pi


def test_passive_network_in_the_sweep_evaluation():
    """The FEM path loads each network with its channel's real impedance; an ideal resistive check: the network's
    voltage at the drivers equals network.solve against that impedance, and the amplifier sees Zin."""
    from speakersim.crossover import design, network
    from speakersim.post.response import Drive, evaluate
    from speakersim.project.pipeline import apply_networks
    f = np.geomspace(200, 10000, 60)
    sw = _synthetic_sweep(n_woofers=1, tweeter=True, f=f)
    drv = [_drivers()[0], _drivers()[2]]
    lp = design.passive_filter("lr", 2, 2000, 8, False)
    hp = design.passive_filter("lr", 2, 2000, 8, True)
    chans = [{"name": "Low", "members": [0], "wiring": "parallel", "network": lp},
             {"name": "High", "members": [1], "wiring": "parallel", "network": hp}]
    out = apply_networks(sw, drv, [Drive(2.83), Drive(2.83, polarity=-1)], chans, evaluate)
    Zl = out["channels"]["Low"]["impedance_load"]
    sol = network.solve(lp, f, Zl)
    assert np.allclose(out["drivers"]["W1"]["voltage"], 2.83 * sol["H"], rtol=1e-9)
    assert np.allclose(out["channels"]["Low"]["impedance"], sol["Zin"])
    Yt = 1 / out["channels"]["Low"]["impedance"] + 1 / out["channels"]["High"]["impedance"]
    assert np.allclose(out["amp_impedance"], 1 / Yt)
    # the woofer is filtered: well down at 8 kHz versus an unfiltered drive
    raw = evaluate(sw, drv, [Drive(2.83), Drive(2.83, enabled=False)])
    k = np.argmin(np.abs(f - 8000))
    assert abs(out["contrib_on_axis"]["W1"][k]) < 0.25 * abs(raw["contrib_on_axis"]["W1"][k])


def test_crossover_setup_passive_drops_ideal_filters():
    from speakersim.project import DriverInstance, Project
    from speakersim.project.pipeline import crossover_setup
    z = dict(center=[0, 0, 0], axis=[0, 0, 1])
    p = Project(drivers=[DriverInstance(id="a", label="W", driver_id="x", **z),
                         DriverInstance(id="b", label="T", driver_id="y", **z)])
    p.crossover = {"enabled": True, "type": "passive", "voltage": 2.83, "channels": [
        {"name": "Low", "drivers": ["a"], "lp": ["lr", 4, 2000.0], "gain_db": -3, "network": [{"type": "series_L",
                                                                                              "L": 1e-3}]},
        {"name": "High", "drivers": ["b"], "hp": ["lr", 4, 2000.0], "polarity": -1, "network": []}]}
    drives, chans = crossover_setup(p, p.drivers)
    assert drives[0].lp is None and drives[0].gain_db == 0.0 and drives[1].polarity == -1
    assert chans[0]["network"][0]["type"] == "series_L"


def test_published_designs_build():
    from speakersim.geometry import wizard_design as wd
    from speakersim.project import published as pb
    lib = _lib()
    ids = set()
    for d in pb.DESIGNS:
        assert d.source.startswith("https://") and d.published
        assert d.id not in ids
        ids.add(d.id)
        drv = lib.get(d.driver_id)
        assert not drv.generic
        c = pb.choice_for(d, lib)
        assert c.volume == pytest.approx(d.volume_l / 1000, rel=1e-6)
        tw = lib.get(d.tweeter_id) if d.tweeter_id else None
        params, insts, info = wd.build(c, drv, tw)
        if d.kind == "ported":
            assert info.get("port_fits"), d.id
            assert c.fb == pytest.approx(d.tuning(), rel=1e-6)
        assert len(insts) == d.n_woofers + (1 if tw else 0)
    # the Tifa's tuning comes from its published port: the built port is the published length
    t = pb.BY_ID["sb-tifa6"]
    c = pb.choice_for(t, lib)
    _, _, info = wd.build(c, lib.get(t.driver_id), lib.get(t.tweeter_id))
    assert info["port_length"] == pytest.approx(0.160, abs=0.002)
    assert 35 < t.tuning() < 46
    # the Dayton sealed box: BassBox's published F3 is 37 Hz
    d = pb.BY_ID["dayton-rss390hf-sealed"]
    c = pb.choice_for(d, lib)
    pr = wd.predict(c, lib.get(d.driver_id))
    assert pr["f3"] == pytest.approx(37, abs=4)


def test_published_project_has_crossover_channels():
    p = _tifa()
    roles = [c.get("role") for c in p.crossover["channels"]]
    assert roles == ["low", "high"] and "Source:" in p.notes


def test_four_woofers_series_parallel_and_grid_layout():
    from speakersim.geometry import wizard_design as wd
    from speakersim.post.response import Drive, evaluate
    lib = _lib()
    drv = lib.get("bc-21ds115")
    c = wd.recommended("ported", drv)
    wd.scale_for_woofers(c, 4)
    assert c.n_woofers == 4
    c.woofer_wiring = "series_parallel"
    p, insts, info = wd.build(c, drv)
    assert len(insts) == 4 and not info["layout_problems"]
    ys = sorted({round(i["center"][1], 3) for i in insts})
    xs_ = sorted({round(i["center"][0], 3) for i in insts})
    assert len(ys) == 2 and len(xs_) == 2           # two abreast, two rows
    pr = wd.predict(c, drv, p["inner"][0], info)
    one = wd.predict(wd.Choice(**{**c.__dict__, "n_woofers": 1, "volume": c.volume / 4}), drv)
    assert np.median(pr["Z"] / one["Z"]) == pytest.approx(1.0, abs=0.03)    # series-parallel: about one woofer
    # the solver: four (decoupled) woofers in series-parallel draw the current of one
    sw = _synthetic_sweep(n_woofers=4, tweeter=False, f=np.geomspace(30, 300, 20))
    sw.Za = sw.Za * 0                                   # no acoustic coupling: an exact electrical check
    W = _drivers(tweeter=False)[0]
    r = evaluate(sw, [W] * 4, [Drive(2.83)] * 4, [{"name": "Low", "members": [0, 1, 2, 3],
                                                  "wiring": "series_parallel"}])
    r1 = evaluate(_synthetic_sweep(n_woofers=1, tweeter=False, f=np.geomspace(30, 300, 20)), [W], [Drive(2.83)],
                  [{"name": "Low", "members": [0], "wiring": "parallel"}])
    assert np.allclose(np.abs(r["channels"]["Low"]["impedance"]), np.abs(W.Ze(2 * np.pi * sw.freqs)
                       + W.Bl ** 2 / W.Zm(2 * np.pi * sw.freqs)), rtol=1e-6)
    assert r1["channels"]["Low"]["impedance"].shape == r["channels"]["Low"]["impedance"].shape


def test_big_published_subs_have_channels():
    from speakersim.project import published as pb
    p = pb.project_for(pb.BY_ID["bc-21ds115-x4"], _lib())
    ch = p.crossover["channels"]
    assert len(p.drivers) == 4 and ch[0]["wiring"] == "series_parallel" and len(ch[0]["drivers"]) == 4


def test_passive_network_analysis_of_a_stored_run(tmp_path):
    """Analysis of a stored run through a passive network: every graph needs analyze_run to work (the passive
    path's flag once overwrote res["passive"], the radiators, and all graphs showed 'No results yet')."""
    import shutil
    from pathlib import Path
    from speakersim.post.analysis import AnalysisOptions
    from speakersim.project import pipeline
    from speakersim.project.io import ProjectDocument
    ex = Path(__file__).resolve().parents[2] / "app" / "speakersim_app" / "examples" / "bookshelf_tifa6" / "bookshelf_tifa6.ssim"
    p = tmp_path / "t.ssim"
    shutil.copy(ex, p)
    doc = ProjectDocument.open(p)
    xo = doc.project.crossover
    xo["type"] = "passive"
    for ch in xo["channels"]:
        hi = ch.get("role") == "high"
        ch["hp"] = ch["lp"] = None
        ch["network"] = ([{"type": "series_C", "C": 8e-6}, {"type": "shunt_L", "L": 8e-4, "dcr": 0.3}] if hi
                         else [{"type": "series_L", "L": 6.4e-4, "dcr": 0.22}, {"type": "shunt_C", "C": 1e-5}])
    rid = doc.project.runs[0].id
    res = pipeline.evaluate_run(doc, rid)
    assert isinstance(res.get("passive", {}), dict) and res["passive_network"]
    _f, A = pipeline.analyze_run(doc, rid, AnalysisOptions())
    al = A["amp_load"]                       # what the amplifier sees: both ways in parallel
    assert 1.0 < al["Z_min"] < 8.0 and al["Z_mag"].shape == A["freqs"].shape


def test_template_on_a_three_way():
    """A template on a 3-way: the mid way is a band-pass between the two points (it was given the woofer's
    low-pass), and even orders invert each way above a crossover point (woofer +, mid -, tweeter +)."""
    from speakersim.crossover import design as xd
    chans = [{"name": n, "drivers": [n], "role": r} for n, r in (("W", "low"), ("M", "mid"), ("T", "high"))]
    a = xd.apply_template(xd.XO_BY_ID["active_lr2"], 2700.0, chans, {}, {}, fc_lo=400.0)
    by = {c["name"]: c for c in a["channels"]}
    assert by["W"]["lp"][2] == 400.0 and by["W"]["hp"] is None
    assert by["M"]["hp"][2] == 400.0 and by["M"]["lp"][2] == 2700.0
    assert by["T"]["hp"][2] == 2700.0 and a["fc_lo"] == 400.0
    assert [by[n]["polarity"] for n in "WMT"] == [1, -1, 1]
    p = xd.apply_template(xd.XO_BY_ID["passive_hifi"], 2700.0, chans, {}, {"W": 8.0, "M": 8.0, "T": 6.0}, fc_lo=400.0)
    by = {c["name"]: [q["type"] for q in c["network"]] for c in p["channels"]}
    assert by["M"][:4] == ["series_L", "shunt_C", "series_C", "shunt_L"] and "lpad" in by["M"]
    assert by["W"][0] == "bsc" and "bsc" not in by["M"]
    two = xd.apply_template(xd.XO_BY_ID["active_lr2"], 2000.0, [chans[0], chans[2]], {}, {})
    assert [c["polarity"] for c in two["channels"]] == [1, -1] and "fc_lo" not in two


def test_compression_drivers_in_the_crossover():
    """A compression driver has no T/S data: the passive templates leave out the Zobel and notch it can't have, the
    instant box model gives it its on-horn level, a CD mid is crossed to the tweeter an octave up (not by the cone
    beaming rule), and a band-pass mid is level-matched between its own crossover points."""
    import numpy as np
    from speakersim.crossover import design as xd, system as xs
    from speakersim.drivers.library import DriverLibrary
    from speakersim.geometry import wizard_design as wd
    lib = DriverLibrary()
    w, cd, tw = lib.get("faitalpro-15fh520"), lib.get("celestion-cdx1-1745-8"), lib.get("bc-de250-8")
    chans = [{"name": n, "drivers": [n], "role": r} for n, r in (("W", "low"), ("M", "mid"), ("T", "high"))]
    for tid in ("passive_hifi", "passive_lr4"):
        p = xd.apply_template(xd.XO_BY_ID[tid], 4800.0, chans, {"W": w, "M": cd, "T": tw},
                              {"W": 8.0, "M": 8.0, "T": 8.0}, fc_lo=2400.0)
        by = {c["name"]: [q["type"] for q in c["network"]] for c in p["channels"]}
        assert "zobel" not in by["M"] and "notch" not in by["T"]
    assert xd.new_part("zobel", cd)["type"] == "zobel"
    assert 4000 <= wd.recommended_xo(cd, tw) <= 5000
    assert xs.mid_band(2400.0, 4800.0)[1] < 4800.0 and xs.mid_band(400.0, 2700.0) == (500.0, 2160.0)
    f = np.geomspace(100, 20000, 200)
    rt, pc = wd._cd_preview(tw, f)
    assert np.all(np.isfinite(pc)) and np.all(rt["Z"] > 0)
