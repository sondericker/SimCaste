"""A3 "BEM at scale" prototypes for decision D6 (not used by the product).

hmat.py          option B: SimCaste's own collocation Burton-Miller BEM with an ACA H-matrix + GMRES (Numba)
bempp_option.py  option A: the same problem with bempp-cl (Galerkin P1 / DP0, Burton-Miller)
bem_sym.py       option C: fem/bem.py split exactly by mirror symmetry (copied from branch a1-symmetry)

Run tools/bem_prototype.py; results and the memo are in docs/benchmarks/.
"""
