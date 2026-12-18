"""The wizard's element list (geometry/wizard_elements.py): any number of drivers, radiators and ports on any panel,
1- to 3-way crossovers, midrange chambers, general ports, the box growing to hold everything."""
import warnings

import numpy as np
import pytest

from speakersim.drivers import DriverLibrary
from speakersim.geometry import wizard, wizard_design as wd, wizard_elements as we

LIB = DriverLibrary()
W = "generic-12-woofer"
MID = "sbacoustics-sb15nrx2c30-8"


def _ids(kind, real=True):
    return [r["id"] for r in LIB.records() if r.get("kind") == kind and not (real and r.get("generic"))]


def _build(c):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return we.build(c, LIB)


@pytest.mark.parametrize("kind", ["sealed", "ported", "passive", "tl", "paraflex", "bandpass4"])
def test_templates_build_with_extras(kind):
    c = we.template(kind, LIB.get(W), LIB)
    locked = [e for e in c.elements if e.get("locked")]
    assert bool(locked) == (kind in we.LINE_KINDS)
    c.elements.append(we.new_element("tweeter", _ids("tweeter")[0]))
    we.recommend_crossover(c, LIB)
    p, insts, info = _build(c)
    assert len(insts) == len([e for e in c.elements if e["role"] != "port"])
    assert {i["id"] for i in insts} == {e["uid"] for e in c.elements if e["role"] != "port"}
    pr = we.predict(c, LIB, info)
    assert pr["two_way"] and np.isfinite(pr["spl"]).all()
    xo = we.crossover(c, insts)
    assert [ch["role"] for ch in xo["channels"]] == ["low", "high"]
    wizard.build_solid(p)


def test_general_ports_tune_together():
    c = we.template("ported", LIB.get(W), LIB)
    c.elements.append(we.new_element("port", shape="slot", slot_w=0.12, slot_h=0.03, face="back"))
    p, _i, info = _build(c)
    assert p["type"] == "sealed" and len(p["ports"]) == 2
    assert info["fb"] == pytest.approx(c.fb, rel=0.01)
    assert all(info["ports_fit"]) and len(wizard.openings(p)) == 2
    assert sum(1 for pr in wizard.default_probes(p) if pr["role"] == "port") == 2
    # a port with its own length: the other one makes up the tuning
    c.elements[1]["length"] = 0.12
    p, _i, info = _build(c)
    assert info["port_lengths"][0] == pytest.approx(0.12)
    assert info["fb"] == pytest.approx(c.fb, rel=0.01)


def test_three_way_with_mid_chamber_and_five_tweeters():
    """A woofer, a midrange in its own chamber and five tweeters, each with a different loading device."""
    c = we.template("sealed", LIB.get(W), LIB)
    c.elements.append(we.new_element("mid", MID))
    tw = LIB.get(_ids("tweeter")[0])
    devs = [None, wd.tweeter_horn_preset("round", tw), wd.tweeter_horn_preset("rect", tw), None, None]
    for k, h in enumerate(devs):
        c.elements.append(we.new_element("tweeter", tw.id, face=("front", "top", "left", "right", "back")[k],
                                         horn=h))
    we.recommend_crossover(c, LIB)
    p, insts, info = _build(c)
    assert len(p["chambers"]) == 1 and info["chambers"][0]["volume"] > 0
    assert not info["layout_problems"], info["layout_problems"]
    hs = [i.get("horn") for i in insts if i["driver_id"] == tw.id]
    assert len(hs) == 5 and sum(1 for h in hs if h) == 2
    axes = {tuple(i["axis"]) for i in insts if i["driver_id"] == tw.id}
    assert len(axes) == 5                                      # one on every panel asked for
    xo = we.crossover(c, insts)
    roles = [ch["role"] for ch in xo["channels"]]
    assert roles == ["low", "mid", "high"]
    mid = xo["channels"][1]
    assert mid["hp"][2] == pytest.approx(c.xo_freq) and mid["lp"][2] == pytest.approx(c.xo_freq2)
    assert len(xo["channels"][2]["drivers"]) == 5
    pr = we.predict(c, LIB, info)
    assert set(pr["spl_bands"]) == {"woofer", "mid", "tweeter"}
    wizard.build_solid(p)


def test_box_grows_to_hold_everything():
    c = we.template("sealed", LIB.get(W), LIB)
    c.volume = 0.005                                       # far too small for a 12" woofer
    c.elements.append(we.new_element("woofer", W, face="back"))
    p, _i, info = _build(c)
    w, h, d = p["inner"]
    sr = wd.seal_radius(LIB.get(W))
    assert w >= 2 * sr and h >= 2 * sr
    assert d >= 2 * wd._driver_depth(LIB.get(W))            # two magnets reaching in from front and back
    assert info["driver_fits"] and not info["layout_problems"]
    # asking for a smaller outside than that keeps the minimum
    we.set_outer_dims(c, (0.1, 0.1, 0.1), LIB)
    p2, _i, info2 = _build(c)
    assert all(a >= b - 1e-6 for a, b in zip(p2["inner"], info["min_inner"]))


def test_top_without_woofer_and_legacy_conversion():
    c = we.template("sealed", LIB.get(W), LIB)
    c.elements = [we.new_element("tweeter", _ids("compression")[0],
                                 horn=wd.tweeter_horn_preset("rect", LIB.get(_ids("compression")[0])))]
    we.recommend_crossover(c, LIB)
    p, insts, info = _build(c)
    pr = we.predict(c, LIB, info)
    assert pr["top_only"] and pr["f3"] and pr["f3"] > 300
    xo = we.crossover(c, insts)
    assert xo["channels"][0]["hp"][2] == pytest.approx(c.top_hp)
    # an old 2-way choice turns into the same drivers as elements
    old = wd.recommended("ported", LIB.get(W))
    old.n_woofers, old.tweeter_id, old.n_tweeters = 2, _ids("tweeter")[0], 1
    new = we.from_legacy(old, LIB)
    assert [e["role"] for e in new.elements] == ["woofer", "woofer", "tweeter", "port"]
    _build(new)


def test_mid_chamber_in_the_1d_model():
    """The box & line model runs a midrange chamber as its own closed duct: the mid's back feeds it, not the box."""
    from speakersim.lumped.boxmodel import BoxNetwork
    from speakersim.project import DriverInstance, EnclosureSpec, Project
    c = we.template("ported", LIB.get(W), LIB)
    c.elements.append(we.new_element("mid", MID))
    p, insts, _info = _build(c)
    proj = Project(enclosure=EnclosureSpec(kind="wizard", params=p), drivers=[DriverInstance(**i) for i in insts])
    from speakersim.project.pipeline import resolve_drivers
    pls, _ = resolve_drivers(proj)
    net = BoxNetwork(proj, pls)
    assert len(net.pods) == 1
    pod_nodes = set(net.pods[0][2])
    mid_i = next(k for k, i in enumerate(proj.drivers) if i.driver_id == MID)
    woof_i = next(k for k, i in enumerate(proj.drivers) if i.driver_id == W)
    assert all(n in pod_nodes for n, _s in net.inj[mid_i])
    assert not any(n in pod_nodes for n, _s in net.inj[woof_i])


def test_small_sealed_box_grows_to_fit_an_added_port():
    """A port added to a small sealed design is tuned and always fits: the box grows (no flip-flop with the
    volume match), and shrinking the outside size stops where the port still fits."""
    lib = DriverLibrary()
    c = we.template("sealed", lib.get("sbacoustics-sb15nrx2c30-8"), lib)
    c.elements += [we.new_element("tweeter", "sb-sb26adc-c000-4"), we.new_element("port", diameter=0.075, face="front")]
    we.sync(c, lib)
    _p, _i, info = we.build(c, lib)
    assert info["ports_fit"] == [True] and not info["layout_problems"]
    we.set_outer_dims(c, [0.05, 0.05, 0.05], lib)
    _p, _i, info = we.build(c, lib)
    assert info["ports_fit"] == [True] and not info["layout_problems"]


def test_mid_open_to_the_main_box():
    """A midrange can skip its own chamber: no pod in the params, the box keeps the pod's air, the mid's prediction
    uses the box, and the checks say the woofers' bass reaches its cone."""
    def make(own):
        c = we.template("sealed", LIB.get(W), LIB)
        c.elements.append(we.new_element("mid", MID, own_chamber=own))
        we.recommend_crossover(c, LIB)
        return c
    c1, c0 = make(True), make(False)
    p1, i1, f1 = _build(c1)
    p0, i0, f0 = _build(c0)
    assert len(p1.get("chambers") or []) == 1 and not p0.get("chambers")
    assert sum(1 for i in i0 if i["driver_id"] == MID) == 1
    assert f0["net_volume"] == pytest.approx(c0.volume, rel=0.05)          # no pod to make room for
    pr0 = we.predict(c0, LIB, f0)
    pr1 = we.predict(c1, LIB, f1)
    m0 = pr0["spl_elements"]
    assert m0 and all(np.all(np.isfinite(np.abs(v[1]) if isinstance(v, tuple) else np.abs(v))) for v in m0.values())
    assert not np.allclose(np.abs(pr0["spl_bands"]["mid"]), np.abs(pr1["spl_bands"]["mid"]))
    msgs = [m for _lv, m in we.checks(c0, LIB, pr0, f0)]
    assert any("shares the main box" in m for m in msgs)
    assert we.has_chamber(we.new_element("mid", MID)) and not we.has_chamber({"role": "mid", "own_chamber": False})
    assert we.has_chamber({"role": "mid"})                      # older designs: a chamber


def test_a_big_horn_does_not_set_the_box_size():
    """A horn stands in front of the panel: the smallest box follows the driver, the horn may reach past the edges."""
    tw = _ids("tweeter")[0]
    h = dict(wd.tweeter_horn_preset("rect", LIB.get(tw)), mouth_width_mm=203.2, mouth_height_mm=127.0,
             length_mm=254.0)
    c = we.template("sealed", LIB.get(W), LIB)
    c.elements = [we.new_element("tweeter", tw, horn=h)]
    we.recommend_crossover(c, LIB)
    mins = we.min_outer(c, LIB)
    assert max(mins[:2]) < 0.15                       # the 8 x 5 in mouth would need about 0.22 m
    we.set_outer_dims(c, mins, LIB)
    _p, _i, info = _build(c)
    assert info["driver_fits"] and not info["layout_problems"]
    # a second driver on the same panel still keeps clear of the horn's mouth
    c.elements.append(we.new_element("woofer", "generic-6.5-mid"))
    c.fixed_dims = False
    _p, _i, info = _build(c)
    assert not info["layout_problems"]
    assert info["min_inner"][1] > 0.127


def test_radiator_area_check():
    """The passive-radiator template's radiators have at least 1.5x the woofer's cone area; one too few is flagged."""
    woofer = next(LIB.get(r["id"]) for r in LIB.records() if r.get("kind") == "woofer" and not r.get("generic"))
    c = we.template("passive", woofer, LIB)
    rads = we.of_role(c, "radiator")
    assert rads
    r = we.radiator_area_ratio(c, LIB)
    assert r is not None and r >= we.PR_AREA_MIN
    assert "aim for" not in we.radiator_area_note(r)
    if len(rads) > 1:                    # take one away: the note asks for more area
        c.elements.remove(rads[-1])
        r1 = we.radiator_area_ratio(c, LIB)
        assert r1 == pytest.approx(r * (len(rads) - 1) / len(rads))
        if r1 < we.PR_AREA_MIN:
            assert "aim for" in we.radiator_area_note(r1)
    assert we.radiator_area_ratio(we.template("sealed", woofer, LIB), LIB) is None


def test_paraflex_fixed_size():
    """A para-flex box with its size set by the user keeps that size; the folds aim the low tuning at the target,
    and the tunings the box really gives are reported."""
    c = we.template("paraflex", LIB.get(W), LIB)
    p0, _, info0 = _build(c)
    t = c.wall
    inner = [x - 2 * t for x in wizard.frame(p0)["outer"]]
    c.fixed_dims, c.proportions = True, list(inner)
    assert wd.pf_fixed_size(c) == pytest.approx(inner)
    p1, _, info1 = _build(c)
    assert wizard.frame(p1)["outer"] == pytest.approx(wizard.frame(p0)["outer"], abs=2e-3)
    assert info1["fb"] == pytest.approx(info0["fb"], rel=0.02)
    assert info1["f_quarter"] == pytest.approx(info0["f_quarter"], rel=0.02)
    c.proportions = [inner[0], inner[1], inner[2] * 1.3]      # deeper: room for a longer line, lower tunings in reach
    p2, _, info2 = _build(c)
    assert wizard.frame(p2)["outer"][2] == pytest.approx(inner[2] * 1.3 + 2 * t, abs=2e-3)
    assert info2["pf_range"]["fb"][0] < info1["pf_range"]["fb"][0] * 0.9
    c.proportions = [0.08, 0.08, 0.08]
    with pytest.raises(ValueError, match="too small"):
        _build(c)


@pytest.mark.parametrize("fold", ["horizontal", "vertical"])
def test_paraflex_fixed_size_tunes_smoothly(fold):
    """In a box of fixed size the low tuning moves the inside (front column / turn gaps), hits any target inside the
    reachable range, and the range is reported for the sliders."""
    c = we.template("paraflex", LIB.get(W), LIB)
    c.pf_fold = fold
    p0, _, _ = _build(c)
    c.fixed_dims, c.proportions = True, [x - 2 * c.wall for x in wizard.frame(p0)["outer"]]
    _, _, info = _build(c)
    lo, hi = info["pf_range"]["fb"]
    assert lo < hi
    fq_lo, fq_hi = info["pf_range"]["f_htr"]
    assert fq_lo <= info["f_quarter"] * 1.01 and info["f_quarter"] <= fq_hi * 1.01
    seen = set()
    for x in np.linspace(lo, hi, 7):
        c.fb = float(x)
        p, _, i = _build(c)
        assert lo * 0.99 <= i["fb"] <= hi * 1.01
        assert wizard.frame(p)["outer"] == pytest.approx(wizard.frame(p0)["outer"], abs=2e-3)
        seen.add((p["paraflex"]["folds"], round(p["paraflex"]["front_depth"], 3), round(p["paraflex"].get("gap", 0), 3)))
    assert len(seen) >= 4                           # the inside really changes with the tuning
    if fold == "horizontal":                        # the shelves have no gaps in their range: every target is hit
        for x in np.linspace(lo, hi, 7):
            c.fb = float(x)
            assert _build(c)[2]["fb"] == pytest.approx(x, rel=0.01)
    c.fb = hi * 2                                   # out of reach: the nearest end, and the check says so
    _, _, i = _build(c)
    assert i["fb"] == pytest.approx(hi, rel=0.01)
    assert any("low tuning is locked" in m for _k, m in we.checks(c, LIB, we.predict(c, LIB, i), i))


def test_paraflex_locks_scale_free_sides():
    """Held sides stay; the free sides scale together to keep the tunings (para-flex locks)."""
    c = we.template("paraflex", LIB.get(W), LIB)
    p0, _, i0 = _build(c)
    inner = list(p0["inner"])
    c.fixed_dims, c.proportions, c.pf_free_dims = True, [inner[0] * 1.3, inner[1], inner[2]], ["h", "d"]
    p, _, i = _build(c)
    assert p["inner"][0] == pytest.approx(inner[0] * 1.3)
    assert p["inner"][1] / p["inner"][2] == pytest.approx(inner[1] / inner[2], rel=1e-6)   # scaled together
    assert i["fb"] == pytest.approx(i0["fb"], rel=0.02) and i["f_quarter"] == pytest.approx(i0["f_quarter"], rel=0.02)
    c.proportions, c.pf_free_dims, c.fb = inner, ["d"], 45.0      # width and height held: the depth follows
    p, _, i = _build(c)
    assert p["inner"][:2] == pytest.approx(inner[:2]) and p["inner"][2] < inner[2]
    assert i["fb"] == pytest.approx(45.0, rel=0.02)
    lo, hi = i["pf_range"]["fb"]
    assert 12 <= lo < 45 <= hi <= 200
    c.pf_locks, c.fb = ["fb", "f_htr"], 300.0                      # a locked tuning out of reach is flagged
    _, _, i = _build(c)
    assert any("locked" in m for _k, m in we.checks(c, LIB, we.predict(c, LIB, i), i))


def test_pick_polarity_never_deepens_the_crossover_dip():
    c = we.template("sealed", LIB.get(W), LIB)
    tw = LIB.get(_ids("tweeter")[0])
    c.elements.append(we.new_element("tweeter", tw.id, horn=wd.tweeter_horn_preset("round", tw)))
    we.recommend_crossover(c, LIB)
    _p, _i, info = we.build(c, LIB)
    assert we.ways(c) == ["woofer", "tweeter"]

    def score():
        ds = we.xo_dips(c, we.predict(c, LIB, info)) or [0.0]
        return max(ds) + 0.25 * sum(ds)
    for tp in (1, -1):                      # from either start, the pick is no worse
        c.tweeter_polarity = tp
        before = score()
        we.pick_polarity(c, LIB, info)
        assert c.tweeter_polarity in (1, -1)
        assert score() <= before + 1e-9


def test_crossover_hole_is_named():
    """A bandpass sub (plays to ~150 Hz) crossed to a tweeter at 1.5 kHz leaves a hole the checks name, blaming the
    woofer; the same tweeter on a sealed box at the same point leaves none."""
    tw = _ids("tweeter")[0]
    for kind, hole in (("bandpass4", True), ("sealed", False)):
        c = we.template(kind, LIB.get(W), LIB)
        c.elements.append(we.new_element("tweeter", tw))
        we.recommend_crossover(c, LIB)
        c.xo_freq = 1500.0
        p, insts, info = _build(c)
        msgs = [m for _l, m in we.checks(c, LIB, we.predict(c, LIB, info), info) if "hole" in m]
        assert bool(msgs) == hole, (kind, msgs)
        if hole:
            assert "the woofer stops near" in msgs[0] and "1500 Hz crossover" in msgs[0]
