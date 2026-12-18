"""The acoustic load on the cones as a compact state-space model (improvement plan C1-a).

A run stores the air load on every cone, Za(f): an n x n matrix (force on cone i per unit velocity of cone j, the
others held still), from the 3D solve, the 1D network or both. The large-signal model (post/large_signal.py) steps
the drivers through time, so it needs that load as a set of ordinary differential equations. Vector fitting
(Gustavsen & Semlyen 1999, with the "relaxed" pole relocation of Gustavsen 2006) turns the sampled matrix into

    Za(s) ~ K / s + D + s E + sum_k R_k / (s - p_k)          s = j w

    K   stiffness (N/m): a sealed box's air spring, the 1/s rise below the first resonance
    D   resistance (N s/m)
    E   mass (kg): the air carried with the cones at high frequency (radiation mass, port air seen through the box)
    p_k common poles (stable: Re p < 0), shared by every matrix entry, in conjugate pairs or real
    R_k residue matrices (symmetric: the load is reciprocal)

The poles are found from the data (no shape is assumed), so any enclosure works: sealed and vented boxes, lines,
para-flex networks, coupled drivers.

Asymptotes: the model has to be right a little outside the swept band too (the drive's low-frequency content, the
cone's DC offset). Below the lowest swept frequency the data is continued six octaves down with K / s + D + s E
fitted to the lowest points (K only when the load is a spring there: a sealed box); far above the top (4x-64x) with
D + s E from the highest points, lightly weighted (closer samples would fight the modes a 3D load has near the top
of its band).

Passivity by construction: a model that is "active" somewhere (Re Za < 0, it would create energy) can make a time
simulation run away. So the final fit uses terms that are each passive (positive real), so their sum is too:
    real pole -g:                G / (s + g),                                G >= 0
    pair -a +- j b:              (c1 s + c0) / (s^2 + 2 a s + a^2 + b^2),    c0 >= 0 and 2 a c1 - c0 >= 0
    D, E, K >= 0
(matrices: positive semi-definite). With u = c0 and v = 2 a c1 - c0 as the unknowns the conditions are plain
non-negativity, so the fit is a non-negative least-squares problem for one cone (exact, scipy's NNLS) and a
least-squares problem over the positive semi-definite cone for several (ADMM with residual balancing, Boyd et al.
2011). Its poles: the ones vector fitting found, near variants of each resonance (damping x0.5 / x2, frequency
+-2 %), and a fixed grid of damped poles 1.5 per octave from 8x below to 16x above the band; terms the fit does not
use are dropped.

Order: the free (unconstrained) fit's pole pairs are added until the passive fit's worst error over the band is
below the target (0.5 % of the entry's size by default, i.e. 0.04 dB / 0.3 degrees), up to MAX_POLES. Where |Za|
passes close to zero (between a line's resonances) its relative error can be larger; total_error() measures the
error against the cone's whole mechanical impedance, which is what moves the response."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

MAX_POLES = 80          # poles, a conjugate pair counts two
VERSION = 2             # cached fits (the run folder's loadfit.json) made by an older fit_best are redone
TARGET = 0.005          # worst relative error over the band
TWO_PI = 2.0 * np.pi


@dataclass
class LoadModel:
    poles: np.ndarray                  # (m,) complex: real poles, and one pole per conjugate pair with Im > 0
    residues: np.ndarray               # (m, n, n) complex
    D: np.ndarray                      # (n, n)
    E: np.ndarray                      # (n, n)
    K: np.ndarray                      # (n, n)
    fmin: float = 0.0
    fmax: float = 0.0
    rms_err: float = 0.0               # relative error over the band (fraction)
    max_err: float = 0.0
    passive: bool = True
    min_eig: float = 0.0               # least eigenvalue of Re Za over the check grid (N s/m)
    notes: list = field(default_factory=list)
    hybrid: int = 0                    # the last `hybrid` rows are port plugs in hybrid form (post/ls_ports.py):
                                       # input the force on the plug, output its speed

    @property
    def n(self) -> int:
        return self.D.shape[0]

    @property
    def order(self) -> int:
        """Number of poles (a conjugate pair counts two)."""
        return int(sum(1 if abs(p.imag) == 0 else 2 for p in self.poles))

    def __call__(self, f) -> np.ndarray:
        """Za at frequencies f (Hz): (nf, n, n)."""
        s = TWO_PI * 1j * np.atleast_1d(np.asarray(f, float))
        return _eval(s, self.poles, self.residues, self.D, self.E, self.K)

    def max_db_error(self, f, Z) -> tuple[float, float]:
        """Worst |level| (dB) and phase (degrees) difference to Z over the given points, entries weighted as in the
        fit (off-diagonal entries relative to their diagonal neighbors)."""
        Zf = self(f)
        sc = _scale(np.asarray(Z))
        ok = np.abs(Z) > 0.05 * sc
        r = np.where(ok, Zf / np.where(ok, Z, 1.0), 1.0)
        return float(np.max(np.abs(20 * np.log10(np.abs(r))))), float(np.max(np.abs(np.degrees(np.angle(r)))))

    def to_dict(self) -> dict:
        c = lambda a: np.stack([np.real(a), np.imag(a)], -1).tolist()
        return {"poles": c(self.poles), "residues": c(self.residues), "D": np.asarray(self.D).tolist(),
                "E": np.asarray(self.E).tolist(), "K": np.asarray(self.K).tolist(), "fmin": self.fmin,
                "fmax": self.fmax, "rms_err": self.rms_err, "max_err": self.max_err, "passive": self.passive,
                "min_eig": self.min_eig, "notes": list(self.notes), "hybrid": int(self.hybrid)}

    @classmethod
    def from_dict(cls, d: dict) -> "LoadModel":
        c = lambda a: (lambda x: x[..., 0] + 1j * x[..., 1])(np.asarray(a, float))
        n = len(d["D"])
        res = c(d["residues"]) if len(d["poles"]) else np.zeros((0, n, n), complex)
        return cls(c(d["poles"]) if len(d["poles"]) else np.zeros(0, complex), res, np.asarray(d["D"], float),
                   np.asarray(d["E"], float), np.asarray(d["K"], float), d.get("fmin", 0.0), d.get("fmax", 0.0),
                   d.get("rms_err", 0.0), d.get("max_err", 0.0), d.get("passive", True), d.get("min_eig", 0.0),
                   list(d.get("notes", [])), int(d.get("hybrid", 0)))


# ---------------------------------------------------------------------------------------------------- helpers
def _eval(s, poles, R, D, E, K):
    s = np.asarray(s, complex)
    Z = D[None] + s[:, None, None] * E[None] + K[None] / s[:, None, None]
    for p, r in zip(poles, R):
        if p.imag == 0:
            Z = Z + np.real(r)[None] / (s - p.real)[:, None, None]
        else:
            Z = Z + r[None] / (s - p)[:, None, None] + np.conj(r)[None] / (s - np.conj(p))[:, None, None]
    return Z


def _scale(Z):
    """Per-entry error scale (nf, n, n): |Z_ii| on the diagonal, sqrt(|Z_ii Z_jj|) off it (an off-diagonal entry
    passes through zero where the coupling changes sign; its error counts against the self loads it adds to)."""
    d = np.abs(np.einsum("fii->fi", Z))
    d = np.maximum(d, 1e-30)
    return np.sqrt(d[:, :, None] * d[:, None, :])


def _basis(s, poles):
    """Real-coefficient basis (N, nb) for the poles: 1/(s-a) for a real pole; for a pair a, a*: 1/(s-a) + 1/(s-a*)
    and j/(s-a) - j/(s-a*)."""
    cols = []
    for a in poles:
        if a.imag == 0:
            cols.append(1.0 / (s - a.real))
        else:
            g1, g2 = 1.0 / (s - a), 1.0 / (s - np.conj(a))
            cols += [g1 + g2, 1j * g1 - 1j * g2]
    return np.array(cols).T if cols else np.zeros((len(s), 0), complex)


def _state_matrices(poles):
    """Real realisation (A, b) of the basis: the zeros of 1 + c^T (sI - A)^-1 b are the relocated poles."""
    nb = sum(1 if a.imag == 0 else 2 for a in poles)
    A = np.zeros((nb, nb))
    b = np.zeros(nb)
    i = 0
    for a in poles:
        if a.imag == 0:
            A[i, i] = a.real
            b[i] = 1.0
            i += 1
        else:
            A[i:i + 2, i:i + 2] = [[a.real, a.imag], [-a.imag, a.real]]
            b[i] = 2.0
            i += 2
    return A, b


def _clean_poles(z, wmax):
    """Sort eigenvalues into real poles and one pole per conjugate pair (Im > 0), unstable ones flipped."""
    z = np.where(z.real > 0, -np.conj(z), z)
    z = np.where(z.real == 0, z - 1e-6 * (abs(z) + 1.0), z)
    real = sorted(float(v.real) for v in z if abs(v.imag) <= 1e-9 * max(abs(v), 1.0))
    cplx = sorted((v for v in z if v.imag > 1e-9 * max(abs(v), 1.0)), key=lambda v: v.imag)
    out = [complex(r, 0.0) for r in real] + list(cplx)
    return np.array(out, complex)


def _realstack(M):
    return np.concatenate([M.real, M.imag], axis=0)


def _extra_cols(s, use):
    cols = []
    if use[0]:
        cols.append(np.ones_like(s))        # D
    if use[1]:
        cols.append(s)                      # E
    if use[2]:
        cols.append(1.0 / s)                # K
    return np.array(cols).T if cols else np.zeros((len(s), 0), complex)


def _relocate(s, F, W, poles, use):
    """One relaxed vector-fitting pole relocation for all responses F (N, M) with weights W (N, M)."""
    N, M = F.shape
    Phi = _basis(s, poles)
    X = _extra_cols(s, use)
    nb = Phi.shape[1]
    Psig = np.concatenate([Phi, np.ones((N, 1))], axis=1)          # sigma = sum c~ phi + d~
    nx = nb + X.shape[1]
    rows = []
    for m in range(M):
        w = W[:, m][:, None]
        A = np.concatenate([w * Phi, w * X, -w * F[:, m][:, None] * Psig], axis=1)
        A = _realstack(A)
        R = np.linalg.qr(A, mode="r")
        rows.append(R[nx:nx + nb + 1, nx:])
    # relaxation: the sum of sigma's real part over the samples equals N (no trivial zero solution)
    cons = np.real(Psig).sum(axis=0)
    scale = np.linalg.norm(np.concatenate(rows, 0)) / max(N, 1)
    Aall = np.concatenate(rows + [scale * cons[None]], 0)
    rhs = np.zeros(Aall.shape[0])
    rhs[-1] = scale * N
    sol = np.linalg.lstsq(Aall, rhs, rcond=None)[0]
    c, d = sol[:nb], sol[nb]
    if abs(d) < 1e-8:
        d = 1e-8 if d >= 0 else -1e-8
    A, b = _state_matrices(poles)
    z = np.linalg.eigvals(A - np.outer(b, c) / d)
    return _clean_poles(z, abs(s.imag).max())


def _residues(s, F, W, poles, use):
    """Least-squares residues and D / E / K for fixed poles: coefficients (M, nb + nextra)."""
    Phi = np.concatenate([_basis(s, poles), _extra_cols(s, use)], axis=1)
    out = np.zeros((F.shape[1], Phi.shape[1]))
    for m in range(F.shape[1]):
        w = W[:, m][:, None]
        A = _realstack(w * Phi)
        b = np.concatenate([(W[:, m] * F[:, m]).real, (W[:, m] * F[:, m]).imag])
        cn = np.linalg.norm(A, axis=0)
        cn[cn == 0] = 1.0
        out[m] = np.linalg.lstsq(A / cn, b, rcond=None)[0] / cn
    return out


def _unpack(coef, poles, n, use, iu):
    """Coefficient rows (one per upper-triangle entry) -> residues (m, n, n), D, E, K."""
    m = len(poles)
    R = np.zeros((m, n, n), complex)
    D, E, K = np.zeros((n, n)), np.zeros((n, n)), np.zeros((n, n))
    for e, (i, j) in enumerate(zip(*iu)):
        c = coef[e]
        k = 0
        for q, a in enumerate(poles):
            if a.imag == 0:
                R[q, i, j] = R[q, j, i] = c[k]
                k += 1
            else:
                R[q, i, j] = R[q, j, i] = c[k] + 1j * c[k + 1]
                k += 2
        for flag, Mx in zip(use, (D, E, K)):
            if flag:
                Mx[i, j] = Mx[j, i] = c[k]
                k += 1
    return R, D, E, K


# ------------------------------------------------------------------------------------------------- asymptotes
def _lf_hf_terms(f, Z, k=6):
    """Per upper-triangle entry: (K, D, E) of K/s + D + sE fitted to the lowest k points, and (D, E) of D + sE
    fitted to the highest k points."""
    n = Z.shape[1]
    s = TWO_PI * 1j * f
    lo, hi = {}, {}
    for i in range(n):
        for j in range(i, n):
            for sl, cols, store in ((s[:k], 3, lo), (s[-k:], 2, hi)):
                A = np.array([1.0 / sl, np.ones_like(sl), sl]).T[:, 3 - cols:]
                zz = Z[:k, i, j] if store is lo else Z[-k:, i, j]
                A = _realstack(A)
                b = np.concatenate([zz.real, zz.imag])
                cn = np.linalg.norm(A, axis=0)
                store[(i, j)] = np.linalg.lstsq(A / cn, b, rcond=None)[0] / cn
    return lo, hi


def _asymptote_points(f, Z, use, n_lo=6, n_hi=5, octaves_lo=6.0, oct_hi=(2.0, 6.0)):
    """Extra samples below and above the band: K/s + D + sE (K only where the load has a stiffness) fitted to the
    lowest points, D + sE to the highest. Returns (f_lo, Z_lo, f_hi, Z_hi)."""
    n = Z.shape[1]
    k = min(6, len(f))
    s = TWO_PI * 1j * f
    lo_f = f[0] * 2.0 ** (-np.linspace(octaves_lo / n_lo, octaves_lo, n_lo))
    hi_f = f[-1] * 2.0 ** np.linspace(oct_hi[0], oct_hi[1], n_hi)
    Zl = np.zeros((n_lo, n, n), complex)
    Zh = np.zeros((n_hi, n, n), complex)
    sl2, sh2 = TWO_PI * 1j * lo_f, TWO_PI * 1j * hi_f
    for i in range(n):
        for j in range(i, n):
            sl = s[:k]
            cols = [np.ones_like(sl), sl] + ([1.0 / sl] if use[2] else [])
            A = _realstack(np.array(cols).T)
            b = np.concatenate([Z[:k, i, j].real, Z[:k, i, j].imag])
            cn = np.linalg.norm(A, axis=0)
            c = np.linalg.lstsq(A / cn, b, rcond=None)[0] / cn
            Kc = c[2] if use[2] else 0.0
            Dl = max(c[0], 0.0) if i == j else c[0]
            Zl[:, i, j] = Zl[:, j, i] = Kc / sl2 + Dl + sl2 * c[1]
            sh = s[-k:]
            A = _realstack(np.array([np.ones_like(sh), sh]).T)
            b = np.concatenate([Z[-k:, i, j].real, Z[-k:, i, j].imag])
            cn = np.linalg.norm(A, axis=0)
            Dc, Ec = np.linalg.lstsq(A / cn, b, rcond=None)[0] / cn
            if i == j:
                Dc, Ec = max(Dc, 0.0), max(Ec, 0.0)
            Zh[:, i, j] = Zh[:, j, i] = Dc + sh2 * Ec
    return lo_f, Zl, hi_f, Zh


def _terms_used(f, Z):
    """Which of D, E, K the model carries. K where the load is a spring at the bottom of the band (its reactance
    negative there: a sealed box; a vented box or a line is a mass there, positive). E where the top of the band
    shows a positive mass."""
    lo, hi = _lf_hf_terms(f, Z)
    n = Z.shape[1]
    stiff = all(Z[0, i, i].imag < 0 for i in range(n))
    mass = all(hi[(i, i)][1] > 0 for i in range(n))
    return (True, mass, stiff)


GRID_PER_OCTAVE = 1.5


def _with_grid(poles, wlo, whi):
    """The relocated poles plus a fixed grid of well-damped ones (real poles and Q = 0.5 / 2 pairs) from far below
    to far above the band: the passive fit (whose terms are each positive real) needs broad terms where the free
    fit used a negative residue, e.g. a piston's radiation resistance rising with frequency."""
    lo, hi = wlo / 8.0, whi * 16.0           # the band's own ends: slower poles would take minutes to settle
    nb = int(np.ceil(np.log2(hi / lo) * GRID_PER_OCTAVE)) + 1
    w0 = np.geomspace(lo, hi, nb)
    extra = [complex(-w, 0.0) for w in w0]
    for q in (0.5, 2.0):
        a = w0 / (2 * q)
        extra += list(-a + 1j * np.sqrt(w0 ** 2 - a ** 2 + 0j).real)
    # each relocated resonance also with a little more / less damping and frequency: a resonance seen at one or
    # two samples is placed by the free fit but the passive fit may need it slightly elsewhere
    near = []
    for p in poles:
        if p.imag > 0:
            for da in (0.5, 2.0):
                near.append(complex(p.real * da, p.imag))
            for df in (0.98, 1.02):
                near.append(complex(p.real, p.imag * df))
    allp = list(poles) + near + [p for p in extra if p.imag >= 0]
    return np.array(allp, complex)


def _drop_unused(poles, R):
    keep = [q for q in range(len(poles)) if np.abs(R[q]).max() > 0]
    return poles[keep], R[keep]


def _fit_residues(s, F, W, poles, use, n, iu):
    """Residues and D / E / K for fixed poles, passive by construction (see _pr_basis): a weighted least-squares fit
    with every term's coefficient matrices kept positive semi-definite (accelerated projected gradient, FISTA)."""
    Phi, kinds = _pr_basis(s, poles, use)
    nb = Phi.shape[1]
    ne = len(iu[0])
    # normal equations per upper-triangle entry, columns scaled to unit norm with the diagonal entries' weights
    A_e, b_e = [], []
    for e in range(ne):
        A = _realstack(W[:, e][:, None] * Phi)
        A_e.append(A)
        b_e.append(np.concatenate([(W[:, e] * F[:, e]).real, (W[:, e] * F[:, e]).imag]))
    diag = [e for e, (i, j) in enumerate(zip(*iu)) if i == j]
    cs = np.sqrt(np.mean([np.sum(A_e[e] ** 2, axis=0) for e in diag], axis=0))
    cs[cs == 0] = 1.0
    N_e = [(A / cs).T @ (A / cs) for A in A_e]
    r_e = [(A / cs).T @ b for A, b in zip(A_e, b_e)]
    # off-diagonal entries count twice (the matrix is symmetric)
    mult = np.array([1.0 if i == j else 2.0 for i, j in zip(*iu)])
    if n == 1:                                   # one cone: plain non-negative least squares, exact
        from scipy.optimize import nnls
        A = A_e[0] / cs
        x = nnls(A, b_e[0], maxiter=50 * nb)[0]
        return _pr_unpack((x / cs)[None, :], poles, kinds, n, iu)
    # several cones: least squares with each column's matrix kept PSD, by ADMM (x: least-squares copy, z: PSD copy)
    import scipy.linalg as sla
    rho = float(np.median([np.trace(N) / nb for N in N_e]))
    Zc = _project(np.array([np.linalg.lstsq(N + 1e-12 * np.trace(N) / nb * np.eye(nb), r, rcond=None)[0]
                            for N, r in zip(N_e, r_e)]), n, iu)
    U = np.zeros_like(Zc)
    chol = None
    for it in range(1500):
        if chol is None:
            chol = [sla.cho_factor(m * N + rho / 2 * np.eye(nb)) for m, N in zip(mult, N_e)]
        Xl = np.array([sla.cho_solve(ch, m * r + rho / 2 * (z - u))
                       for ch, m, r, z, u in zip(chol, mult, r_e, Zc, U)])
        Zn = _project(Xl + U, n, iu)
        U = U + Xl - Zn
        pr = np.linalg.norm(Xl - Zn)
        du = rho * np.linalg.norm(Zn - Zc)
        Zc = Zn
        if pr <= 1e-6 * max(np.linalg.norm(Zn), 1e-300) and du <= 1e-6 * max(np.linalg.norm(rho * U), 1e-300):
            break
        if it % 20 == 19:                    # residual balancing (Boyd et al. 2011, 3.4.1)
            if pr > 10 * du:
                rho, U, chol = rho * 2, U / 2, None
            elif du > 10 * pr:
                rho, U, chol = rho / 2, U * 2, None
    X = Zc
    X = X / cs[None, :]
    return _pr_unpack(X, poles, kinds, n, iu)


def _pr_basis(s, poles, use):
    """Basis whose non-negative (PSD) coefficients give a positive-real (passive) load term by term:
        real pole -g:          G / (s + g)
        pair p = -a + j b:     [U (s / 2a + 1) + V s / 2a] / (s^2 + 2 a s + |p|^2)
    (c1 s + c0) / (s^2 + 2a s + w0^2) is positive real exactly when c0 >= 0 and 2a c1 - c0 >= 0: here c0 = U,
    2a c1 - c0 = V.) Then D, s E, K / s, all >= 0."""
    cols, kinds = [], []
    for p in poles:
        if p.imag == 0:
            cols.append(1.0 / (s - p.real))
            kinds.append(("real", p))
        else:
            a = -p.real
            q = s * s + 2 * a * s + abs(p) ** 2
            cols.append((s / (2 * a) + 1.0) / q)
            cols.append((s / (2 * a)) / q)
            kinds += [("U", p), ("V", p)]
    for flag, col, name in zip(use, (np.ones_like(s), s, 1.0 / s), ("D", "E", "K")):
        if flag:
            cols.append(col)
            kinds.append((name, None))
    return np.array(cols).T, kinds


def _project(X, n, iu):
    """Each basis column's coefficients, as a symmetric n x n matrix, onto the positive semi-definite cone."""
    if n == 1:
        return np.maximum(X, 0.0)
    out = X.copy()
    for b in range(X.shape[1]):
        M = np.zeros((n, n))
        M[iu] = X[:, b]
        M = M + np.triu(M, 1).T
        lam, V = np.linalg.eigh(M)
        M = (V * np.maximum(lam, 0.0)) @ V.T
        out[:, b] = M[iu]
    return out


def _pr_unpack(X, poles, kinds, n, iu):
    """PR coefficients -> pole residues (m, n, n) and D, E, K."""
    def mat(col):
        M = np.zeros((n, n))
        M[iu] = X[:, col]
        return M + np.triu(M, 1).T
    R = np.zeros((len(poles), n, n), complex)
    D, E, K = np.zeros((n, n)), np.zeros((n, n)), np.zeros((n, n))
    col = 0
    for q, p in enumerate(poles):
        if p.imag == 0:
            R[q] = mat(col)
            col += 1
        else:
            a, bta = -p.real, p.imag
            U, V = mat(col), mat(col + 1)
            col += 2
            c1, c0 = (U + V) / (2 * a), U
            re = c1 / 2
            R[q] = re + 1j * (re * a - c0 / 2) / bta
    for name, _ in kinds[col:]:
        M = mat(col)
        col += 1
        if name == "D":
            D = M
        elif name == "E":
            E = M
        else:
            K = M
    return R, D, E, K


# ------------------------------------------------------------------------------------------------------- fit
def fit(f, Z, target: float = TARGET, max_poles: int = MAX_POLES, iterations: int = 12,
        asymptotes: bool = True, passive: bool = True, zself=None, terms=None) -> LoadModel:
    """Fit the sampled load Z (nf, n, n) at f (Hz, ascending). The poles come from vector fitting, its order rising
    until the free fit's worst relative error over the band is below target / 2 (or max_poles / 2); then the
    passive fit (passive=True) chooses its terms from those poles, near variants of them and a fixed grid of damped
    poles.

    terms: (D, E, K) to carry, instead of the choice made from the data's ends.

    zself(f) -> (nf, n), optional: each cone's own impedance (its mechanics and the coil's damping, Zm + Bl^2 / Ze).
    Errors are then weighed against the cone's whole impedance (Za_ii + Zself_i), which is what moves its motion,
    instead of against |Za| alone (which can pass close to zero between a line's resonances); and passivity is
    asked of the load together with the cones (Re (Za + Zself) >= 0, what keeps the driven system stable).

    Two candidates, the better (on the band) is kept: the passive-by-construction fit (_pr_basis), and the free fit
    corrected by the least change that removes every passivity violation (_enforce)."""
    f = np.asarray(f, float)
    Z = np.asarray(Z, complex)
    if Z.ndim == 1:
        Z = Z[:, None, None]
    Z = 0.5 * (Z + np.transpose(Z, (0, 2, 1)))          # reciprocal: symmetric
    nf, n, _ = Z.shape
    iu = np.triu_indices(n)
    Zs_band = None if zself is None else np.asarray(zself(f), complex).reshape(nf, n)
    Zw = Z if Zs_band is None else Z + np.einsum("fi,ij->fij", Zs_band, np.eye(n))
    sc_band = _scale(Zw)
    use = tuple(terms) if terms is not None else (_terms_used(f, Z) if nf >= 6 else (True, True, True))
    if asymptotes and nf >= 6:
        lf, Zl, hf, Zh = _asymptote_points(f, Z, use)
        # far above the band only (4x and up), lightly weighted: closer samples fight the modes a 3D load has near
        # the top of its band
        fa = np.concatenate([lf[::-1], f, hf])
        Za = np.concatenate([Zl[::-1], Z, Zh])
        wext = np.concatenate([np.full(len(lf), 0.3), np.ones(nf), np.full(len(hf), 0.05)])
    else:
        fa, Za, wext = f, Z, np.ones(nf)
    s = TWO_PI * 1j * fa
    F = np.stack([Za[:, i, j] for i, j in zip(*iu)], 1)
    sc = _scale(Za)
    if Zs_band is not None:    # the band's samples weighed against the cones' whole impedance
        k0 = len(lf) if (asymptotes and nf >= 6) else 0
        sc[k0:k0 + nf] = sc_band
    W = np.stack([wext / sc[:, i, j] for i, j in zip(*iu)], 1)
    wlo, whi = TWO_PI * fa[0], TWO_PI * fa[-1]
    s_band = TWO_PI * 1j * f
    free, best = None, None
    frees = []
    npairs, tries = 2, 0
    notes = []
    while True:
        beta = np.geomspace(max(wlo, TWO_PI * 1.0), whi, npairs)
        poles = (-beta / 100.0 + 1j * beta).astype(complex)
        for _ in range(iterations):
            poles = _relocate(s, F, W, poles, use)
        R, D, E, K = _unpack(_residues(s, F, W, poles, use), poles, n, use, iu)
        mx = float((np.abs(_eval(s_band, poles, R, D, E, K) - Z) / sc_band).max())
        if free is None or mx < free[0]:
            free = (mx, poles, R, D, E, K)
        frees.append((mx, poles, R, D, E, K))
        top = 2 * npairs + 4 > max_poles // 2
        # one cone: the passive fit is a quick NNLS, tried at every order; several: once the free fit is close
        if passive and (n == 1 or mx <= target / 2 or top):
            # the passive fit from these poles; up to three more orders while it misses the target
            pool = _with_grid(poles, TWO_PI * f[0], TWO_PI * f[-1])
            Rp, Dp, Ep, Kp = _fit_residues(s, F, W, pool, use, n, iu)
            pp, Rp = _drop_unused(pool, Rp)
            mxp = float((np.abs(_eval(s_band, pp, Rp, Dp, Ep, Kp) - Z) / sc_band).max())
            if best is None or mxp < best[0]:
                best = (mxp, pp, Rp, Dp, Ep, Kp)
            tries += 1
            if mxp <= target or (n > 1 and tries >= 3) or top:
                break
        elif not passive and (mx <= target or top):
            break
        npairs += 2
    notes = []
    cands = []
    if passive:
        cands.append(("passive terms", best[1:]))
        # the correction is tried on the lowest order that meets the target (simpler models behave better off the
        # band) and on the most accurate one
        first = next((fr for fr in frees if fr[0] <= target / 2), None)
        for fr in [x for x in (first, free) if x is not None][: 2 if first is not free else 1]:
            try:
                m_e = _enforce(LoadModel(*fr[1:], float(f[0]), float(f[-1])), f, Z, sc_band, zself)
                if m_e is not None:
                    cands.append(("free fit, corrected", (m_e.poles, m_e.residues, m_e.D, m_e.E, m_e.K)))
            except Exception as e:  # noqa: BLE001 - the passive-terms fit stands on its own
                notes.append(f"correction of the free fit failed: {e}")
    else:
        cands.append(("free fit", free[1:]))
    scored = []
    for name, (pp, R, D, E, K) in cands:
        m = LoadModel(pp, R, D, E, K, float(f[0]), float(f[-1]), notes=list(notes) + [f"method: {name}"])
        err = np.abs(m(f) - Z) / sc_band
        m.max_err, m.rms_err = float(err.max()), float(np.sqrt(np.mean(err ** 2)))
        lam, _ = min_real_eig(m, check_grid(m, f), zself)
        m.min_eig = float(lam.min())
        scale_Z = float(np.median(np.abs(np.einsum("fii->fi", Zw))))
        m.passive = m.min_eig >= -1e-6 * scale_Z
        scored.append(m)
    ok = [m for m in scored if m.passive] or scored
    model = min(ok, key=lambda m: m.max_err)
    if not model.passive:
        model.notes.append(f"not passive: least eigenvalue of Re Za {model.min_eig:.3g} N s/m")
    return model


def fit_best(f, Z, zself=None, orders=(40, 80, 120)) -> LoadModel:
    """fit() with each pole budget in orders; the passive model with the least error on the band. (A line with
    many sharp resonances sampled at a few points per resonance is fitted best at different budgets; a wide run with
    a 3D-to-analytic seam can miss at the large budgets, whose free fit then cannot be corrected and only the far
    poorer passive-terms fit is left, while 40 poles fit it to a few %: the Tifa 6 bookshelf example, 750 % at
    80 / 120 poles, 16 % at 40.)"""
    ms = [fit(f, Z, max_poles=o, zself=zself) for o in orders]
    ok = [m for m in ms if m.passive] or ms
    return min(ok, key=lambda m: m.max_err)


def _enforce(model, f, Z, sc_band, zself, rounds: int = 30):
    """The free fit with its residues and D changed by the least weighted amount (relative to the cones' whole
    impedance on the band, a tenth of that weight off it) that makes Re(Za + Zself) >= 0 on the check grid
    (Gustavsen & Semlyen 2001: residue perturbation; a quadratic program per round, SLSQP, adding the frequencies
    still violating each round). None when it does not get there."""
    from scipy.optimize import minimize
    n = model.n
    iu = np.triu_indices(n)
    ne = len(iu[0])
    grid = check_grid(model, f)
    sb = TWO_PI * 1j * f
    nb = _basis(sb[:1], model.poles).shape[1] + 1
    Hm = np.zeros((ne * nb, ne * nb))
    Zg = model(grid)
    sc_g = _scale(Zg if zself is None else Zg + np.einsum("fi,ij->fij", np.asarray(zself(grid), complex),
                                                           np.eye(n)))
    for s_, scl, wt in ((sb, sc_band, 1.0), (TWO_PI * 1j * grid, sc_g, 0.1)):
        Phi = np.concatenate([_basis(s_, model.poles), np.ones((len(s_), 1))], axis=1)
        for e, (i, j) in enumerate(zip(*iu)):
            Aw = _realstack(wt * Phi / scl[:, i, j][:, None])
            Hm[e * nb:(e + 1) * nb, e * nb:(e + 1) * nb] += Aw.T @ Aw
    Hm = 0.5 * (Hm + Hm.T) + 1e-12 * np.trace(Hm) / len(Hm) * np.eye(len(Hm))
    scale_Z = float(np.median(sc_band))
    margin = 1e-6 * scale_Z
    R0, D0 = model.residues.copy(), model.D.copy()
    base = LoadModel(model.poles, R0, D0, model.E, model.K)
    rows, rhs = [], []
    x = np.zeros(ne * nb)
    for rnd in range(rounds):
        cur = LoadModel(model.poles, R0 + _delta(x, model.poles, n, iu, nb)[0],
                        D0 + _delta(x, model.poles, n, iu, nb)[1], model.E, model.K)
        lam, V = min_real_eig(cur, grid, zself)
        bad = np.where(lam < -margin * 0.1)[0]
        dinf = np.linalg.eigh(0.5 * (cur.D + cur.D.T))
        if not len(bad) and dinf[0][0] >= -margin * 0.1:
            return cur
        # the worst point of each run of violating frequencies, plus its neighbours
        pick = []
        if len(bad):
            runs = np.split(bad, np.where(np.diff(bad) > 1)[0] + 1)
            for r_ in runs:
                k = r_[np.argmin(lam[r_])]
                pick += sorted({max(k - 1, 0), k, min(k + 1, len(grid) - 1)})
        Zb = np.real(base(grid[pick])) if pick else np.zeros((0, n, n))
        Zs = np.real(np.asarray(zself(grid[pick]), complex)) if (zself is not None and pick) else None
        for q, k in enumerate(pick):
            v = V[k]
            phi = np.concatenate([_basis(np.array([TWO_PI * 1j * grid[k]]), model.poles),
                                  np.ones((1, 1))], axis=1)[0].real
            row = np.zeros(ne * nb)
            for e, (i, j) in enumerate(zip(*iu)):
                row[e * nb:(e + 1) * nb] = phi * v[i] * v[j] * (1.0 if i == j else 2.0)
            z0 = float(v @ Zb[q] @ v) + (float(v @ np.diag(Zs[q]) @ v) if Zs is not None else 0.0)
            rows.append(row)
            rhs.append(margin - z0)
        if dinf[0][0] < -margin * 0.1:
            v = dinf[1][:, 0]
            row = np.zeros(ne * nb)
            for e, (i, j) in enumerate(zip(*iu)):
                row[e * nb + nb - 1] = v[i] * v[j] * (1.0 if i == j else 2.0)
            rows.append(row)
            rhs.append(margin - float(v @ (0.5 * (D0 + D0.T)) @ v))
        C, b = np.array(rows), np.array(rhs)
        sol = minimize(lambda z: 0.5 * z @ Hm @ z, x, jac=lambda z: Hm @ z, method="SLSQP",
                       constraints=[{"type": "ineq", "fun": lambda z: C @ z - b, "jac": lambda z: C}],
                       options={"maxiter": 1000, "ftol": 1e-14})
        x = sol.x
    return None


def _delta(x, poles, n, iu, nb):
    dR = np.zeros((len(poles), n, n), complex)
    dD = np.zeros((n, n))
    for e, (i, j) in enumerate(zip(*iu)):
        c = x[e * nb:(e + 1) * nb]
        k = 0
        for q, a in enumerate(poles):
            if a.imag == 0:
                dR[q, i, j] = dR[q, j, i] = c[k]
                k += 1
            else:
                dR[q, i, j] = dR[q, j, i] = c[k] + 1j * c[k + 1]
                k += 2
        dD[i, j] = dD[j, i] = c[k]
    return dR, dD


def total_error(model: LoadModel, f, Z, Zm) -> float:
    """Worst error of the fitted load relative to each cone's whole mechanical impedance (its own Zm, nf x n, plus
    the load): the measure that matters for the cone's motion (|Za| itself may pass close to zero)."""
    Z = np.asarray(Z, complex)
    Zf = model(f)
    tot = np.abs(np.einsum("fii->fi", Z) + np.asarray(Zm))
    sc = np.sqrt(tot[:, :, None] * tot[:, None, :])
    return float((np.abs(Zf - Z) / sc).max())


def resonance_error_db(model: LoadModel, f, Z, prominence: float = 0.05) -> float:
    """Worst level difference (dB) at the peaks of |Za_ii| (the box's or line's resonances)."""
    from scipy.signal import find_peaks
    Z = np.asarray(Z, complex)
    Zf = model(f)
    worst = 0.0
    for i in range(Z.shape[1]):
        a = np.abs(Z[:, i, i])
        pk, _ = find_peaks(a, prominence=prominence * a.max())
        for k in pk:
            worst = max(worst, abs(20 * np.log10(abs(Zf[k, i, i]) / a[k])))
    return worst


# -------------------------------------------------------------------------------------------------- passivity
def check_grid(model: LoadModel, f_band=None) -> np.ndarray:
    """Frequencies (Hz) for the passivity check: far below to far above the band, densest in it, plus every pole's
    resonance frequency."""
    lo, hi = max(model.fmin, 1.0), max(model.fmax, 2.0)
    g = [np.geomspace(lo / 1000.0, hi * 100.0, 1200)]
    if f_band is not None:
        g.append(np.asarray(f_band, float))
    for p in model.poles:
        if p.imag > 0:
            f0 = p.imag / TWO_PI
            g.append(f0 * np.array([0.98, 0.995, 1.0, 1.005, 1.02]))
    out = np.unique(np.concatenate(g))
    return out[out > 0]


def min_real_eig(model: LoadModel, f, zself=None):
    """Least eigenvalue of Re Za(jw) (plus the cones' own Re Zself when given) at each frequency, with its
    eigenvector."""
    Zr = np.real(model(f))
    if zself is not None:
        Zr = Zr + np.einsum("fi,ij->fij", np.real(np.asarray(zself(f), complex)), np.eye(Zr.shape[1]))
    Zr = 0.5 * (Zr + np.transpose(Zr, (0, 2, 1)))
    lam, V = np.linalg.eigh(Zr)
    return lam[:, 0], V[:, :, 0]


# ------------------------------------------------------------------------------------------- time-domain form
def realisation(model: LoadModel):
    """Per-pole data for time stepping: poles (m,) complex, residues (m, n, n) complex, a flag per pole (1 = a
    conjugate pair, output 2 Re(R xi); 0 = real, output Re(R xi)). Each pole drives n states xi' = p xi + u."""
    pair = np.array([1.0 if p.imag != 0 else 0.0 for p in model.poles])
    return np.asarray(model.poles, complex), np.asarray(model.residues, complex), pair
