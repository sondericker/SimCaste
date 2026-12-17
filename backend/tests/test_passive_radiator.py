"""Passive radiators: driver model, Small's lumped model, the coupled solve (post/response.evaluate) and the 3D FEM
against Small's theory."""
import numpy as np
import pytest

from speakersim.constants import C0, RHO0
from speakersim.drivers import DriverLibrary
from speakersim.lumped.reference import (passive_radiator_box, port_end_correction, pr_added_mass_for,
                                         vented_box)


def test_passive_driver_model_and_added_mass():
    lib = DriverLibrary()
    pr = lib.get("generic-12-passive")
    assert pr.kind == "passive" and pr.Bl == 0.0 and pr.Re is None
    assert pr.Fs == pytest.approx(1 / (2 * np.pi * np.sqrt(pr.Mms * pr.Cms)), rel=1e-9)
    assert np.allclose(pr.Ze(np.array([1.0, 100.0])), 1.0)
    h = pr.with_added_mass(0.2)
    assert h.Mms == pytest.approx(pr.Mms + 0.2) and h.Mmd == pytest.approx(pr.Mmd + 0.2)
    assert h.Fs == pytest.approx(pr.Fs * np.sqrt(pr.Mms / h.Mms), rel=1e-9)
    assert h.Cms == pr.Cms and h.Rms == pr.Rms and not h.warnings
    assert "over the maker" in " ".join(pr.with_added_mass(0.5).warnings)      # 400 g allowed
    assert pr.with_added_mass(0.0) is pr

    from speakersim.project.model import DriverInstance
    inst = DriverInstance("PR", pr.id, [0, 0, 0], [0, 0, 1], added_mass=0.137)
    assert lib.for_instance(inst).Mms == pytest.approx(pr.Mms + 0.137)
    w = DriverInstance("W", "generic-12-woofer", [0, 0, 0], [0, 0, 1], added_mass=0.1)
    assert lib.for_instance(w).Mms == lib.get("generic-12-woofer").Mms        # drivers ignore it

    from speakersim.drivers.library import record_to_driver
    with pytest.raises(ValueError):
        record_to_driver({"id": "x", "manufacturer": "", "model": "", "kind": "passive", "Sd_cm2": 100,
                          "Mms_g": 20}).complete()                            # no compliance / losses


def test_small_lumped_model_limits_and_tuning():
    lib = DriverLibrary()
    drv, pr = lib.get("generic-12-woofer"), lib.get("generic-12-passive")
    f = np.geomspace(10, 300, 400)
    Vb = 0.06
    # tuning: the add-on mass for fb, and the impedance minimum sits there
    m = pr_added_mass_for(30.0, Vb, pr)
    r = passive_radiator_box(drv, pr.with_added_mass(m), Vb, f)
    assert r["fb"] == pytest.approx(30.0, rel=1e-9)
    z = np.abs(r["Z"])
    band = (f > 20) & (f < 45)
    assert f[band][np.argmin(z[band])] == pytest.approx(30.0, rel=0.02)
    # two radiators of half the mass each give the same tuning as one of the full mass (same total mass/area^2)
    m2 = pr_added_mass_for(30.0, Vb, pr, n_pr=2)
    assert passive_radiator_box(drv, pr.with_added_mass(m2), Vb, f, n_pr=2)["fb"] == pytest.approx(30.0, rel=1e-9)
    # an infinitely compliant, lossless radiator is a port of the same acoustic mass: Small's vented box exactly
    port_r, port_len = 0.05, 0.20
    Sp = np.pi * port_r ** 2
    Map = RHO0 * (port_len + port_end_correction(port_r)) / Sp
    loose = pr.with_added_mass(0)
    from dataclasses import replace
    loose = replace(loose, Sd=Sp, Mms=Map * Sp ** 2, Cms=1e9, Rms=1e-12)
    a = passive_radiator_box(drv, loose, Vb, f)
    b = vented_box(drv, Vb, port_r, port_len, f)
    assert np.max(np.abs(20 * np.log10(np.abs(a["p"]) / np.abs(b["p"])))) < 0.01
    assert np.max(np.abs(a["Z"] - b["Z"]) / np.abs(b["Z"])) < 1e-4


def test_evaluate_drives_a_passive_radiator_through_the_air():
    """A synthetic two-source load (driver + radiator sharing a box compliance) through evaluate(): the radiator
    moves only by the air, has no electrical outputs, and the result equals the lumped model with the same load."""
    from types import SimpleNamespace
    from speakersim.post.response import Drive, evaluate
    lib = DriverLibrary()
    drv = lib.get("generic-12-woofer")
    pr = lib.get("generic-12-passive").with_added_mass(0.137)
    f = np.geomspace(10, 200, 200)
    w = 2 * np.pi * f
    Vb = 0.06
    Cab = Vb / (RHO0 * C0 ** 2)
    S = np.array([drv.Sd, pr.Sd])
    m1 = 8.0 / 3.0 * RHO0 * np.sqrt(S / np.pi) ** 3
    # the box pushes on both cones (a common compliance); each cone's front + back air mass on its own diagonal
    Za = np.zeros((len(f), 2, 2), complex)
    for i in range(len(f)):
        Za[i] = np.outer(S, S) / (1j * w[i] * Cab) + np.diag(1j * w[i] * 2 * m1)
    obs = SimpleNamespace(r_eval=1.0, angles_deg=np.array([0.0]), sphere=lambda t: None, solid_angle=None,
                          planes=[], sphere_dirs=lambda: None, split=lambda t: (t[0], t[:0], t[:0]))
    H = np.zeros((len(f), 1, 2), complex)
    H[:, 0, 0] = 1j * w * RHO0 * drv.Sd / (4 * np.pi)
    H[:, 0, 1] = -1j * w * RHO0 * pr.Sd / (4 * np.pi)       # its outward side is the back of the box
    sweep = SimpleNamespace(freqs=f, source_labels=["W", "PR"], source_kinds=["woofer", "passive"], Za=Za,
                            D=np.zeros((len(f), 2, 0)), H=H, obs=obs, timings={}, probes=[], G=None)
    out = evaluate(sweep, [drv, pr], [Drive(voltage=2.83), Drive(voltage=2.83)])
    assert set(out["drivers"]) == {"W"} and set(out["passive"]) == {"PR"}
    up = out["passive"]["PR"]["velocity"]
    uw = out["drivers"]["W"]["velocity"]
    # no radiation resistance in this synthetic load: the lumped model with Ra = 0 (Rap from Rms only)
    Sp = pr.Sd
    Zp = pr.Rms / Sp ** 2 + 1j * w * (pr.Mmd + 2 * m1[1]) / Sp ** 2 + 1 / (1j * w * pr.Cms * Sp ** 2)
    Zbox = 1 / (1j * w * Cab + 1 / Zp)
    Zmech = drv.Rms + 1j * w * (drv.Mmd + 2 * m1[0]) + 1 / (1j * w * drv.Cms) + drv.Sd ** 2 * Zbox
    u_ref = drv.Bl * 2.83 / (drv.Ze(w) * Zmech + drv.Bl ** 2)
    up_ref = -drv.Sd * u_ref * Zbox / Zp / Sp
    assert np.max(np.abs(uw - u_ref) / np.abs(u_ref)) < 1e-6
    assert np.max(np.abs(up - up_ref) / np.abs(up_ref)) < 1e-6


@pytest.mark.slow
def test_fem_sealed_box_with_passive_radiator_matches_small():
    """3D FEM: a 59 L box with a 12" woofer and a 12" radiator on the same front baffle, the radiator tuned to 30 Hz
    by add-on mass, against Small's lumped model: impedance minimum within 2 %, SPL within 0.6 dB from 20 to 80 Hz
    (below 20 Hz is the radiator's own notch, where cone and radiator cancel) and radiator excursion within 3 % from
    20 to 45 Hz.

    The SPL limit is about the model, not the mesh: Small's has no cabinet, and meshes 4x finer (mirrored and ordinary
    agree within 0.02 dB) sit 0.85 dB above it at 80 Hz. This mesh gives 0.52 dB mirrored, 0.30 dB ordinary
    (2026-12-17).

    Both on one baffle on purpose: with the radiator on the back, the 3D result near fb is up to 1.9 dB under
    Small's at 3 m in front (measured 2026-12-13). That is real: the cabinet moves each source's acoustic centre
    (a source on a rigid body radiates as a monopole plus a dipole term), +-4-12 degrees of phase at 20-60 Hz
    between front and back, which counts where cone and radiator cancel. Excursions still agree within 3 %."""
    from speakersim.fem.simulation import Observation, log_frequencies, run_sweep
    from speakersim.fem.solver import FEMModel, Source
    from speakersim.geometry import occ_builder as ob
    from speakersim.geometry.scene import DriverPlacement, MeshSettings
    from speakersim.post.response import Drive, evaluate, spl
    lib = DriverLibrary()
    drv, pr0 = lib.get("generic-12-woofer"), lib.get("generic-12-passive")
    w_, h_, d_, wall = 0.36, 0.75, 0.22, 0.019
    Vb = w_ * h_ * d_
    pr = pr0.with_added_mass(pr_added_mass_for(30.0, Vb, pr0))
    solid = ob.sealed_box((w_, h_, d_), wall)
    cx = w_ / 2 + wall
    yw, yp = wall + 0.75 * h_, wall + 0.25 * h_
    zf = d_ + wall + wall / 2
    a = drv.piston_radius
    for y in (yw, yp):
        solid = ob.cut_hole(solid, (cx, y, zf), (0, 0, 1), a + 0.01, 0.1)
    pls = [DriverPlacement("W", drv.id, (cx, yw, zf), (0, 0, 1), a, a + 0.025, thickness=0.01),
           DriverPlacement("PR", pr.id, (cx, yp, zf), (0, 0, 1), a, a + 0.025, thickness=0.01)]
    mesh = ob.build_air_mesh(solid, pls, MeshSettings(f_max=200.0))
    model = FEMModel(mesh, [Source(pls[0], drv, 0), Source(pls[1], pr, 1)], order=2)
    obs = Observation(np.array([cx, wall + h_ / 2, d_ + 2 * wall]), np.array([0, 0, 1.0]), np.array([0, 1.0, 0]),
                      r_eval=max(3.0, 2 * mesh.domain_radius))
    f = np.union1d(log_frequencies(15, 150, 24), np.arange(26.0, 36.01, 0.25))   # fine around the tuning
    sw = run_sweep(model, f, obs)
    out = evaluate(sw, [drv, pr], [Drive(voltage=2.83), Drive(voltage=0.0)])
    assert set(out["passive"]) == {"PR"} and set(out["drivers"]) == {"W"}
    ref = passive_radiator_box(drv, pr, Vb, f)
    # the impedance minimum (not exactly fb even in Small's model: the driver and the losses move it)
    band = (f > 20) & (f < 45)
    f_min = f[band][np.argmin(np.abs(out["drivers"]["W"]["impedance"])[band])]
    f_ref = f[band][np.argmin(np.abs(ref["Z"])[band])]
    assert f_min == pytest.approx(f_ref, rel=0.02), (f_min, f_ref)
    assert f_ref == pytest.approx(ref["fb"], rel=0.04)
    sel = (f >= 20) & (f <= 80)
    dspl = spl(out["on_axis"][sel]) - spl(ref["p"][sel])
    assert np.max(np.abs(dspl)) < 0.6, dspl
    # excursion where it matters (around fb, where Xmax is reached); above ~1.5 fb the radiator barely moves and the
    # two cones' coupling through the outside air (not in Small's model) adds up to 6 % (80 Hz)
    xs = (f >= 20) & (f <= 45)
    xr = np.abs(out["passive"]["PR"]["excursion"][xs])
    assert np.max(np.abs(xr / np.abs(ref["x_pr"][xs]) - 1)) < 0.03


def test_wizard_passive_radiator_alignment_front_and_back():
    """The wizard's 'sealed + passive radiator' alignment: radiators chosen and counted, the add-on mass on every
    radiator instance, both faces fit, the preview's impedance minimum near the target, the checks speak."""
    from speakersim.geometry import wizard, wizard_design as wd
    lib = DriverLibrary()
    d = lib.get("generic-12-woofer")
    c = wd.recommended("passive", d)
    assert c.pr_id == "generic-12-passive" and c.n_pr == 2          # same size: two of them (area >= 1.5x)
    for face in ("front", "back"):
        c.pr_face = face
        params, insts, info = wd.build(c, d)
        assert params["type"] == "sealed" and not info["layout_problems"], info["layout_problems"]
        rads = [i for i in insts if i["driver_id"] == c.pr_id]
        assert len(rads) == 2
        net = wizard.describe(params)["net_volume"]
        assert c.volume * 0.99 <= net <= c.volume * 1.12      # bigger only where the drivers need the room
        m = wd.pr_mass_for(c, lib.get(c.pr_id))
        assert all(i["added_mass"] == pytest.approx(m) for i in rads)
        assert all(i["axis"][2] == (1.0 if face == "front" else -1.0) for i in rads)
        pred = wd.predict(c, d, params["inner"][0], info)
        f = pred["f"]
        band = (f > 0.6 * c.fb) & (f < 1.6 * c.fb)
        assert f[band][np.argmin(pred["Z"][band])] == pytest.approx(c.fb, rel=0.06)
        msgs = " ".join(m_ for _l, m_ in wd.checks(c, d, pred, info))
        assert f"Add {m * 1e3:.0f} g" in msgs
    # too heavy a radiator for the tuning (a high tuning in a small box): an error, not a negative mass
    c.fb, c.volume = 120.0, 0.02
    assert wd.pr_mass_for(c, lib.get(c.pr_id)) < 0
    assert [lv for lv, m_ in wd.checks(c, d, wd.predict(c, d)) if "already tunes" in m_] == ["error"]
    assert wd.preview_params(c, d)["pr_mass"] == 0.0
    # the design round-trips through choice_from_design (kind and radiators recognised)
    c2 = wd.recommended("passive", d)
    params, insts, _ = wd.build(c2, d)
    back = wd.choice_from_design(params, [i["driver_id"] for i in insts], lib)
    assert back.kind == "passive" and back.pr_id == c2.pr_id and back.n_pr == 2


def test_wizard_passive_box_runs_in_the_instant_engine():
    """A wizard-built radiator box through the real pipeline (1D network): the radiators come out as passive
    sources and the woofer's impedance minimum sits near the tuning."""
    from speakersim.geometry import wizard_design as wd
    from speakersim.project import ProjectDocument, pipeline
    from speakersim.project.model import DriverInstance, EnclosureSpec, Project
    lib = DriverLibrary()
    d = lib.get("generic-12-woofer")
    c = wd.recommended("passive", d)
    c.fb = 32.0
    params, insts, _ = wd.build(c, d)
    p = Project(name="PR", enclosure=EnclosureSpec(kind="wizard", params=params),
                drivers=[DriverInstance(**i) for i in insts])
    p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave = 15, 150, 48
    p.sweep.engines = {**p.sweep.engines, "preset": "instant"}
    doc = ProjectDocument(p)
    rec = pipeline.run(doc, name="t", lib=lib)
    out = pipeline.evaluate_run(doc, rec.id, lib)
    assert set(out["passive"]) == {"Radiator 1", "Radiator 2"} and set(out["drivers"]) == {"Woofer"}
    f = np.asarray(out["freqs"])
    z = np.abs(out["drivers"]["Woofer"]["impedance"])
    band = (f > 22) & (f < 45)
    assert f[band][np.argmin(z[band])] == pytest.approx(32.0, rel=0.06)
    # the add-on mass is a live setting: heavier radiators, lower tuning, no new solve
    for inst in doc.project.drivers:
        if inst.label.startswith("Radiator"):
            inst.added_mass *= 1.5
    out2 = pipeline.evaluate_run(doc, rec.id, lib)
    z2 = np.abs(out2["drivers"]["Woofer"]["impedance"])
    assert f[band][np.argmin(z2[band])] < 0.95 * f[band][np.argmin(z[band])]
    # the analysis: radiator excursion curves and a radiator Xmax limit in max SPL
    _, A = pipeline.analyze_run(doc, rec.id, lib=lib)
    assert set(A["passive"]) == {"Radiator 1", "Radiator 2"}
    assert A["passive"]["Radiator 1"]["xmax_mm"] and np.nanmax(A["passive"]["Radiator 1"]["excursion_mm"]) > 0
    assert "radiator_excursion" in A["limits"]["voltage_limits"]


def test_wizard_dialog_builds_a_passive_radiator_design():
    """The wizard's Passive radiator card: step 2 offers radiator, count and each one's panel, the preview shows the
    radiator's excursion, and the built design has radiator instances carrying the add-on mass."""
    import sys
    from PySide6.QtWidgets import QApplication, QComboBox
    app = QApplication.instance() or QApplication(sys.argv)
    from speakersim_app.wizard.design_wizard import DesignWizard
    from speakersim.geometry import wizard_elements as we
    dlg = DesignWizard(units="in")
    app.processEvents()
    dlg._pick_type("passive"); app.processEvents()
    dlg._goto(1); app.processEvents()
    rads = we.of_role(dlg.c, "radiator")                        # step 2: the template's radiators
    assert len(rads) == 2
    for e in rads:
        e["face"] = "back"
    dlg._goto(2); app.processEvents()
    assert dlg.pages.currentIndex() == 2 and dlg.c.kind == "passive" and dlg.c.pr_id and dlg.c.n_pr == 2
    assert dlg.pred.get("pr_x_mm") is not None and np.nanmax(dlg.pred["pr_x_mm"]) > 0
    dlg._goto(3); app.processEvents()
    rads = [i for i in dlg.insts if DriverLibrary().get(i["driver_id"]).kind == "passive"]
    assert rads and all(i.get("added_mass", 0.0) >= 0.0 for i in rads)
    assert all(i["axis"][2] < 0 for i in rads)                  # on the back panel, facing backwards
    dlg.done(0)
