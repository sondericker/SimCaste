"""Compression drivers outside the transient solver: the analytic model above the 3D range, the 3D fields, the
efficiency, and the driver editor keeping each driver's type and placeholder marking."""
import numpy as np
import pytest


def _placements():
    from speakersim.geometry.scene import DriverPlacement
    w = DriverPlacement("W", "w", np.array([0.1, 0.2, 0.3]), np.array([0, 0, 1.0]), 0.06, 0.075)
    cd = DriverPlacement("CD", "cd", np.array([0.1, 0.05, 0.3]), np.array([0, 0, 1.0]), 0.0127, 0.028, one_sided=True)
    return [w, cd]


def test_analytic_compression_driver_is_a_matched_source_into_its_radiation_load():
    from speakersim.constants import C0, RHO0
    from speakersim.fem.analytic import _field, baffle_outline, hf_transfer, radiation_impedance
    from speakersim.fem.simulation import Observation, image_points
    pl = _placements()
    obs = Observation(np.zeros(3), np.array([0, 0, 1.0]), np.array([0, 1.0, 0]), 2.0)
    f = np.array([50.0, 3000.0, 30000.0])
    Za, D, H = hf_transfer(pl, ["woofer", "compression"], obs, f, np.zeros(3), np.array([0.2, 0.4, 0.3]),
                           image_points=image_points)
    assert Za.shape == (3, 1, 1) and D.shape == (3, 1, 1) and H.shape == (3, len(obs.points()), 2)
    # the compression driver's column is the piston field per unit velocity times u / p_s = 1 / (rho c + Zr / S)
    k = 2 * np.pi * f / C0
    c = pl[1].front_center
    e, ew = baffle_outline(c, pl[1].axis, np.zeros(3), np.array([0.2, 0.4, 0.3]))
    piston = _field(c, pl[1].axis, pl[1].radius, k, 2 * np.pi * f, obs.points(), e, ew)
    ratio = H[:, 0, 1] / piston[:, 0]
    S = np.pi * pl[1].radius ** 2
    assert np.allclose(ratio, 1 / (RHO0 * C0 + radiation_impedance(pl[1].radius, k) / S))
    # small throat: almost no load, u = p_s / (rho c); large ka: the load is rho c too, u = p_s / (2 rho c)
    assert abs(ratio[0] * RHO0 * C0 - 1) < 0.05 and abs(abs(ratio[2]) * 2 * RHO0 * C0 - 1) < 0.1


def _sweep_with_cd():
    from speakersim.fem.simulation import Observation, SweepResult
    f = np.geomspace(500, 5000, 9)
    nf = len(f)
    obs = Observation(np.zeros(3), np.array([0, 0, 1.0]), np.array([0, 1.0, 0]), 2.0)
    nobs = len(obs.points())
    H = np.ones((nf, nobs, 2), complex)
    Za = np.full((nf, 1, 1), 10 + 5j)
    D = np.zeros((nf, 1, 1), complex)
    fields = np.zeros((2, 4, 2), np.complex64)
    fields[:, :, 1] = 1.0                       # only the compression driver's unit field is non-zero
    return SweepResult(f, ["W", "CD"], ["woofer", "compression"], Za, D, H, obs, np.array([800.0, 2000.0]), fields,
                       {}, {}, [], None)


def test_fields_and_efficiency_include_the_compression_driver():
    from speakersim.drivers import DriverLibrary
    from speakersim.post.analysis import analyze
    from speakersim.post.field import FieldInterpolator, snapshot_pressures
    from speakersim.post.response import Drive, evaluate
    lib = DriverLibrary()
    w = next(lib.get(r["id"]) for r in lib.records() if r.get("kind", "woofer") == "woofer" and not r.get("generic"))
    cd = lib.get("generic-1in-cd")
    sw = _sweep_with_cd()
    res = evaluate(sw, [w, cd], [Drive(), Drive()])
    snaps = snapshot_pressures(sw, res)
    assert all(np.abs(p).max() > 0 for _f, p in snaps)          # was zero: the views drove the cones only
    assert np.abs(FieldInterpolator(sw, res).pressure(1200.0)).max() > 0
    A = analyze(res, [w, cd], ["W", "CD"])
    p_w = A["drivers"]["W"]["power_W"]
    assert np.allclose(A["acoustic"]["electrical_power_W"], p_w + 2.83 ** 2 / (cd.nominal_impedance or 8.0))


def test_driver_editor_keeps_tweeters_and_placeholder_marks():
    import sys
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim_app.panels.driver_library import DriverLibraryDialog
    dlg = DriverLibraryDialog()
    recs = {r["id"]: r for r in dlg.lib.records()}
    tw = next(r for r in recs.values() if r.get("kind") == "tweeter")
    dlg._load(dict(recs["generic-1in-cd"]), read_only=True)       # the combo was on "compression"
    dlg._load(dict(tw), read_only=True)
    dlg._duplicate()
    assert dlg._record_from_form()["kind"] == "tweeter"
    gen = next(r for r in recs.values() if r.get("generic") and r.get("kind") == "woofer")
    dlg._load(dict(gen), read_only=True)
    dlg._duplicate()
    assert dlg._record_from_form()["generic"] is True
    dlg.deleteLater()


# ------------------------------------------------------------------ the source module (drivers/compression.py)
def _synthetic_cd(**kw):
    """A made-up compression driver for the source-module checks (not a library entry: these numbers are not a real
    product's)."""
    import math
    from speakersim.drivers.model import Driver
    a, at, h, L = 0.022, 0.0127, 0.001, 0.008
    rec = dict(id="t", manufacturer="test", model="synthetic", kind="compression", Re=6.0, Le=0.0, Bl=10.0,
               Mms=1.5e-3, Fs=600.0, Qms=5.0, Sd=math.pi * a * a, throat_diameter=2 * at,
               front_chamber=math.pi * a * a * h, plug_length=L, chamber_exit_radius=at, nominal_impedance=8.0)
    rec.update(kw)
    return Driver(**rec).complete(), (a, at, h, L)


def test_matched_source_and_throat_load_identities():
    from speakersim.drivers import compression as cdm
    from speakersim.drivers.library import DriverLibrary
    f = np.geomspace(300, 20000, 30)
    cd = DriverLibrary().get("generic-1in-cd")
    assert cdm.model_name(cd) == "generic" and not cdm.has_motor(cd)
    p_s, z_s = cdm.source(cd, f)
    assert np.allclose(z_s, cdm.Z0) and np.allclose(p_s, cd.cd_source_pressure(f, 1.0 / (cd.nominal_impedance or 8)))
    zL = cdm.Z0 * (0.3 + 0.8j) * np.ones(len(f))
    assert np.allclose(cdm.equivalent_excitation(cd, f, zL), p_s)        # a matched source: nothing changes
    # the load back from a matched solve's throat pressure, and the same throat flow for any source
    Pt = zL / (cdm.Z0 + zL)
    assert np.allclose(cdm.load_from_pt(Pt), zL)
    drv, _ = _synthetic_cd()
    p2, z2 = cdm.source(drv, f)
    s_eq = cdm.equivalent_excitation(drv, f, zL)
    assert np.allclose(s_eq / (cdm.Z0 + zL), p2 / (z2 + zL))


def test_two_port_matches_a_full_2d_solve():
    """The source module (two-port: chamber compliance, radial chamber flow, channel as a tube) into the load of its
    exit vs the full axisymmetric solve of diaphragm + chamber + channel with the motor coupled: SPL within 0.2 dB
    to 2 kHz and 1.2 dB to k a = 2 of the chamber; impedance within 5 % away from the resonance peak. Lossless walls (both
    sides the same physics). Above k a = 3.83 the chamber's radial mode is outside a lumped source's reach."""
    import math
    import netgen.occ as occ
    from speakersim.drivers import compression as cdm
    from speakersim.fem import axisym
    from speakersim.geometry.cover import Cover
    drv, (a, at, h, L) = _synthetic_cd()
    f = np.geomspace(300, 5000, 21)
    cov = Cover(pattern="center", chamber_depth=h, chamber_radius=a, plate=L, rim=0.01, open_radius=at)
    des = axisym.cover_in_baffle(cov, None, a=a)
    des.wall_losses = False
    full = axisym.sweep(des, f)
    w = 2 * np.pi * f
    Zeb = drv.Ze(w)
    Zm = drv.Rms + 1j * w * drv.Mmd + 1 / (1j * w * drv.Cms)
    u = drv.Bl * 2.83 / Zeb / (Zm + drv.Bl ** 2 / Zeb + full.Za[:, 0, 0])
    p_full = full.H[:, 0, 0] * u
    Z_full = Zeb + drv.Bl ** 2 / (Zm + full.Za[:, 0, 0])
    # the exit's own load: a piston of the throat's size on top of the same cover, standing on the baffle
    zt, ro, R = h + L, a + 0.01, 0.1
    wp = occ.WorkPlane()
    wp.MoveTo(0, zt).LineTo(at, zt, name="cone_front_0").LineTo(ro, zt, name="cover").LineTo(ro, 0, name="cover")
    wp.LineTo(R, 0, name="baffle").ArcTo(0, R, occ.gp_Vec2d(0, 1), name="outer").LineTo(0, zt, name="axis")
    face = wp.Face()
    face = face if face.mass > 0 else face.Reversed()
    dx = axisym.AxiDesign(face, R, True, [axisym.AxiSource(0)])
    dx.wall_losses = False
    ex = axisym.sweep(dx, f)
    St = math.pi * at * at
    zL = ex.Za[:, 0, 0] / St
    p_s, z_s = cdm.source(drv, f)
    p_mod = ex.H[:, 0, 0] * 2.83 * p_s / (z_s + zL)
    d = np.abs(20 * np.log10(np.abs(p_mod / p_full)))
    ka = w / 343 * a
    assert d[f <= 2000].max() < 0.2 and d[ka <= 2].max() < 1.2
    Z_mod = cdm.electrical(drv, f, zL, 2.83)["impedance"]
    away = np.abs(f - drv.Fs) > 0.3 * drv.Fs
    assert np.max(np.abs(np.abs(Z_mod[away]) / np.abs(Z_full[away]) - 1)) < 0.05


def test_pwt_curve_sources():
    """A datasheet plane-wave-tube curve: alone, a matched minimum-phase source that reproduces it; with a motor
    model, it calibrates the level (the model keeps its impedance)."""
    import math
    from speakersim.drivers import compression as cdm
    f0 = np.geomspace(200, 30000, 120)
    hp = (1j * f0 / 800) ** 2 / ((1j * f0 / 800) ** 2 + math.sqrt(2) * 1j * f0 / 800 + 1)   # 2nd-order at 800 Hz
    curve = {"f": list(f0), "db": list(110 + 20 * np.log10(np.abs(hp))), "watts": 1.0}
    drv, _ = _synthetic_cd(pwt_curve=curve, Re=None, Bl=None, Mms=None, Fs=None, Qms=None, front_chamber=None)
    assert cdm.model_name(drv) == "PWT curve"
    f = np.geomspace(400, 10000, 15)
    p = cdm.pwt_pressure(drv, f, volts=math.sqrt(8.0))                    # 1 W into 8 ohm
    want = np.interp(np.log(f), np.log(f0), curve["db"])
    assert np.max(np.abs(20 * np.log10(np.abs(p) / 2e-5) - want)) < 0.05
    # minimum phase: the Butterworth high-pass's own phase (a minimum-phase filter) within a few degrees
    hpf = (1j * f / 800) ** 2 / ((1j * f / 800) ** 2 + math.sqrt(2) * 1j * f / 800 + 1)
    err = np.degrees(np.angle(p / np.abs(p) / (hpf / np.abs(hpf))))
    assert np.max(np.abs(err)) < 6
    motor, _ = _synthetic_cd(pwt_curve=curve)
    assert cdm.model_name(motor) == "motor + PWT curve"
    p = cdm.pwt_pressure(motor, f, volts=math.sqrt(8.0))
    assert np.max(np.abs(20 * np.log10(np.abs(p) / 2e-5) - want)) < 0.05


def test_evaluate_uses_the_source_model_and_throat_load():
    """evaluate(): a motor compression driver gets its impedance and excursion with the throat load from Pt; the
    on-axis level follows p_s (z0 + zL) / (z_s + zL) times the matched transfer."""
    from speakersim.drivers import compression as cdm
    from speakersim.drivers.library import DriverLibrary
    from speakersim.post.response import Drive, evaluate
    sw = _sweep_with_cd()
    f = sw.freqs
    zL = cdm.Z0 * (0.6 + 0.4j)
    sw.Pt = np.full((len(f), 1), zL / (cdm.Z0 + zL))
    w = DriverLibrary().get("generic-6.5-mid")
    drv, _ = _synthetic_cd()
    d_cd = Drive()
    d_w = Drive()
    d_w.enabled = False
    d_w.voltage = 0.0
    res = evaluate(sw, [w, drv], [d_w, d_cd])
    assert res["cd_model"]["CD"] == "motor" and "CD" in res["drivers"] and "CD" not in res["cd_power"]
    want = 2.83 * cdm.equivalent_excitation(drv, f, zL)
    assert np.allclose(res["excitation"][1], want)
    Z = res["drivers"]["CD"]["impedance"]
    assert np.all(np.abs(Z) > drv.Re * 0.99) and np.isfinite(res["drivers"]["CD"]["excursion"]).all()


def test_passive_network_filters_a_compression_driver():
    """A passive high-pass on a compression driver's channel: loaded by its motor model's impedance (or the
    nominal resistance without one), and the driver's excitation follows the network's output."""
    from speakersim.crossover import design, network
    from speakersim.drivers.library import DriverLibrary
    from speakersim.post.response import Drive, evaluate
    from speakersim.project.pipeline import apply_networks
    sw = _sweep_with_cd()
    f = sw.freqs
    w = DriverLibrary().get("generic-6.5-mid")
    hp = design.passive_filter("lr", 2, 1500, 8, True)
    for cd in (_synthetic_cd()[0], DriverLibrary().get("generic-1in-cd")):
        chans = [{"name": "High", "members": [1], "wiring": "parallel", "network": hp}]
        bare = evaluate(sw, [w, cd], [Drive(2.83), Drive(2.83)])
        out = apply_networks(sw, [w, cd], [Drive(2.83), Drive(2.83)], chans, evaluate)
        Zl = out["channels"]["High"]["impedance_load"]
        H = network.solve(hp, f, Zl)["H"]
        assert np.allclose(out["excitation"][1], bare["excitation"][1] * H)
        assert np.abs(H[0]) < 0.4 < np.abs(H[-1])                      # 500 Hz cut, 5 kHz passed
