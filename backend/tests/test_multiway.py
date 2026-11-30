"""2-way / multi-driver support: series and parallel wiring, crossover channels, the analytic high-frequency model,
multi-driver wizard boxes (layout, rear port) and their build plans."""
import warnings
from types import SimpleNamespace

import numpy as np
import pytest


def _lib():
    from speakersim.drivers import DriverLibrary
    return DriverLibrary()


def _synthetic_sweep(n_woofers=2, tweeter=True, f=None):
    """Two woofers (+ a tweeter) on one baffle, transfer data from the analytic model (no FEM needed)."""
    from speakersim.fem.analytic import hf_transfer
    from speakersim.fem.simulation import Observation, SweepResult
    f = np.geomspace(100, 10000, 60) if f is None else f
    pls, kinds, labels = [], [], []
    for k in range(n_woofers):
        pls.append(SimpleNamespace(front_center=np.array([0.0, 0.1 + 0.2 * k, 0.0]), axis=np.array([0, 0, 1.0]),
                                   radius=0.065, one_sided=False))
        kinds.append("woofer"); labels.append(f"W{k + 1}")
    if tweeter:
        pls.append(SimpleNamespace(front_center=np.array([0.0, 0.5, 0.0]), axis=np.array([0, 0, 1.0]),
                                   radius=0.013, one_sided=True))
        kinds.append("tweeter"); labels.append("T")
    obs = Observation(ref=np.array([0, 0.3, 0.0]), forward=np.array([0, 0, 1.0]), up=np.array([0, 1.0, 0]),
                      r_eval=2.0, angles_deg=np.arange(-90, 91, 30.0))
    Za, D, H = hf_transfer(pls, kinds, obs, f, np.array([-0.12, -0.05, -0.3]), np.array([0.12, 0.65, 0.0]))
    sw = SweepResult(f, labels, kinds, Za, D, H, obs, np.zeros(0), np.zeros((0, 0, len(pls))), {}, {})
    return sw


def _drivers(tweeter=True):
    lib = _lib()
    w = next(r for r in lib.records() if r.get("kind") == "woofer")
    W = lib.get(w["id"])
    out = [W, W]
    if tweeter:
        out.append(lib.get("generic-1in-dome-tweeter"))
    return out


def _drives(n, **kw):
    from speakersim.post.response import Drive
    return [Drive(2.83, **kw) for _ in range(n)]


def test_series_and_parallel_wiring():
    from speakersim.post.response import evaluate
    sw = _synthetic_sweep(tweeter=False, f=np.geomspace(20, 2000, 50))
    drv = _drivers(tweeter=False)
    par = evaluate(sw, drv, _drives(2), [{"name": "Low", "members": [0, 1], "wiring": "parallel"}])
    ser = evaluate(sw, drv, _drives(2), [{"name": "Low", "members": [0, 1], "wiring": "series"}])
    Zp, Zs = np.abs(par["channels"]["Low"]["impedance"]), np.abs(ser["channels"]["Low"]["impedance"])
    Z1 = np.abs(par["drivers"]["W1"]["impedance"])
    # parallel halves, series doubles (each coil's own impedance stays the same)
    assert np.allclose(Zp, Z1 / 2, rtol=0.05)
    assert np.allclose(Zs, Z1 * 2, rtol=0.05)
    # series: one current through both, the voltages add to the channel voltage
    assert np.allclose(ser["drivers"]["W1"]["current"], ser["drivers"]["W2"]["current"])
    vsum = ser["drivers"]["W1"]["voltage"] + ser["drivers"]["W2"]["voltage"]
    assert np.allclose(vsum, ser["channels"]["Low"]["voltage"], rtol=1e-6)
    # series at the same voltage: a quarter of the power, i.e. about 6 dB quieter
    d = 20 * np.log10(np.abs(par["on_axis"]) / np.abs(ser["on_axis"]))
    assert np.allclose(d[5:40], 6.02, atol=0.5)


def test_crossover_sums_flat_and_channels_map(tmp_path):
    from speakersim.post.response import Drive, evaluate
    from speakersim.project import DriverInstance, Project
    from speakersim.project.pipeline import crossover_setup
    z = dict(center=[0, 0, 0], axis=[0, 0, 1])
    p = Project(drivers=[DriverInstance(id="a", label="W1", driver_id="x", **z),
                         DriverInstance(id="b", label="W2", driver_id="x", **z),
                         DriverInstance(id="c", label="T", driver_id="y", **z)])
    p.crossover = {"enabled": True, "voltage": 2.83, "channels": [
        {"name": "Low", "drivers": ["a", "b"], "wiring": "series", "hp": None, "lp": ["lr", 4, 2000.0],
         "gain_db": 0, "delay_s": 0, "polarity": 1},
        {"name": "High", "drivers": ["c"], "wiring": "parallel", "hp": ["lr", 4, 2000.0], "lp": None,
         "gain_db": -3.0, "delay_s": 0, "polarity": -1}]}
    drives, chans = crossover_setup(p, p.drivers)
    assert [c["members"] for c in chans] == [[0, 1], [2]] and chans[0]["wiring"] == "series"
    assert drives[0].lp == ["lr", 4, 2000.0] and drives[2].hp == ["lr", 4, 2000.0]
    assert drives[2].gain_db == -3.0 and drives[2].polarity == -1
    p.crossover["enabled"] = False
    assert crossover_setup(p, p.drivers) == (None, None)
    # an LR4 pair on point sources at the same spot sums to the unfiltered response (allpass)
    f = np.geomspace(200, 10000, 80)
    sw = _synthetic_sweep(n_woofers=1, tweeter=False, f=f)
    drv = _drivers(tweeter=False)[:1]
    full = evaluate(sw, drv, [Drive(2.83)])["on_axis"]
    lo = evaluate(sw, drv, [Drive(2.83, lp=("lr", 4, 2000.0))])["on_axis"]
    hi = evaluate(sw, drv, [Drive(2.83, hp=("lr", 4, 2000.0))])["on_axis"]
    assert np.allclose(np.abs(lo + hi), np.abs(full), rtol=1e-6)


def test_analytic_model_baffle_step_and_beaming():
    sw = _synthetic_sweep(n_woofers=1, tweeter=False, f=np.array([50.0, 200.0, 5000.0, 10000.0]))
    H = np.abs(sw.H[:, :, 0])
    on, off90 = H[:, 0], H[:, 1 + 6]         # horizontal arc: -90 ... +90 in 30 degree steps; index 6 = +90
    # low frequency: about half the high-frequency on-axis level (6 dB baffle step) and nearly omni
    lf = 20 * np.log10(on[0] / (2 * np.pi * 50.0)) - 20 * np.log10(on[2] / (2 * np.pi * 5000.0))
    assert -9 < lf < -3
    assert abs(20 * np.log10(off90[0] / on[0])) < 3
    # 10 kHz from a 6.5" cone: strongly beamed
    assert 20 * np.log10(off90[3] / on[3]) < -12
    # radiation resistance: mass-like at low ka, rho c S at high ka
    from speakersim.constants import C0, RHO0
    from speakersim.fem.analytic import radiation_impedance
    a = 0.065
    Z = radiation_impedance(a, np.array([0.01, 200.0]))
    assert Z[0].real < 1e-3 * RHO0 * C0 * np.pi * a * a
    assert abs(Z[1].real / (RHO0 * C0 * np.pi * a * a) - 1) < 0.02


def _multi(kind="ported", n=2, tw=True, **change):
    from speakersim.geometry import wizard_design as wd
    lib = _lib()
    drv = lib.get("generic-12-woofer")
    t = lib.get("generic-1in-dome-tweeter") if tw else None
    c = wd.recommended(kind, drv)
    wd.scale_for_woofers(c, n)
    if t:
        c.tweeter_id = t.id
        c.xo_freq = wd.recommended_xo(drv, t)
    for k, v in change.items():
        setattr(c, k, v)
    if kind == "ported":
        wd.fit_port(c, drv)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        p, insts, info = wd.build(c, drv, t)
    return c, p, insts, info, drv, t, lib


@pytest.mark.parametrize("arr", ["tweeter_top", "mtm"])
def test_multi_driver_wizard_layout(arr):
    c, p, insts, info, drv, t, lib = _multi(arrangement=arr)
    assert len(insts) == 3 and not info["layout_problems"]
    ys = {i["driver_id"]: [] for i in insts}
    for i in insts:
        ys[i["driver_id"]].append(i["center"][1])
    ty = ys[t.id][0]
    if arr == "mtm":
        assert min(ys[drv.id]) < ty < max(ys[drv.id])
    else:
        assert ty > max(ys[drv.id])
    # a dragged driver lands exactly there; an overlap is reported
    from speakersim.geometry import wizard_design as wd
    lay = dict(info["layout"])
    k = next(iter(lay))
    other = [kk for kk in lay if kk != k][0]
    c.layout = {**lay, k: list(lay[other])}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        _, _, info2 = wd.build(c, drv, t)
    assert info2["layout_problems"]


def test_rear_port_and_build_plans():
    from speakersim.geometry.cutlist import build_cutlist
    c, p, insts, info, drv, t, lib = _multi(port_shape="round", port_face="back")
    assert p["port"]["face"] == "back"
    cl = build_cutlist(p, [(i_, lib.get(i_["driver_id"])) for i_ in insts])
    holes = [(b.role, h.what) for b in cl.boards for h in b.holes]
    assert sum(1 for r, w in holes if w == "driver cut-out") == 3
    assert ("back", "port tube") in holes and ("front", "port tube") not in holes


def test_two_way_prediction_sums_and_checks():
    from speakersim.geometry import wizard_design as wd
    c, p, insts, info, drv, t, lib = _multi(kind="sealed", n=1)
    c.tweeter_level_db = wd.match_tweeter_level(c, drv, t)
    pr = wd.predict(c, drv, tw=t)
    assert pr["two_way"] and pr["f"][-1] >= 15000
    f, s = pr["f"], pr["spl"]
    band = (f > 400) & (f < 8000)
    assert np.ptp(s[band]) < 8        # no hole at the crossover
    c.tweeter_polarity = -1           # flipping the tweeter changes the sum around the crossover only
    s2 = wd.predict(c, drv, tw=t)["spl"]
    near = (f > c.xo_freq / 2) & (f < c.xo_freq * 2)
    far = (f < c.xo_freq / 8) | (f > c.xo_freq * 8)
    assert np.max(np.abs(s2 - s)[near]) > 1.0 and np.max(np.abs(s2 - s)[far]) < 0.5
    msgs = " ".join(m for _, m in wd.checks(c, drv, pr, info, t))
    assert "beam" in msgs.lower() or "crossover" in msgs.lower()


def test_impedance_is_measured_per_channel():
    """With a crossover, impedance = the channel driven alone (others shorted): never below Re, filter-independent."""
    from speakersim.post.response import Drive, evaluate
    f = np.geomspace(20, 20000, 80)
    sw = _synthetic_sweep(n_woofers=2, tweeter=True, f=f)
    drv = _drivers(tweeter=True)
    chans = [{"name": "Low", "members": [0, 1], "wiring": "parallel"}, {"name": "High", "members": [2], "wiring": "parallel"}]
    lo, hi = ("lr", 4, 2000.0), ("lr", 4, 2000.0)
    a = evaluate(sw, drv, [Drive(2.83, lp=lo), Drive(2.83, lp=lo), Drive(2.83, hp=hi)], chans)
    b = evaluate(sw, drv, [Drive(2.83), Drive(2.83), Drive(2.83)], chans)
    Zt = np.abs(a["drivers"]["T"]["impedance"])
    assert Zt.min() >= drv[2].Re * 0.98
    assert np.allclose(Zt, np.abs(b["drivers"]["T"]["impedance"]))
    assert np.allclose(np.abs(a["channels"]["Low"]["impedance"]), np.abs(b["channels"]["Low"]["impedance"]))
