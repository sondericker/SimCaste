"""Round horns / waveguides: profiles, records, the axisymmetric solve against exact and 1-D references."""
import math
from dataclasses import replace

import numpy as np
import pytest

from speakersim.constants import C0, RHO0
from speakersim.fem import axisym
from speakersim.geometry import horn as hm


def test_profiles_record_and_shape():
    h = hm.Horn(profile="os", throat_radius=0.0127, mouth_radius=0.08, length=0.06, rim=0.01, roundover=0.005)
    assert hm.Horn.from_record(h.to_record()) == h
    for prof in ("os", "exponential", "tractrix", "conical"):    # closed-form r(z); R-OSSE / free-form: test_horn_profiles
        g = replace(h, profile=prof)
        z = np.linspace(0, g.depth, 50)
        r = g.radius_at(z)
        assert r[0] == pytest.approx(g.throat_radius, rel=1e-3) and r[-1] == pytest.approx(g.mouth_radius, rel=1e-3)
        assert np.all(np.diff(r) >= -1e-12)                             # flares out
        P = np.array(g.polygon())
        area = 0.5 * np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])
        assert area > 0 and P[:, 1].min() == pytest.approx(0.0) and P[:, 1].max() == pytest.approx(g.depth)
    t = replace(h, profile="tractrix")                                 # length follows from the radii
    s = math.sqrt(t.mouth_radius ** 2 - t.throat_radius ** 2)
    assert t.depth == pytest.approx(t.mouth_radius * math.log((t.mouth_radius + s) / t.throat_radius) - s)
    assert t.cutoff() == pytest.approx(343.0 / (2 * math.pi * t.mouth_radius))
    st = hm.starting_horn(0.0127, 90.0)
    assert st.coverage() == pytest.approx(90.0, abs=4.0) and not st.fit(0.0127)
    assert st.fit(0.03)                                                # throat narrower than the driver
    with pytest.raises(ValueError):
        hm.Horn(throat_radius=0.05, mouth_radius=0.04).check_values()


def _flush(h, R=0.3):
    """The horn sunk into an infinite baffle (mouth in the baffle plane), driven by a piston filling the throat,
    lossless: the case Webster's equation describes."""
    L = h.depth
    pieces = [[(0.0, -L), (h.throat_radius, -L)], [(float(h.radius_at(z)), z - L) for z in np.linspace(0, L, 81)]]
    return axisym.AxiDesign(axisym.profile_in_baffle(pieces, R, 0, fixed=(1,), spline=False), R, True,
                            [axisym.AxiSource(0)], wall_losses=False)


class _Tube(hm.Horn):
    def radius_at(self, z):
        return np.full_like(np.asarray(z, float), self.throat_radius)


def test_tube_resonance_matches_the_exact_line():
    """A flanged tube driven by a piston: the first impedance peak at c / 4 L' (Webster is exact for a tube), the
    same for two outer radii (the mesh resolves the tube however coarse the wavelength allows)."""
    a, L = 0.0127, 0.25
    t = _Tube(profile="conical", throat_radius=a, mouth_radius=a * 1.001, length=L)
    f = np.linspace(310, 350, 41)
    ref = f[np.argmax(hm.webster_throat_impedance(t, f).real)]
    for R in (0.3, 0.6):
        za = axisym.sweep(_flush(t, R), f, ppw=10).Za[:, 0, 0]
        assert f[np.argmax(za.real)] == pytest.approx(ref, abs=2.0)     # 1 Hz steps; flanged vs piston end


def test_exponential_horn_against_webster():
    h = hm.Horn(profile="exponential", throat_radius=0.0127, mouth_radius=0.1, length=0.25)
    f = np.array([250.0, 300.0, 3000.0, 4000.0])
    z = axisym.sweep(_flush(h), f, ppw=8).Za[:, 0, 0] / (RHO0 * C0 * math.pi * h.throat_radius ** 2)
    w = hm.webster_throat_impedance(h, f)
    assert np.all(z[:2].real < 0.05) and np.all(w[:2].real < 0.05)    # below the 451 Hz cut-off: no load
    assert np.allclose(z[2:], w[2:], rtol=0.1)                          # well above: rho c / S, both


def test_waveguide_gives_on_axis_gain():
    """A 90-degree OS waveguide on a 1" exit: more level on axis than the bare exit in the baffle, from where the
    mouth takes control up, and a narrower beam (45 degrees down relative to on axis)."""
    h = hm.starting_horn(0.0127, 90.0)
    f = np.array([4000.0, 8000.0])
    ang = (0.0, 60.0)
    wg = axisym.sweep(axisym.horn_in_baffle(h), f, angles_deg=ang).H[:, :, 0]
    bare = axisym.sweep(axisym.horn_in_baffle(None, a=0.0127), f, angles_deg=ang).H[:, :, 0]   # exit alone
    gain = 20 * np.log10(np.abs(wg[:, 0]) / np.abs(bare[:, 0]))
    assert np.all(gain > 3.0)
    off_wg = 20 * np.log10(np.abs(wg[:, 1]) / np.abs(wg[:, 0]))
    off_bare = 20 * np.log10(np.abs(bare[:, 1]) / np.abs(bare[:, 0]))
    assert np.all(off_wg < off_bare)


def _sealed_with_horn():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    from test_fdtd import _sealed_doc
    from speakersim.project import pipeline as pp
    doc = _sealed_doc(f_max=800.0)
    pls, drv = pp.resolve_drivers(doc.project)
    doc.project.drivers[0].horn = hm.starting_horn(drv[0].piston_radius, 90.0).to_record()
    return doc


def test_horn_on_a_placement_reaches_the_fdtd_grid_and_the_engine_rule():
    from speakersim.fdtd.grid import build_grid
    from speakersim.project import engines
    from speakersim.project import pipeline as pp
    from speakersim.project.model import Project
    from speakersim.project.preflight import checks
    doc = _sealed_with_horn()
    p = doc.project
    assert Project.from_dict(p.to_dict()).drivers[0].horn == p.drivers[0].horn
    pls, _ = pp.resolve_drivers(p)
    pl = pls[0]
    assert pl.horn is not None
    g = build_grid(doc, pls, 0.004)
    assert any("horn as" in x for x in g.log)
    hz = pl.horn
    front = pl.center + 0.5 * max(float(pl.thickness), 2 * g.h) * pl.axis
    u = np.cross(pl.axis, [1.0, 0, 0] if abs(pl.axis[0]) < 0.9 else [0, 1.0, 0])
    u /= np.linalg.norm(u)
    z = 0.5 * hz.depth
    inside_wall = front + z * pl.axis + (float(hz.radius_at(z)) + 0.5 * hz.rim) * u
    in_air = front + z * pl.axis + 0.5 * float(hz.radius_at(z)) * u
    cell = lambda x: tuple(np.floor((x - g.origin) / g.h).astype(int))   # noqa: E731
    assert g.solid[cell(inside_wall)] and not g.solid[cell(in_air)]
    assert (g.cab_hi - g.cab_lo).max() >= hz.depth                       # the grid holds the horn
    p.sweep.engines = {"preset": "fast"}
    assert engines.settings(p)["device_forced"] and engines.device_names(p) == "a horn"
    assert any("A horn fitted" in m for _l, m, _a in checks(p))


def test_horn_on_the_occ_route_meshes():
    """The wizard box's air mesh (OCC route) has the horn cut out, and the air ball holds it."""
    from speakersim.project import pipeline as pp
    doc = _sealed_with_horn()
    p = doc.project
    p.mesh.f_max = 400.0
    pls, _ = pp.resolve_drivers(p)
    m_h = pp.build_mesh(doc, pls)
    p.drivers[0].horn = None
    pls0, _ = pp.resolve_drivers(p)
    m_0 = pp.build_mesh(doc, pls0)
    hz = pls[0].horn
    assert m_h.tag_area("wall") > m_0.tag_area("wall") + 2 * math.pi * hz.mouth_radius * hz.depth * 0.8
    tip = pls[0].front_center + hz.depth * pls[0].axis
    assert np.linalg.norm(tip - m_h.domain_center) < m_h.domain_radius - 0.01


@pytest.mark.parametrize("shape", ["round", "rect"])
def test_stl_route_with_a_horn(shape):
    """STL models: the rebuilt surface takes the horn as one more solid of revolution and stays closed; the
    enclosed solid grows by about the horn body's volume."""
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
    hz = hm.Horn(profile="conical", throat_radius=a, mouth_radius=a + 0.04, length=0.05, rim=0.01)
    if shape == "rect":
        hz = hm.RectHorn(throat_radius=a, mouth_width=2 * a + 0.1, mouth_height=2 * a + 0.04, length=0.05, rim=0.01)
    vols = {}
    for with_horn in (False, True):
        pl = DriverPlacement("w", drv.id, c, [0, 0, 1], a, a + 0.015, t)
        pl.horn = hz if with_horn else None
        m, _log = sr.rebuild(box, h=0.03, placements=[pl], holes=[(c, [0, 0, 1], pl.seal_radius - 0.005, 3 * t)])
        assert m.is_watertight
        vols[with_horn] = abs(m.volume)
    if shape == "rect":
        assert vols[True] - vols[False] == pytest.approx(hm.rect_mesh_local(hz).volume(), rel=0.08)
        return
    P = np.array(hz.polygon())
    # Pappus: volume of revolution = 2 pi * (area-weighted centroid radius) * area
    x, y = P[:, 0], P[:, 1]
    cr = x * np.roll(y, -1) - np.roll(x, -1) * y
    A = 0.5 * cr.sum()
    rc = (cr * (x + np.roll(x, -1))).sum() / (6 * A)
    assert vols[True] - vols[False] == pytest.approx(2 * np.pi * rc * A, rel=0.08)


def test_rect_horn_shape_and_volume():
    """Rectangular waveguide: record round-trip, coverage in each plane, round throat, the three bodies (manifold
    mesh, OCC loft, point test) hold the exact volume (block minus the integral of the superellipse area), equal
    angles with an elliptical mouth reduce to the round OS waveguide, and the frame follows up / rotation."""
    from scipy.integrate import quad
    h = hm.starting_rect_horn(0.0127, 90.0, 50.0)
    assert hm.from_record(h.to_record()).to_record() == h.to_record() and hm.is_rect(hm.from_record(h.to_record()))
    ch, cv = h.coverage()
    assert ch == pytest.approx(90.0, abs=0.1) and cv == pytest.approx(50.0, abs=0.1)
    assert h.area(0.0) == pytest.approx(math.pi * 0.0127 ** 2)
    X, Y = h.outer
    exact = 4 * X * Y * h.length - quad(h.area, 0, h.length)[0]
    assert hm.rect_mesh_local(h).volume() == pytest.approx(exact, rel=2e-3)
    assert hm.occ_solid(h, (0.1, 0.2, 0.3), (0, 0, 1)).mass == pytest.approx(exact, rel=5e-3)
    rng = np.random.default_rng(1)
    P = rng.uniform([-X, -Y, 0], [X, Y, h.length], (300000, 3))
    frac = hm.contains_world(h, P, (0, 0, 0), (0, 0, 1)).mean()
    assert frac * 4 * X * Y * h.length == pytest.approx(exact, rel=0.01)
    r = hm.RectHorn(throat_radius=0.0127, mouth_width=0.09, mouth_height=0.09, length=0.05, squareness=2.0)
    o = hm.Horn(profile="os", throat_radius=0.0127, mouth_radius=0.045, length=0.05)
    assert r.area(0.03) == pytest.approx(math.pi * float(o.radius_at(0.03)) ** 2, rel=1e-9)
    ew, eh, a = hm.local_frame((0, 0, 1))
    assert np.allclose(ew, [1, 0, 0]) and np.allclose(eh, [0, 1, 0])
    ew, eh, a = hm.local_frame((0, 0, 1), 90.0)                  # turned: the width runs vertically
    assert np.allclose(np.abs(ew), [0, 1, 0]) and np.allclose(np.abs(eh), [1, 0, 0])
    ew, eh, a = hm.local_frame((0, -1, 0))                       # firing down: height along +-Z
    assert abs(eh[2]) == pytest.approx(1.0)
    assert hm.RectHorn.fit(h, 0.0127) == []


def test_multicell_horn_geometry():
    """Multi-cell: vanes at fixed fractions of the opening; the manifold, the OCC solid and the point test hold
    the same volume; vanes add their slabs; on a grid coarser than the vane they stay one cube thick (no air path
    between neighbouring cells); a vane too thick for its cells is refused."""
    h = hm.RectHorn(throat_radius=0.0127, mouth_width=0.24, mouth_height=0.12, length=0.10, rim=0.01,
                    cells_w=3, cells_h=2, vane=0.003, vane_start=0.02)
    h.check_values()
    assert h.multicell and [d for d, _ in h.vanes()] == [0, 0, 1]
    assert hm.from_record(h.to_record()).to_record() == h.to_record()
    b = hm.rect_mesh_local(h).volume()
    b0 = hm.rect_mesh_local(hm.RectHorn(**{**h.__dict__, "cells_w": 1, "cells_h": 1})).volume()
    assert b > b0
    assert hm.occ_solid(h, (0, 0, 0), (0, 0, 1)).mass == pytest.approx(b, rel=0.01)
    X, Y = h.outer
    rng = np.random.default_rng(2)
    P = rng.uniform([-X, -Y, 0], [X, Y, h.length], (1_000_000, 3))
    assert hm.contains_world(h, P, (0, 0, 0), (0, 0, 1)).mean() * 4 * X * Y * h.length == pytest.approx(b, rel=0.01)
    # 4 mm cubes on 3 mm vanes, driver axis tilted (the worst case for staircase gaps): in the band between the
    # vanes' start and the mouth, the air splits into exactly the 6 cells (face-connected, as sound moves on the grid)
    from scipy import ndimage
    cell = 0.004
    axis = np.array([1.0, 0.6, 2.0]) / np.linalg.norm([1.0, 0.6, 2.0])
    ew, eh, a = hm.local_frame(axis)
    R = 0.2
    g = np.arange(-R, R, cell) + cell / 2
    Xg, Yg, Zg = np.meshgrid(g, g, g + R / 2, indexing="ij")
    Pg = np.stack([Xg, Yg, Zg], -1)
    solid = hm.contains_world(h, Pg, (0, 0, 0), axis, cell=cell)
    lx, ly, lz = Pg @ ew, Pg @ eh, Pg @ a
    wz, hz = h.half_widths(lz)
    band = (lz > h.vane_start + 0.012) & (lz < h.length - 0.006) &         ((np.abs(lx) / wz) ** 2 + (np.abs(ly) / hz) ** 2 <= 1.0)          # inside the opening (ellipse inside it)
    labels, n = ndimage.label(band & ~solid)
    sizes = np.bincount(labels.ravel())[1:]
    assert (sizes > 20).sum() == 6
    with pytest.raises(ValueError):
        hm.RectHorn(**{**h.__dict__, "cells_w": 8, "vane": 0.01, "vane_start": 0.0}).check_values()


def test_rect_horn_through_the_routes(tmp_path):
    """A rectangular waveguide on the sealed box: FDTD cubes in the wall (width horizontal, height vertical), the
    OCC air mesh has it cut out, the STL rebuild stays closed and grows by the body's volume, and the STL export
    is closed."""
    pytest.importorskip("manifold3d")
    trimesh = pytest.importorskip("trimesh")
    from speakersim.fdtd.grid import build_grid
    from speakersim.project import pipeline as pp
    doc = _sealed_with_horn()
    p = doc.project
    pls, drv = pp.resolve_drivers(p)
    h = hm.starting_rect_horn(drv[0].piston_radius, 90.0, 40.0)
    p.drivers[0].horn = h.to_record()
    pls, _ = pp.resolve_drivers(p)
    pl = pls[0]
    assert hm.is_rect(pl.horn)
    g = build_grid(doc, pls, 0.004)
    front = pl.center + 0.5 * max(float(pl.thickness), 2 * g.h) * pl.axis
    ew, eh, a = hm.local_frame(pl.axis)
    z = 0.6 * h.length
    w, hh = (float(v) for v in h.half_widths(z))
    X, Y = h.outer
    cell = lambda x: tuple(np.floor((x - g.origin) / g.h).astype(int))   # noqa: E731
    assert g.solid[cell(front + z * a + 0.5 * (w + X) * ew)]              # wall beside the opening
    assert g.solid[cell(front + z * a + 0.5 * (hh + Y) * eh)]             # wall above it (narrower)
    assert not g.solid[cell(front + z * a + 0.8 * w * ew)]                # opening, across the width
    p.mesh.f_max = 400.0
    m = pp.build_mesh(doc, pls)
    p.drivers[0].horn = None
    m0 = pp.build_mesh(doc, pp.resolve_drivers(p)[0])
    assert m.tag_area("wall") > m0.tag_area("wall") + 2 * (h.mouth_width + h.mouth_height) * h.length * 0.6
    out = hm.write_stl(h, tmp_path / "h.stl")
    t = trimesh.load(out)
    assert t.is_watertight and abs(t.volume) == pytest.approx(hm.rect_mesh_local(h).volume() * 1e9, rel=0.01)


def test_horn_dialog_edits_and_previews():
    """The horn designer: starts from a waveguide whose throat matches the driver, flags a throat that is too
    narrow, gives back the record (None after Remove), and its preview shows on-axis gain at 8 kHz."""
    import os
    import sys
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim.drivers.library import DriverLibrary
    from speakersim.project.model import DriverInstance
    from speakersim_app.devices.horn_dialog import PREVIEW_F, HornDialog, preview
    drv = DriverLibrary().get("generic-1in-cd")
    inst = DriverInstance(label="T", driver_id=drv.id, center=[0, 0, 0], axis=[0, 0, 1])
    dlg = HornDialog(drv, inst, "mm")
    assert dlg.fit.text().startswith("✓") and "Coverage" in dlg.readout.text()
    rec = dlg.result_record()
    assert rec["kind"] == "horn" and rec["throat_radius_mm"] == pytest.approx(drv.piston_radius * 1000, rel=1e-3)
    dlg.throat.setValue(10.0)                                   # 10 mm across on a 1" exit
    assert dlg.fit.text().startswith("⚠")
    dlg.profile.setCurrentIndex(dlg.profile.findData("tractrix"))
    assert not dlg.length.isEnabled()
    dlg._remove()
    assert dlg.result_record() is None
    dlg.done(0)
    f, hb, hh = preview(hm.Horn.from_record(rec), None, drv.piston_radius)
    k = np.argmin(np.abs(f - 8000))
    assert 20 * np.log10(abs(hh[k, 0]) / abs(hb[k, 0])) > 3.0
    assert len(f) == len(PREVIEW_F)
    # rectangular: the shape switch starts a 90 x 50 waveguide; the preview gives each plane, the narrower
    # (height) plane drops more at 60 degrees
    dlg = HornDialog(drv, inst, "mm")
    dlg.shape.setCurrentIndex(dlg.shape.findData("rect"))
    rec = dlg.result_record()
    assert rec["kind"] == "rect" and dlg.form.isRowVisible(dlg.mouth_w) and not dlg.form.isRowVisible(dlg.mouth)
    h = hm.from_record(rec)
    assert h.coverage()[0] == pytest.approx(90, abs=0.5) and h.coverage()[1] == pytest.approx(50, abs=0.5)
    assert "×" in dlg.readout.text()
    dlg.turn.setCurrentIndex(1)
    assert dlg.result_record()["rotation"] == 90.0
    assert not dlg.form.isRowVisible(dlg.vane)
    dlg.cells_w.setValue(3)                                        # multi-cell: vane rows appear, record has cells
    assert dlg.form.isRowVisible(dlg.vane) and "3 × 1 cells" in dlg.readout.text()
    dlg.vane_start.setValue(0.0); dlg.cells_w.setValue(8); dlg.vane.setValue(10.0)
    assert dlg.fit.text().startswith("⚠")                         # 8 cells of 10 mm vanes on a 1" throat
    dlg.cells_w.setValue(3); dlg.vane.setValue(2.0)
    assert dlg.result_record()["cells_w"] == 3
    dlg.done(0)
    f, hb, hh = preview(h, None, drv.piston_radius, bare=hb)
    assert hh.shape == (len(f), 3, 2)
    k = np.argmin(np.abs(f - 8000))
    assert abs(hh[k, 2, 1]) < abs(hh[k, 2, 0])


@pytest.mark.slow
def test_horn_3d_fem_and_transient_agree():
    """The same sealed box with and without a small waveguide, solved by the 3D FEM (OCC route) and the transient
    solver (4 mm cubes): the horn's effect on the on-axis level agrees within 0.6 dB from 150 to 700 Hz, and it is
    real (several dB at the top). Measured 2026-12-13: FEM 41 s, FDTD 7 s; horn effect within 0.5 dB."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    from test_fdtd import _sealed_doc
    from speakersim.fdtd import engine
    from speakersim.fdtd.grid import build_grid
    from speakersim.fem.simulation import SweepResult
    from speakersim.project import pipeline as pp
    out = {}
    for with_horn in (False, True):
        doc = _sealed_doc(f_max=700.0)
        p = doc.project
        p.mesh.cone_model = "flat"
        pls, drv = pp.resolve_drivers(p)
        if with_horn:
            a = pls[0].seal_radius + 0.002
            p.drivers[0].horn = hm.Horn(profile="os", throat_radius=a, mouth_radius=a + 0.05, length=0.07,
                                        rim=0.012).to_record()
        p.sweep.engines = {"preset": "all3d"}
        p.sweep.fem_fmax = 700.0
        fem = SweepResult.load(doc.results_dir(pp.run(doc, "FEM").id))
        pls, drv = pp.resolve_drivers(p)
        res = engine.run(build_grid(doc, pls, 0.004), pls, drv, fem.freqs, fem.obs, f_top=2000.0, window=0.02)
        out[with_horn] = (20 * np.log10(np.abs(fem.H[:, 0, 0])), 20 * np.log10(np.abs(res.H[:, 0, 0])))
    d_fem = out[True][0] - out[False][0]
    d_fdtd = out[True][1] - out[False][1]
    assert np.max(np.abs(d_fem - d_fdtd)) < 0.6
    assert d_fem[-1] > 3.0


@pytest.mark.slow
@pytest.mark.parametrize("cells", [1, 3])
def test_rect_horn_3d_fem_and_transient_agree(cells):
    """The sealed box with a rectangular waveguide (wide x short mouth) vs without, 3D FEM vs transient solver: the
    horn's effect agrees on axis and at 60 degrees in both planes, and the wider mouth narrows its own plane more
    (below pattern control a bigger mouth beams more). Measured 2026-12-13: on axis within 0.55 dB (the transient
    solver's own staircase spread at the top is +-0.4 dB between 3, 4 and 5 mm cubes), at 60 degrees within 0.4 dB;
    FEM 70 s (curvaturesafety 1 for the lofted walls: 407 s -> 70 s, <= 0.12 dB on axis), FDTD ~10 s.
    Multi-cell (3 cells across, 5 mm vanes from 20 mm): on axis within 0.4 dB, 60 degrees within 0.62 dB; FEM 80 s."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    from test_fdtd import _sealed_doc
    from speakersim.fdtd import engine
    from speakersim.fdtd.grid import build_grid
    from speakersim.fem.simulation import SweepResult
    from speakersim.project import pipeline as pp
    out = {}
    for with_horn in (False, True):
        doc = _sealed_doc(f_max=700.0)
        p = doc.project
        p.mesh.cone_model = "flat"
        pls, drv = pp.resolve_drivers(p)
        if with_horn:
            a = pls[0].seal_radius + 0.002
            p.drivers[0].horn = hm.RectHorn(throat_radius=a, mouth_width=2 * a + 0.16, mouth_height=2 * a + 0.03,
                                            length=0.07, rim=0.012, cells_w=cells, vane=0.005,
                                            vane_start=0.02).to_record()
        p.sweep.engines = {"preset": "all3d"}
        p.sweep.fem_fmax = 700.0
        fem = SweepResult.load(doc.results_dir(pp.run(doc, "FEM").id))
        pls, drv = pp.resolve_drivers(p)
        res = engine.run(build_grid(doc, pls, 0.004), pls, drv, fem.freqs, fem.obs, f_top=2000.0, window=0.02)
        ang = np.asarray(fem.obs.angles_deg)
        i60 = int(np.argmin(np.abs(ang - 60)))
        n = len(ang)
        cols = [0, 1 + i60, 1 + n + i60]                      # on axis, horizontal 60, vertical 60
        out[with_horn] = tuple(20 * np.log10(np.abs(r.H[:, cols, 0])) for r in (fem, res))
    d_fem = out[True][0] - out[False][0]
    d_fdtd = out[True][1] - out[False][1]
    assert np.max(np.abs(d_fem[:, 0] - d_fdtd[:, 0])) < 0.7
    assert np.max(np.abs(d_fem[:, 1:] - d_fdtd[:, 1:])) < 1.0
    assert d_fem[-1, 0] > 2.0
    assert d_fem[-1, 1] < d_fem[-1, 2] - 0.5               # the wide plane narrows more at the top


def test_mid_horn_templates():
    """Cone-loaded mid horns on a 6.5" mid, band from 400 Hz: the pattern horns (conical, OS) are sized by Keele's
    rule and hold the pattern at the band edge; the loading horns (exponential, tractrix) have their cut-off below
    it and lift the level from it. Measured 2026-12-13 (axisymmetric, infinite baffle): conical / OS -15 dB at 60
    degrees from 300 Hz (bare cone: -0.2 dB), +10-13 dB on axis; exponential / tractrix +11-15 dB at 400 Hz."""
    from speakersim.drivers.library import DriverLibrary
    from speakersim.project.model import DriverInstance
    from speakersim_app.devices.horn_dialog import preview, throat_of
    from speakersim_app.devices.plug_dialog import driver_cone
    drv = DriverLibrary().get("generic-6.5-mid")
    inst = DriverInstance(label="M", driver_id=drv.id, center=[0, 0, 0], axis=[0, 0, 1])
    g = driver_cone(drv, inst)
    a = throat_of(drv, g)
    fl = 400.0
    for k in hm.MID_TEMPLATES:
        h = hm.mid_horn(k, a, fl)
        h.check_values()
        assert not h.fit(a) and not hm.band_fit(h, fl), k
        assert hm.band_fit(hm.mid_horn(k, a, 2 * fl), fl)           # sized for a higher band: flagged here
    assert hm.pattern_frequency(hm.mid_horn("conical", a, fl)) == pytest.approx(fl, rel=0.02)
    assert hm.mid_horn("tractrix", a, fl).cutoff() == pytest.approx(hm.MID_LOADING * fl, rel=1e-6)
    bare = None
    for k in ("conical", "exponential"):
        f, hb, hh = preview(hm.mid_horn(k, a, fl), g, drv.piston_radius, bare, f_min=200.0)
        bare = hb
        i = int(np.argmin(np.abs(f - fl)))
        gain = 20 * np.log10(abs(hh[i, 0]) / abs(hb[i, 0]))
        narrow = 20 * np.log10(abs(hh[i, 2]) / abs(hh[i, 0])) - 20 * np.log10(abs(hb[i, 2]) / abs(hb[i, 0]))
        assert gain > 6.0, (k, gain)
        if k == "conical":
            assert narrow < -8.0, narrow
    assert f[0] == pytest.approx(200.0)


def test_horn_dialog_mid_horn_row():
    import os
    import sys
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim.drivers.library import DriverLibrary
    from speakersim.project.model import DriverInstance
    from speakersim_app.devices.horn_dialog import HornDialog
    drv = DriverLibrary().get("generic-6.5-mid")
    inst = DriverInstance(label="M", driver_id=drv.id, center=[0, 0, 0], axis=[0, 0, 1])
    dlg = HornDialog(drv, inst, "mm")
    assert not dlg.mid_row.isHidden()
    dlg.f_low.setValue(300)
    assert dlg.fit.text().startswith("⚠")              # the small starting waveguide can't hold 90 deg at 300 Hz
    dlg.mid_kind.setCurrentIndex(dlg.mid_kind.findData("tractrix"))
    dlg._mid()
    rec = dlg.result_record()
    assert rec["profile"] == "tractrix" and dlg.fit.text().startswith("✓")
    dlg.done(0)
    cd = DriverLibrary().get("generic-1in-cd")
    dlg = HornDialog(cd, DriverInstance(label="T", driver_id=cd.id, center=[0, 0, 0], axis=[0, 0, 1]), "mm")
    assert dlg.mid_row.isHidden()
    dlg.done(0)


@pytest.mark.parametrize("shape", ["round", "rect"])
def test_horn_shaped_body_meshes_exports_and_round_trips(shape, tmp_path):
    """A horn-shaped body (shell): the outside follows the flare at the wall thickness, much less solid than the
    block; it round-trips its record, meshes on the OCC route, keeps a wall in the FDTD grid and exports STEP/STL."""
    from speakersim.project import pipeline as pp
    doc = _sealed_with_horn()
    p = doc.project
    p.mesh.f_max = 400.0
    pls, drv = pp.resolve_drivers(p)
    a = drv[0].piston_radius
    h = (hm.starting_horn(a, 90.0) if shape == "round" else hm.starting_rect_horn(a, 90.0, 50.0))
    h.shell = 0.004
    rec = h.to_record()
    assert hm.from_record(rec).shell == pytest.approx(0.004)
    block = hm.from_record({**rec, "shell_mm": 0.0})
    v_shell = hm.occ_solid(h, (0, 0, 0), (0, 0, 1)).mass
    v_block = hm.occ_solid(block, (0, 0, 0), (0, 0, 1)).mass
    assert 0 < v_shell < 0.6 * v_block
    # the wall: solid just outside the inner wall half-way down, air well outside it
    z = 0.5 * h.depth
    r_in = float(h.radius_at(z)) if shape == "round" else float(h.half_widths(z)[0])
    P = np.array([[r_in + 0.002, 0, z], [r_in + 0.02, 0, z]])
    assert list(hm.contains_world(h, P, (0, 0, 0), (0, 0, 1))) == [True, False]
    assert hm.contains_world(h, P[:1] + [[0.003, 0, 0]], (0, 0, 0), (0, 0, 1), cell=0.006)[0]   # >= 1.5 cubes
    p.drivers[0].horn = rec
    pls, _ = pp.resolve_drivers(p)
    m = pp.build_mesh(doc, pls)
    assert m.tag_area("wall") > 0
    hm.write_step(h, tmp_path / "h.step")
    hm.write_stl(h, tmp_path / "h.stl")
    assert (tmp_path / "h.step").stat().st_size > 1000 and (tmp_path / "h.stl").stat().st_size > 1000
