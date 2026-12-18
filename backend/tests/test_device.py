"""Loading devices (geometry/device.py): the phase plug's record, shape, fit checks, and its axisymmetric model."""
from dataclasses import replace

import numpy as np
import pytest

from speakersim.geometry import cone, device

SD = 0.0133


def _open_centre():
    return cone.resolve(replace(cone.estimate(SD), cap="none"), SD)


def test_record_round_trip_and_profiles():
    p = device.PhasePlug(mount="front", profile="ellipse", length=0.05, base_radius=0.02, gap=0.006)
    q = device.from_record(p.to_record())
    assert q == p
    assert p.to_record()["length_mm"] == pytest.approx(50.0)
    for prof in device.PROFILES:
        r = replace(p, profile=prof).radius_at(np.linspace(0, 0.05, 11))
        assert r[0] == pytest.approx(0.02) and r[-1] == pytest.approx(0.0, abs=1e-9)
        assert np.all(np.diff(r) <= 1e-12)                       # tapers to the tip
    with pytest.raises(ValueError):
        device.from_record({"kind": "phase_plug", "mount": "sideways"})


def test_fit_checks():
    g_open = _open_centre()
    g_cap = cone.resolve(cone.estimate(SD), SD)
    pole = device.bullet_for(g_open, xmax=0.005)
    assert pole.mount == "pole" and pole.fit(g_open, 0.005) == []
    assert pole.fit(g_cap, 0.005)                                # a dust cap is in the way
    fat = replace(pole, base_radius=g_open.r_hole * 1.05)
    assert fat.fit(g_open, 0.005)                                # rubs the cone's inner edge
    front = device.bullet_for(g_cap, xmax=0.005)
    assert front.mount == "front" and front.fit(g_cap, 0.005) == []
    assert replace(front, gap=0.004).fit(g_cap, 0.005)          # the cone would hit it at Xmax
    # polygon: closed on the axis, above the cone for a front plug
    pts = np.array(front.polygon(g_cap))
    assert pts[:, 0].min() == pytest.approx(0.0) and pts[:, 1].min() >= g_cap.z_front(0.0) + front.gap - 1e-9



def test_thin_conformal_plugs_are_refused():
    """A conformal plug that gets thinner than it can be built or meshed (a flat top over a surround that rolls up)
    fails the fit check, and slots that eat the whole plug give a plain reason, not a crash."""
    g = cone.resolve(cone.estimate(SD), SD)
    for key in ("conformal", "rings"):
        p = device.template(key, g, 0.004)
        t, _r, need = p.thinnest(g)
        assert t > need and p.fit(g, 0.004) == []
    # a dome tweeter whose surround rolls up past the dome's edge: a flat ring plug is a 0.02 mm sliver there
    from speakersim.drivers.library import DriverLibrary
    tw = DriverLibrary().get("sb-sb21sdc-c000-4")
    gt = cone.resolve(tw.cone_shape(), tw.Sd, max_outer=tw.piston_radius + 0.009, min_depth=0.018)
    assert device.template("dome_ring", gt, tw.Xmax or 0.0).fit(gt, tw.Xmax or 0.0) == []
    flat = device.PhasePlug(mount="conformal", profile="cone", slots=1, length=0.000924, base_radius=0.012704,
                            gap=0.0042146, rounding=0.02, slot_width=0.0012889)
    assert any("thick" in m for m in flat.fit(gt, tw.Xmax or 0.0))
    eaten = replace(device.template("rings", g, 0.004), slots=1, slot_width=3 * g.r_cone)
    assert eaten.polygons(g) == []
    with pytest.raises(ValueError, match="slots leave no plug"):
        device.readouts(g, eaten)


def test_axisymmetric_plug_leaves_the_bass_alone():
    """A pole plug changes nothing in the bass (< 0.1 dB at 300 Hz), changes the top end, and the mesh is
    converged (< 0.2 dB)."""
    pytest.importorskip("netgen.occ")
    from speakersim.fem import axisym
    g = _open_centre()
    plug = device.bullet_for(g, xmax=0.005)
    f = np.array([300.0, 800.0, 3000.0, 6000.0])
    bare = axisym.sweep(axisym.cone_in_baffle(g, R=0.3), f)
    wp = axisym.sweep(axisym.cone_in_baffle(g, R=0.3, plug=plug), f, check=True)
    d = 20 * np.log10(np.abs(wp.H[:, 0, 0] / bare.H[:, 0, 0]))
    assert abs(d[0]) < 0.1 and abs(d[1]) < 0.6               # (it fills part of the cone cavity: a little at 800 Hz)
    assert np.max(np.abs(d[2:])) > 1.0
    assert wp.convergence_db < 0.2


def _sealed_with_plug():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    from test_fdtd import _sealed_doc
    from speakersim.project import pipeline as pp
    doc = _sealed_doc(f_max=800.0)
    p = doc.project
    p.sweep.f_min = 100.0
    pls, drv = pp.resolve_drivers(p)
    xmax = drv[0].Xmax or 0.005
    geo = cone.resolve(drv[0].cone_shape(), drv[0].Sd)
    p.drivers[0].device = device.bullet_for(geo, xmax=xmax).to_record()
    return doc


def test_plug_in_a_project_turns_on_the_real_cone_and_reaches_the_fdtd_grid():
    """A device on a driver instance: the placement gets a real cone (even with the flat-disc setting) and the plug; the
    transient solver's grid has the plug as solid cubes on the axis in front of the cone."""
    from speakersim.fdtd.grid import build_grid
    from speakersim.project import pipeline as pp
    doc = _sealed_with_plug()
    doc.project.mesh.cone_model = "flat"           # a plug overrides even "flat"
    pls, _ = pp.resolve_drivers(doc.project)
    pl = pls[0]
    assert pl.cone is not None and pl.device is not None
    g = build_grid(doc, pls, 0.004)
    assert any("phase plug as" in x for x in g.log)
    front = pl.center + 0.5 * max(float(pl.thickness), 2 * g.h) * pl.axis
    mid = front + (pl.device.base_z(pl.cone) + 0.3 * pl.device.length) * pl.axis
    assert g.solid[tuple(np.floor((mid - g.origin) / g.h).astype(int))]


@pytest.mark.slow
def test_plug_in_a_3d_run_leaves_the_bass_alone():
    """Full 3D run (OCC route, curved P2) of the sealed SB17 box with a front bullet plug: the mesh has the plug,
    and the on-axis response below 400 Hz is the bare driver's within 0.25 dB."""
    from speakersim.project import pipeline as pp
    res = {}
    for plug in (False, True):
        doc = _sealed_with_plug()
        doc.project.mesh.cone_model = "real"
        # 12 elements per wavelength: on the default (~4.4k nodes) the two meshes differ by up to 0.3 dB of
        # discretisation alone (the frame ring reaching the panel face moved it from 0.14 to 0.28 dB); here the
        # difference is the plug's (0.05-0.09 dB)
        doc.project.mesh.elements_per_wavelength = 12.0
        if not plug:
            doc.project.drivers[0].device = None
        rec = pp.run(doc, "r")
        out = pp.evaluate_run(doc, rec.id)
        res[plug] = (np.asarray(out["freqs"]), np.abs(np.asarray(out["on_axis"])), rec.mesh_summary["nodes"])
    f, s0, n0 = res[False]
    _f, s1, n1 = res[True]
    assert n1 > n0
    lo = f < 400
    # a constant ~0.1 dB: the axisymmetric solver puts ~0.04 dB of it on the air the plug adds to the cone's load
    # (0.07 g on 13.9 g Mms); the rest is the different 3D mesh round the plug
    assert np.max(np.abs(20 * np.log10(s1[lo] / s0[lo]))) < 0.15


def test_stl_route_with_a_plug():
    """STL models: the rebuilt surface takes the plug as one more solid of revolution and stays closed."""
    pytest.importorskip("manifold3d")
    trimesh = pytest.importorskip("trimesh")
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry import stl_repair as sr
    from speakersim.geometry.scene import DriverPlacement
    drv = DriverLibrary().get("generic-6.5-mid")
    a = drv.piston_radius
    W, H, D, t = 0.22, 0.30, 0.20, 0.019
    outer = trimesh.creation.box((W + 2 * t, H + 2 * t, D + 2 * t))
    outer.apply_translation([W / 2 + t, H / 2 + t, D / 2 + t])
    inner = trimesh.creation.box((W, H, D))
    inner.apply_translation([W / 2 + t, H / 2 + t, D / 2 + t])
    inner.invert()
    box = trimesh.util.concatenate([outer, inner])
    c = np.array([W / 2 + t, H / 2 + t, D + 1.5 * t])
    out = {}
    for with_plug in (False, True):
        pl = DriverPlacement("w", drv.id, c, [0, 0, 1], a, a + 0.015, t)
        pl.cone = cone.resolve(drv.cone_shape(), drv.Sd, max_outer=a + 0.009, min_depth=t)
        if with_plug:
            pl.device = device.bullet_for(pl.cone, xmax=0.005)
        m, _log = sr.rebuild(box, h=0.03, placements=[pl], holes=[(c, [0, 0, 1], pl.seal_radius - 0.005, 3 * t)])
        assert m.is_watertight
        out[with_plug] = m
    # the plug's solid adds volume in front of the cone (the surface encloses solid material)
    assert abs(out[True].volume) > abs(out[False].volume) + 0.5 * 1e-6


def test_plug_readouts():
    """Design read-outs: a pole plug fills the cavity without changing the straight paths of an open funnel; a
    plug over a dome cap forms a chamber (exit ring, compression, low-pass, radial mode) and lengthens the paths
    from the cap; the bare path spread is the depth from the cone's bottom to the mouth plane."""
    for cap in ("none", "dome"):
        sh = cone.estimate(0.0133)
        sh = replace(sh, cap=cap)
        g = cone.resolve(sh, 0.0133)
        p = device.bullet_for(g, 0.004)
        ro = device.readouts(g, p)
        pts = np.array([q for _n, seg in g.segments() for q in seg])
        depth = pts[:, 1].max() - g.z_inner
        assert 0.0 < ro["volume"] < ro["volume_bare"]
        assert ro["f_path_bare"] == pytest.approx(343.0 / (2 * ro["path_bare"]))
        if cap == "none":
            assert ro["chamber"] is None
            assert ro["path"] == pytest.approx(ro["path_bare"], rel=0.01)
            assert ro["path_bare"] == pytest.approx(depth, rel=0.05)
        else:
            ch = ro["chamber"]
            assert ch["f_mode"] == pytest.approx(2.405 * 343.0 / (2 * np.pi * p.base_radius), rel=1e-6)
            assert ch["exit_area"] > 0 and ch["volume"] > 0 and 1e3 < ch["f_lowpass"] < 2e4
            assert ro["path"] > ro["path_bare"]


def test_plug_dialog_edits_and_returns_record():
    """The phase-plug designer: starts from a bullet that clears the cone, flags a plug that hits the cone, gives
    back the record (or None after Remove), and its preview function returns bare vs plug far fields."""
    import sys
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim.drivers.library import DriverLibrary
    from speakersim.project.model import DriverInstance
    from speakersim_app.devices.plug_dialog import PlugDialog
    drv = DriverLibrary().get("generic-6.5-mid")
    inst = DriverInstance(label="W", driver_id=drv.id, center=[0, 0, 0], axis=[0, 0, 1])
    dlg = PlugDialog(drv, inst, "mm")
    assert dlg.fit.text().startswith("✓")
    assert "Chamber under the plug" in dlg.readout.text() and "filled" in dlg.readout.text()
    rec = dlg.result_record()
    assert rec["kind"] == "phase_plug" and rec["mount"] == "front"
    dlg.gap.setValue(0.0)                                      # touching the cap at rest: must warn
    assert dlg.fit.text().startswith("⚠")
    dlg._remove()
    assert dlg.result_record() is None
    dlg.done(0)
    inst.device = rec                                          # reopening edits the stored plug
    dlg2 = PlugDialog(drv, inst, "in")
    assert abs(dlg2.plug.length - rec["length_mm"] / 1000) < 0.0001 and dlg2.remove_btn.isEnabled()
    dlg2.done(0)


def test_device_engine_rule_and_gap_cubes():
    """A loading device is solved by an engine that sees it: any preset but All 3D becomes the transient solver
    above the 3D range, with cubes at least 4 across the plug's narrowest gap (1.5 mm floor, then a warning)."""
    from speakersim.project import engines
    from speakersim.project.preflight import checks
    doc = _sealed_with_plug()
    p = doc.project
    p.sweep.engines = {"preset": "fast"}
    st = engines.settings(p)
    assert st["preset"] == "fdtd" and st["device_forced"]
    gap = engines.device_gap(p)
    assert gap == pytest.approx(p.drivers[0].device["gap_mm"] * 1e-3, rel=0.02)
    fd = engines.fdtd_plan(p, on=True)
    assert fd["h"] <= gap / engines.FDTD_GAP_CUBES + 1e-12 or fd["h"] == engines.FDTD_GAP_MIN_H
    p.sweep.engines = {"preset": "all3d"}
    assert not engines.settings(p)["device_forced"]
    p.sweep.engines = {"preset": "fast"}
    p.drivers[0].device = dict(p.drivers[0].device, gap_mm=2.0)
    msgs = [m for _l, m, _a in checks(p)]
    assert any("phase plug is fitted" in m for m in msgs) and any("approximate" in m for m in msgs)
    p.drivers[0].device = None
    assert engines.settings(p)["preset"] == "fast" and engines.device_gap(p) is None


def _mid_cone():
    from speakersim.drivers import DriverLibrary
    drv = DriverLibrary().get("generic-6.5-mid")
    return drv, cone.resolve(drv.cone_shape(), drv.Sd)


def test_plug_templates_and_ring_slots():
    """The four families fit the cone; a ring-slot plug is cut into slots + 1 pieces at equal-area radii, its
    underside follows the cone at the gap, and its record (with explicit slot radii) round-trips."""
    drv, g = _mid_cone()
    xm = 0.004
    for k in device.TEMPLATES:
        p = device.template(k, g, xm)
        p.check_values()
        assert p.fit(g, xm) == [], k
    r = device.template("rings", g, xm)
    assert r.mount == "conformal" and len(r.polygons(g)) == r.slots + 1
    assert r.slot_centres(g) == pytest.approx(r.base_radius * np.sqrt((np.arange(r.slots) + 0.5) / r.slots))
    U = r.underside(g)
    assert U[:, 1] == pytest.approx([g.z_front(x) + r.gap for x in U[:, 0]])
    ch = device.readouts(g, r)["chamber"]
    assert ch["compression"] == pytest.approx(2.0, rel=0.1)
    # a slot is air, the plug next to it solid
    rc = r.slot_centres(g)[0]
    z = g.z_front(rc) + r.gap + 0.001
    r2 = rc + r.slot_width
    assert not r.contains(g, rc, z) and r.contains(g, r2, g.z_front(r2) + r.gap + 0.001)
    q = replace(r, slot_radii=tuple(rc_ + 0.001 for rc_ in r.slot_centres(g)))
    back = device.from_record(q.to_record())
    assert back.slot_radii == pytest.approx(q.slot_radii) and back.slots == q.slots
    with pytest.raises(ValueError):
        replace(r, mount="front").check_values()                 # slots only on a plug that follows the cone
    assert replace(r, slot_radii=(0.02, 0.021)).fit(g, xm)        # overlapping slots
    assert replace(r, gap=0.003).fit(g, xm)                       # the cone hits it at Xmax


def test_plug_solid_on_every_route():
    """A ring-slot plug: OCC solid, manifold (STL route) and the r-z mask agree on its volume."""
    pytest.importorskip("netgen.occ")
    drv, g = _mid_cone()
    r = device.template("rings", g, 0.004)
    v = device.solid_volume(g, r)
    s = device.occ_solid(r, g, np.zeros(3), np.array([0.0, 0.0, 1.0]))
    assert s.mass == pytest.approx(v, rel=0.01)
    from speakersim.geometry.cone import manifold_revolve
    vm = sum(manifold_revolve(P, np.zeros(3), [0, 0, 1], 256).volume() for P in r.polygons(g))
    assert vm == pytest.approx(v, rel=0.01)
    h = 0.0003
    rr = np.arange(0, r.base_radius + h, h) + h / 2
    zz = np.arange(g.z_inner - 0.01, r.top(g) + h, h) + h / 2
    R, Z = np.meshgrid(rr, zz)
    vr = float((r.contains(g, R, Z) * 2 * np.pi * R).sum() * h * h)
    assert vr == pytest.approx(v, rel=0.02)


def test_equalise_paths():
    """Equalising a ring-slot plug moves its slots and height for a much smaller path spread; a bullet keeps most of
    its volume (a plug in front of a cone only lengthens paths: it must not just shrink away)."""
    drv, g = _mid_cone()
    xm = 0.004
    r = device.template("rings", g, xm)
    q, before, after = device.equalise(g, r, xm)
    assert after < 0.8 * before and q.fit(g, xm) == [] and len(q.slot_radii) == r.slots
    b = device.template("bullet", g, xm)
    q, before, after = device.equalise(g, b, xm)
    assert after <= before and device.solid_volume(g, q) >= 0.8 * device.solid_volume(g, b) - 1e-12


def test_ring_plug_axisymmetric_preview():
    """The ring-slot plug meshes in the axisymmetric solver (several pieces), leaves the bass alone and changes the
    top."""
    pytest.importorskip("netgen.occ")
    from speakersim.fem import axisym
    drv, g = _mid_cone()
    r = device.template("rings", g, 0.004)
    f = np.array([300.0, 3000.0, 8000.0])
    bare = axisym.sweep(axisym.cone_in_baffle(g, R=0.3), f)
    wp = axisym.sweep(axisym.cone_in_baffle(g, R=0.3, plug=r), f)
    d = 20 * np.log10(np.abs(wp.H[:, 0, 0] / bare.H[:, 0, 0]))
    assert abs(d[0]) < 0.3 and np.max(np.abs(d[1:])) > 1.0


def test_plug_dialog_templates_and_equalise():
    import os
    import sys
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim.drivers.library import DriverLibrary
    from speakersim.project.model import DriverInstance
    from speakersim_app.devices.plug_dialog import PlugDialog
    drv = DriverLibrary().get("generic-6.5-mid")
    dlg = PlugDialog(drv, DriverInstance(label="M", driver_id=drv.id, center=[0, 0, 0], axis=[0, 0, 1]), "mm")
    assert not dlg.form.isRowVisible(dlg.slots)
    dlg.template.setCurrentIndex(dlg.template.findData("rings"))
    dlg._auto()
    rec = dlg.result_record()
    assert rec["mount"] == "conformal" and rec["slots"] >= 2 and dlg.form.isRowVisible(dlg.slot_w)
    assert "Air layer" in dlg.readout.text()
    dlg._equalise()
    assert "→" in dlg.eq_note.text() and dlg.result_record()["slot_radii_mm"]
    dlg.slots.setValue(dlg.slots.value() + 1)                    # a new count resets to equal areas
    assert not dlg.result_record()["slot_radii_mm"]
    dlg.done(0)


def test_preview_levels_and_measured_overlay():
    """The device previews in dB SPL at 2.83 V (2D pressure per unit acceleration x the driver's acceleration from
    its T/S data), the change from bare, and a project's measured curve over the level."""
    import os
    import sys
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim.constants import RHO0
    from speakersim.drivers.library import DriverLibrary
    from speakersim.lumped.reference import infinite_baffle
    from speakersim.project.model import DriverInstance
    from speakersim_app.devices.plug_dialog import PlugDialog
    drv = DriverLibrary().get("generic-6.5-mid")
    f = np.geomspace(300, 3000, 20)
    # mass-controlled band: a = Bl V / (Re Mms), as the textbook
    a = infinite_baffle(drv, np.array([800.0]))["a"][0]
    mms = drv.Mmd + 2 * 8 / 3 * RHO0 * drv.piston_radius ** 3
    assert abs(abs(a) / (drv.Bl * 2.83 / (drv.Re * mms)) - 1) < 0.1
    ref = {"name": "datasheet", "kind": "spl", "f": list(f), "mag": [90.0] * len(f), "phase": None,
           "offset_db": 0.0, "source": "x.frd"}
    dlg = PlugDialog(drv, DriverInstance(label="M", driver_id=drv.id, center=[0, 0, 0], axis=[0, 0, 1]), "mm",
                     references=[ref])
    H = np.full(len(f), RHO0 * drv.Sd / (2 * np.pi), complex)      # a baffled piston: p / a at 1 m
    pv = dlg.pview
    pv.set_curves(f, [(H, H, "bare", "#888888", 2, None, True), (2 * H, H, "with", "#F2449A", 2, None, False)])
    items = dlg.graph.getPlotItem().listDataItems()
    assert len(items) == 3 and items[-1].name() == "Measured: datasheet"
    spl = items[0].getData()[1]
    assert 85 < spl[5] < 95                                         # a 6.5" mid at 2.83 V on a baffle
    pv.view.setCurrentIndex(pv.view.findData("delta"))
    items = dlg.graph.getPlotItem().listDataItems()
    assert len(items) == 1 and np.allclose(items[0].getData()[1], 20 * np.log10(2))
    dlg.done(0)


def test_preview_progress_and_stop():
    """The device previews report their progress (and time left) and stop when asked."""
    import os
    import sys
    import time
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from speakersim.drivers.library import DriverLibrary
    from speakersim.project.model import DriverInstance
    from speakersim_app.devices.preview_plot import ticker
    from speakersim_app.devices.plug_dialog import PlugDialog
    seen = []
    tick = ticker([np.array([100.0, 5000.0])] * 2, seen.append)
    for f in (100.0, 5000.0, 100.0, 5000.0):
        tick(f)
    assert np.all(np.diff(seen) > 0) and abs(seen[-1] - 1.0) < 1e-12 and seen[0] < 0.2
    drv = DriverLibrary().get("generic-6.5-mid")
    dlg = PlugDialog(drv, DriverInstance(label="M", driver_id=drv.id, center=[0, 0, 0], axis=[0, 0, 1]), "mm")
    dlg._preview_clicked()                       # start
    assert dlg._job is not None and dlg.run_btn.text() == "Stop"
    t0 = time.time()
    while dlg._frac == 0.0 and time.time() - t0 < 60:
        time.sleep(0.05)
    dlg._check()
    assert "% ·" in dlg.status.text() and "s so far" in dlg.status.text()
    dlg._preview_clicked()                       # stop
    assert dlg.run_btn.text() == "Stopping…"
    while not dlg._job.done():
        time.sleep(0.05)
    assert time.time() - t0 < 30
    dlg._check()
    assert dlg._job is None and dlg.run_btn.text() == "Preview the response" and "Stopped" in dlg.status.text()
    app.processEvents()
    dlg.done(0)


@pytest.mark.parametrize("kind", ["bullet", "cap", "conformal", "rings"])
def test_plug_exports_stl_and_step(tmp_path, kind):
    """Export STL / STEP: a watertight body with the plug's volume, base at z = 0, axis +Z (millimeters)."""
    import netgen.occ as occ
    import trimesh
    g = cone.resolve(cone.estimate(SD), SD)
    plug = device.template(kind, g, 0.004)
    vol = device.solid_volume(g, plug) * 1e9                  # mm^3
    t = trimesh.load(device.write_stl(plug, g, tmp_path / "p.stl"))
    assert t.is_watertight and t.volume == pytest.approx(vol, rel=0.01)
    assert t.bounds[0][2] == pytest.approx(0.0, abs=1e-3) and t.bounds[1][2] > 1.0
    s = occ.OCCGeometry(device.write_step(plug, g, tmp_path / "p.step")).shape
    assert s.mass == pytest.approx(vol, rel=0.01)
