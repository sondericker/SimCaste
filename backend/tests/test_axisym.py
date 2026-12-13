"""Axisymmetric FEM (fem/axisym.py) against exact results (Tier A of the loading-devices validation)."""
import numpy as np
import pytest

from speakersim.constants import C0, RHO0

pytest.importorskip("netgen.occ")


def test_baffled_piston_matches_the_exact_solution():
    """Rigid piston in an infinite baffle, ka 0.1 to 7: radiation impedance (Struve) and on-axis pressure at 1 m
    (exact on-axis formula) within 0.2 %."""
    from speakersim.fem import axisym
    from speakersim.fem.analytic import radiation_impedance
    a = 0.0825
    m = axisym.piston_in_baffle(a, 5000.0)
    S = np.pi * a * a
    assert m.areas["cone_front_0"] == pytest.approx(S, rel=1e-9)
    for f in (70.0, 400.0, 1500.0, 5000.0):
        k = 2 * np.pi * f / C0
        P = m.solve(f)
        Za = m.forces(P)[0, 0]
        Zx = radiation_impedance(a, k)
        assert abs(Za - Zx) / abs(Zx) < 2e-3, f
        p = m.far_field(P, f, 1.0, [0.0])[0, 0]
        pex = 1j * RHO0 * C0 * (np.exp(-1j * k) - np.exp(-1j * k * np.sqrt(1 + a * a)))
        assert abs(abs(p) / abs(pex) - 1) < 2e-3, f


def test_baffled_piston_directivity():
    """Far-field directivity of the baffled piston: 2 J1(ka sin t) / (ka sin t)."""
    from scipy.special import j1
    from speakersim.fem import axisym
    a, f = 0.0825, 3000.0
    m = axisym.piston_in_baffle(a, f)
    P = m.solve(f)
    th = np.radians([0, 15, 30, 45, 60, 75])
    p = np.abs(m.far_field(P, f, 50.0, th)[:, 0])
    x = 2 * np.pi * f / C0 * a * np.sin(th)
    D = np.where(x > 1e-9, 2 * j1(np.maximum(x, 1e-9)) / np.maximum(x, 1e-9), 1.0)
    rel = p / p[0]
    keep = np.abs(D) > 0.05                       # away from the nulls
    assert np.allclose(rel[keep], np.abs(D[keep]), atol=0.01)


def test_free_space_pulsating_sphere():
    """Free space (all Legendre orders): a pulsating sphere of radius a, unit surface velocity. Exact:
    Za = rho c S jka / (1 + jka) and p(r) = rho c (a / r) jka / (1 + jka) e^{-jk(r - a)}, the same in every
    direction."""
    import netgen.occ as occ
    from speakersim.fem import axisym
    a, R = 0.05, 0.2
    wp = occ.WorkPlane()
    wp.MoveTo(0, -a).ArcTo(0, a, occ.gp_Vec2d(1, 0), name="cone_front_0").LineTo(0, -a)
    cut = wp.Face()
    wp2 = occ.WorkPlane()
    wp2.MoveTo(0, -R).ArcTo(0, R, occ.gp_Vec2d(1, 0), name="outer").LineTo(0, -R, name="axis")
    air = wp2.Face() - cut
    for e in air.edges:
        if e.name == "cone_front_0":
            e.maxh = 0.005
    ng = occ.OCCGeometry(air, dim=2).GenerateMesh(maxh=0.012)
    mesh = axisym.from_netgen_2d(ng, R, baffle=False)
    m = axisym.AxiModel(mesh, [axisym.AxiSource(0, normal=True)], f_top=3000.0)
    S = 4 * np.pi * a * a
    assert m.areas["cone_front_0"] == pytest.approx(S, rel=1e-4)        # curved P2: the sphere's true area
    for f in (100.0, 1000.0, 3000.0):
        k = 2 * np.pi * f / C0
        P = m.solve(f)
        z = 1j * k * a / (1 + 1j * k * a)
        assert m.forces(P)[0, 0] / (RHO0 * C0 * S) == pytest.approx(z, rel=3e-3)
        p = m.far_field(P, f, 1.0, np.radians([0, 60, 120, 180]))[:, 0]
        assert np.allclose(np.abs(p), RHO0 * C0 * a * abs(z), rtol=3e-3)


def test_narrow_slit_limits():
    """The slit model: plain adiabatic air when wide, Poiseuille resistance + isothermal compression when narrow."""
    from speakersim.constants import ETA, GAMMA, P0
    from speakersim.fem.axisym import narrow_slit
    rho, kappa = narrow_slit(10000.0, 0.05)                 # 5 cm: boundary layers negligible
    assert abs(rho / RHO0 - 1) < 0.01 and abs(kappa / (GAMMA * P0) - 1) < 0.01
    f, d = 1.0, 1e-4                                        # 0.1 mm at 1 Hz
    rho, kappa = narrow_slit(f, d)
    w = 2 * np.pi * f
    assert (1j * w * rho).real == pytest.approx(3 * ETA / (d / 2) ** 2, rel=0.01)
    assert abs(kappa / P0 - 1) < 0.01


def test_narrow_annular_slit_is_a_lossy_line():
    """A closed annular gap (0.5 mm wide, radius 40 mm, 20 mm long) driven at its open end: the narrow-region FEM
    equals the closed lossy line Z = Z_c / (j tan(k L)) with the slit's rho, kappa (Z_c = sqrt(rho kappa),
    k = w sqrt(rho / kappa))."""
    import netgen.occ as occ
    from speakersim.fem import axisym
    r1, d, L = 0.04, 0.0005, 0.02
    wp = occ.WorkPlane()
    wp.MoveTo(r1, 0).LineTo(r1 + d, 0, name="cone_front_0").LineTo(r1 + d, L, name="wall")
    wp.LineTo(r1, L, name="wall").LineTo(r1, 0, name="wall")
    face = wp.Face()
    face.name = "gap"
    ng = occ.OCCGeometry(face, dim=2).GenerateMesh(maxh=d / 2)
    mesh = axisym.from_netgen_2d(ng, 1.0, baffle=False)
    m = axisym.AxiModel(mesh, [axisym.AxiSource(0)], narrow={"gap": d})
    S = np.pi * ((r1 + d) ** 2 - r1 ** 2)
    assert m.areas["cone_front_0"] == pytest.approx(S, rel=1e-9)
    for f in (50.0, 500.0, 3000.0):
        w = 2 * np.pi * f
        rho, kappa = axisym.narrow_slit(f, d)
        Zc, k = np.sqrt(rho * kappa), w * np.sqrt(rho / kappa)
        Zx = S * Zc / (1j * np.tan(k * L))
        Za = m.forces(m.solve(f))[0, 0]
        assert abs(Za - Zx) / abs(Zx) < 0.01, (f, Za, Zx)


def test_band_sweep_and_convergence_check():
    """A sweep meshes each octave for its own top frequency (coarse at the bottom) and stays exact; refining the
    mesh once more changes the far field by well under the 0.2 dB gate."""
    import netgen.occ as occ
    from speakersim.fem import axisym
    from speakersim.fem.analytic import radiation_impedance
    a, R = 0.05, 0.15
    wp = occ.WorkPlane()
    wp.MoveTo(0, 0).LineTo(a, 0, name="cone_front_0").LineTo(R, 0, name="baffle")
    wp.ArcTo(0, R, occ.gp_Vec2d(0, 1), name="outer").LineTo(0, 0, name="axis")
    d = axisym.AxiDesign(wp.Face(), R, True, [axisym.AxiSource(0)])
    freqs = np.geomspace(100, 8000, 13)
    sw = axisym.sweep(d, freqs, check=True)
    assert sw.ndofs[0] < sw.ndofs[-1] / 4
    k = 2 * np.pi * freqs / C0
    Zx = radiation_impedance(a, k)
    assert np.max(np.abs(sw.Za[:, 0, 0] - Zx) / np.abs(Zx)) < 5e-3
    assert sw.convergence_db < 0.2


def test_wall_losses_agree_with_the_slit_model_in_a_wide_gap():
    """A 3 mm annular gap (wide against the ~0.05 mm boundary layer) at its quarter-wave resonance: plain air with
    boundary-layer wall losses and the narrow-region slit model give the same (loss-limited) load, and both differ
    clearly from lossless air."""
    import netgen.occ as occ
    from speakersim.fem import axisym
    r1, d, L = 0.04, 0.003, 0.05

    def model(**kw):
        wp = occ.WorkPlane()
        wp.MoveTo(r1, 0).LineTo(r1 + d, 0, name="cone_front_0").LineTo(r1 + d, L, name="wall")
        wp.LineTo(r1, L, name="wall").LineTo(r1, 0, name="wall")
        face = wp.Face()
        face.name = "gap"
        ng = occ.OCCGeometry(face, dim=2).GenerateMesh(maxh=d / 3)
        return axisym.AxiModel(axisym.from_netgen_2d(ng, 1.0, baffle=False), [axisym.AxiSource(0)], **kw)
    walls, slit, bare = model(), model(narrow={"gap": d}), model(wall_losses=False)
    f0 = C0 / (4 * L)
    for f in (0.9 * f0, f0, 1.1 * f0):
        zw, zs, zb = (m.forces(m.solve(f))[0, 0] for m in (walls, slit, bare))
        assert abs(zw - zs) / abs(zs) < 0.03, (f, zw, zs)
    zs, zb = (m.forces(m.solve(f0))[0, 0] for m in (slit, bare))
    assert abs(zb - zs) / abs(zs) > 0.5            # at f0 the lossless line's load goes to ~0: losses set it


def _tube(rt=0.01, L=0.1, z=1.0):
    import netgen.occ as occ
    from speakersim.fem import axisym
    wp = occ.WorkPlane()
    wp.MoveTo(0, 0).LineTo(rt, 0, name="cone_front_0").LineTo(rt, L, name="wall").LineTo(0, L, name="absorber")
    wp.LineTo(0, 0, name="axis")
    face = wp.Face()
    face = face if face.mass > 0 else face.Reversed()
    des = axisym.AxiDesign(face, 1.0, False, [axisym.AxiSource(0)])
    des.wall_losses = False
    des.absorber_z = z
    return des


def test_plane_wave_tube_absorber():
    """A piston at the end of a tube: an endless tube (absorber = rho c) loads it with rho c S exactly and the far end
    reads rho c per unit velocity; a 2 rho c end gives the line's input impedance."""
    import math
    from speakersim.constants import C0, RHO0
    from speakersim.fem import axisym
    rt, L = 0.01, 0.1
    f = np.array([500.0, 3000.0, 9000.0])
    S = math.pi * rt ** 2
    sw = axisym.sweep(_tube(rt, L), f)
    assert np.allclose(sw.Za[:, 0, 0], RHO0 * C0 * S, rtol=4e-3)
    assert np.allclose(np.abs(sw.Pt[:, 0]), RHO0 * C0, rtol=4e-3)
    assert np.allclose(np.angle(sw.Pt[:, 0]), np.angle(np.exp(-1j * 2 * np.pi * f / C0 * L)), atol=0.01)
    s2 = axisym.sweep(_tube(rt, L, 2.0), f)
    t = np.tan(2 * np.pi * f / C0 * L)
    zin = RHO0 * C0 * (2 + 1j * t) / (1 + 2j * t)
    assert np.allclose(s2.Za[:2, 0, 0] / S, zin[:2], rtol=1e-3) and abs(s2.Za[2, 0, 0] / S / zin[2] - 1) < 0.01
