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
    for prof in hm.PROFILES:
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


def test_stl_route_with_a_horn():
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
    vols = {}
    for with_horn in (False, True):
        pl = DriverPlacement("w", drv.id, c, [0, 0, 1], a, a + 0.015, t)
        pl.horn = hz if with_horn else None
        m, _log = sr.rebuild(box, h=0.03, placements=[pl], holes=[(c, [0, 0, 1], pl.seal_radius - 0.005, 3 * t)])
        assert m.is_watertight
        vols[with_horn] = abs(m.volume)
    P = np.array(hz.polygon())
    # Pappus: volume of revolution = 2 pi * (area-weighted centroid radius) * area
    x, y = P[:, 0], P[:, 1]
    cr = x * np.roll(y, -1) - np.roll(x, -1) * y
    A = 0.5 * cr.sum()
    rc = (cr * (x + np.roll(x, -1))).sum() / (6 * A)
    assert vols[True] - vols[False] == pytest.approx(2 * np.pi * rc * A, rel=0.08)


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
