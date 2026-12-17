"""Minimal frozen-app test of bempp-cl: Burton-Miller pulsating sphere (642 P1 dofs), compare with the analytic."""
import sys, time, numpy as np
t0 = time.time()
import bempp_cl.api as bempp
from bempp_cl.api.operators.boundary import helmholtz, sparse
print("bempp", bempp.__version__, "device interface:", bempp.DEFAULT_DEVICE_INTERFACE, flush=True)
g = bempp.shapes.regular_sphere(3) if hasattr(bempp, "shapes") and hasattr(bempp.shapes, "regular_sphere") else None
if g is None:
    raise SystemExit("no shapes module")
k = 1.0
P1, DP0 = bempp.function_space(g, "P", 1), bempp.function_space(g, "DP", 0)
eta = 1j / k
lhs = 0.5 * sparse.identity(P1, P1, P1) - helmholtz.double_layer(P1, P1, P1, k) + eta * helmholtz.hypersingular(P1, P1, P1, k)
rhs = -(helmholtz.single_layer(DP0, P1, P1, k) + eta * (0.5 * sparse.identity(DP0, P1, P1) + helmholtz.adjoint_double_layer(DP0, P1, P1, k)))
q = np.ones(DP0.global_dof_count, complex)
L = np.asarray(lhs.weak_form().A); R = np.asarray(rhs.weak_form().A)
p = np.linalg.solve(L, R @ q)
# exterior pulsating sphere, radius 1, dp/dn = 1: p = h0(ka)/(k h0'(ka)) with h0 = e^{ix}/(ix)
h0 = lambda x: np.exp(1j * x) / (1j * x)
dh0 = lambda x: np.exp(1j * x) * (1j * x - 1) / (1j * x * x)
ex = h0(k) / (k * dh0(k))
err = abs(p.mean() - ex) / abs(ex)
print("mean surface p %.5f%+.5fj exact %.5f%+.5fj rel err %.4f; %.0f s" % (p.mean().real, p.mean().imag, ex.real, ex.imag, err, time.time() - t0))
sys.exit(0 if err < 0.02 else 1)
