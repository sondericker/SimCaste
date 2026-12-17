"""Time stepping of the large-signal model (post/large_signal.py): drivers with position-dependent Bl, Kms, Le, L2,
R2, a two-node thermal model, all coupled through the fitted acoustic load (lumped/loadfit.py). Compiled with numba
(nogil, so several frequencies run in parallel threads); plain Python when numba is missing (slow but correct).

Per cone k (x position, u velocity, i coil current, i2 current in the L2 branch):
    d/dt [Le(x) i]  = v - Re(T) i - Bl(x) u - R2(x) (i - i2)          coil (flux form: the reluctance force below
    d/dt [L2(x) i2] = R2(x) (i - i2)                                    then conserves energy)
    dx/dt           = u
    sum_l M_kl du_l/dt = Bl(x) i - Kms(x) x - Rms u + i^2/2 dLe/dx + i2^2/2 dL2/dx - Kq |u| u - F_load,k
    F_load,k = sum_l (K_kl x_l + D_kl u_l) + sum_p c_p Re( sum_l R_p,kl xi_p,l ),   xi_p,l' = p xi_p,l + u_l
M = the diaphragms' masses (diagonal) + the load's mass term E. Kq: a quadratic loss (a port plug's jet loss,
plan B2). Passive cones (radiators, port plugs): no coil (i = i2 = 0).

Trapezoidal rule for every equation (A-stable; for a steady sine the linear part is exact at a frequency warped by
tan(pi f / fs) / (pi f / fs), so a step 64x shorter than the period keeps that below 0.03 %), Newton iterations on
the nonlinear terms each step. A load pole far above the step rate (|p| h > 2) is stepped by backward Euler
instead (no ringing at half the sampling rate). A coil with no inductance (Le = 0) is solved algebraically.
Heating is stepped after each step (backward Euler, stable for any time constants):
    Ctv dTv/dt = P - (Tv - Tm) / Rtv',   Ctm dTm/dt = (Tv - Tm) / Rtv' - Tm / Rtm,   Re(T) = Re (1 + alpha Tv)
with P = Re(T) i^2 + R2 (i - i2)^2 and Rtv' = Rtv / (1 + cooling |u|) (forced convection by the moving coil);
temperatures are rises above ambient."""
from __future__ import annotations

import numpy as np

NCURVE = 5          # Bl, Kms, Le, L2, R2
_COMPILED = None


def _curve(coef, nco, lo, hi, floor, x):
    """(y, dy/dx, d2y/dx2) of one curve: polynomial inside [lo, hi], end tangent outside, floored."""
    xc = x
    out = False
    if xc < lo:
        xc = lo
        out = True
    elif xc > hi:
        xc = hi
        out = True
    y = 0.0
    d = 0.0
    d2 = 0.0
    for j in range(nco - 1, -1, -1):
        d2 = d2 * xc + 2.0 * d
        d = d * xc + y
        y = y * xc + coef[j]
    if out:
        y = y + d * (x - xc)
        d2 = 0.0
    if y < floor:
        return floor, 0.0, 0.0
    return y, d, d2


def step_chunk(nc, act, alg, br, hyb, coef, nco, lo, hi, floor, Re0, Rms, Kq, M, Kmat, Dmat,
               Ap, B0, B1, Rres, cp, Zeff, th, Rtv, Ctv, Rtm, Ctm, alpha, cool, h, V, state, xi,
               out_x, out_u, out_i, out_f, out_T, out_v):
    """Advance len(V) steps. V (nsteps, nc): coil voltage at each new step. state (10, nc): x, u, i, i2, Tv, Tm,
    v (previous voltage), f_n (mechanical force), g_n (coil equation right side), r_n (L2 branch right side).
    xi (m, nc) complex: the load's pole states. Outputs per step (nsteps, nc). Returns Newton failures."""
    N = 4 * nc
    m = Ap.shape[0]
    fails = 0
    J = np.zeros((N, N))
    r = np.zeros(N)
    y = np.zeros(N)
    xih = np.zeros((m, nc), dtype=np.complex128)
    Fh = np.zeros(nc)
    lam_n = np.zeros(nc)
    mu_n = np.zeros(nc)
    Mu_n = np.zeros(nc)
    for n in range(V.shape[0]):
        # quantities at the old step
        for k in range(nc):
            x = state[0, k]
            i = state[2, k]
            i2 = state[3, k]
            le = _curve(coef[k, 2], nco[k, 2], lo[k, 2], hi[k, 2], floor[k, 2], x)[0]
            l2 = _curve(coef[k, 3], nco[k, 3], lo[k, 3], hi[k, 3], floor[k, 3], x)[0]
            lam_n[k] = le * i
            mu_n[k] = l2 * i2
            s = 0.0
            for l in range(nc):
                s += M[k, l] * state[1, l]
            Mu_n[k] = s
        # load history: pole states advanced by the old velocities
        for p in range(m):
            for l in range(nc):
                xih[p, l] = Ap[p] * xi[p, l] + B0[p] * state[1, l]
        for k in range(nc):
            s = 0.0
            for p in range(m):
                acc = 0.0 + 0.0j
                for l in range(nc):
                    acc += Rres[p, k, l] * xih[p, l]
                s += cp[p] * acc.real
            Fh[k] = s
        # Newton on y = [i, i2, x, u] at the new step, from the old values
        for k in range(nc):
            y[k] = state[2, k]
            y[nc + k] = state[3, k]
            y[2 * nc + k] = state[0, k] + h * state[1, k]
            y[3 * nc + k] = state[1, k]
        ok = False
        for it in range(16):
            for a in range(N):
                r[a] = 0.0
                for b in range(N):
                    J[a, b] = 0.0
            for k in range(nc):
                ii = y[k]
                i2 = y[nc + k]
                x = y[2 * nc + k]
                u = y[3 * nc + k]
                bl, dbl, d2bl = _curve(coef[k, 0], nco[k, 0], lo[k, 0], hi[k, 0], floor[k, 0], x)
                km, dkm, d2km = _curve(coef[k, 1], nco[k, 1], lo[k, 1], hi[k, 1], floor[k, 1], x)
                le, dle, d2le = _curve(coef[k, 2], nco[k, 2], lo[k, 2], hi[k, 2], floor[k, 2], x)
                l2, dl2, d2l2 = _curve(coef[k, 3], nco[k, 3], lo[k, 3], hi[k, 3], floor[k, 3], x)
                r2, dr2, d2r2 = _curve(coef[k, 4], nco[k, 4], lo[k, 4], hi[k, 4], floor[k, 4], x)
                if br[k] == 0:
                    r2 = 0.0
                    dr2 = 0.0
                re = Re0[k] * (1.0 + alpha[k] * state[4, k])
                if act[k] == 1:
                    g = V[n, k] - re * ii - bl * u - r2 * (ii - i2)
                    if alg[k] == 1:                     # no inductance: Ohm's law each step
                        r[k] = -g
                        J[k, k] = re + r2
                        J[k, nc + k] = -r2
                        J[k, 2 * nc + k] = dbl * u + dr2 * (ii - i2)
                        J[k, 3 * nc + k] = bl
                    else:
                        r[k] = le * ii - lam_n[k] - 0.5 * h * (g + state[8, k])
                        J[k, k] = le + 0.5 * h * (re + r2)
                        J[k, nc + k] = -0.5 * h * r2
                        J[k, 2 * nc + k] = dle * ii + 0.5 * h * (dbl * u + dr2 * (ii - i2))
                        J[k, 3 * nc + k] = 0.5 * h * bl
                    if br[k] == 1:
                        rr = r2 * (ii - i2)
                        r[nc + k] = l2 * i2 - mu_n[k] - 0.5 * h * (rr + state[9, k])
                        J[nc + k, nc + k] = l2 + 0.5 * h * r2
                        J[nc + k, k] = -0.5 * h * r2
                        J[nc + k, 2 * nc + k] = dl2 * i2 - 0.5 * h * dr2 * (ii - i2)
                    else:
                        r[nc + k] = i2
                        J[nc + k, nc + k] = 1.0
                else:
                    r[k] = ii
                    J[k, k] = 1.0
                    r[nc + k] = i2
                    J[nc + k, nc + k] = 1.0
                # position
                r[2 * nc + k] = x - state[0, k] - 0.5 * h * (u + state[1, k])
                J[2 * nc + k, 2 * nc + k] = 1.0
                J[2 * nc + k, 3 * nc + k] = -0.5 * h
                if hyb[k] == 1:
                    # a port plug in hybrid form: the slot carries the force on the plug, the load's output for
                    # this row is the plug's speed v; massless, so the force is the jet loss alone: f + Kq |v| v = 0
                    vv = Fh[k]
                    for l in range(nc):
                        vv += Kmat[k, l] * y[2 * nc + l] + (Dmat[k, l] + Zeff[k, l]) * y[3 * nc + l]
                    g2 = 2.0 * Kq[k] * abs(vv)
                    r[3 * nc + k] = u + Kq[k] * abs(vv) * vv
                    for l in range(nc):
                        J[3 * nc + k, 3 * nc + l] = g2 * (Dmat[k, l] + Zeff[k, l])
                        J[3 * nc + k, 2 * nc + l] = g2 * Kmat[k, l]
                    J[3 * nc + k, 3 * nc + k] += 1.0
                    continue
                # momentum
                f = bl * ii - km * x - Rms[k] * u + 0.5 * ii * ii * dle + 0.5 * i2 * i2 * dl2 - Kq[k] * abs(u) * u
                f -= Fh[k]
                dfx = dbl * ii - (dkm * x + km) + 0.5 * ii * ii * d2le + 0.5 * i2 * i2 * d2l2
                mu = 0.0
                for l in range(nc):
                    f -= Kmat[k, l] * y[2 * nc + l] + (Dmat[k, l] + Zeff[k, l]) * y[3 * nc + l]
                    mu += M[k, l] * y[3 * nc + l]
                    J[3 * nc + k, 3 * nc + l] = M[k, l] + 0.5 * h * (Dmat[k, l] + Zeff[k, l])
                    J[3 * nc + k, 2 * nc + l] = 0.5 * h * Kmat[k, l]
                r[3 * nc + k] = mu - Mu_n[k] - 0.5 * h * (f + state[7, k])
                J[3 * nc + k, 3 * nc + k] += 0.5 * h * (Rms[k] + 2.0 * Kq[k] * abs(u))
                J[3 * nc + k, 2 * nc + k] += -0.5 * h * dfx
                J[3 * nc + k, k] = -0.5 * h * (bl + ii * dle)
                J[3 * nc + k, nc + k] = -0.5 * h * (i2 * dl2)
            dy = np.linalg.solve(J, r)
            big = 0.0
            for a in range(N):
                y[a] -= dy[a]
                ref = 1e-4 if a < 2 * nc else (1e-7 if a < 3 * nc else 1e-6)
                e = abs(dy[a]) / (abs(y[a]) + ref)
                if e > big:
                    big = e
            if big < 1e-11:
                ok = True
                break
        if not ok:
            fails += 1
        # accept: pole states, then the old-step quantities for the next step, heating
        for p in range(m):
            for l in range(nc):
                xi[p, l] = xih[p, l] + B1[p] * y[3 * nc + l]
        for k in range(nc):
            ii = y[k]
            i2 = y[nc + k]
            x = y[2 * nc + k]
            u = y[3 * nc + k]
            bl = _curve(coef[k, 0], nco[k, 0], lo[k, 0], hi[k, 0], floor[k, 0], x)[0]
            km = _curve(coef[k, 1], nco[k, 1], lo[k, 1], hi[k, 1], floor[k, 1], x)[0]
            dle = _curve(coef[k, 2], nco[k, 2], lo[k, 2], hi[k, 2], floor[k, 2], x)[1]
            dl2 = _curve(coef[k, 3], nco[k, 3], lo[k, 3], hi[k, 3], floor[k, 3], x)[1]
            r2 = _curve(coef[k, 4], nco[k, 4], lo[k, 4], hi[k, 4], floor[k, 4], x)[0] if br[k] == 1 else 0.0
            re = Re0[k] * (1.0 + alpha[k] * state[4, k])
            fl = 0.0
            for l in range(nc):
                fl += Kmat[k, l] * y[2 * nc + l] + Dmat[k, l] * y[3 * nc + l]
            for p in range(m):
                acc = 0.0 + 0.0j
                for l in range(nc):
                    acc += Rres[p, k, l] * xi[p, l]
                fl += cp[p] * acc.real
            f = bl * ii - km * x - Rms[k] * u + 0.5 * ii * ii * dle + 0.5 * i2 * i2 * dl2 - Kq[k] * abs(u) * u - fl
            state[7, k] = f
            if act[k] == 1:
                state[8, k] = V[n, k] - re * ii - bl * u - r2 * (ii - i2)
                state[9, k] = r2 * (ii - i2)
            state[0, k] = x
            state[1, k] = u
            state[2, k] = ii
            state[3, k] = i2
            state[6, k] = V[n, k]
            if th[k] == 1:
                P = re * ii * ii + r2 * (ii - i2) * (ii - i2)
                # backward Euler on the two-node network (stable for any time constants)
                gv = 1.0 / (Rtv[k] / (1.0 + cool[k] * abs(u)))
                gm = 1.0 / Rtm[k]
                a11 = Ctv[k] / h + gv
                a12 = -gv
                a21 = -gv
                a22 = Ctm[k] / h + gv + gm
                b1 = Ctv[k] / h * state[4, k] + P
                b2 = Ctm[k] / h * state[5, k]
                det = a11 * a22 - a12 * a21
                state[4, k] = (b1 * a22 - a12 * b2) / det
                state[5, k] = (a11 * b2 - a21 * b1) / det
            out_x[n, k] = x
            out_u[n, k] = u
            out_i[n, k] = ii
            out_f[n, k] = fl
            out_T[n, k] = state[4, k]
            out_v[n, k] = V[n, k]
    return fails


def is_compiled() -> bool:
    return _COMPILED is not None


def compiled():
    """step_chunk compiled by numba (nogil), or the plain Python function when numba is missing."""
    global _COMPILED, _curve
    if _COMPILED is not None:
        return _COMPILED
    try:
        import numba
        cur = numba.njit(nogil=True, cache=False, inline="always")(_curve)
        g = dict(step_chunk.__globals__)
        g["_curve"] = cur
        import types
        fn = types.FunctionType(step_chunk.__code__, g, "step_chunk")
        _COMPILED = numba.njit(nogil=True, cache=False)(fn)
    except Exception:  # noqa: BLE001 - numba missing or failing: the slow path still gives the right answer
        _COMPILED = step_chunk
    return _COMPILED
