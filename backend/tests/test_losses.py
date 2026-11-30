"""Viscothermal boundary-layer losses: FEM duct vs Kirchhoff's classical attenuation.

A closed-closed rectangular duct is driven by a unit normal velocity on one end;
its input impedance is Z = -j Z0 cot(kc L) with the lossy wavenumber
kc = k + (1 - j) alpha (attenuation and dispersion are equal in the thin-layer
limit). The resonance peak height is set entirely by the losses, so it is a
sharp test of their magnitude.
"""
import numpy as np
import pytest

from speakersim.constants import C0, ETA, GAMMA, PRANDTL, RHO0


def _duct_mesh(L, a, h):
    import netgen.occ as occ
    from speakersim.mesh.acoustic_mesh import from_netgen
    box = occ.Box(occ.Pnt(0, 0, 0), occ.Pnt(L, a, a))
    for f in box.faces:
        c = f.center
        f.name = "inlet" if abs(c.x) < 1e-9 else "wall"
    ng = occ.OCCGeometry(box).GenerateMesh(maxh=h)
    return from_netgen(ng, [L / 2, a / 2, a / 2], L)


def _impedance(mesh, freqs, losses):
    from skfem import Basis, ElementTetP2, FacetBasis, MeshTet
    from speakersim.fem.solver import _asm_load, _asm_mass, _asm_stiff, _asm_tangential_stiff, boundary_layer_terms
    m = MeshTet(mesh.points.T.copy(), mesh.tets.T.copy())
    e = ElementTetP2()
    b = Basis(m, e)
    K, M = _asm_stiff(b), _asm_mass(b)
    lookup = {tuple(r): i for i, r in enumerate(np.sort(m.facets.T, axis=1))}

    def facets(tag):
        return np.array([lookup[tuple(r)] for r in np.sort(mesh.tris_with_tag(tag), axis=1)])
    fb_in = FacetBasis(m, e, facets=facets("inlet"))
    fb_w = FacetBasis(m, e, facets=facets("wall"))
    load = _asm_load(fb_in)
    S_T, M_w = _asm_tangential_stiff(fb_w), _asm_mass(fb_w)
    area = load.sum()
    out = []
    import scipy.sparse.linalg as spla
    for f in freqs:
        w = 2 * np.pi * f
        A = K / RHO0 - M * w ** 2 / (RHO0 * C0 ** 2)
        if losses:
            A = A + boundary_layer_terms(S_T, M_w, w)
        # unit inward normal velocity on the inlet: (1/rho) dp/dn = -j w v_n  ->  rhs = j w <1, q>
        p = spla.spsolve(A.tocsc(), 1j * w * load)
        out.append((load @ p) / area)  # mean pressure per unit velocity = specific impedance
    return np.array(out)


@pytest.mark.slow
def test_duct_losses_match_kirchhoff():
    L, a = 0.5, 0.02
    mesh = _duct_mesh(L, a, 0.008)
    f1 = C0 / (2 * L)  # first closed-closed resonance
    freqs = np.linspace(f1 * 0.985, f1 * 1.015, 31)
    Z = np.abs(_impedance(mesh, freqs, losses=True))
    w = 2 * np.pi * freqs
    alpha = (4 * a) / (2 * a * a * C0) * np.sqrt(w * ETA / RHO0 / 2) * (1 + (GAMMA - 1) / np.sqrt(PRANDTL))
    kc = w / C0 + (1 - 1j) * alpha
    Zref = np.abs(-1j * RHO0 * C0 / np.tan(kc * L))
    # peak height (mesh dispersion shifts the peak slightly, so compare maxima)
    assert Z.max() == pytest.approx(Zref.max(), rel=0.05)  # measured: within 1.8 %
    # and without losses the FEM peak is far higher (losses really dissipate)
    Z0 = np.abs(_impedance(mesh, freqs, losses=False))
    assert Z0.max() > 3 * Z.max()
