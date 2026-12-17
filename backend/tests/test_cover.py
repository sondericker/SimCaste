"""Slotted covers (geometry/cover.py): shape, read-outs, the three 3D routes, the axisymmetric preview and the
engine rule."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

from speakersim.geometry import cover as cv

sys.path.insert(0, str(Path(__file__).parent))


def test_record_patterns_and_open_area():
    for pat in cv.PATTERNS:
        c = cv.starting_cover(0.08, pat)
        back = cv.from_record(c.to_record())
        assert back.pattern == pat and back.count == c.count
        assert back.slot_width == pytest.approx(c.slot_width, abs=1e-7)
        assert c.compression(0.08) == pytest.approx(3.0, rel=0.06)      # the starting cover hits its target
        # the analytic mask and the exact 2D shape agree on the open area
        g = np.linspace(-c.open_radius, c.open_radius, 801)
        X, Y = np.meshgrid(g, g)
        a_mask = c.openings_mask(X, Y).sum() * (g[1] - g[0]) ** 2
        assert a_mask == pytest.approx(c.open_area(), rel=0.03)
    hole = cv.Cover(pattern="center", open_radius=0.03, chamber_radius=0.06)
    assert hole.open_area() == pytest.approx(math.pi * 0.03 ** 2, rel=0.002)
    assert hole.first_mode() == pytest.approx(3.8317 * 343 / (2 * math.pi * 0.06), rel=1e-3)
    with pytest.raises(ValueError):
        cv.Cover(open_radius=0.1, chamber_radius=0.05).check_values()
    with pytest.raises(ValueError):
        cv.Cover(pattern="radial", inner_radius=0.08, open_radius=0.075).check_values()
    assert cv.Cover(chamber_radius=0.05).fit(0.08)                    # ring on the cone
    assert cv.Cover(chamber_depth=0.002).fit(0.07, protrusion=0.003)  # plate on the dust cap


@pytest.mark.parametrize("pat", ["parallel", "annular", "radial"])
def test_routes_agree_on_the_solid(pat):
    """manifold3d (STL route, drawing, STL export), OpenCASCADE (FEM route) and the transient solver's raster hold the
    same solid, placed on a tilted axis and turned."""
    ax = np.array([0.3, 0.2, 1.0])
    ax /= np.linalg.norm(ax)
    c0 = np.array([0.01, 0.02, 0.03])
    c = cv.starting_cover(0.06, pat)
    c.rotation = 20
    vm = cv.manifold_body(c, c0, ax, 192).volume()
    vo = cv.occ_solid(c, c0, ax).mass
    lo, hi = cv.extent(c, c0, ax)
    h = 0.0007
    g = [np.arange(l_, u_, h) + h / 2 for l_, u_ in zip(lo, hi)]
    X = np.stack(np.meshgrid(*g, indexing="ij"), -1)
    vr = cv.contains_world(c, X, c0, ax).sum() * h ** 3
    assert vo == pytest.approx(vm, rel=0.01)
    assert vr == pytest.approx(vm, rel=0.02)
    # a point in a slot is air, the plate next to it solid, the chamber air, the ring solid
    from speakersim.geometry.horn import local_frame
    ew, eh, a = local_frame(ax, c.rotation)
    zp = c.chamber_depth + 0.5 * c.plate
    gpts = np.stack(np.meshgrid(np.linspace(-c.open_radius, c.open_radius, 201),
                                np.linspace(-c.open_radius, c.open_radius, 201)), -1).reshape(-1, 2)
    m = c.openings_mask(gpts[:, 0], gpts[:, 1])
    xo, yo = gpts[m][len(gpts[m]) // 2]
    P = lambda x, y, z: c0 + x * ew + y * eh + z * a      # noqa: E731
    assert not cv.contains_world(c, P(xo, yo, zp), c0, ax)
    assert cv.contains_world(c, P(0.0, 0.0, 0.5 * c.chamber_depth), c0, ax) == False   # noqa: E712
    assert cv.contains_world(c, P(c.chamber_radius + 0.5 * c.rim, 0.0, 0.5 * c.chamber_depth), c0, ax)


def _sealed_with_cover(pattern="parallel"):
    from test_fdtd import _sealed_doc
    from speakersim.project import pipeline as pp
    doc = _sealed_doc(f_max=800.0)
    pls, drv = pp.resolve_drivers(doc.project)
    doc.project.drivers[0].cover = cv.starting_cover(drv[0].piston_radius, pattern).to_record()
    return doc


def test_cover_on_a_placement_reaches_the_grid_engine_rule_and_checks():
    from speakersim.fdtd.grid import build_grid
    from speakersim.geometry import horn as hm
    from speakersim.project import engines
    from speakersim.project import pipeline as pp
    from speakersim.project.model import Project
    from speakersim.project.preflight import checks
    doc = _sealed_with_cover()
    p = doc.project
    assert Project.from_dict(p.to_dict()).drivers[0].cover == p.drivers[0].cover
    pls, _ = pp.resolve_drivers(p)
    pl = pls[0]
    assert pl.cover is not None and pl.cone is not None              # a cover always gets the real cone
    g = build_grid(doc, pls, 0.004)
    assert any("slotted cover as" in x for x in g.log)
    assert (g.cab_hi - g.cab_lo).max() >= pl.cover.depth
    p.sweep.engines = {"preset": "fast"}
    assert engines.settings(p)["device_forced"] and engines.device_names(p) == "a slotted cover"
    assert engines.device_gap(p) == pytest.approx(min(pl.cover.slot_width, pl.cover.chamber_depth), rel=1e-6)
    assert not [m for lvl, m, _a in checks(p) if lvl == "error"]
    # a horn and a cover on one driver: an error, and the cover is left out of the build
    p.drivers[0].horn = hm.starting_horn(pl.radius, 90.0).to_record()
    assert any("horn or a slotted cover" in m for lvl, m, _a in checks(p) if lvl == "error")
    pls, _ = pp.resolve_drivers(p)
    assert pls[0].horn is not None and pls[0].cover is None


def test_cover_on_the_occ_route_meshes():
    from speakersim.project import pipeline as pp
    doc = _sealed_with_cover("annular")
    p = doc.project
    p.mesh.f_max = 400.0
    pls, _ = pp.resolve_drivers(p)
    m_c = pp.build_mesh(doc, pls)
    p.drivers[0].cover = None
    m_0 = pp.build_mesh(doc, pp.resolve_drivers(p)[0])
    c = pls[0].cover
    assert m_c.tag_area("wall") > m_0.tag_area("wall") + 2 * math.pi * c.outer_radius * c.depth


def test_stl_route_with_a_cover():
    pytest.importorskip("manifold3d")
    trimesh = pytest.importorskip("trimesh")
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry import stl_repair as sr
    from speakersim.geometry.scene import DriverPlacement
    drv = DriverLibrary().get("generic-6.5-mid")
    a = drv.piston_radius
    W, H, D, t = 0.30, 0.36, 0.20, 0.019
    outer = trimesh.creation.box((W + 2 * t, H + 2 * t, D + 2 * t))
    outer.apply_translation([W / 2 + t, H / 2 + t, D / 2 + t])
    inner = trimesh.creation.box((W, H, D))
    inner.apply_translation([W / 2 + t, H / 2 + t, D / 2 + t])
    inner.invert()
    box = trimesh.util.concatenate([outer, inner])
    c = np.array([W / 2 + t, H / 2 + t, D + 1.5 * t])
    cover = cv.starting_cover(a + 0.016, "parallel")
    vols = {}
    for with_cover in (False, True):
        pl = DriverPlacement("w", drv.id, c, [0, 0, 1], a, a + 0.015, t)
        pl.cover = cover if with_cover else None
        m, _log = sr.rebuild(box, h=0.03, placements=[pl], holes=[(c, [0, 0, 1], pl.seal_radius - 0.005, 3 * t)])
        assert m.is_watertight
        vols[with_cover] = abs(m.volume)
    assert vols[True] - vols[False] == pytest.approx(cv.manifold_body(cover, (0, 0, 0), (0, 0, 1)).volume(), rel=0.08)


def test_axisym_preview_peaks_near_the_estimate(tmp_path):
    """The chamber + openings resonance: the axisymmetric model's on-axis gain over the bare piston peaks within
    about a third of an octave of Cover.resonance() (a lumped estimate), for a central hole (exact in r-z)."""
    from speakersim.fem import axisym as ax
    a = 0.08
    c = cv.starting_cover(a, "center")
    f = np.geomspace(400, 4000, 21)
    bare = ax.sweep(ax.horn_in_baffle(None, a=a, R=0.2), f)
    s = ax.sweep(ax.cover_in_baffle(c, a=a, R=0.2), f)
    d = 20 * np.log10(np.abs(s.H[:, 0, 0]) / np.abs(bare.H[:, 0, 0]))
    assert abs(d[0]) < 0.5                                    # far below: no effect
    fpk = f[int(np.argmax(d))]
    assert abs(math.log2(fpk / c.resonance())) < 0.34
    assert d.max() > 4 and d[-1] < -6                         # a peak, then the low-pass
    cv.write_stl(c, tmp_path / "c.stl")
    assert (tmp_path / "c.stl").stat().st_size > 1000


@pytest.mark.slow
@pytest.mark.parametrize("pattern", ["center", "parallel"])
def test_cover_3d_fem_and_transient_agree(pattern):
    """The sealed box with a slotted cover vs without, 3D FEM vs transient solver (3 mm cubes): the cover's effect
    on axis and at 60 degrees agrees, and it is real (the chamber resonance lifts the top). Measured 2026-12-13:
    parallel slots within 0.25 dB (gain rising to +10.6 dB at 700 Hz); central hole within 0.6 dB up the rise, its
    +19 dB peak at 571 Hz (FEM) vs 586 Hz (transient, 2.6 %), 19.1 vs 18.0 dB. About 2.5 min per case."""
    from test_fdtd import _sealed_doc
    from speakersim.fdtd import engine
    from speakersim.fdtd.grid import build_grid
    from speakersim.fem.simulation import SweepResult
    from speakersim.project import pipeline as pp
    out = {}
    for with_cover in (False, True):
        doc = _sealed_doc(f_max=700.0)
        p = doc.project
        p.mesh.cone_model = "flat"
        pls, drv = pp.resolve_drivers(p)
        if with_cover:
            a = drv[0].piston_radius
            p.drivers[0].cover = cv.Cover(pattern=pattern, chamber_radius=pls[0].seal_radius + 0.002, rim=0.012,
                                          chamber_depth=0.012, plate=0.008, slot_width=0.012, count=2,
                                          open_radius=a if pattern != "center" else 0.025).to_record()
        p.sweep.engines = {"preset": "all3d"}
        p.sweep.fem_fmax = 700.0
        fem = SweepResult.load(doc.results_dir(pp.run(doc, "FEM").id))
        pls, drv = pp.resolve_drivers(p)
        res = engine.run(build_grid(doc, pls, 0.003), pls, drv, fem.freqs, fem.obs, f_top=2000.0, window=0.02)
        ang = np.asarray(fem.obs.angles_deg)
        i60 = int(np.argmin(np.abs(ang - 60)))
        cols = [0, 1 + i60]
        out[with_cover] = (np.asarray(fem.freqs),) + tuple(20 * np.log10(np.abs(r.H[:, cols, 0])) for r in (fem, res))
    f0 = out[False][0]                     # the sweep may add points near sharp resonances: compare on the bare grid
    on = lambda k, i: np.stack([np.interp(np.log(f0), np.log(out[k][0]), out[k][i][:, j]) for j in range(2)], -1)  # noqa: E731
    d_fem = on(True, 1) - on(False, 1)
    d_fdtd = on(True, 2) - on(False, 2)
    print(pattern, np.round(d_fem.T, 2), np.round(d_fdtd.T, 2))
    # off the chamber resonance the effect agrees closely; on its sharp peak (up to +19 dB for the central hole) a
    # shift of a few % in its frequency (the hole's edge in cubes) moves the level a lot, so check the peak itself:
    # its frequency and height
    ipk = int(np.argmax(d_fem[:, 0]))
    off = (np.abs(d_fem[:, 0]) < 10.0) & (np.arange(len(f0)) < ipk + (ipk == len(f0) - 1))   # the rise to the peak
    assert np.max(np.abs(d_fem[off] - d_fdtd[off])) < 1.0
    assert d_fem[:, 0].max() > 5.0

    def peak(d):
        i = int(np.argmax(d[:, 0]))
        y0, y1, y2 = d[i - 1:i + 2, 0]
        t = 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2)                     # parabola through the top three (log f)
        return np.exp(np.log(f0[i]) + t * np.log(f0[i + 1] / f0[i])), y1 - 0.25 * (y0 - y2) * t
    if 0 < ipk < len(f0) - 1:                     # the resonance inside the band (central hole: 571 vs 586 Hz)
        (fa, la), (fb, lb) = peak(d_fem), peak(d_fdtd)
        print("peak", fa, la, fb, lb)
        assert abs(fb / fa - 1) < 0.04 and abs(la - lb) < 2.5


def test_cover_plans(tmp_path):
    """Imported CAD with a slotted cover: a drawing page and a 1:1 template, and a closed STL of the cover."""
    trimesh = pytest.importorskip("trimesh")
    from speakersim.drivers import DriverLibrary
    from speakersim.post.plans import plans_available, write_plans
    from speakersim.project.io import ProjectDocument
    ex = Path(__file__).resolve().parents[2] / "app" / "speakersim_app" / "examples"
    doc = ProjectDocument.open(ex / "paraflex_sub" / "paraflex_sub.ssim")
    d = doc.project.drivers[-1]
    c = cv.starting_cover(DriverLibrary().get(d.driver_id).piston_radius, "annular")
    d.horn = None
    d.cover = c.to_record()
    assert plans_available(doc)[0]
    write_plans(doc, tmp_path / "c.pdf", units="in", png_dir=tmp_path / "png")
    assert len(list((tmp_path / "png").glob("*.png"))) >= 2
    m = trimesh.load(tmp_path / "c cover 1.stl")
    assert m.is_watertight
    assert abs(m.volume) == pytest.approx(cv.manifold_body(c, (0, 0, 0), (0, 0, 1)).volume() * 1e9, rel=0.01)


def test_cover_dialog_edits_and_previews():
    """The cover designer: starts at 3 : 1 over the cone, pattern switches keep the squeeze, flags a chamber that
    sits on the cone, gives back the record (None after Remove); the preview lifts the level near the resonance."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim.drivers.library import DriverLibrary
    from speakersim.project.model import DriverInstance
    from speakersim_app.devices.cover_dialog import CoverDialog, preview
    drv = DriverLibrary().get("generic-6.5-mid")
    inst = DriverInstance(label="W", driver_id=drv.id, center=[0, 0, 0], axis=[0, 0, 1])
    dlg = CoverDialog(drv, inst, "mm")
    assert dlg.fit.text().startswith("✓"), dlg.fit.text()
    assert "Resonance" in dlg.readout.text() and "Open area" in dlg.readout.text()
    rec = dlg.result_record()
    assert rec["kind"] == "cover" and rec["pattern"] == "parallel"
    assert cv.from_record(rec).compression(drv.piston_radius) == pytest.approx(3.0, rel=0.06)
    dlg.pattern.setCurrentIndex(dlg.pattern.findData("radial"))
    assert dlg.form.isRowVisible(dlg.inner) and not dlg.form.isRowVisible(dlg.bridges)
    c = cv.from_record(dlg.result_record())
    assert c.pattern == "radial" and c.compression(drv.piston_radius) == pytest.approx(3.0, rel=0.08)
    dlg.pattern.setCurrentIndex(dlg.pattern.findData("center"))
    assert not dlg.form.isRowVisible(dlg.slot)
    dlg.chamber.setValue(60.0)                                   # 60 mm chamber on a 6.5" cone
    assert dlg.fit.text().startswith("⚠")
    dlg._remove()
    assert dlg.result_record() is None
    dlg.done(0)
    c = cv.starting_cover(drv.piston_radius + 0.005, "center", 4.0)
    f, hb, hc = preview(c, None, drv.piston_radius)
    gain = 20 * np.log10(np.abs(hc[:, 0]) / np.abs(hb[:, 0]))
    k = int(np.argmin(np.abs(f - c.resonance())))
    assert gain[k] > 2.0 and abs(gain[0]) < 0.5


def test_cover_exports_step(tmp_path):
    """Export STEP: the same solid as the STL (millimeters, baffle side at z = 0)."""
    import netgen.occ as occ
    import trimesh
    c = cv.starting_cover(0.07, "parallel")
    t = trimesh.load(cv.write_stl(c, tmp_path / "c.stl"))
    s = occ.OCCGeometry(cv.write_step(c, tmp_path / "c.step")).shape
    assert s.mass == pytest.approx(abs(t.volume), rel=0.01)
    bb = s.bounding_box
    assert bb[0].z == pytest.approx(0.0, abs=1e-3) and bb[1].z == pytest.approx(c.depth * 1000, rel=1e-3)
