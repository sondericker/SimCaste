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
