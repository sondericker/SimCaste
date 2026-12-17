"""Solver engines: exact outer boundary (DtN), PML assembly, BEM, the 1D box & line model, engine planning,
eigenmodes and the sweep strategy. Each is checked against an exact or analytic answer."""
import numpy as np
import pytest
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from speakersim.constants import C0, RHO0


# ------------------------------------------------------------------ helpers
def _ball(R=0.35, h=0.07, a=0.1):
    import netgen.occ as occ
    from speakersim.mesh.acoustic_mesh import from_netgen
    s = occ.Sphere(occ.Pnt(0, 0, 0), R); s.faces.name = "outer"
    c = occ.Sphere(occ.Pnt(0, 0, 0), a)
    air = s - c
    for f in air.faces:
        if abs(f.mass - 4 * np.pi * a * a) < 1e-3:
            f.name = "src"
    return from_netgen(occ.OCCGeometry(air).GenerateMesh(maxh=h), np.zeros(3), R)


def _fe(mesh):
    from skfem import MeshTet, ElementTetP2, FacetBasis
    m = MeshTet(mesh.points.T.copy(), mesh.tets.T.copy())
    el = ElementTetP2()
    fl = {tuple(r): k for k, r in enumerate(np.sort(m.facets.T, axis=1))}

    def fb(tag):
        return FacetBasis(m, el, facets=np.array([fl[tuple(r)] for r in np.sort(mesh.tris_with_tag(tag), axis=1)]))
    return m, el, fb


# ------------------------------------------------------------------ exact boundary
def test_real_spherical_harmonics_orthonormal_on_the_mesh():
    from speakersim.fem import exterior as ex
    mesh = _ball()
    _m, _el, fb = _fe(mesh)
    fbo = fb("outer")
    Y = ex.real_sph_harm(5, fbo.global_coordinates().value.reshape(3, -1).T, np.zeros(3))
    G = (Y * fbo.dx.reshape(-1)[:, None]).T @ Y / 0.35 ** 2
    assert np.abs(G - np.eye(len(G))).max() < 0.02


def test_woodbury_lowrank_solve_matches_dense():
    from speakersim.fem.exterior import AugLU, aug_operator
    rng = np.random.default_rng(1)
    n, r = 60, 7
    A0 = sp.random(n, n, 0.1, random_state=1, format="csc") + sp.eye(n) * 5.0
    A0 = (A0 + A0.T).astype(complex).tocsc()
    U = sp.csr_matrix(rng.standard_normal((n, r)) * (rng.random((n, r)) < 0.3))
    c = rng.standard_normal(r) + 1j * rng.standard_normal(r)
    b = rng.standard_normal(n) + 0j
    full = A0.toarray() + U.toarray() @ np.diag(c) @ U.toarray().T
    x = AugLU(spla.splu(A0), U, c).solve(b)
    assert np.allclose(full @ x, b, atol=1e-9)
    assert np.allclose(aug_operator(A0, U, c) @ x, b, atol=1e-9)


def test_exact_boundary_beats_absorbing_sphere_for_a_dipole():
    """Oscillating sphere (l = 1) in a tight air ball: the DtN boundary is far more accurate than Bayliss-Turkel."""
    from scipy.special import spherical_jn, spherical_yn
    from skfem import Basis, BilinearForm, LinearForm, asm
    from skfem.helpers import dot, grad
    from speakersim.fem import exterior as ex
    R, a = 0.35, 0.1
    mesh = _ball(R)
    m, el, fb = _fe(mesh)
    fbo, fbs = fb("outer"), fb("src")
    bb = Basis(m, el)
    K = asm(BilinearForm(lambda u, v, w: dot(grad(u), grad(v))), bb) / RHO0
    M = asm(BilinearForm(lambda u, v, w: u * v), bb) / (RHO0 * C0 ** 2)
    B = asm(BilinearForm(lambda u, v, w: u * v), fbo)
    h1 = lambda x, d=False: spherical_jn(1, x, d) - 1j * spherical_yn(1, x, d)   # noqa: E731
    f = 150.0
    w = 2 * np.pi * f; k = w / C0
    rhs = 1j * w * asm(LinearForm(lambda v, w_: v * w_.x[2] / np.linalg.norm(w_.x, axis=0)), fbs)
    lu = spla.splu((K - w ** 2 * M + B * ((1j * k + 1 / R) / RHO0)).tocsc())
    L = ex.dtn_order(f, R)
    sols = {"sphere": lu.solve(rhs), "dtn": ex.AugLU(lu, ex.dtn_basis(fbo, np.zeros(3), L), ex.dtn_coeffs(f, R, L)).solve(rhs)}
    exact = -1j * w * RHO0 / (k * h1(k * a, True)) * h1(k * R)
    x = fbo.global_coordinates().value
    cth = x[2] / np.linalg.norm(x, axis=0)
    err = {}
    for name, sol in sols.items():
        pv = fbo.interpolate(sol).value
        c1 = (pv * cth * fbo.dx).sum() / (cth ** 2 * fbo.dx).sum()
        err[name] = abs(c1 - exact) / abs(exact)
    assert err["dtn"] < 0.15 and err["sphere"] > 2 * err["dtn"]


def test_pml_elementwise_assembly_matches_skfem():
    from skfem import Basis, BilinearForm, asm
    from skfem.helpers import dot, grad
    from speakersim.fem.exterior import PMLShell
    mesh = _ball(h=0.09)
    m, el, _fb = _fe(mesh)
    tets = np.arange(len(mesh.tets))[::2]
    sh = PMLShell(m, el, tets, np.zeros(3), 0.2, 0.15)
    ref = asm(BilinearForm(lambda u, v, w: dot(grad(u), grad(v))), Basis(m, el, elements=tets))
    assert abs(sh._sum("all", np.ones(len(tets))) - ref).max() < 1e-10
    # far inside the physical region (no stretching) the shell matrix is plain air
    A = sh.matrix(200.0)
    assert np.isfinite(A.data).all()


# ------------------------------------------------------------------ BEM
def test_bem_pulsating_and_oscillating_sphere_including_irregular_frequency():
    import trimesh
    from scipy.special import spherical_jn, spherical_yn
    from speakersim.fem import bem as B
    a = 0.3
    ico = trimesh.creation.icosphere(subdivisions=3, radius=a)
    s = B.Surface(ico.vertices, ico.faces, -np.ones(len(ico.faces), int))
    h1 = lambda x, d=False: spherical_jn(1, x, d) - 1j * spherical_yn(1, x, d)   # noqa: E731
    ct = s.c[:, 2] / np.linalg.norm(s.c, axis=1)
    for f in (200.0, C0 * np.pi / (2 * np.pi * a)):          # the second is the interior resonance ka = pi
        k = 2 * np.pi * f / C0
        ps = B.solve_surface(s, f, np.c_[np.ones(s.N), ct])
        mono = RHO0 * C0 * (1j * k * a) / (1 + 1j * k * a)
        dip = -1j * 2 * np.pi * f * RHO0 / (k * h1(k * a, True)) * h1(k * a)
        c1 = (ps[:, 1] * ct * s.A).sum() / (ct ** 2 * s.A).sum()
        assert abs(ps[:, 0].mean() - mono) / abs(mono) < 0.04
        assert abs(c1 - dip) / abs(dip) < 0.05


def test_compressed_bem_matches_the_dense_solver(monkeypatch):
    """A cabinet without mirror planes: the H-matrix solver gives the dense one's surface pressure and far field, for
    two sources at once; solve_surface picks it above FAST_MIN elements and falls back to dense when it fails."""
    pytest.importorskip("numba")
    from speakersim.fem import bem as B
    from speakersim.fem import bem_fast as F
    disc = {"kind": "disc", "center": np.array([0.1, 0.27, 0.283]), "normal": np.array([0, 0, 1.0]), "radius": 0.06,
            "area": np.pi * 0.06 ** 2}
    s = B.box_surface([0, 0, 0], [0.224, 0.399, 0.283], 0.025, [disc])
    V = s.V.copy()
    V[:, 0] += 0.07 * V[:, 1] + 0.05 * V[:, 2]
    s = B.Surface(V, s.F, s.patch)
    assert not B.mirror_maps(s) and s.N < B.FAST_MIN
    vn = np.zeros((s.N, 2), complex)
    vn[s.patch == 0, 0] = 1.0
    vn[s.n[:, 1] > 0.9, 1] = 1.0
    f = 1500.0
    dense = B.solve_surface(s, f, vn)
    fast = F.solve_surface(s, f, vn)
    assert np.linalg.norm(fast - dense, axis=0) == pytest.approx(0, abs=1e-4 * np.linalg.norm(dense, axis=0).min())
    pts = np.array([[0.1, 0.2, 2.0], [1.5, 0.2, 1.0], [0.1, 0.2, -2.0]])
    a, b = (B.field(s, f, p, vn, pts) for p in (dense, fast))
    assert np.abs(20 * np.log10(np.abs(b / a))).max() < 0.005
    calls = []
    monkeypatch.setattr(B, "FAST_MIN", 100)
    monkeypatch.setattr(F, "solve_surface", lambda *_a: calls.append(1) or fast)
    assert B.solve_surface(s, f, vn) is fast and calls
    def fail(*_a):
        raise RuntimeError("no convergence")
    monkeypatch.setattr(F, "solve_surface", fail)
    assert np.allclose(B.solve_surface(s, f, vn), dense)


def test_overlapping_compressed_bem_solves():
    """Two solves at once from different threads (the GUI and a run) give the same answer as one."""
    pytest.importorskip("numba")
    from concurrent.futures import ThreadPoolExecutor
    from speakersim.fem import bem as B
    from speakersim.fem import bem_fast as F
    s = B.box_surface([0, 0, 0], [0.2, 0.3, 0.25], 0.035, [])
    vn = (s.n[:, 2] > 0.9).astype(complex)[:, None]
    one = F.solve_surface(s, 1000.0, vn)
    with ThreadPoolExecutor(3) as ex:
        for p in ex.map(lambda _i: F.solve_surface(s, 1000.0, vn), range(6)):
            assert np.allclose(p, one, atol=1e-5 * np.abs(one).max())


def test_bem_element_cap_follows_the_memory(monkeypatch):
    """The cap grows with the RAM, stays within its share of it, and sets the highest BEM frequency."""
    from speakersim.fem import bem as B
    gb = 2.0 ** 30
    caps = [B.max_elements(r * gb) for r in (4, 8, 16, 32, 64)]
    assert caps == sorted(caps) and caps[0] >= B.MIN_CAP and caps[-1] == B.MAX_CAP
    assert 45_000 < caps[2] < 60_000
    for r, n in zip((8, 16, 32), caps[1:4]):
        assert B.box_bytes(n) <= B.RAM_SHARE * r * gb * 1.001
    assert B.max_elements(0) == B.NO_RAM_CAP
    lo, hi = [0, 0, 0], [0.224, 0.399, 0.283]
    assert B.max_freq(lo, hi, 40_000) == pytest.approx(2 * B.max_freq(lo, hi, 10_000))
    monkeypatch.setenv("SIMCASTE_BEM_MAX", "5000")
    assert B.max_elements() == 5000


def test_bem_box_surface_patches_carry_exact_area():
    from speakersim.fem import bem as B
    patches = [{"kind": "disc", "center": [0.2, 0.2, 0.3], "normal": [0, 0, 1], "radius": 0.1, "area": np.pi * 0.01},
               {"kind": "rect", "center": [0.2, 0.05, 0.3], "normal": [0, 0, 1], "half": (0.15, 0.02),
                "axes": (0, 1), "area": 0.3 * 0.04}]
    s = B.box_surface([0, 0, 0], [0.4, 0.5, 0.3], 0.03, patches)
    out = np.sum(s.n * (s.c - np.array([0.2, 0.25, 0.15])), axis=1) > 0
    assert out.all()                                      # normals point out of the box
    for k, pt in enumerate(patches):
        assert abs(s.A[s.patch == k].sum() * s.scale[k] - pt["area"]) < 1e-12
    assert abs(s.A.sum() - 2 * (0.4 * 0.5 + 0.5 * 0.3 + 0.4 * 0.3)) < 1e-9


# ------------------------------------------------------------------ 1D box & line model
def _example(name):
    from pathlib import Path
    from speakersim.project.io import ProjectDocument
    root = Path(__file__).resolve().parents[2] / "app" / "speakersim_app" / "examples"
    return ProjectDocument.open(root / name / f"{name}.ssim")


def test_box_model_sealed_is_an_air_spring_and_ported_tunes_right():
    from speakersim.geometry import wizard
    from speakersim.lumped.boxmodel import BoxNetwork
    from speakersim.project import pipeline
    doc = _example("sealed_10")
    p = doc.project
    p.sweep.boundary_losses = False
    p.sweep.damping = {"walls": "rigid"}          # the ideal air spring (cabinet losses act like leakage)
    pl, _ = pipeline.resolve_drivers(p)
    net = BoxNetwork(p, pl)
    V = wizard.describe(p.enclosure.params)["net_volume"]
    Sd = np.pi * pl[0].radius ** 2
    f = 20.0
    Za = net.solve(f)["Za"][0, 0]
    spring = Sd ** 2 / (1j * 2 * np.pi * f * V / (RHO0 * C0 ** 2))
    assert abs(Za.imag / spring.imag - 1) < 0.02            # (plus the small near-field mass)
    for ex in ("ported_12", "slot_15", "bandpass_12"):
        d = _example(ex)
        pl, _ = pipeline.resolve_drivers(d.project)
        net = BoxNetwork(d.project, pl)
        fs = np.geomspace(15, 150, 500)
        Q = np.abs([net.solve(x)["Q"][0, 0] for x in fs])
        fb = wizard.describe(d.project.enclosure.params)["fb"]
        assert abs(fs[np.argmax(Q)] / fb - 1) < 0.05, ex


def test_box_model_probe_rows_follow_the_fem_layout():
    from speakersim.lumped.boxmodel import BoxNetwork
    from speakersim.project import pipeline
    doc = _example("tl_10")
    p = doc.project
    pl, _ = pipeline.resolve_drivers(p)
    net = BoxNetwork(p, pl)
    assert net.exposed == [True] and net.openings and 300 < net.valid_fmax() < 2000
    meta = [{"kind": "point", "valid": True, "rows": [0, 1], "center": net.X[3].tolist()},
            {"kind": "disc", "valid": True, "rows": [1, 3], "center": net.X[5].tolist(), "normal": [0, 0, 1],
             "area": 0.003}]
    sol = net.solve(200.0)
    G = net.probe_rows(meta, sol, 200.0, 3)
    assert G.shape == (3, 1) and np.isfinite(G).all() and abs(G[0, 0] - sol["P"][3, 0]) < 1e-9 * abs(G[0, 0]) + 1e-12


# ------------------------------------------------------------------ planning
def test_engine_plan_rules():
    from speakersim.project import engines
    p = _example("bandpass_12").project
    p.sweep.fem_fmax, p.sweep.f_max = 250.0, 5000.0
    p.sweep.engines = {"preset": "fast"}
    pl = engines.plan(p)
    assert not pl["bem"]["on"]
    p.sweep.engines = {"preset": "detail"}
    assert engines.plan(p)["bem"]["on"] and engines.plan(p)["line"]["on"]
    p.sweep.engines = {"preset": "fast"}
    s = _example("sealed_10").project
    s.sweep.fem_fmax, s.sweep.f_max = 250.0, 5000.0
    assert not engines.plan(s)["line"]["on"]                       # Fast: no 1D model for an exposed driver
    s.sweep.engines = {"preset": "lines"}
    assert engines.plan(s)["line"]["on"]
    assert pl["line"]["forced"] and pl["line"]["on"] and pl["line"]["fmax"] == 5000.0
    assert pl["bem"]["available"] and pl["bem"]["cap"] > 500 and engines.exterior(p) == "dtn"
    q = _example("paraflex_sub").project                   # imported CAD
    pq = engines.plan(q)
    assert not pq["line"]["available"] and not pq["bem"]["available"] and "wizard" in pq["line"]["reason"]
    q.sweep.exterior = "sphere"
    assert engines.exterior(q) == "sphere"


def test_estimate_model_scales_sensibly():
    from speakersim.project import estimate as est
    assert est.t_factor(60000) > 3.5 * est.t_factor(30000)
    assert est.fem_seconds(30000, 20, groups=2) < est.fem_seconds(30000, 20, groups=6)
    assert est.n_groups(20, 250) == 3 and est.n_groups(100, 200) == 1
    assert est.bem_seconds([2000], 1.0) > est.bem_seconds([500], 1.0)


def test_sweep_groups_span_one_and_a_half_octaves():
    from speakersim.fem.simulation import CLUSTER_OCTAVES, frequency_clusters
    f = np.geomspace(20, 500, 40)
    cl = frequency_clusters(f)
    assert all(np.log2(c[-1] / c[0]) <= CLUSTER_OCTAVES + 1e-9 for c in cl) and len(cl) == 4


# ------------------------------------------------------------------ eigenmodes (end to end)
@pytest.mark.slow
def test_eigenmodes_of_a_sealed_box_match_the_rigid_box_resonances():
    from speakersim.fem.modes import ModeSet
    from speakersim.project import pipeline
    doc = _example("sealed_10")
    p = doc.project
    p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave, p.sweep.fem_fmax = 40.0, 700.0, 2, 0
    p.sweep.engines = {"preset": "fast", "modes": {"on": True, "fmax": 700.0, "count": 4}}
    # the rigid-box formula is for an empty box: a flat cone (with "auto", a 3D range this high brings in the real
    # 10" cone and frame, whose volume in an 18 cm deep box lowers the height mode by 8 %)
    p.mesh.cone_model = "flat"
    rec = pipeline.run(doc, name="modes")
    ms = ModeSet.load(doc.results_dir(rec.id) / "modes.npz")
    w, h, d = p.enclosure.params["inner"]
    assert len(ms.freqs) >= 2
    assert abs(ms.freqs[0] / (C0 / (2 * h)) - 1) < 0.02 and "height" in ms.where[0]
    assert abs(ms.freqs[1] / (C0 / (2 * w)) - 1) < 0.02 and "width" in ms.where[1]


@pytest.mark.slow
def test_engines_extend_a_run_above_the_3d_range():
    """A hybrid run with the 1D model and BEM on produces finite results and stays close to a full-3D reference."""
    from speakersim.drivers import DriverLibrary
    from speakersim.project import pipeline
    lib = DriverLibrary()

    def run(cut, line, bem):
        doc = _example("ported_12")
        p = doc.project
        p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave, p.sweep.fem_fmax = 40.0, 500.0, 4, cut
        p.sweep.engines = {"preset": "detail" if bem else ("lines" if line else "fast"),
                           "bem": {"fmax": 600.0}, "modes": {"on": False}}
        rec = pipeline.run(doc, name="x", lib=lib)
        return pipeline.evaluate_run(doc, rec.id, lib), rec.timings
    ref, _ = run(0, False, False)
    hyb, tm = run(250, True, True)
    assert tm["engines"] == ["fem", "line", "bem", "piston"]
    f = np.intersect1d(ref["freqs"], hyb["freqs"])     # extra points around sharp resonances differ per run
    a, b = np.isin(ref["freqs"], f), np.isin(hyb["freqs"], f)
    d = 20 * np.log10(np.abs(hyb["on_axis"][b]) / np.abs(ref["on_axis"][a]))
    assert np.isfinite(d).all() and np.mean(np.abs(d[(f > 260) & (f < 450)])) < 1.5
