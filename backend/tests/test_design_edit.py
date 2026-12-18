"""Edit design: applying a wizard result keeps each driver's identity (matched by role, not list position) and
keeps the crossover in step with the drivers and the wizard's crossover settings."""
import warnings

import pytest

from speakersim.drivers import DriverLibrary
from speakersim.geometry import wizard_design as wd
from speakersim.project.design_edit import apply_wizard_edit, wizard_crossover
from speakersim.project.model import DriverInstance, EnclosureSpec, Project

LIB = DriverLibrary()
W, T = "generic-12-woofer", "generic-1in-dome-tweeter"


def _design(n=1, tw=True, **change):
    drv = LIB.get(W)
    t = LIB.get(T) if tw else None
    c = wd.recommended("ported", drv)
    wd.scale_for_woofers(c, n)
    if t:
        c.tweeter_id = t.id
        c.xo_freq = wd.recommended_xo(drv, t)
    for k, v in change.items():
        setattr(c, k, v)
    wd.fit_port(c, drv)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        params, insts, _ = wd.build(c, drv, t)
    return c, params, insts


def _project(n=1, tw=True):
    c, params, insts = _design(n, tw)
    drivers = [DriverInstance(**i) for i in insts]
    p = Project(name="edit test", enclosure=EnclosureSpec(kind="wizard", params=params,
                                                          wizard_choice=wd.choice_to_dict(c)), drivers=drivers)
    p.crossover = wizard_crossover(c, drivers, LIB) or {}
    return p


def _result(c, params, insts):
    return {"params": params, "insts": insts, "name": "", "choice": wd.choice_to_dict(c)}


def _channel_of(p, inst_id):
    return next(ch for ch in p.crossover["channels"] if inst_id in ch["drivers"])


def test_adding_a_woofer_to_a_two_way_keeps_the_tweeter_in_its_channel():
    p = _project(n=1)
    tweeter = next(i for i in p.drivers if i.driver_id == T)
    tid, hp = tweeter.id, list(_channel_of(p, tweeter.id)["hp"])
    apply_wizard_edit(p, _result(*_design(n=2)), LIB)
    assert sorted(i.driver_id for i in p.drivers) == sorted([W, W, T])
    tweeter = next(i for i in p.drivers if i.driver_id == T)
    assert tweeter.id == tid                                  # the same instance (its drive and channel kept)
    assert list(_channel_of(p, tid)["hp"]) == hp
    for i in p.drivers:                                       # both woofers in the low channel, none high-passed
        if i.driver_id == W:
            ch = _channel_of(p, i.id)
            assert ch["role"] == "low" and ch["hp"] is None and ch["lp"]
    assert sum(len(ch["drivers"]) for ch in p.crossover["channels"]) == 3


def test_removing_and_adding_the_tweeter():
    p = _project(n=1)
    notes = apply_wizard_edit(p, _result(*_design(n=1, tw=False)), LIB)
    assert [i.driver_id for i in p.drivers] == [W] and "tweeter channel removed" in notes
    (ch,) = p.crossover["channels"]
    assert ch["lp"] is None                                    # the woofer is no longer low-passed for a tweeter
    notes = apply_wizard_edit(p, _result(*_design(n=1, tw=True)), LIB)
    assert "tweeter channel added" in notes
    roles = {ch["role"]: ch for ch in p.crossover["channels"]}
    assert roles["high"]["hp"] and roles["low"]["lp"]


def test_crossover_settings_from_the_wizard_apply_only_when_changed():
    p = _project(n=1)
    low = next(ch for ch in p.crossover["channels"] if ch["role"] == "low")
    low["lp"] = ["bw", 2, 1800.0]                              # tuned by hand on the Crossover page
    c, params, insts = _design(n=1)                            # same wizard settings: the hand tuning stays
    apply_wizard_edit(p, _result(c, params, insts), LIB)
    assert next(ch for ch in p.crossover["channels"] if ch["role"] == "low")["lp"] == ["bw", 2, 1800.0]
    c2, params2, insts2 = _design(n=1, xo_freq=3000.0, tweeter_level_db=-4.0)
    notes = apply_wizard_edit(p, _result(c2, params2, insts2), LIB)
    chans = {ch["role"]: ch for ch in p.crossover["channels"]}
    assert chans["low"]["lp"][2] == 3000.0 and chans["high"]["hp"][2] == 3000.0
    assert chans["high"]["gain_db"] == pytest.approx(-4.0)
    assert any("3000 Hz" in n for n in notes)


def test_wizard_edit_navigation_on_a_two_way(tmp_path):
    """Regression: on a 2-way design, Next from the drivers step (and the Tune step in the list) did nothing, because
    the tune graph compared the design with a 1-way recommendation of a different length and the step crashed."""
    import sys
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from speakersim_app.wizard.design_wizard import DesignWizard
    p = _project(n=1)
    dlg = DesignWizard(units="in", edit=p, start="driver")
    for _ in range(5):                                         # the design loads on a zero-delay timer, as in the app
        app.processEvents()
    assert dlg.pages.currentIndex() == 1
    dlg.b_next.click(); app.processEvents()
    assert dlg.pages.currentIndex() == 2
    dlg.steps.setCurrentRow(3); app.processEvents()
    assert dlg.pages.currentIndex() == 3
    dlg.steps.setCurrentRow(2); app.processEvents()
    assert dlg.pages.currentIndex() == 2
    dlg.done(0)


def test_tweeter_waveguide_in_the_wizard():
    """A tweeter waveguide from the wizard: the prediction carries its on-axis gain (the 2D solver's, cached), the
    level match follows it, the built tweeter carries the horn and the baffle makes room for it; re-editing keeps a
    hand-edited horn unless the wizard's waveguide setting itself changes."""
    import numpy as np
    drv, t = LIB.get(W), LIB.get(T)
    c, params, insts = _design(1)
    flat = wd.predict(c, drv, tw=t)
    lvl0 = wd.match_tweeter_level(c, drv, t)
    c.tweeter_horn = wd.tweeter_horn_preset("round", t)
    assert wd.tweeter_horn_key(c.tweeter_horn, t) == "round"
    g = wd.horn_gain(c.tweeter_horn, t.piston_radius, flat["f"])
    assert abs(g[flat["f"] < 100]).max() == pytest.approx(1.0, abs=1e-9)        # no effect in the bass
    k = np.argmin(np.abs(flat["f"] - 4000))
    assert 20 * np.log10(abs(g[k])) > 3.0
    withh = wd.predict(c, drv, tw=t)
    assert withh["spl_tweeter"][k] - flat["spl_tweeter"][k] == pytest.approx(20 * np.log10(abs(g[k])), abs=1e-6)
    assert wd.match_tweeter_level(c, drv, t) < lvl0 - 3
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        params2, insts2, info = wd.build(c, drv, t)
    tw_inst = next(i for i in insts2 if i["driver_id"] == t.id)
    assert tw_inst["horn"] == c.tweeter_horn and not info["layout_problems"]
    room = dict((k_, r) for k_, r, _ in info["layout_items"])["T1"]
    from speakersim.geometry import horn as hm
    assert room == pytest.approx(hm.outer_radius(hm.from_record(c.tweeter_horn)))
    # the waveguide's delay: a notch in the sum is flagged, with the polarity that helps when it does
    c.tweeter_level_db = wd.match_tweeter_level(c, drv, t)
    pr = wd.predict(c, drv, tw=t)
    msgs = [m for _l, m in wd.checks(c, drv, pr, tw=t) if "dips" in m]
    assert (wd.crossover_dip(c, pr) > 6.0) == bool(msgs)
    # edit merge: a hand-edited horn survives an unrelated edit, the wizard's own change replaces it
    p = _project(n=1)
    p.enclosure.wizard_choice = wd.choice_to_dict(c)
    tw_p = next(d for d in p.drivers if d.driver_id == t.id)
    mine = hm.starting_horn(t.piston_radius, 60.0).to_record()
    tw_p.horn = mine
    c2 = wd.choice_from_dict(p.enclosure.wizard_choice)
    c2.xo_freq = c.xo_freq * 1.1
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        pr, ins, _ = wd.build(c2, drv, t)
    apply_wizard_edit(p, _result(c2, pr, ins), LIB)
    assert next(d for d in p.drivers if d.driver_id == t.id).horn == mine
    c3 = wd.choice_from_dict(p.enclosure.wizard_choice)
    c3.tweeter_horn = None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        pr, ins, _ = wd.build(c3, drv, t)
    apply_wizard_edit(p, _result(c3, pr, ins), LIB)
    assert next(d for d in p.drivers if d.driver_id == t.id).horn is None


def test_wizard_waveguide_control(tmp_path):
    """Editing a 2-way made before the element list: its drivers become elements that keep the project instances'
    ids and loading devices (a hand-edited horn shows), a waveguide set on the tweeter element is built with it."""
    import copy
    import sys
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from speakersim.geometry import horn as hm
    from speakersim.geometry import wizard_elements as we
    from speakersim_app.wizard.design_wizard import DesignWizard
    p = _project(n=1)
    tw_p = next(d for d in p.drivers if d.driver_id == T)
    tw_p.horn = hm.starting_horn(LIB.get(T).piston_radius, 60.0).to_record()
    dlg = DesignWizard(units="in", edit=p, start="driver")
    for _ in range(5):
        app.processEvents()
    assert dlg.pages.currentIndex() == 1
    tws = we.of_role(dlg.c, "tweeter")
    assert len(tws) == 1 and tws[0]["uid"] == tw_p.id and tws[0]["horn"] == tw_p.horn
    assert {e["uid"] for e in dlg.c.elements if e["role"] != "port"} == {d.id for d in p.drivers}
    tws[0]["horn"] = wd.tweeter_horn_preset("rect", LIB.get(T))
    dlg.b_next.click(); app.processEvents()
    assert dlg.pages.currentIndex() == 2
    ti = next(i for i in dlg.insts if i["id"] == tw_p.id)
    assert ti["horn"]["kind"] == "rect"
    dlg._goto(3); app.processEvents()
    assert dlg.b_next.isEnabled()
    dlg._create()
    trial = copy.deepcopy(p)
    apply_wizard_edit(trial, dlg.edit_result, LIB)
    assert next(d for d in trial.drivers if d.id == tw_p.id).horn["kind"] == "rect"
    dlg.done(0)



def test_element_edit_keeps_a_passive_crossover():
    """A tweeter swap on a design saved before the newer crossover settings existed (stored as None) kept nothing
    of its passive network: the wizard's defaults counted as a change and the crossover was rebuilt as active
    filters. Never-set settings are no change, and a passive network stays while the ways stay."""
    from speakersim.geometry import wizard_elements as we
    c = we.template("ported", LIB.get(W), LIB)
    c.elements.append(we.new_element("tweeter", T, face="front"))
    we.sync(c, LIB)
    params, insts, _ = we.build(c, LIB)
    drivers = [DriverInstance(**i) for i in insts]
    choice = wd.choice_to_dict(c)
    for k in ("xo_freq2", "top_hp", "mid_level_db", "mid_polarity"):   # as an older file stored them
        choice[k] = None
    p = Project(name="passive", enclosure=EnclosureSpec(kind="wizard", params=params, wizard_choice=choice),
                drivers=drivers)
    xo = we.crossover(c, drivers)
    xo["type"], xo["template"] = "passive", "passive_hifi"
    for ch in xo["channels"]:
        ch["network"] = [{"kind": "C", "value": 4.7e-6}]               # stands for its parts
    p.crossover = xo
    other = next(r["id"] for r in LIB.records() if r.get("kind") == "tweeter" and r["id"] != T)
    c2 = wd.choice_from_dict(choice)
    for e in c2.elements:
        if e["role"] == "tweeter":
            e["driver_id"] = other
    we.sync(c2, LIB)
    params2, insts2, _ = we.build(c2, LIB)
    for d in insts2:                                     # the wizard keeps each element's id
        d["id"] = next((o.id for o in p.drivers if o.label == d["label"]), d.get("id"))
    notes = we.apply_edit(p, {"params": params2, "insts": insts2, "name": "", "choice": wd.choice_to_dict(c2)}, LIB)
    assert p.crossover["type"] == "passive" and p.crossover["template"] == "passive_hifi"
    assert all(ch.get("network") for ch in p.crossover["channels"])
    assert not any("set from the wizard" in n for n in notes)
    c3 = wd.choice_from_dict(wd.choice_to_dict(c2))
    c3.xo_freq = 3000.0                                  # a real change of the wizard's crossover: parts still kept
    params3, insts3, _ = we.build(c3, LIB)
    for d in insts3:
        d["id"] = next((o.id for o in p.drivers if o.label == d["label"]), d.get("id"))
    notes = we.apply_edit(p, {"params": params3, "insts": insts3, "name": "", "choice": wd.choice_to_dict(c3)}, LIB)
    assert p.crossover["type"] == "passive" and any("passive crossover kept" in n for n in notes)


def test_a_driver_moved_by_hand_keeps_its_spot_in_edit_design():
    """Moving the tweeter 5 cm up in Properties, then making the box bigger in Edit design, put the tweeter back
    where the wizard lays it out: the move was lost. The wizard adopts hand-moved drivers as placed."""
    from speakersim.geometry import wizard_elements as we
    c = we.template("sealed", LIB.get(W), LIB)
    c.elements.append(we.new_element("tweeter", T, face="front"))
    we.sync(c, LIB)
    _params, insts, _ = we.build(c, LIB)
    drivers = [DriverInstance(**i) for i in insts]
    assert we.adopt_positions(c, drivers, LIB) == []          # nothing moved: the wizard keeps laying them out
    tw = next(d for d in drivers if d.label.startswith("Tweeter"))
    tw.center = [tw.center[0], tw.center[1] + 0.05, tw.center[2]]
    assert we.adopt_positions(c, drivers, LIB) == [tw.label]
    c.volume *= 1.3
    _p2, insts2, _ = we.build(c, LIB)
    t2 = next(i for i in insts2 if i["id"] == tw.id)
    assert abs(t2["center"][1] - tw.center[1]) < 1e-6

@pytest.mark.parametrize("new", ["sbacoustics-sb17nrx2c35-8", "bc-15sw115"])
def test_a_woofer_swap_keeps_the_box(new):
    """Swapping the woofer in Edit design reset the box to the new driver's recommendation (9.7 x 40 x 29 in
    became 16 x 25 x 18 in). The box now stays; it only grows where the new driver doesn't fit."""
    from speakersim.geometry import wizard_elements as we
    old = "dayton-rs225-8"
    c = we.template("ported", LIB.get(old), LIB)
    we.sync(c, LIB)
    p0, _i, i0 = we.build(c, LIB)
    for e in we.of_role(c, "woofer"):
        e["driver_id"] = new
    we.sync(c, LIB)
    assert we.keep_box(c, old, LIB)
    p1, _i, i1 = we.build(c, LIB)
    assert all(b >= a - 1e-6 for a, b in zip(p0["inner"], p1["inner"]))   # never smaller
    assert abs(p1["inner"][2] - p0["inner"][2]) < 1e-6                        # the depth holds
    assert abs(i1["fb"] - i0["fb"]) < 0.05                                    # the tuning holds
    if new.startswith("sb"):                                                  # a smaller driver: the same box
        assert all(abs(a - b) < 1e-6 for a, b in zip(p0["inner"], p1["inner"]))
    else:                                                                     # a 15 in one: wider to hold it
        assert p1["inner"][0] > p0["inner"][0] + 0.05
