"""Gates of improvement plan Phase 2, C1-a / C1-b / D6a: the fitted acoustic load, the large-signal driver model
and its data import.

C1-a  fitted load vs analytic sealed / vented boxes within 0.05 dB (5 Hz-2 kHz), passive; a 3D para-flex run's load
      within 0.2 dB at its line resonances.
C1-b  small signal = the linear evaluate() (0.05 dB on runs whose sampling resolves their resonances); a pure cubic
      stiffness (Duffing) gives H3 within 0.5 dB of an independent harmonic-balance solution; a symmetric Bl(x)
      only odd harmonics (even ones below -80 dB); an asymmetric Kms(x) a DC offset toward the softer side, of the
      size second-order theory gives (10 %); the coil's steady temperature P Rth (2 %) and time constant Rtv Ctv
      (2 %); input power = losses + power into the load (1 %).
D6a   CSV and polynomial imports, estimate shapes and labels."""
from __future__ import annotations

import math
import shutil
from pathlib import Path

import numpy as np
import pytest
from scipy.optimize import fsolve
from scipy.special import j1, struve

from speakersim.drivers import large_signal as dls
from speakersim.drivers.library import DriverLibrary
from speakersim.lumped import loadfit
from speakersim.post import large_signal as ls

RHO, C = 1.204, 343.0
EX = Path(__file__).resolve().parents[2] / "app" / "speakersim_app" / "examples"


def _piston(f, a):
    x = 2 * (2 * np.pi * f / C) * a
    return RHO * C * np.pi * a * a * (1 - 2 * j1(x) / x + 2j * struve(1, x) / x)


def _sealed_za(f, a, Vb):
    w = 2 * np.pi * f
    Sd = np.pi * a * a
    return _piston(f, a) + RHO * C ** 2 * Sd ** 2 / (Vb * 1j * w) + 1j * w * 8 / 3 * RHO * a ** 3


def _vented_za(f, a, Vb, rp=0.05, Lp=0.2):
    w = 2 * np.pi * f
    Sd, Sp = np.pi * a * a, np.pi * rp * rp
    Map = RHO * (Lp + 1.46 * rp) / Sp
    Zp = 1j * w * Map + RHO * C * (w / C) ** 2 / (4 * np.pi)
    Zb = 1 / (1j * w * Vb / (RHO * C ** 2) + 1 / Zp)
    return _piston(f, a) + Sd ** 2 * Zb + 1j * w * 8 / 3 * RHO * a ** 3


@pytest.fixture(scope="module")
def woofer():
    d = DriverLibrary().get("generic-12-woofer")
    d.complete()
    return d


def _system(d, Vb=0.06, f=None, curves=None, thermal=None):
    f = np.geomspace(10, 1000, 160) if f is None else f
    w = 2 * np.pi * f
    a = d.piston_radius
    Za = _sealed_za(f, a, Vb)[:, None, None]
    H = (1j * w * RHO * d.Sd / (2 * np.pi) * np.exp(-1j * w / C))[:, None]
    from dataclasses import replace
    dd = replace(d, large_signal=({"curves": curves or {}, "scale_to_ts": True,
                                   **({"thermal": thermal} if thermal else {})}))
    return ls.LSSystem(f, Za, H, [dd], ["woofer"], ["W"], np.ones((len(f), 1)))


# ---------------------------------------------------------------------------------------------------- C1-a
@pytest.mark.parametrize("kind", ["sealed", "vented"])
def test_fit_analytic_box(kind):
    f = np.geomspace(5, 2000, 300)
    Z = (_sealed_za(f, 0.11, 0.05) if kind == "sealed" else _vented_za(f, 0.11, 0.05))
    m = loadfit.fit(f, Z)
    db, deg = m.max_db_error(f, Z[:, None, None])
    assert db < 0.05, (db, m.order)
    assert m.passive and m.min_eig >= 0


def test_fit_two_cones_passive():
    """Two cones in one vented box (coupled through the box and their mutual radiation): a 2 x 2 load."""
    f = np.geomspace(10, 1000, 200)
    w = 2 * np.pi * f
    a = 0.11
    Sd = np.pi * a * a
    Zb = _vented_za(f, a, 0.08) - _piston(f, a) - 1j * w * 8 / 3 * RHO * a ** 3
    Z = np.zeros((len(f), 2, 2), complex)
    for i in range(2):
        for j in range(2):
            Z[:, i, j] = Zb + (_piston(f, a) + 1j * w * 8 / 3 * RHO * a ** 3 if i == j else 0.3 * _piston(f, a))
    m = loadfit.fit(f, Z)
    assert m.passive
    assert m.max_err < 0.02


def _example(name, tmp_path):
    from speakersim.project.io import ProjectDocument
    p = tmp_path / f"{name}.ssim"
    shutil.copy(EX / name / f"{name}.ssim", p)
    doc = ProjectDocument.open(p)
    return doc, doc.project.runs[-1].id


def test_fit_paraflex_resonances(tmp_path):
    doc, rid = _example("paraflex_sub", tmp_path)
    try:
        S = ls.from_run(doc, rid, use_cache=False)
        assert S.load.passive
        assert loadfit.resonance_error_db(S.load, S.f, S.Za) < 0.2
    finally:
        doc.close()


@pytest.mark.parametrize("name,tol", [("sealed_10", 0.05), ("ported_12", 0.05), ("paraflex_sub", 0.2)])
def test_small_signal_equals_evaluate(name, tol, tmp_path):
    """1 mV: the stepped sine equals the linear evaluate() of the run (the fitted load's error only; the time
    stepping itself is within 0.01 dB of the fitted load's linear response)."""
    from speakersim.post import ls_ports
    from speakersim.post.response import spl
    from speakersim.project.pipeline import evaluate_inputs, run_inputs
    doc, rid = _example(name, tmp_path)
    try:
        S = ls.from_run(doc, rid)
        sweep, drv, dr, ch, _ = run_inputs(doc, rid)
        res = evaluate_inputs(sweep, drv, dr, ch)
        amp = res["drive_voltage"]
        Zs = S.Za
        S.Za = ls_ports.impedance_of(S.load, S.f)
        _, pfit = S.linear(S.f, 1e-3)
        S.Za = Zs
        for q in range(0, len(S.f), 3):
            p = ls.sine_point(S, float(S.f[q]), 1e-3, 1)
            assert p["settled"]
            assert abs(p["spl"] - spl(res["on_axis"][q] * 1e-3 / amp)) < tol, S.f[q]
            assert abs(p["spl"] - spl(pfit[q])) < 0.01, S.f[q]
        # the cache: a second build reads the fitted load back
        cached = "loadfit_plugs.json" if S.load.hybrid else "loadfit.json"
        assert (Path(doc.results_dir(rid)) / cached).exists()
        S2 = ls.from_run(doc, rid)
        assert S2.load.order == S.load.order
    finally:
        doc.close()


# ---------------------------------------------------------------------------------------------------- C1-b
def _hb_duffing(S, f0, vrms, c3, nh=9):
    """Independent harmonic balance (odd harmonics, alternating frequency / time) of the same driver with
    Kms(x) = k0 (1 + c3 x^2), against the fitted load: the cone's pressure harmonics."""
    d = S.drivers[0]
    k0 = 1.0 / d.Cms
    hs = np.arange(1, nh + 1, 2)
    w = 2 * np.pi * f0 * hs
    Za = S.load(w / (2 * np.pi))[:, 0, 0]
    ze = d.Ze(w)
    Z = d.Rms + 1j * w * S.Mmd[0] + k0 / (1j * w) + Za + d.Bl ** 2 / ze
    F = np.zeros(len(hs), complex)
    F[0] = d.Bl * SQ2 * vrms / ze[0]
    N = 256
    t = np.arange(N) / N

    def xt(X):
        return np.real(sum(X[q] * np.exp(2j * np.pi * h * t) for q, h in enumerate(hs)))

    def res(v):
        X = v[:len(hs)] + 1j * v[len(hs):]
        x = xt(X)
        fnl = k0 * c3 * x ** 3
        Fn = np.array([2.0 / N * np.sum(fnl * np.exp(-2j * np.pi * h * t)) for h in hs])
        r = Z * (1j * w * X) + Fn - F
        return np.concatenate([r.real, r.imag]) / abs(F[0])

    X0 = F / (Z * 1j * w)
    v = fsolve(res, np.concatenate([X0.real, X0.imag]), xtol=1e-13)
    X = v[:len(hs)] + 1j * v[len(hs):]
    U = 1j * w * X
    H = ls._interp_c(S.f, S.Hon, w / (2 * np.pi), S.tau)[:, 0]
    return H * U


SQ2 = math.sqrt(2.0)


def test_duffing_matches_harmonic_balance(woofer):
    k0 = 1.0 / woofer.Cms
    c3 = 1.0 / (0.006 ** 2)                         # Kms doubles at 6 mm
    xs = np.linspace(-0.015, 0.015, 31)
    S = _system(woofer, curves={"Kms": {"poly": [k0, 0.0, k0 * c3], "range": [-0.015, 0.015]}})
    for f0, v in ((30.0, 8.0), (60.0, 15.0)):
        p = ls.sine_point(S, f0, v, 5)
        P = _hb_duffing(S, f0, v, c3)
        h3_hb = 20 * np.log10(abs(P[1]) / abs(P[0]))
        h3 = 20 * np.log10(p["harm_pct"][1] / 100)
        assert p["thd"] > 0.5                               # a real nonlinearity, not the linear limit
        assert abs(h3 - h3_hb) < 0.5, (f0, h3, h3_hb)
        assert abs(p["spl"] - 20 * np.log10(abs(P[0]) / SQ2 / 2e-5)) < 0.05


def test_symmetric_bl_only_odd_harmonics(woofer):
    bl0 = woofer.Bl
    S = _system(woofer, curves={"Bl": {"poly": [bl0, 0.0, -bl0 / (0.012 ** 2)], "range": [-0.012, 0.012]}})
    p = ls.sine_point(S, 40.0, 20.0, 5)
    hp = p["harm_pct"]          # H2..H5
    assert hp[1] > 0.3          # H3 clearly there
    assert 20 * np.log10(hp[0] / 100) < -80 and 20 * np.log10(hp[2] / 100) < -80
    assert abs(p["x_dc"][0]) < 1e-6 * p["x1"][0]


def test_asymmetric_kms_dc_offset(woofer):
    """Kms(x) = k0 (1 + a x): stiffer outward. The cone drifts inward (toward the softer side) by
    x_dc = -k0 a <x^2> / K_dc, K_dc = k0 + the box's air spring (second order in the amplitude)."""
    k0 = 1.0 / woofer.Cms
    a = 15.0                                       # 1/m: +1.5 % stiffness per mm
    S = _system(woofer, curves={"Kms": {"poly": [k0, k0 * a], "range": [-0.02, 0.02]}})
    p = ls.sine_point(S, 40.0, 4.0, 3)
    X1 = p["x1"][0] * 1e-3
    K_dc = k0 + float(S.load.K[0, 0])
    expect = -k0 * a * X1 ** 2 / 2 / K_dc * 1e3
    assert p["x_dc"][0] < 0
    assert abs(p["x_dc"][0] - expect) < 0.10 * abs(expect), (p["x_dc"][0], expect)


def test_thermal_steady_state_and_time_constant(woofer):
    th = {"Rtv": 2.0, "Ctv": 5.0, "Rtm": 1.0, "Ctm": 50.0, "coil": "copper"}
    S = _system(woofer, thermal=th)
    fs = 4000.0
    h = 1 / fs
    disc = S.disc(h)
    state, xi = S.new_state()
    accel = 100.0                                  # thermal capacities / 100: tau_v = 0.1 s, tau_m = 0.5 s
    t = np.arange(1, int(6.0 * fs) + 1) / fs
    V = (SQ2 * 10.0 * np.sin(2 * np.pi * 200 * t))[:, None]
    x, u, i, fl, Tv, v, nf = S.step(V, h, state, xi, disc, accel)
    n_per = int(fs / 200)
    re = S.Re0[0] * (1 + S.alpha[0] * Tv[-n_per:, 0])
    P = np.mean(re * i[-n_per:, 0] ** 2)
    T_end = np.mean(Tv[-n_per:, 0])
    assert abs(T_end - P * (th["Rtv"] + th["Rtm"])) < 0.02 * T_end
    # time constant: magnet held at ambient (tiny Rtm), constant resistance
    th2 = {"Rtv": 2.0, "Ctv": 5.0, "Rtm": 1e-6, "Ctm": 1.0, "alpha": 1e-12}
    S2 = _system(woofer, thermal=th2)
    state, xi = S2.new_state()
    x, u, i, fl, Tv, v, nf = S2.step(V, h, state, xi, S2.disc(h), accel)
    tau = th2["Rtv"] * th2["Ctv"] / accel
    Pm = np.mean(S2.Re0[0] * i[-n_per:, 0] ** 2)
    k = int(round(tau * fs))
    frac = np.mean(Tv[k - n_per // 2:k + n_per // 2, 0]) / (Pm * th2["Rtv"])
    assert abs(frac - (1 - math.exp(-1))) < 0.02


def test_energy_balance(woofer):
    """Steady state: electrical input = coil + suspension losses + power into the load (radiated and lost in
    the box), with every nonlinearity on."""
    d = woofer
    S = _system(d, curves=dls.estimate(d)["curves"])
    p = ls.sine_point(S, 35.0, 25.0, 5)
    n = p["n_per"] * max(1, len(p["v"]) // p["n_per"])
    v, i, u, fl = (p[k][-n:, 0] for k in ("v", "i", "u", "fl"))
    pin = np.mean(v * i)
    loss = np.mean(S.Re0[0] * i ** 2) + np.mean(S.Rms[0] * u ** 2)
    load = np.mean(fl * u)
    assert p["thd"] > 1
    assert abs(pin - loss - load) < 0.01 * pin, (pin, loss, load)


def test_analyses_run(woofer):
    """Every analysis runs end to end on a small system and gives sane numbers."""
    d = woofer
    from dataclasses import replace
    S = _system(d, curves=dls.estimate(d)["curves"])
    spec = ls.LSSpec(analysis="sine", level=10.0, f_lo=20, f_hi=200, ppo=2)
    r = ls.analyse(S, spec)
    assert len(r["sine"]["f"]) >= 4 and np.all(np.isfinite(r["sine"]["thd"]))
    r = ls.analyse(S, ls.LSSpec(analysis="levels", levels=[1.0, 30.0], f_lo=20, f_hi=200, ppo=2))
    comp = np.array(r["vs_level"]["spl"]) - np.array(r["vs_level"]["spl_lin"])
    assert np.all(np.abs(comp[:, 0]) < 0.05)            # 1 V: linear
    assert np.min(comp[:, 1]) < -0.2                    # 30 V: compressed somewhere
    r = ls.analyse(S, ls.LSSpec(analysis="maxspl", f_lo=30, f_hi=120, ppo=1, thd_limit=10.0, v_max=60.0))
    assert all(lim in ("thd", "amplifier", "excursion") for lim in r["maxspl"]["limit"])
    r = ls.analyse(S, ls.LSSpec(analysis="twotone", level=10.0, f1=30.0, f_lo=20, f_hi=400, ppo=1))
    assert len(r["twotone"]["f2"]) >= 2 and np.all(np.array(r["twotone"]["imd2"]) > 0)
    r = ls.analyse(S, ls.LSSpec(analysis="multitone", level=10.0, f_lo=20, f_hi=300))
    assert len(r["multitone"]["mtnd_db"]) >= 3
    th = {"Rtv": 2.0, "Ctv": 20.0, "Rtm": 1.0, "Ctm": 500.0}
    S2 = _system(d, curves=dls.estimate(d)["curves"], thermal=th)
    r = ls.analyse(S2, ls.LSSpec(analysis="noise", level=10.0, duration=2.0, accel=50.0, f_lo=20, f_hi=200))
    T = np.array(r["noise"]["Tv"])
    assert T[-1, 0] > T[len(T) // 4, 0] > 0
    assert np.isfinite(r["noise"]["compression_db"]).any()


def test_linear_flags_switch_off_nonlinearity(woofer):
    d = woofer
    S = _system(d, curves=dls.estimate(d)["curves"])
    S_lin = ls.LSSystem(S.f, S.Za, S.Hon, S.drivers, S.kinds, S.labels, S.T, nonlin={k: False for k in ls.NONLIN},
                        load=S.load)
    p = ls.sine_point(S_lin, 30.0, 30.0, 5)
    assert p["thd"] < 1e-4
    assert abs(p["spl"] - p["spl_lin"]) < 0.05


# ------------------------------------------------------------------------------------------------------ D6a
def test_estimate_shapes(woofer):
    rec = dls.estimate(woofer)
    cs = dls.curve_set(woofer, rec)
    xm = woofer.Xmax
    bl = dls.eval_poly(cs["Bl"]["c"], cs["Bl"]["range"], [0.0, xm])
    assert abs(bl[0] - woofer.Bl) < 1e-6 * woofer.Bl
    assert abs(bl[1] / bl[0] - 0.82) < 0.02
    xl = woofer.Xmech if woofer.Xmech and woofer.Xmech > xm else 2 * xm
    k = dls.eval_poly(cs["Kms"]["c"], cs["Kms"]["range"], [0.0, xl])
    assert abs(k[1] / k[0] - 4.0) < 0.1
    assert all(c["label"] == "estimated" for c in rec["curves"].values())
    assert any("ESTIMATED" in w for w in dls.warnings(woofer, rec))


def test_csv_import(woofer):
    txt = "x [mm]; Bl [T m]; Cms [mm/N]; Le [mH]\n" + "\n".join(
        f"{x:.1f}; {woofer.Bl * (1 - 0.004 * x * x):.4f}; {woofer.Cms * 1e3 / (1 + 0.01 * x * x):.5f}; "
        f"{woofer.Le * 1e3 * (1 - 0.02 * x):.4f}" for x in np.arange(-10, 10.5, 1.0))
    rec = dls.parse_csv(txt, source="test table")
    assert set(rec["curves"]) == {"Bl", "Kms", "Le"}
    cs = dls.curve_set(woofer, rec)
    assert cs["Kms"]["fit_err"] < 0.01
    k5 = dls.eval_poly(cs["Kms"]["c"], cs["Kms"]["range"], 0.005)
    assert abs(k5 * woofer.Cms - 1.25) < 0.02
    assert cs["Bl"]["range"] == (-0.010, 0.010)
    assert rec["curves"]["Bl"]["label"] == "measured" and rec["curves"]["Bl"]["source"] == "test table"


def test_poly_import_mm_units(woofer):
    txt = "range: -8, 8\nBl [T m]: 17.0, -0.05, -0.08\nKms [N/mm]: 5.6, 0.1, 0.05\nLe [mH]: 0.8, -0.02\n"
    rec = dls.parse_poly(txt, x_unit="mm", source="report")
    c = rec["curves"]
    assert c["Bl"]["range"] == [-0.008, 0.008]
    # Bl at 5 mm: 17 - 0.25 - 2 = 14.75 T m
    assert abs(np.polynomial.polynomial.polyval(0.005, c["Bl"]["poly"]) - 14.75) < 1e-9
    assert abs(np.polynomial.polynomial.polyval(0.002, c["Kms"]["poly"]) - (5.6 + 0.2 + 0.2) * 1e3) < 1e-6
    with pytest.raises(ValueError):
        dls.parse_poly("Bl: 1, 2\n")                 # no range


def test_beyond_range_extrapolates_and_flags(woofer):
    rec = {"curves": {"Bl": {"poly": [woofer.Bl, 0, -woofer.Bl / 0.01 ** 2 * 0.3], "range": [-0.005, 0.005]}}}
    cs = dls.curve_set(woofer, rec)
    y, dy = dls.eval_poly(cs["Bl"]["c"], cs["Bl"]["range"], np.array([0.005, 0.006, 1.0]), cs["Bl"]["floor"], True)
    assert abs(y[1] - (y[0] + dy[0] * 0.001)) < 1e-9        # the end tangent
    assert y[2] == pytest.approx(cs["Bl"]["floor"])        # floored far out
    S = _system(woofer, curves=rec["curves"])
    p = ls.sine_point(S, 25.0, 40.0, 3)
    assert p["beyond"] == ["W"]


# ---------------------------------------------------------------------------------------------------- B2
def _vented_blocked(f, a, Vb, rp, Lp):
    """A vented box as cone + port plug, every term exact and lumped: (Za_free, G, Zpp, Zcc, Zcp, Hc, Hp, Sp)."""
    w = 2 * np.pi * f
    Sd, Sp = np.pi * a * a, np.pi * rp * rp
    Cb = Vb / (RHO * C ** 2)
    Mp = RHO * (Lp + 1.46 * rp) * Sp                                   # the port's air mass (kg)
    Zrp = RHO * C * Sp * (w * rp / C) ** 2 / 2                         # the mouth's radiation resistance
    Zcc = _piston(f, a) + 1j * w * 8 / 3 * RHO * a ** 3 + Sd * Sd / (1j * w * Cb)
    Zcp = Sd * Sp / (1j * w * Cb)
    Zpp = 1j * w * Mp + Zrp + Sp * Sp / (1j * w * Cb)
    G = -Zcp / Zpp
    Za = Zcc - Zcp * Zcp / Zpp
    Hc = 1j * w * RHO * Sd / (2 * np.pi) * np.exp(-1j * w / C)
    Hp = 1j * w * RHO * Sp / (2 * np.pi) * np.exp(-1j * w / C)
    return Za, G, Zpp, Zcc, Zcp, Hc, Hp, Sp


def _plug_system(d, K, f=None):
    from speakersim.post import ls_ports
    f = np.geomspace(8, 800, 200) if f is None else f
    Za, G, Zpp, Zcc, Zcp, Hc, Hp, Sp = _vented_blocked(f, d.piston_radius, 0.08, 0.05, 0.25)
    Hon = Hc + Hp * G
    pl = {"name": "Port", "area": Sp, "Zpp": Zpp, "G": G[:, None], "Hp": Hp, "probe": 0}
    Zaug, Haug, Taug, Gaug = ls_ports.augment(Za[:, None, None], Hon[:, None], np.ones((len(f), 1)),
                                              G[:, None, None], ["Port"], [pl])
    from dataclasses import replace
    dd = replace(d, large_signal={"curves": {}, "scale_to_ts": True})
    S = ls.LSSystem(f, Zaug, Haug, [dd, ls_ports.plug_driver(pl)], ["woofer", "plug"], ["W", "Port"], Taug,
                    Gu=Gaug, probe_names=["Port"], plug_area=[0.0, Sp], port_k={"Port": K},
                    nonlin={"Bl": False, "Kms": False, "Le": False, "thermal": False})
    return S, (f, Za, G, Zpp, Zcc, Zcp, Hc, Hp, Sp)


def test_port_plug_augmentation_is_exact():
    """The augmented cone-plug load reproduces the blocked lumped matrix, and a lossless plug the free system."""
    from speakersim.post import ls_ports
    f = np.geomspace(8, 800, 50)
    Za, G, Zpp, Zcc, Zcp, Hc, Hp, Sp = _vented_blocked(f, 0.13, 0.08, 0.05, 0.25)
    pl = {"name": "Port", "area": Sp, "Zpp": Zpp, "G": G[:, None], "Hp": Hp, "probe": 0}
    Zaug, Haug, _, Gaug = ls_ports.augment(Za[:, None, None], (Hc + Hp * G)[:, None], np.ones((50, 1)),
                                           G[:, None, None], ["Port"], [pl])
    assert np.allclose(Zaug[:, 0, 0], Zcc) and np.allclose(Zaug[:, 0, 1], Zcp) and np.allclose(Zaug[:, 1, 0], Zcp)
    assert np.allclose(Haug[:, 0], Hc) and np.allclose(Gaug[:, 0], [0, 1])


def _describing_function(S, lumped, d, f0, vrms, K):
    """Quasi-steady port compression: the lumped cone + port circuit with the jet loss replaced by its fundamental
    (|v| v -> 8 / (3 pi) |V| V, V peak), iterated to a fixed point. On-axis SPL and port speed (rms)."""
    f, Za, G, Zpp, Zcc, Zcp, Hc, Hp, Sp = lumped
    i = lambda Y: np.interp(f0, f, Y.real) + 1j * np.interp(f0, f, Y.imag)
    w = 2 * np.pi * f0
    ze = d.Ze(np.array([w]))[0]
    Zm = d.Rms + 1j * w * d.Mmd + 1 / (1j * w * d.Cms) + d.Bl ** 2 / ze
    E = d.Bl * vrms * SQ2 / ze
    Kq = RHO * K * Sp / 2
    V = 0.0
    for _ in range(200):
        A = np.array([[Zm + i(Zcc), i(Zcp)], [i(Zcp), i(Zpp) + Kq * 8 / (3 * np.pi) * abs(V)]])
        U, Vn = np.linalg.solve(A, [E, 0])
        V = 0.5 * V + 0.5 * Vn
    p = i(Hc) * U + i(Hp) * V
    return 20 * np.log10(abs(p) / SQ2 / 2e-5), abs(V) / SQ2


@pytest.mark.parametrize("K", [0.8, 1.5])
def test_port_compression_vs_quasi_steady(woofer, K):
    """Port compression at the tuning, from 1 mV to the level where the port's air speed passes ~20 m/s: the time
    model vs the quasi-steady (describing function) solution of the same lumped circuit within 0.5 dB, the linear
    limit unchanged and the compression growing with level."""
    S, lumped = _plug_system(woofer, K)
    U, _ = S.linear(S.f)
    fb = float(S.f[np.argmax(np.abs(U[:, 1]))])
    comp = []
    for v in (1e-3, 5.0, 15.0, 30.0):
        q = ls.sine_point(S, fb, v, 3)
        spl_df, vp_df = _describing_function(S, lumped, woofer, fb, v, K)
        assert abs(q["spl"] - spl_df) < 0.5, (v, q["spl"], spl_df)
        comp.append(q["spl"] - 20 * np.log10(v))
    comp = [comp[0] - c for c in comp]                 # compression vs the 1 mV level (dB)
    assert comp[1] < comp[2] < comp[3] and comp[3] > 1.0, comp


@pytest.mark.slow
def test_load_fit_of_a_wide_hybrid_run():
    """The Tifa 6 bookshelf example (18 Hz - 18 kHz, 3D below 280 Hz, analytic above): the 80 / 120 pole budgets
    leave only the passive-terms fit (750 % worst error, every level 5-10 dB low); fit_best's 40-pole budget fits it
    to within 20 %."""
    from pathlib import Path
    from speakersim.lumped import loadfit
    from speakersim.project.io import ProjectDocument
    from speakersim.project.pipeline import run_inputs
    ex = Path(__file__).resolve().parents[2] / "app" / "speakersim_app" / "examples" / "bookshelf_tifa6" / "bookshelf_tifa6.ssim"
    doc = ProjectDocument.open(ex)
    sweep, drv, *_ = run_inputs(doc, doc.project.runs[0].id)
    f = np.asarray(sweep.freqs)
    zs = lambda fq: ls._self_impedance(fq, drv, list(sweep.source_kinds), [0.0] * len(drv))  # noqa: E731
    m = loadfit.fit_best(f, np.asarray(sweep.Za), zself=zs)
    assert m.passive and m.max_err < 0.2
