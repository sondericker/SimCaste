"""Drive-dependent responses evaluated from a stored SweepResult (no FEM needed).

Gives SPL (on-axis + polars, normalized to 1 m), per-driver contributions,
electrical impedance, cone excursion, impulse/step response and group delay.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..constants import C0, P_REF
from ..drivers.model import Driver
from ..fem.simulation import SweepResult


@dataclass
class Drive:
    voltage: float = 2.83
    polarity: int = 1
    gain_db: float = 0.0
    delay_s: float = 0.0
    hp: tuple | None = None  # (type, order, fc): type 'bw' (Butterworth) or 'lr' (Linkwitz-Riley)
    lp: tuple | None = None
    enabled: bool = True
    tf: object = None  # optional complex transfer per frequency (a passive crossover network), multiplied in
    dsp: object = None  # optional active DSP blocks (crossover/dsp.py), evaluated as their analog prototypes

    def complex_voltage(self, f):
        v = self.voltage * self.polarity * 10 ** (self.gain_db / 20) * np.exp(-2j * np.pi * f * self.delay_s)
        v = v * np.ones_like(f, dtype=complex)
        if self.hp:
            v = v * _filter(self.hp, f, high=True)
        if self.lp:
            v = v * _filter(self.lp, f, high=False)
        if self.tf is not None:
            v = v * np.asarray(self.tf, complex)
        if self.dsp:
            from ..crossover.dsp import chain_tf
            v = v * chain_tf(self.dsp, f)
        return v if self.enabled else 0 * v


def _butter(order, f, fc, high):
    s = 1j * f / fc
    if high:
        s = 1 / s
    poles = [np.exp(1j * np.pi * (2 * k + order + 1) / (2 * order)) for k in range(order)]
    h = np.ones_like(s)
    for p in poles:
        h = h / (s - p)
    return h * np.prod([-p for p in poles]).real


def _filter(spec, f, high):
    kind, order, fc = spec
    if kind == "lr":
        return _butter(order // 2, f, fc, high) ** 2
    return _butter(order, f, fc, high)


def evaluate(sweep: SweepResult, drivers: list[Driver], drives: list[Drive], channels=None) -> dict:
    """drivers/drives are in source order (same as sweep.source_labels).

    channels: optional crossover channels [{"name", "members": [source indices], "wiring": "parallel"|"series"|
    "series_parallel"}] (series_parallel: the members split into two series strings wired in parallel).
    Parallel drivers each get the channel voltage. Series drivers share ONE current, and the channel voltage splits
    between them according to their (coupled) impedances. Members of a series group must have identical drives."""
    f = sweep.freqs
    w = 2 * np.pi * f
    kinds = sweep.source_kinds
    widx = [j for j, k in enumerate(kinds) if k != "compression"]
    cidx = [j for j, k in enumerate(kinds) if k == "compression"]
    nf, nw, nc = len(f), len(widx), len(cidx)

    V = np.array([drives[j].complex_voltage(f) for j in range(len(kinds))])  # (nsrc, nf)
    u = np.zeros((nw, nf), complex)
    s = np.zeros((nc, nf), complex)
    from ..drivers import compression as cdm
    Pt = getattr(sweep, "Pt", None)
    zL = np.zeros((nc, nf), complex)
    for c, j in enumerate(cidx):
        d = drivers[j]
        # the solve drove each throat as a matched source per unit p_s; the driver's own source (p_s, z_s per volt)
        # into the throat load the solve found (z_L from its throat pressure; matched when the result has none)
        zL[c] = cdm.load_from_pt(Pt[:, c]) if Pt is not None and Pt.shape[1] == nc else cdm.Z0
        s[c] = V[j] * cdm.equivalent_excitation(d, f, zL[c])
    Zm = np.array([drivers[j].Zm(w) for j in widx])
    dM = getattr(sweep, "mass_correction", None)
    if dM:      # real cones: the shaped cone's extra air load is already in Za, so it comes off the moving mass
        Zm = Zm - 1j * w[None, :] * np.array([float(dM[j] or 0.0) for j in widx])[:, None]
    fx = getattr(sweep, "flex", None)
    if fx:
        # cone flex: as the outer cone decouples the coil carries less of the moving mass (Adams 1981), up to the
        # highest frequency a flex-aware solver covered (above it the result is a rigid piston's)
        from ..geometry.cone import flex_mass_factor
        f_ = w / (2 * np.pi)
        for row, j in enumerate(widx):
            rec = fx[j] if j < len(fx) else None
            if not rec:
                continue
            m = np.where(f_ <= float(rec.get("top") or 0.0), flex_mass_factor(rec, f_), 1.0)
            Mmd = drivers[j].Mmd - float((dM[j] if dM else 0.0) or 0.0)
            Zm[row] = Zm[row] + 1j * w * Mmd * (m - 1.0)
    Ze = np.array([drivers[j].Ze(w) for j in widx])
    Bl = np.array([drivers[j].Bl for j in widx])
    pos = {j: k for k, j in enumerate(widx)}
    # passive radiators: cones with no motor (Bl = 0, no coil): moved only by the air; never in a channel
    passive = {k for k, j in enumerate(widx) if drivers[j].kind == "passive"}
    series = []
    for ch in channels or []:
        mem = [pos[j] for j in ch["members"] if j in pos and pos[j] not in passive]
        if ch.get("wiring") == "series" and len(mem) > 1:
            series.append(mem)
        elif ch.get("wiring") == "series_parallel" and len(mem) > 3:   # two series strings in parallel
            h = len(mem) // 2
            series += [mem[:h], mem[h:]]
    in_series = {k: g for g, grp in enumerate(series) for k in grp}
    ns = len(series)
    # impedance "cases": each crossover channel (or lone driver) driven alone at 1 V unfiltered, every other driver
    # shorted by its amplifier. That is what an impedance measurement sees; the ratio V/I under the real (filtered)
    # drive is meaningless where the filter has removed the voltage but neighbours still move the cone.
    grp_of = {}
    for ch in channels or []:
        mem = [pos[j] for j in ch["members"] if j in pos and pos[j] not in passive]
        for k in mem:
            grp_of.setdefault(k, tuple(mem))
    cases = list(dict.fromkeys(grp_of.get(k, (k,)) for k in range(nw) if k not in passive))
    case_of = {k: c for c, mem in enumerate(cases) for k in mem}
    for k in passive:                     # (no drive of their own: their column stays zero)
        case_of[k] = 0
    nk = len(cases)
    Iser = np.zeros((ns, nf), complex)
    U1 = np.zeros((nk, nw, nf), complex)      # cone velocities per unit-voltage case
    I1 = np.zeros((nk, ns, nf), complex)      # series-group currents per case
    for i in range(nf):
        if nw == 0:
            break
        # unknowns: cone velocities u (nw) and one current per series group (ns)
        A = np.zeros((nw + ns, nw + ns), complex)
        A[:nw, :nw] = sweep.Za[i]
        for k in range(nw):
            if k in in_series:              # Zm u + Za u - Bl I_g = 0 (force balance with the shared current)
                A[k, k] += Zm[k, i]
                A[k, nw + in_series[k]] = -Bl[k]
            else:                           # current eliminated: I = (V - Bl u) / Ze
                A[k, k] += Zm[k, i] + Bl[k] ** 2 / Ze[k, i]
        for g, grp in enumerate(series):    # sum over the group of (Bl u + Ze I) = channel voltage
            for k in grp:
                A[nw + g, k] = Bl[k]
                A[nw + g, nw + g] += Ze[k, i]
        R = np.zeros((nw + ns, 1 + nk), complex)
        for k in range(nw):
            if k not in in_series:
                R[k, 0] = Bl[k] * V[widx[k], i] / Ze[k, i]
                R[k, 1 + case_of[k]] = Bl[k] / Ze[k, i]
        if nc:
            R[:nw, 0] -= sweep.D[i] @ s[:, i]
        for g, grp in enumerate(series):
            R[nw + g, 0] = V[widx[grp[0]], i]
            R[nw + g, 1 + case_of[grp[0]]] = 1.0
        X = np.linalg.solve(A, R)
        u[:, i] = X[:nw, 0]
        Iser[:, i] = X[nw:, 0]
        U1[:, :, i] = X[:nw, 1:].T
        I1[:, :, i] = X[nw:, 1:].T

    excit = np.zeros((len(kinds), nf), complex)
    excit[widx] = u
    excit[cidx] = s
    contrib = np.einsum("fos,sf->sof", sweep.H, excit)  # (nsrc, nobs, nf)
    total = contrib.sum(axis=0)
    norm = sweep.obs.r_eval  # normalise to 1 m
    # remove the propagation delay of r_eval so phase is referenced to 1 m
    phase_ref = np.exp(1j * 2 * np.pi * f * (sweep.obs.r_eval - 1.0) / C0)
    total = total * norm * phase_ref
    contrib = contrib * norm * phase_ref

    on_axis, hor, ver = sweep.obs.split(total)
    out = {
        "freqs": f,
        "on_axis": on_axis,
        "horizontal": hor,
        "vertical": ver,
        "angles": sweep.obs.angles_deg,
        "contrib_on_axis": {sweep.source_labels[j]: contrib[j, 0] for j in range(len(kinds))},
        "drivers": {},
        "passive": {},              # passive radiators: velocity, excursion, air load (no electrical quantities)
        "excitation": excit,        # (nsrc, nf): cone velocity (woofers) or source pressure p_s (compression drivers)
    }
    def unit_current(k):
        """Coil current and voltage of source k in its own unit-voltage case (others shorted)."""
        c = case_of[k]
        if k in in_series:
            I = I1[c, in_series[k]]
            return I, Ze[k] * I + Bl[k] * U1[c, k]
        return (1.0 - Bl[k] * U1[c, k]) / Ze[k], np.ones(nf, complex)

    Za = np.asarray(sweep.Za) if nw else None          # (nf, nw, nw) acoustic load on the cones (both sides)
    Zu = np.einsum("fkl,lf->kf", Za, u) if nw else None   # load force per cone with all cones moving
    for k, j in enumerate(widx):
        if k in passive:
            out["passive"][sweep.source_labels[j]] = {
                "velocity": u[k], "excursion": u[k] / (1j * w), "Za_self": Za[:, k, k],
                "Za_eff": np.where(np.abs(u[k]) > 1e-30, Zu[k] / np.where(np.abs(u[k]) > 1e-30, u[k], 1.0),
                                   Za[:, k, k])}
            continue
        if k in in_series:   # the group's current; this coil's share of the channel voltage
            I = Iser[in_series[k]]
            Vk = Ze[k] * I + Bl[k] * u[k]
        else:
            I = (V[j] - Bl[k] * u[k]) / Ze[k]
            Vk = V[j]
        I_1, V_1 = unit_current(k)
        with np.errstate(divide="ignore", invalid="ignore"):
            Z = np.where(np.abs(I_1) > 0, V_1 / I_1, np.nan)     # impedance as measured (see `cases`)
        out["drivers"][sweep.source_labels[j]] = {
            "velocity": u[k], "excursion": u[k] / (1j * w), "current": I, "impedance": Z,
            "power_in": np.real(Vk * np.conj(I)), "voltage": Vk,
            # self load (this cone alone) and effective load (with the other cones moving as driven: their air
            # pushes on this cone too, e.g. two woofers into one horn throat)
            "Za_self": Za[:, k, k],
            "Za_eff": np.where(np.abs(u[k]) > 1e-30, Zu[k] / np.where(np.abs(u[k]) > 1e-30, u[k], 1.0), Za[:, k, k]),
        }
    # what the amplifier channel sees: total current and impedance per crossover channel
    out["channels"] = {}
    for ch in channels or []:
        mem = [j for j in ch["members"] if j in pos and pos[j] not in passive]
        if not mem:
            continue
        labs = [sweep.source_labels[j] for j in mem]
        Vch = V[mem[0]]
        ks = [pos[j] for j in mem]   # load impedance: the channel alone at 1 V, the others shorted
        # one current per series string (a plain series channel is one string, series-parallel two)
        firsts, seen = [], set()
        for k, lb in zip(ks, labs):
            g = in_series.get(k)
            if g is None or g not in seen:
                firsts.append((k, lb))
                if g is not None:
                    seen.add(g)
        Ich = sum(out["drivers"][lb]["current"] for _, lb in firsts)
        I_1 = sum(unit_current(k)[0] for k, _ in firsts)
        with np.errstate(divide="ignore", invalid="ignore"):
            Zch = np.where(np.abs(I_1) > 0, 1.0 / I_1, np.nan)
        out["channels"][ch["name"]] = {"voltage": Vch, "current": Ich, "impedance": Zch,
                                       "wiring": ch.get("wiring", "parallel"), "drivers": labs}
    # compression drivers: with a motor model their coil, diaphragm and load like any driver; without one the
    # electrical power their sensitivity is quoted for, |V|^2 / R
    out["cd_power"] = {}
    for c, j in enumerate(cidx):
        el = cdm.electrical(drivers[j], f, zL[c], V[j])
        if el is not None:
            out["drivers"][sweep.source_labels[j]] = el
        else:
            out["cd_power"][sweep.source_labels[j]] = np.abs(V[j]) ** 2 / (drivers[j].nominal_impedance or 8.0)
    out["cd_model"] = {sweep.source_labels[j]: cdm.model_name(drivers[j]) for j in cidx}
    # compression drivers in crossover channels: their impedance (the motor model's, else the nominal resistance)
    # joins the channel's in parallel, so a passive network sees its real load
    cpos = {j: c for c, j in enumerate(cidx)}
    for ch in channels or []:
        cm = [j for j in ch["members"] if j in cpos]
        if not cm:
            continue
        Y1 = np.zeros(nf, complex)                # per volt
        Ich = np.zeros(nf, complex)
        for j in cm:
            el = out["drivers"].get(sweep.source_labels[j])
            Z = el["impedance"] if el is not None else np.full(nf, drivers[j].nominal_impedance or 8.0, complex)
            Y1 = Y1 + 1.0 / Z
            Ich = Ich + V[j] / Z
        c = out["channels"].get(ch["name"])
        if c is None:
            out["channels"][ch["name"]] = {"voltage": V[cm[0]], "current": Ich, "impedance": 1.0 / Y1,
                                           "wiring": ch.get("wiring", "parallel"),
                                           "drivers": [sweep.source_labels[j] for j in cm]}
        else:
            with np.errstate(divide="ignore", invalid="ignore"):
                c["impedance"] = 1.0 / (1.0 / c["impedance"] + Y1)
            c["current"] = c["current"] + Ich
            c["drivers"] = c["drivers"] + [sweep.source_labels[j] for j in cm]
    out["fem_fmax"] = sweep.timings.get("fem_fmax") if sweep.timings.get("hybrid") else None
    fx = [r for r in (getattr(sweep, "flex", None) or []) if r]
    out["flex_onset"] = min(float(r["onset"]) for r in fx) if fx else None   # lowest cone-flex onset (Hz)
    on = [d.voltage for d in drives if d.enabled]
    out["drive_voltage"] = float(max(on)) if on else None   # the amplifier setting, before filters and trims
    out["sphere"] = sweep.obs.sphere(total)  # (n_sphere, nf), normalised to 1 m
    out["solid_angle"] = sweep.obs.solid_angle
    out["planes"] = list(sweep.obs.planes)
    out["sphere_dirs"] = sweep.obs.sphere_dirs()
    out["probes"] = _probe_values(sweep, excit, w)
    return out


def _probe_values(sweep: SweepResult, excit: np.ndarray, w: np.ndarray) -> dict:
    """Physical probe quantities for this drive (rms complex amplitudes)."""
    from ..constants import RHO0
    if sweep.G is None or not sweep.probes:
        return {}
    vals = np.einsum("frs,sf->rf", sweep.G, excit)  # (nrows, nf)
    out = {}
    for pm in sweep.probes:
        if not pm.get("valid"):
            continue
        a, b = pm["rows"]
        v = vals[a:b]
        d = {"kind": pm["kind"], "role": pm.get("role", "")}
        if pm["kind"] == "point":
            d["p"] = v[0]
        elif pm["kind"] == "disc":
            d["p"] = v[0]
            q_disc = -v[1] / (1j * w * RHO0)  # volume velocity through the sampled disc, m^3/s
            d["u"] = q_disc / pm["area"]  # mean particle velocity, m/s
            d["area"] = pm.get("area_eff", pm["area"])
            d["Q"] = d["u"] * d["area"]  # whole-duct volume velocity (uniform-flow assumption)
        elif pm["kind"] == "line":
            k = (b - a) // 2
            d["s"] = np.array(pm["s"])
            d["p"] = v[:k]
            d["u"] = -v[k:] / (1j * w[None] * RHO0)
            d["length"] = pm["length"]
        out[pm["name"]] = d
    return out


def spl(p):
    return 20 * np.log10(np.abs(p) / P_REF + 1e-30)


def bulk_delay(f, p, t_max: float = 0.02) -> float:
    """The delay (s) that best lines up the phase of p over all frequencies: the peak of |sum exp(j(angle p +
    w tau))| (the flight time to the microphone plus the driver's own delay)."""
    f = np.asarray(f, float)
    ok = np.abs(p) > 0
    if ok.sum() < 3:
        return 0.0
    u = np.exp(1j * np.angle(np.asarray(p)[ok]))
    w = 2 * np.pi * f[ok]
    best = 0.0
    for step in (t_max / 400, None):                 # coarse grid, then fine around the best
        taus = (np.linspace(0.0, t_max, 401) if step and best == 0.0 else
                np.linspace(best - t_max / 400, best + t_max / 400, 201))
        score = np.abs(np.exp(1j * np.outer(taus, w)) @ u)
        best = float(taus[int(np.argmax(score))])
    return max(best, 0.0)


def unwrap_phase(f, p, tau: float = None):
    """Continuous (accumulated) phase of p in radians. A plain unwrap fails where the phase turns more than half a
    turn between samples, which the flight time alone does above a few kHz on a log grid (1 m: ~1050 deg per kHz):
    the bulk delay is taken out first and added back exactly afterwards."""
    f = np.asarray(f, float)
    tau = bulk_delay(f, p) if tau is None else tau
    w = 2 * np.pi * f
    return np.unwrap(np.angle(np.asarray(p) * np.exp(1j * w * tau))) - w * tau


def group_delay(f, p):
    ph = unwrap_phase(f, p)
    return -np.gradient(ph, 2 * np.pi * f)


def impulse_response(f, p, fs=None, n=None):
    """Band-limited impulse + step response from a log-spaced complex response.

    The response is interpolated (log magnitude, unwrapped phase) onto a linear
    grid fine enough to resolve the lowest frequency (df <= f0/16, so the
    record is >= 16 periods of f0 long and does not time-alias). Below f0 the
    magnitude continues the low-end slope (a natural high-pass roll-off rather
    than a brick-wall edge, which would ring); above 0.8 fmax it is tapered to
    zero with a raised cosine. Returns t, h, step.
    """
    f = np.asarray(f, float)
    fmax = f[-1]
    fs = fs or 4 * fmax
    n = n or int(2 ** np.ceil(np.log2(16 * fs / f[0])))
    n = min(n, 2 ** 20)
    fl = np.fft.rfftfreq(n, 1 / fs)
    lmag = np.log(np.maximum(np.abs(p), 1e-30))
    ph = unwrap_phase(f, p)
    k = max(np.polyfit(np.log(f[:4]), lmag[:4], 1)[0], 1.0)  # low-end slope, at least 6 dB/oct
    lm = np.interp(fl, f, lmag)
    lo = fl < f[0]
    lm[lo] = lmag[0] + k * (np.log(np.maximum(fl[lo], 1e-9)) - np.log(f[0]))
    phl = np.interp(fl, f, ph)
    win = np.ones_like(fl)
    hi = fl > 0.8 * fmax
    win[hi] = 0.5 * (1 + np.cos(np.pi * np.clip((fl[hi] - 0.8 * fmax) / (0.2 * fmax), 0, 1)))
    Hl = np.exp(lm) * win * np.exp(1j * phl)
    Hl[0] = 0.0
    h = np.fft.irfft(Hl, n) * fs
    # circular FFT: energy arriving "before" t=0 (band-limiting pre-ringing, removed
    # propagation delay) wraps to the end of the record. Rotate by 1/8 of the record
    # so the whole response is contiguous; t keeps 0 at the reference time.
    pre = n // 8
    h = np.roll(h, pre)
    t = (np.arange(n) - pre) / fs
    step = np.cumsum(h) / fs
    return t, h, step
