"""Cabinet wall losses (materials/damping.WALLS) and extra frequency points around sharp resonances (post/refine)."""
import numpy as np

from speakersim.fdtd import engine as FE
from speakersim.post import refine as RF


def test_cabinet_walls_default_to_typical_and_scale_with_the_box():
    from speakersim.materials import damping as D
    from speakersim.project.examples import sealed_bookshelf
    p = sealed_bookshelf()
    p.sweep.damping = {"lining": "none"}                 # saved before the setting existed
    assert D.settings(p)["walls"] == "typical"
    assert D.cabinet_beta(p) == D.WALLS["typical"][1] > 0
    # an empty 16 L box: the rate behind the 3D eigenmode check (Q 92.6 at 693 Hz with the walls' own 3.4 /s)
    r = D.cabinet_rate(p, 0.0158, 0.44)
    q = 2 * np.pi * 693 / (2 * (r + 3.4))
    assert 85 < q < 100
    p.sweep.damping = {"walls": "rigid"}
    assert D.cabinet_beta(p) == 0 and D.cabinet_rate(p, 0.0158, 0.44) == 0


def test_cabinet_walls_cover_the_inside_walls_in_3d():
    from speakersim.fem.solver import FEMModel, Source
    from speakersim.materials import damping as D
    from speakersim.project.examples import sealed_bookshelf
    from speakersim.project.io import ProjectDocument
    from speakersim.project.pipeline import build_mesh, resolve_drivers
    doc = ProjectDocument(sealed_bookshelf())
    p = doc.project
    p.mesh.f_max = 300.0
    pl, drv = resolve_drivers(p)
    mesh = build_mesh(doc, pl)
    cab = D.cabinet_walls(p, mesh)
    assert cab is not None
    m = FEMModel(mesh, [Source(pl[0], drv[0], 0)], order=1, cabinet=cab)
    w, h, d = p.enclosure.params["inner"]
    inside = 2 * (w * h + w * d + h * d) - np.pi * pl[0].radius ** 2
    assert abs(m.M_cab.sum() / inside - 1) < 0.15        # the surface mass matrix sums to its area
    rigid = FEMModel(mesh, [Source(pl[0], drv[0], 0)], order=1)
    dA = (m.system(500.0) - rigid.system(500.0)).toarray()
    assert np.allclose(dA.real, 0) and dA.imag.sum() > 0  # a pure loss term, j w beta / (rho c) <p, q>


def _lorentz(f, f0, q, r=50.0):
    return 2.0 + 10j * f / f0 + r / (1 + 1j * q * (f / f0 - f0 / f))


def test_a_resonance_between_grid_points_is_found_and_refined():
    f = np.geomspace(500, 1000, 25)                      # 24 per octave
    f0 = np.sqrt(f[8] * f[9])                            # right between two points: neither shows the peak
    za = _lorentz(f, f0, 100)[:, None, None]
    hits = RF.sharp_features(f, za)
    assert 8 in hits or 9 in hits
    ex = RF.extra_points(f, hits)
    assert len(ex) and np.all((ex > f[min(hits) - 1]) & (ex < f[max(hits) + 1]))
    assert not set(np.round(ex, 6)) & set(np.round(f, 6))
    fine = np.geomspace(500, 1000, 1200)                 # resolved: nothing to add
    assert RF.sharp_features(fine, _lorentz(fine, f0, 100)[:, None, None]) == []
    smooth = np.geomspace(500, 1000, 25)
    assert RF.sharp_features(smooth, _lorentz(smooth, 2000.0, 3)[:, None, None]) == []


def test_transient_extra_points_follow_the_resonance_from_the_continuation_fits():
    """Synthetic run: one resonance (pole p) on a background, seen through the three windows. The extra points
    come from the fits at the grid points and must match the exact response off the grid."""
    f = np.geomspace(500, 1000, 25)
    w = 2 * np.pi * f
    sig = np.array(FE.CONT_WINDOWS) / 0.015
    f0 = np.sqrt(f[8] * f[9])
    p = -20.0 + 2j * np.pi * f0                          # decays at 20 /s (Q about 110)

    def y(s_abs):                                        # cone load at the absolute Laplace variable
        return 1.0 + 300.0 / (s_abs - p)

    def yh(s_abs):                                       # far field: the same pole, a sloping background
        return 2.0 + 0.5 * s_abs / (2j * np.pi * 700) + 500.0 / (s_abs - p)
    win = np.array([y(sg + 1j * w) for sg in sig])       # (3, nf)
    own, ok, C = FE.continue_to_axis(win, sig, np.zeros(len(f)), pole=True)
    assert np.allclose(own, y(1j * w), rtol=1e-6)
    specs = win[:, :, None].astype(np.complex64)         # one cone row, no probes
    Hw = np.array([yh(sg + 1j * w) for sg in sig])[:, :, None].astype(np.complex64)   # one point, tau = 0
    keep = [(specs, Hw, C, ok)]
    Za = own[:, None, None]
    H = yh(1j * w)[:, None, None]
    G = np.zeros((len(f), 0, 1), complex)
    fr, Zr, Hr, Gr = FE._refine(f, Za, H, G, keep, sig, w, None, 0.0, np.zeros(1))
    assert len(fr) > len(f) and np.all(np.diff(fr) > 0) and Gr.shape == (len(fr), 0, 1)
    exact = y(2j * np.pi * fr)
    err = np.abs(Zr[:, 0, 0] - exact) / np.abs(exact)
    assert err.max() < 0.02
    # the peak is now on the curve: within 1 % of the true maximum
    assert abs(np.abs(Zr[:, 0, 0]).max() / np.abs(exact).max() - 1) < 0.01
    # the far field (tau = 0 here) also gets the kernel's growth with w, at most the 1.5 % half grid step
    eh = yh(2j * np.pi * fr)
    assert np.max(np.abs(Hr[:, 0, 0] - eh) / np.abs(eh)) < 0.035


def test_averages_and_smoothing_ignore_the_extra_points():
    from speakersim.post.analysis import corner_frequencies, smooth_oct
    f = np.geomspace(20, 20000, 241)
    y = 85 + 3 * np.sin(np.log(f))
    ex = np.geomspace(1000, 1100, 40)                    # a dense cluster of extra points
    fa = np.sort(np.concatenate([f, ex]))
    ya = 85 + 3 * np.sin(np.log(fa))
    s1 = smooth_oct(f, y, 1 / 3)
    s2 = np.interp(f, fa, smooth_oct(fa, ya, 1 / 3))
    assert np.max(np.abs(s1 - s2)) < 0.05
    r1 = corner_frequencies(f, y, (200, 2000))["reference_db"]
    r2 = corner_frequencies(fa, ya, (200, 2000))["reference_db"]
    assert abs(r1 - r2) < 0.05


def test_merging_two_sweeps_keeps_frequency_order():
    from speakersim.fem.simulation import Observation, SweepResult

    def sw(fr):
        n = len(fr)
        obs = Observation(np.zeros(3), np.array([0, 0, 1.0]), np.array([0, 1.0, 0]), 2.0, np.zeros(1))
        return SweepResult(np.asarray(fr, float), ["a"], ["woofer"], np.arange(n)[:, None, None] * (1 + 0j),
                           np.zeros((n, 1, 0), complex), np.asarray(fr)[:, None, None] * (1 + 0j), obs,
                           np.zeros(0), np.zeros((0, 0, 1), complex), {"x": 1}, {}, [], np.zeros((n, 0, 1), complex))
    m = RF.merge(sw([100, 200, 400]), sw([150, 300]))
    assert list(m.freqs) == [100, 150, 200, 300, 400]
    assert list(m.H[:, 0, 0].real) == [100, 150, 200, 300, 400]
    assert m.timings == {"x": 1}
