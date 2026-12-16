"""Port compression in the large-signal model (improvement plan Phase 2, B2): "port plugs".

A port's acoustic resistance grows with its air speed (the jet that forms at the ends, turbulence):

    R(v) = R_lin + K rho |v| / (2 A)        (Vanderkooy 1998; Backman; Button et al. 2018)

K is the loss coefficient of the port's ends (about 1.5 for sharp edges, 0.8 for a small flare, 0.3 for a full
flare). In the time loop this is a force -rho K A |u| u / 2 on a massless, springless virtual membrane (a "plug")
across the port, whose velocity u is the port's air speed.

The 3D run solved the port as open air, so its load matrix Za couples the cones only. The plug is added after the
fact, without a new solve ("augmentation"):

    the run gives          G(f)    the port's air speed per unit cone velocity (the port's disc probe)
    the 1D duct model      Zpc(f)  the force on a held plug per unit cone velocity (the box coupling)
    and from both          Zpp(f)  the impedance on the plug with every cone held still (plug_load)

and the cone-plug load is built so that a plug with no loss reproduces the run exactly:

    [ Za + G^T Zpp G    -G^T Zpp ]        cones
    [   -Zpp G            Zpp    ]        plug

With the plug free (its force zero) its velocity is G u and the cones see Za: the linear result is the run's, at
any Zpp. Zpp only sets how strongly the jet loss acts back on the system (the loop impedance it works against);
the 1D model gives it from the real port and chamber geometry. The on-axis pressure likewise: the cones' blocked
transfer is H - Hp G, with Hp the port mouth's radiation per unit plug velocity (a baffled piston of the port's
area, as above the 3D FEM range), so H u_c + Hp u_p = H u_c when u_p = G u_c.

The time model takes this in hybrid form (hybrid_fit): the plug's input is the force on it, its output its
speed, so the large, cancelling terms of the matrix above are never fitted.

Scope: wizard designs whose ports are explicit ducts (ported, 4th-order bandpass; round and slot ports). Imported
CAD (STEP / STL) has no duct model, so port compression is not available there (warned).
"""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from ..constants import C0, RHO0

# loss coefficient presets of the ports' ends (UI); about the sum of entry and exit losses
K_PRESETS = {"sharp": 1.5, "small flare": 0.8, "full flare": 0.3}
K_DEFAULT = 1.5


def available(project) -> str | None:
    """None if port plugs can be built for the project, else the reason (shown to the user)."""
    enc = project.enclosure
    if not (enc.kind == "wizard" and enc.params):
        return "port compression needs a wizard design (its ports are known ducts); imported CAD is not supported"
    if enc.params.get("type") not in ("ported", "bandpass4"):
        return "this design has no port"
    return None


def plugs_of(project, sweep, Gu, probe_names, lib=None) -> list:
    """The port plugs of a run: [{name, area, Zpp (nf,), G (nf, nc), Hp (nf,), probe}], nc = the run's cones in
    source order without compression drivers. Empty when the design has none."""
    if available(project) is not None or Gu is None:
        return []
    from ..fem.simulation import image_points
    from ..geometry import wizard
    from ..lumped.boxmodel import BoxNetwork
    from ..project.engines import _opening_field
    from ..project.pipeline import resolve_drivers
    p = project.enclosure.params
    placements, _ = resolve_drivers(project, lib)
    net = BoxNetwork(project, placements)
    f = np.asarray(sweep.freqs, float)
    obs = sweep.obs
    pts = obs.points()[:1]
    groups = image_points(pts, obs.planes) if obs.planes else [pts]
    outer = np.asarray(wizard.frame(p)["outer"], float)
    phase_ref = np.exp(1j * 2 * np.pi * f * (obs.r_eval - 1.0) / C0)
    metas = {pm["name"]: pm for pm in (sweep.probes or []) if pm.get("valid") and pm["kind"] == "disc"}
    widx = [j for j, k in enumerate(sweep.source_kinds) if k != "compression"]
    Za = np.asarray(sweep.Za)[:, widx][:, :, widx]
    out = []
    for op in net.openings:
        if op.get("length") is None or op["name"] not in probe_names or op["name"] not in metas:
            continue
        q = probe_names.index(op["name"])
        A = float(op["area"])
        G = np.asarray(Gu[:, q, :])                                       # (nf, nc)
        Zpp1, Zpc1 = net.plug_impedance(op["name"], metas[op["name"]]["center"], f)
        Zpp = plug_load(f, Za, G, Zpp1, Zpc1[:, widx])
        Hp = A * _opening_field(op, f, groups, np.zeros(3), outer)[:, 0] * obs.r_eval * phase_ref
        a = np.sqrt(A / np.pi)
        out.append({"name": op["name"], "area": A, "Zpp": Zpp, "G": G, "Hp": Hp, "probe": q,
                    "mass": RHO0 * A * (float(op["length"]) + 1.46 * a)})
    return out


def plug_load(f, Za, G, Zpp1, Zpc1):
    """The plug's own load Zpp (nf,), consistent with the run.

    Any Zpp keeps the linear result exact, but the cone's blocked load Za + G^T Zpp G is only smooth (fit-able,
    passive) when Zpp's zero falls exactly on the run's port resonance, where G has its pole; the 1D model's own
    tuning is a fraction of a percent off, which at a resonance with Q ~ 50 is fatal. So near the tuning Zpp is
    taken from the run: the plug's force with the plug held still, -Zpp G, is the box coupling Zpc the 1D model
    gives (smooth), Zpp = -alpha Zpc / G (least squares over the cones), with one complex constant alpha that
    makes the blocked cone load smoothest (second differences in log f). Well above the tuning (3-6 x the peak of
    |G|) it blends into the 1D model's Zpp."""
    w = np.sum(np.abs(G) ** 2, axis=1)
    Zraw = -np.sum(np.conj(G) * Zpc1, axis=1) / np.maximum(w, 1e-30)
    lf = np.log(f)

    def d2(y):
        return (y[2:] - y[1:-1]) / (lf[2:] - lf[1:-1])[:, None] - (y[1:-1] - y[:-2]) / (lf[1:-1] - lf[:-2])[:, None]
    nc = G.shape[1]
    diag = np.stack([Za[:, k, k] for k in range(nc)], 1)
    add = G * G * Zraw[:, None]
    if len(f) >= 5:
        a_, b_ = d2(add).ravel(), d2(diag).ravel()
        alpha = -np.vdot(a_, b_) / max(np.vdot(a_, a_).real, 1e-300)
        if not np.isfinite(alpha) or abs(alpha - 1) > 0.5:
            alpha = 1.0
    else:
        alpha = 1.0
    Zrun = alpha * Zraw
    fpk = float(f[int(np.argmax(w))])
    t = np.clip((lf - np.log(3 * fpk)) / np.log(2.0), 0.0, 1.0)
    return (1 - t) * Zrun + t * Zpp1


def augment(Za, Hon, T, Gu, probe_names, plugs):
    """The cone-plug load, transfers and probe rows (see the module notes). Returns (Za, Hon, T, Gu) with the plugs
    appended after the cones."""
    nf, nc, _ = Za.shape
    P = len(plugs)
    if not P:
        return Za, Hon, T, Gu
    n = nc + P
    G = np.stack([pl["G"] for pl in plugs], 1)                     # (nf, P, nc)
    Zpp = np.zeros((nf, P, P), complex)
    for k, pl in enumerate(plugs):
        Zpp[:, k, k] = pl["Zpp"]
    Zaug = np.zeros((nf, n, n), complex)
    GtZ = np.einsum("fpc,fpq->fcq", G, Zpp)                        # G^T Zpp  (nf, nc, P)
    Zaug[:, :nc, :nc] = Za + np.einsum("fcq,fqd->fcd", GtZ, G)
    Zaug[:, :nc, nc:] = -GtZ
    Zaug[:, nc:, :nc] = -np.transpose(GtZ, (0, 2, 1))
    Zaug[:, nc:, nc:] = Zpp
    Hp = np.stack([pl["Hp"] for pl in plugs], 1)                   # (nf, P)
    Haug = np.concatenate([Hon - np.einsum("fp,fpc->fc", Hp, G), Hp], 1)
    Taug = np.concatenate([T, np.zeros((nf, P), complex)], 1)
    Gaug = None
    if Gu is not None:
        Gaug = np.concatenate([Gu, np.zeros((nf, Gu.shape[1], P), complex)], 2)
        for k, pl in enumerate(plugs):
            Gaug[:, pl["probe"], :] = 0.0
            Gaug[:, pl["probe"], nc + k] = 1.0
    return Zaug, Haug, Taug, Gaug


def split(Zaug, P: int):
    """The pieces of an augmented load with P plugs at the end: Za (nf, nc, nc) the cones' load with the ports open,
    G (nf, P, nc) each plug's speed per cone speed, Zpp (nf, P) each plug's own impedance. Exact inverse of
    augment() (in floating point: the large terms cancel in double precision, not through a fit)."""
    Zaug = np.asarray(Zaug, complex)
    nc = Zaug.shape[1] - P
    Zpp = np.stack([Zaug[:, nc + k, nc + k] for k in range(P)], 1)
    G = -Zaug[:, nc:, :nc] / Zpp[:, :, None]
    Za = Zaug[:, :nc, :nc] - np.einsum("fpc,fp,fpd->fcd", G, Zpp, G)
    return Za, G, Zpp


def hybrid_fit(f, Zaug, P: int, zself=None):
    """The cone-plug load as a time-domain model in hybrid form (loadfit.LoadModel with hybrid = P):

        [ F_cones ]   [ Za    -G^T ] [ u_cones ]
        [ v_plugs ] = [ G      Yp  ] [ f_plugs ]          Yp = 1 / Zpp

    inputs the cones' velocities and the forces on the plugs (the jet loss), outputs the forces on the cones and the
    plugs' velocities. Fitting the impedance form directly fails: its cone entry Za + G^T Zpp G is a small difference
    of large box stiffnesses (below the port's tuning) or port masses (above it), which relative fit errors swamp
    (up to 4 dB in the response). In hybrid form every entry is smooth and of its own size, and the pieces are
    fitted apart (the cones' load and Yp passive, as without plugs; G free) and simply summed: poles of different
    entries never multiply. With the plugs' force zero the cones see exactly the fitted Za.

    The plugs' rows carry no mass term (the time loop has no derivative of the force input); Yp's rise below the
    port's tuning is made of poles."""
    from ..lumped import loadfit
    f = np.asarray(f, float)
    Za, G, Zpp = split(Zaug, P)
    nc = Za.shape[1]
    n = nc + P
    zc = None if zself is None else (lambda fq: np.asarray(zself(fq))[:, :nc])
    mz = loadfit.fit_best(f, Za, zself=zc)
    poles, res = [list(mz.poles)], [[]]
    D, E, K = np.zeros((n, n)), np.zeros((n, n)), np.zeros((n, n))
    D[:nc, :nc], E[:nc, :nc], K[:nc, :nc] = mz.D, mz.E, mz.K
    R0 = np.zeros((len(mz.poles), n, n), complex)
    R0[:, :nc, :nc] = mz.residues
    res[0] = R0
    notes = list(mz.notes) + [f"hybrid port plugs ({P})"]
    worst = 0.0

    def add(y, rows_cols, terms, passive):
        nonlocal worst
        # no asymptote points: they continue the data as K / s + D + s E, and these rows carry no E
        m = loadfit.fit(f, y, passive=passive, asymptotes=False, terms=terms)
        worst = max(worst, m.max_err)
        R = np.zeros((len(m.poles), n, n), complex)
        for (i, j), sg in rows_cols:
            R[:, i, j] = sg * m.residues[:, 0, 0]
            D[i, j] += sg * m.D[0, 0]
            K[i, j] += sg * m.K[0, 0]
        poles.append(list(m.poles))
        res.append(R)

    for k in range(P):
        for j in range(nc):
            if np.abs(G[:, k, j]).max() > 0:
                add(G[:, k, j], [((nc + k, j), 1.0), ((j, nc + k), -1.0)], (True, False, False), False)
        add(1.0 / Zpp[:, k], [((nc + k, nc + k), 1.0)], (True, False, True), True)
    notes.append(f"port pieces fitted within {100 * worst:.2g} %")
    pl = np.array([p for ps in poles for p in ps], complex)
    R = np.concatenate([r for r in res if len(r)], 0) if pl.size else np.zeros((0, n, n), complex)
    return loadfit.LoadModel(pl, R, D, E, K, float(f[0]), float(f[-1]), mz.rms_err, mz.max_err, mz.passive,
                             mz.min_eig, notes, P)


def impedance_of(model, f):
    """The fitted load in impedance form (nf, n, n) at f, also for a hybrid model (the matrix augment() builds,
    from the fitted Za, G and Yp)."""
    H = model(f)
    P = int(getattr(model, "hybrid", 0) or 0)
    if not P:
        return H
    nc = H.shape[1] - P
    Zpp = 1.0 / np.stack([H[:, nc + k, nc + k] for k in range(P)], 1)
    G = H[:, nc:, :nc]
    Z = np.zeros_like(H)
    GtZ = np.einsum("fpc,fp->fcp", G, Zpp)
    Z[:, :nc, :nc] = H[:, :nc, :nc] + np.einsum("fcp,fpd->fcd", GtZ, G)
    Z[:, :nc, nc:] = -GtZ
    Z[:, nc:, :nc] = -np.transpose(GtZ, (0, 2, 1))
    for k in range(P):
        Z[:, nc + k, nc + k] = Zpp[:, k]
    return Z


def plug_driver(pl) -> SimpleNamespace:
    """Stand-in 'driver' of a plug (kind "plug"): its area for the jet loss; no mass, spring or motor."""
    return SimpleNamespace(kind="plug", Sd=pl["area"], Bl=0.0, Cms=None, Mmd=0.0, Rms=0.0, name=pl["name"],
                           large_signal=None, Xmax=None, Mport=float(pl.get("mass") or 0.0))
