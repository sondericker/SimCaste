"""Large-signal behavior of a stored run (improvement plan C1-b, B2): distortion, compression, DC offset, heating.

The acoustics stay linear (sound pressure in a box is tiny next to atmospheric pressure); only the drivers (and the
air jet in a port) are nonlinear. A run already holds the exact linear load on every cone, Za(f), the pressure each
cone makes at the microphone, H(f), and the probes (port air speed). So nothing is solved again:
    1. Za is fitted once as a passive state-space model (lumped/loadfit.py, cached in the run's folder);
    2. the drivers, with Bl(x), Kms(x), Le(x), L2(x), R2(x) and a thermal model (drivers/large_signal.py), are
       stepped through time against that load (post/ls_kernel.py);
    3. the cone velocities u(t) give the pressure by the linear transfer H: for a steady sine harmonic by harmonic
       (H at each harmonic's frequency), for noise and music by FFT convolution.
The drive reaching each coil is the amplifier voltage through the crossover as the linear evaluation sees it (a
passive network's transfer computed with the drivers' small-signal impedance; series strings get their linear
share). Compression drivers add their linear contribution to the pressure.

Analyses (LSSpec.analysis):
    sine        stepped sine at one level: SPL of the fundamental, harmonics H2..H5, THD, DC offset, peak
                excursion, current, power, port air speed, coil temperature (with heating on)
    levels      the same at several levels: compression (output vs the linear prediction), THD vs level, peak
                excursion vs level
    maxspl      per frequency the level where THD reaches a limit (or the amplifier's maximum): "Max SPL at X % THD"
    twotone     intermodulation: a low tone f1 with a swept high tone f2 at 1/4 of its amplitude (IEC 60268-5);
                second- and third-order sidebands f2 +- f1, f2 +- 2 f1 relative to f2
    multitone   a sparse comb of tones; distortion is everything at the frequencies not excited (Klippel's MTND)
    noise       IEC 60268-1-style pink noise (crest factor 2): coil temperature vs time, power compression per
                third octave against the linear prediction at the same input
    wav         a music clip through the model: WAV files of the on-axis pressure, linear and with every
                nonlinearity, and each one alone (auralisation, as Klippel's SIM-AUR does)

THD here counts the harmonics up to the run's top frequency (higher ones are not known: H there is not solved).
"""
from __future__ import annotations

import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from ..constants import C0, P_REF, RHO0
from ..drivers import large_signal as dls
from . import ls_ports
from ..lumped import loadfit
from . import ls_kernel

NONLIN = ("Bl", "Kms", "Le", "thermal", "port")
NONLIN_NAMES = {"Bl": "Force factor Bl(x)", "Kms": "Suspension Kms(x)", "Le": "Inductance Le(x), L2, R2",
                "thermal": "Heating", "port": "Port compression"}
ANALYSES = ("sine", "levels", "maxspl", "twotone", "multitone", "noise", "wav")
MAXC = 10                      # polynomial coefficients per curve (order 9)
SAMPLES_PER_HARMONIC = 64      # time steps per period of the highest harmonic
SQ2 = math.sqrt(2.0)


@dataclass
class LSSpec:
    analysis: str = "sine"
    level: float = 2.83                       # amplifier voltage, V rms
    levels: list = field(default_factory=lambda: [1.0, 2.83, 8.0, 20.0, 40.0])
    f_lo: float | None = None                 # analysis band (default: the run's, top at most 1 kHz)
    f_hi: float | None = None
    ppo: int = 6                              # stepped-sine points per octave
    level_freqs: list = field(default_factory=list)   # "levels": frequencies (empty: three automatic ones)
    harmonics: int = 5
    thd_limit: float = 10.0                   # %, "maxspl"
    v_max: float = 100.0                      # V rms, "maxspl": the amplifier's limit
    f1: float | None = None                   # "twotone": the low tone (default: the lowest impedance peak)
    ratio: float = 4.0                        # "twotone": f1 amplitude / f2 amplitude
    duration: float = 10.0                    # s, "noise"
    accel: float = 1.0                        # "noise": heating speed-up (thermal capacities / accel)
    heating: bool = False                     # sine-type analyses: let the coil heat up
    wav_path: str = ""
    wav_seconds: float = 15.0
    nonlin: dict = field(default_factory=lambda: {k: True for k in NONLIN})
    port_k: dict = field(default_factory=dict)          # port plug label -> loss coefficient K (B2)
    estimate_missing: bool = False            # drivers without large-signal data get ESTIMATED curves (dls.estimate)
    workers: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "LSSpec":
        return cls(**{k: v for k, v in (d or {}).items() if k in cls.__dataclass_fields__})


# ---------------------------------------------------------------------------------------------- interpolation
def _interp_c(f, Y, fn, tau=0.0):
    """Complex Y (nf, ...) at fn, linear in log f on Y e^{j w tau} (the bulk delay taken out); NaN outside."""
    f = np.asarray(f, float)
    fn = np.atleast_1d(np.asarray(fn, float))
    Y = np.asarray(Y)
    Yd = Y * np.exp(2j * np.pi * f * tau).reshape((-1,) + (1,) * (Y.ndim - 1))
    lf, lfn = np.log(f), np.log(np.maximum(fn, 1e-12))
    flat = Yd.reshape(len(f), -1)
    out = np.empty((len(fn), flat.shape[1]), complex)
    for c in range(flat.shape[1]):
        out[:, c] = np.interp(lfn, lf, flat[:, c].real) + 1j * np.interp(lfn, lf, flat[:, c].imag)
    out *= np.exp(-2j * np.pi * fn * tau)[:, None]
    out[(fn < f[0] * (1 - 1e-9)) | (fn > f[-1] * (1 + 1e-9))] = np.nan
    return out.reshape((len(fn),) + Y.shape[1:])


# -------------------------------------------------------------------------------------------------- the system
class LSSystem:
    """The drivers, their load and their transfers, ready for time stepping.

    f (nf,) the run's frequencies; Za (nf, nc, nc) the load on the cones; Hon (nf, nc) on-axis pressure at 1 m per
    unit cone velocity; drivers / kinds / labels per cone; T (nf, nc) coil voltage per amplifier volt (0 for
    passive cones); Gu (nf, nprobe, nc) port air speed per unit cone velocity; p_cd (nf,) compression drivers'
    linear pressure per volt; plug_area per cone (port plugs, m^2) for the jet loss."""

    def __init__(self, f, Za, Hon, drivers, kinds, labels, T, mass_corr=None, Gu=None, probe_names=None,
                 p_cd=None, nonlin=None, load=None, plug_area=None, port_k=None, tau=0.0):
        self.f = np.asarray(f, float)
        self.Za = np.asarray(Za, complex)
        self.Hon = np.asarray(Hon, complex)
        self.drivers, self.kinds, self.labels = list(drivers), list(kinds), list(labels)
        self.T = np.asarray(T, complex)
        self.nc = len(self.drivers)
        self.dM = np.array([float(m or 0.0) for m in (mass_corr or [0.0] * self.nc)])
        self.Gu = Gu
        self.probe_names = list(probe_names or [])
        self.p_cd = np.zeros(len(self.f), complex) if p_cd is None else np.asarray(p_cd, complex)
        self.nonlin = {k: True for k in NONLIN}
        self.nonlin.update(nonlin or {})
        self.plug_area = np.array(plug_area if plug_area is not None else [0.0] * self.nc, float)
        self.port_k = dict(port_k or {})
        self.tau = float(tau)
        zs = lambda fq: _self_impedance(fq, self.drivers, self.kinds, list(self.dM))  # noqa: E731
        P = sum(1 for k in self.kinds if k == "plug")
        if load is None:
            load = ls_ports.hybrid_fit(self.f, self.Za, P, zs) if P else loadfit.fit_best(self.f, self.Za, zself=zs)
        self.load = load
        self.warnings = []
        self._arrays()

    # ------------------------------------------------------------------ driver arrays
    def _arrays(self):
        nc = self.nc
        self.act = np.zeros(nc, np.int64)
        self.alg = np.zeros(nc, np.int64)
        P = int(getattr(self.load, "hybrid", 0) or 0)
        self.hyb = np.array([1 if k >= nc - P else 0 for k in range(nc)], np.int64)
        self.br = np.zeros(nc, np.int64)
        self.coef = np.zeros((nc, ls_kernel.NCURVE, MAXC))
        self.nco = np.ones((nc, ls_kernel.NCURVE), np.int64)
        self.lo = np.full((nc, ls_kernel.NCURVE), -1.0)
        self.hi = np.full((nc, ls_kernel.NCURVE), 1.0)
        self.floor = np.zeros((nc, ls_kernel.NCURVE))
        self.Re0 = np.zeros(nc)
        self.Rms = np.zeros(nc)
        self.Mmd = np.zeros(nc)
        self.Kq = np.zeros(nc)
        self.th = np.zeros(nc, np.int64)
        self.Rtv, self.Ctv, self.Rtm, self.Ctm = np.ones(nc), np.ones(nc), np.ones(nc), np.ones(nc)
        self.alpha = np.zeros(nc)
        self.cool = np.zeros(nc)
        self.xrange = []
        nl = self.nonlin
        for k, (d, kind) in enumerate(zip(self.drivers, self.kinds)):
            if kind == "plug":
                # a massless, springless virtual membrane across a port: moved by the air alone; its jet loss
                # rho K |u| u / 2 over the port area (Kq = rho K A / 2)
                K = float(self.port_k.get(self.labels[k], ls_ports.K_DEFAULT)) if nl.get("port", True) else 0.0
                self.Kq[k] = RHO0 * K * self.plug_area[k] / 2.0
                self.xrange.append(None)
                continue
            self.Mmd[k] = float(d.Mmd) - self.dM[k]
            self.Rms[k] = float(d.Rms or 0.0)
            cs = dls.curve_set(d)
            use = {"Bl": nl.get("Bl", True), "Kms": nl.get("Kms", True), "Le": nl.get("Le", True),
                   "L2": nl.get("Le", True), "R2": nl.get("Le", True)}
            for c, name in enumerate(dls.CURVES):
                cur = cs.get(name)
                if cur is None:
                    continue
                co = np.asarray(cur["c"], float)
                if not use[name] or len(co) > MAXC:
                    v0 = float(np.polynomial.polynomial.polyval(0.0, co))
                    if len(co) > MAXC and use[name]:
                        self.warnings.append(f"{self.labels[k]}: {name}(x) above order {MAXC - 1} is cut")
                        co = co[:MAXC]
                    else:
                        co = np.array([v0])
                self.coef[k, c, :len(co)] = co
                self.nco[k, c] = len(co)
                self.lo[k, c], self.hi[k, c] = cur["range"]
                self.floor[k, c] = cur["floor"]
            given = [c["range"] for c in cs.values() if c["given"]]
            self.xrange.append((max(r[0] for r in given), min(r[1] for r in given)) if given else None)
            if kind == "passive" or not d.Bl:
                continue
            self.act[k] = 1
            self.Re0[k] = float(d.Re)
            self.alg[k] = 1 if (self.coef[k, 2, :self.nco[k, 2]] == 0).all() else 0
            self.br[k] = 1 if ("L2" in cs and "R2" in cs and (d.L2 and d.R2)) else 0
            thd = dls.thermal_of(d)
            if thd and nl.get("thermal", True):
                self.th[k] = 1
                self.Rtv[k], self.Ctv[k], self.Rtm[k], self.Ctm[k] = thd["Rtv"], thd["Ctv"], thd["Rtm"], thd["Ctm"]
                self.alpha[k] = thd["alpha"]
                self.cool[k] = thd["cooling"]
        # mass matrix: diaphragms + the load's mass term
        self.M = np.diag(self.Mmd) + np.asarray(self.load.E, float)
        mm = self.hyb == 0                     # a hybrid plug's row has no momentum equation
        if np.linalg.eigvalsh(0.5 * (self.M + self.M.T)[np.ix_(mm, mm)])[0] <= 0:
            raise ValueError("the moving mass matrix is not positive (a port plug needs the port's air mass in "
                             "the fitted load)")

    # ------------------------------------------------------------------ linear reference
    def linear(self, f, vrms=1.0, fitted=False):
        """Small-signal cone velocities (nf, nc) and on-axis pressure (nf,) for vrms at the amplifier, with the
        sampled (not the fitted) load: what evaluate() gives for the same drive. fitted: with the fitted load the
        time stepping uses instead (what the stepper gives at a small level; the reference for compression, so
        the fit's own small error near a deep null is not read as compression). Not for hybrid (port plug) fits,
        whose plug rows are not an impedance: those fall back to the sampled load."""
        f = np.atleast_1d(np.asarray(f, float))
        if fitted and not int(getattr(self.load, "hybrid", 0) or 0):
            Za = np.asarray(self.load(f), complex)
        else:
            Za = _interp_c(self.f, self.Za, f, 0.0)
        T = _interp_c(self.f, self.T, f, 0.0)
        H = _interp_c(self.f, self.Hon, f, self.tau)
        pcd = _interp_c(self.f, self.p_cd, f, self.tau)
        w = 2 * np.pi * f
        U = np.zeros((len(f), self.nc), complex)
        for q, wq in enumerate(w):
            A = Za[q].copy()
            b = np.zeros(self.nc, complex)
            for k, d in enumerate(self.drivers):
                if self.kinds[k] == "plug":
                    continue
                Zm = self.Rms[k] + 1j * wq * self.Mmd[k] + 1.0 / (1j * wq * d.Cms)
                A[k, k] += Zm
                if self.act[k]:
                    ze = d.Ze(np.array([wq]))[0]
                    A[k, k] += d.Bl ** 2 / ze
                    b[k] = d.Bl * T[q, k] * vrms / ze
            U[q] = np.linalg.solve(A, b)
        return U, np.einsum("fk,fk->f", H, U) + pcd * vrms

    # ------------------------------------------------------------------ stepping
    def disc(self, h):
        """The load's pole states for step h: (Ap, B0, B1, R, cp, Zeff)."""
        lm = self.load
        p = np.asarray(lm.poles, complex)
        Ap = np.empty(len(p), complex)
        B0 = np.empty(len(p), complex)
        B1 = np.empty(len(p), complex)
        # backward Euler for poles far above the step rate (no ringing at fs / 2) only when every term is passive on
        # its own; a corrected free fit is passive only as a sum, with large opposing terms, and mapping its terms by
        # different rules breaks that (the trapezoidal rule maps the whole sum alike and keeps it passive)
        own = any("passive terms" in n for n in lm.notes)
        for q, pq in enumerate(p):
            if own and abs(pq) * h > 2.0:
                Ap[q] = 1.0 / (1.0 - h * pq)
                B0[q] = 0.0
                B1[q] = h / (1.0 - h * pq)
            else:
                den = 1.0 - 0.5 * h * pq
                Ap[q] = (1.0 + 0.5 * h * pq) / den
                B0[q] = B1[q] = 0.5 * h / den
        cp = np.array([2.0 if pq.imag != 0 else 1.0 for pq in p])
        R = np.ascontiguousarray(lm.residues, complex) if len(p) else np.zeros((0, self.nc, self.nc), complex)
        Zeff = np.zeros((self.nc, self.nc))
        for q in range(len(p)):
            Zeff += cp[q] * np.real(R[q] * B1[q])
        return Ap, B0, B1, R, cp, Zeff

    def min_fs(self):
        """The least sampling rate for the coils: a step under 4 Le / Re keeps the trapezoidal rule from
        ringing on the electrical time constant."""
        fs = 2000.0
        for k, d in enumerate(self.drivers):
            if self.act[k]:
                le = float(self.coef[k, 2, 0])
                if le > 0:
                    fs = max(fs, self.Re0[k] / (4 * le))
                if self.br[k]:
                    l2, r2 = float(self.coef[k, 3, 0]), float(self.coef[k, 4, 0])
                    if l2 > 0:
                        fs = max(fs, r2 / (4 * l2))
        return fs

    def settle_time(self) -> float:
        """Longest a steady sine is run for (s): about 12 time constants of the slowest load resonance in the band
        (a lightly damped line mode rings for seconds), at least 3 s, at most 30 s."""
        p = np.asarray(self.load.poles)
        p = p[(np.abs(p) < 2 * np.pi * 2 * self.f[-1]) & (np.abs(p) > 2 * np.pi * self.f[0] / 4)]
        sig = float(np.min(-p.real)) if len(p) else 10.0
        return float(min(30.0, max(3.0, 12.0 / max(sig, 1e-3))))

    def new_state(self):
        return np.zeros((10, self.nc)), np.zeros((len(self.load.poles), self.nc), complex)

    def step(self, V, h, state, xi, disc, accel=1.0, heating=True):
        """Advance len(V) steps (V: (nsteps, nc) coil voltages). Returns per-step x, u, i, load force, Tv, v and
        the count of steps whose Newton iteration did not converge."""
        Ap, B0, B1, R, cp, Zeff = disc
        n = V.shape[0]
        out = [np.zeros((n, self.nc)) for _ in range(6)]
        fn = ls_kernel.compiled()
        fails = fn(self.nc, self.act, self.alg, self.br, self.hyb, self.coef, self.nco, self.lo, self.hi, self.floor,
                   self.Re0, self.Rms, self.Kq, self.M, np.asarray(self.load.K, float),
                   np.asarray(self.load.D, float), Ap, B0, B1, R, cp, Zeff,
                   self.th if heating else np.zeros_like(self.th), self.Rtv,
                   self.Ctv / accel, self.Rtm, self.Ctm / accel, self.alpha, self.cool, float(h),
                   np.ascontiguousarray(V, float), state, xi, *out)
        hy = self.hyb == 1
        if hy.any():   # hybrid plugs: the kernel's velocity slot holds the force on the plug, its load output the speed
            u, fl = out[1], out[3]
            u[:, hy], fl[:, hy] = fl[:, hy].copy(), u[:, hy].copy()
            out[0][:, hy] = 0.0
        return (*out, int(fails))

    # ------------------------------------------------------------------ pressure of a time signal
    def pressure_of(self, U, fs, extra=None):
        """On-axis pressure (Pa at 1 m) of cone velocities U (nsteps, nc) sampled at fs, by FFT convolution with H
        (zero outside the run's band), plus extra (nf_fft,) complex spectrum if given."""
        n = U.shape[0]
        nfft = int(2 ** math.ceil(math.log2(max(n, 2))))
        F = np.fft.rfftfreq(nfft, 1.0 / fs)
        Uf = np.fft.rfft(U, nfft, axis=0)
        H = _interp_c(self.f, self.Hon, np.maximum(F, 1e-9), self.tau)
        H = np.nan_to_num(H)
        P = np.einsum("fk,fk->f", H, Uf)
        if extra is not None:
            P = P + extra
        return np.fft.irfft(P, nfft)[:n]


# --------------------------------------------------------------------------------------------- run -> system
def from_run(doc, run_id: str, lib=None, nonlin=None, port_k=None, use_cache: bool = True,
             estimate_missing: bool = False, progress=None) -> LSSystem:
    """The large-signal system of a stored run (the load fit cached in the run's folder). estimate_missing: drivers
    with no large-signal record (and an Xmax) get the generic ESTIMATED curves of drivers/large_signal.estimate."""
    from ..project.pipeline import evaluate_inputs, run_inputs
    _say(progress, 0.0, "Reading the run's results…")
    sweep, drv, dr, channels, insts = run_inputs(doc, run_id, lib)
    res = evaluate_inputs(sweep, drv, dr, channels)
    if estimate_missing:
        drv = [with_estimate(d) for d in drv]
    folder = Path(doc.results_dir(run_id))
    rec = next(r for r in doc.project.runs if r.id == run_id)
    from ..project.model import Project
    snap = Project.from_dict({**rec.snapshot, "runs": []}) if rec.snapshot else doc.project
    plugs, why = [], ls_ports.available(snap)
    if (nonlin or {}).get("port", True) and why is None:
        _say(progress, 0.0, "Setting up the port model…")
        Gu, names = _port_speeds(sweep, [j for j, k in enumerate(sweep.source_kinds) if k != "compression"])
        try:
            plugs = ls_ports.plugs_of(snap, sweep, Gu, names, lib)
        except Exception as e:  # noqa: BLE001
            why = f"port compression not available: {e}"
    cache = (folder / ("loadfit_plugs.json" if plugs else "loadfit.json")) if use_cache else None
    _say(progress, 0.0, "Loading the fitted acoustic load…" if cache is not None and cache.exists() else
         "Fitting the acoustic load: a model of the box the drivers push against (once per run, then cached)…")
    sysm = system_from(sweep, drv, res, nonlin=nonlin, port_k=port_k, plugs=plugs, cache=cache)
    if (nonlin or {}).get("port", True) and not plugs and why and why != "this design has no port":
        sysm.warnings.append(why)
    return sysm


def with_estimate(d):
    """The driver with ESTIMATED large-signal curves when it has none (and the data for an estimate)."""
    from dataclasses import replace
    has = (getattr(d, "large_signal", None) or {}).get("curves")
    if has or d.kind in ("compression", "passive") or not (d.Bl and d.Xmax and d.Cms):
        return d
    try:
        return replace(d, large_signal=dls.estimate(d))
    except ValueError:
        return d


def missing_data(doc, run_id: str, lib=None) -> list:
    """Labels of the run's drivers (with a motor) that have no large-signal curves."""
    from ..project.pipeline import run_inputs
    sweep, drv, *_ = run_inputs(doc, run_id, lib)
    return [lab for lab, d, k in zip(sweep.source_labels, drv, sweep.source_kinds)
            if k != "compression" and d.kind != "passive" and d.Bl and
            not (getattr(d, "large_signal", None) or {}).get("curves")]


def _port_speeds(sweep, widx):
    """(Gu (nf, nprobe, nc), names): the air speed through each disc probe per unit cone velocity (outward)."""
    f = np.asarray(sweep.freqs, float)
    if sweep.G is None or not sweep.probes:
        return None, []
    rows, names = [], []
    w = 2 * np.pi * f
    for pm in sweep.probes:
        if pm.get("valid") and pm["kind"] == "disc":
            a, _b = pm["rows"]
            rows.append(-sweep.G[:, a + 1, widx] / (1j * w[:, None] * RHO0 * pm["area"]))
            names.append(pm["name"])
    return (np.stack(rows, 1) if rows else None), names


def system_from(sweep, drivers, res, nonlin=None, port_k=None, cache=None, plugs=None) -> LSSystem:
    """LSSystem from a SweepResult, its drivers (source order) and the linear evaluation at the run's drive.
    plugs: port plugs (post/ls_ports.plugs_of) appended after the cones, for port compression."""
    f = np.asarray(sweep.freqs, float)
    kinds = list(sweep.source_kinds)
    widx = [j for j, k in enumerate(kinds) if k != "compression"]
    cidx = [j for j, k in enumerate(kinds) if k == "compression"]
    labels = [sweep.source_labels[j] for j in widx]
    amp = float(res.get("drive_voltage") or 1.0)
    T = np.zeros((len(f), len(widx)), complex)
    for k, j in enumerate(widx):
        el = res["drivers"].get(sweep.source_labels[j])
        if el is not None and "voltage" in el:
            T[:, k] = np.asarray(el["voltage"]) / amp
    phase_ref = np.exp(1j * 2 * np.pi * f * (sweep.obs.r_eval - 1.0) / C0)
    Hon = sweep.H[:, 0, widx] * sweep.obs.r_eval * phase_ref[:, None]
    p_cd = np.zeros(len(f), complex)
    for j in cidx:
        p_cd = p_cd + np.asarray(res["contrib_on_axis"][sweep.source_labels[j]]) / amp
    Gu, names = _port_speeds(sweep, widx)
    dM = getattr(sweep, "mass_correction", None)
    mass_corr = [float((dM[j] if dM else 0.0) or 0.0) for j in widx]
    cones = [drivers[j] for j in widx]
    ckinds = [kinds[j] if drivers[j].kind != "passive" else "passive" for j in widx]
    Za = np.asarray(sweep.Za)
    plugs = list(plugs or [])
    if plugs:
        Za, Hon, T, Gu = ls_ports.augment(Za, Hon, T, Gu, names, plugs)
        cones += [ls_ports.plug_driver(pl) for pl in plugs]
        ckinds += ["plug"] * len(plugs)
        labels = labels + [pl["name"] for pl in plugs]
        mass_corr = mass_corr + [0.0] * len(plugs)
    from .response import bulk_delay
    tau = bulk_delay(f, res["on_axis"])
    load = None
    Zself = _self_impedance(f, cones, ckinds, mass_corr)
    key = _za_key(f, Za, Zself)
    if cache is not None and Path(cache).exists():
        try:
            d = json.loads(Path(cache).read_text())
            if d.get("key") == key:
                load = loadfit.LoadModel.from_dict(d["model"])
        except (OSError, ValueError, KeyError):
            load = None
    if load is None:
        zs = lambda fq: _self_impedance(fq, cones, ckinds, mass_corr)  # noqa: E731
        if plugs:
            load = ls_ports.hybrid_fit(f, Za, len(plugs), zs)
        else:
            load = loadfit.fit_best(f, Za, zself=zs)
        if cache is not None:
            try:
                Path(cache).write_text(json.dumps({"key": key, "model": load.to_dict()}))
            except OSError:
                pass
    plug_area = [float(d.Sd) if k == "plug" else 0.0 for d, k in zip(cones, ckinds)]
    return LSSystem(f, Za, Hon, cones, ckinds, labels, T, mass_corr, Gu, names,
                    p_cd, nonlin, load, plug_area, port_k, tau)


def _self_impedance(f, drivers, kinds, mass_corr):
    """Each cone's own impedance Zm + Bl^2 / Ze (nf, nc): what the load's fit errors are weighed against."""
    w = 2 * np.pi * np.asarray(f, float)
    out = np.zeros((len(w), len(drivers)), complex)
    for k, (d, kind) in enumerate(zip(drivers, kinds)):
        if kind == "plug":     # the port's air mass: the scale its fit error is judged against (no real part)
            out[:, k] = 1j * w * float(getattr(d, "Mport", 0.0) or 0.0)
            continue
        if not d.Cms:
            continue
        out[:, k] = (d.Rms or 0.0) + 1j * w * (d.Mmd - mass_corr[k]) + 1.0 / (1j * w * d.Cms)
        if d.kind != "passive" and d.Bl:
            out[:, k] += d.Bl ** 2 / d.Ze(w)
    return out


def _za_key(f, Za, Zself=None) -> str:
    import hashlib
    h = hashlib.sha1()
    h.update(np.asarray(f, float).tobytes())
    h.update(np.ascontiguousarray(Za, complex).tobytes())
    if Zself is not None:
        h.update(np.ascontiguousarray(Zself, complex).tobytes())
    return h.hexdigest()[:16] + f"-v{loadfit.__dict__.get('VERSION', 1)}"


# ------------------------------------------------------------------------------------------------ stepped sine
def _dft(sig, n_per, nh):
    """Peak complex amplitudes of harmonics 0..nh of sig (whole periods of n_per samples; row 0 = mean)."""
    N = sig.shape[0]
    t = np.arange(N)
    out = np.empty((nh + 1,) + sig.shape[1:], complex)
    out[0] = sig.mean(axis=0)
    for hm in range(1, nh + 1):
        e = np.exp(-2j * np.pi * hm * t / n_per)
        out[hm] = 2.0 / N * np.tensordot(e, sig, axes=(0, 0))
    return out


def sine_point(sysm: LSSystem, f0: float, vrms: float, nh: int = 5, heating: bool = False,
               max_time: float | None = None, tones=None) -> dict:
    """Steady-state response to a sine of vrms (amplifier, V rms) at f0, harmonics up to nh. tones: optional
    extra [(f, vrms)] at whole multiples of the analysis grid (two-tone; then the result holds the raw spectra)."""
    nc = sysm.nc
    if max_time is None:
        max_time = sysm.settle_time()
    fmax_h = nh * f0 if tones is None else max(f for f, _ in tones) + nh * min(f for f, _ in tones)
    fs_need = max(SAMPLES_PER_HARMONIC * fmax_h, sysm.min_fs(), 64 * f0)
    base = f0 if tones is None else tones[0][0] / 4.0          # the analysis grid (window = 1 / base)
    n_per = int(math.ceil(fs_need / base))
    if tones is None:
        # pre-warped: the trapezoidal rule answers a sine of frequency f as the real system answers
        # (fs / pi) tan(pi f / fs); stepping at fs = pi f0 / tan(pi / n_per) with the drive at fs / n_per makes that
        # exactly f0 (a lightly damped port or line resonance would otherwise shift by ~(pi / n_per)^2 / 3)
        fs = math.pi * f0 / math.tan(math.pi / n_per)
        fsim = {f0: fs / n_per}
    else:
        fs = n_per * base
        fsim = {fq: fq for fq, _ in tones}
    h = 1.0 / fs
    disc = sysm.disc(h)
    comps = [(f0, vrms)] if tones is None else list(tones)
    amps = []
    for fq, vr in comps:
        T = _interp_c(sysm.f, sysm.T, [fq], 0.0)[0]
        amps.append((fsim[fq], SQ2 * vr * np.nan_to_num(T)))
    state, xi = sysm.new_state()
    ramp = max(4.0 / f0, 0.02)
    blk_per = max(1, int(math.ceil(0.05 * base)))       # periods of the grid per block (>= 50 ms)
    nblk = n_per * blk_per
    prev = None
    t0 = 0
    settled = False
    fails = 0
    while True:
        t = (t0 + 1 + np.arange(nblk)) / fs
        env = np.where(t < ramp, 0.5 - 0.5 * np.cos(np.pi * np.clip(t / ramp, 0, 1)), 1.0)
        V = np.zeros((nblk, nc))
        for fq, a in amps:
            V += env[:, None] * np.real(a[None, :] * np.exp(2j * np.pi * fq * t)[:, None])
        x, u, i, fl, Tv, v, nf = sysm.step(V, h, state, xi, disc, heating=heating)
        fails += nf
        t0 += nblk
        X = _dft(np.c_[x, u], n_per, nh if tones is None else 0)
        if tones is None and t[0] > ramp:
            ref = np.abs(X[1]).max() + 1e-30
            if prev is not None and np.abs(X - prev).max() < 2e-5 * ref:
                settled = True
                break
            prev = X
        elif tones is not None and t[0] > ramp:
            cur = np.abs(np.fft.rfft(u, axis=0))
            if prev is not None and np.abs(cur - prev).max() < 2e-5 * (cur.max() + 1e-30):
                settled = True
                break
            prev = cur
        if t0 / fs > max_time:
            break
    out = {"f": f0, "fs": fs, "settled": settled, "newton_fails": fails, "t_end": t0 / fs,
           "x": x, "u": u, "i": i, "v": v, "fl": fl, "Tv": Tv, "n_per": n_per}
    if tones is not None:
        return out
    Hk = _dft(np.c_[x, u, i], n_per, nh)
    X, U, I = Hk[:, :nc], Hk[:, nc:2 * nc], Hk[:, 2 * nc:]
    fh = f0 * np.arange(nh + 1)
    Hh = _interp_c(sysm.f, sysm.Hon, np.maximum(fh, 1e-9), sysm.tau)
    P = np.einsum("hk,hk->h", Hh, U)
    P[1] += _interp_c(sysm.f, sysm.p_cd, [f0], sysm.tau)[0] * SQ2 * vrms
    P[0] = 0.0
    out.update(_point_metrics(sysm, out, X, U, I, P, fh, vrms))
    return out


def _point_metrics(sysm, raw, X, U, I, P, fh, vrms):
    nc = sysm.nc
    x, i, v = raw["x"], raw["i"], raw["v"]
    harm = np.abs(P[2:]) / max(abs(P[1]), 1e-30)
    known = np.isfinite(harm)
    thd = float(np.sqrt(np.nansum(harm[known] ** 2))) * 100 if known.any() else float("nan")
    _, plin = sysm.linear([fh[1]], vrms)
    _, pfit = sysm.linear([fh[1]], vrms, fitted=True)
    m = {"spl": 20 * np.log10(abs(P[1]) / SQ2 / P_REF + 1e-30),
         "spl_lin": float(20 * np.log10(abs(plin[0]) / P_REF + 1e-30)),
         "spl_fit": float(20 * np.log10(abs(pfit[0]) / P_REF + 1e-30)),
         "harm_db": 20 * np.log10(np.abs(P[2:]) / SQ2 / P_REF + 1e-30),
         "harm_pct": harm * 100, "thd": thd,
         "x_dc": X[0].real * 1e3, "x_peak": np.abs(x).max(axis=0) * 1e3,
         "x1": np.abs(X[1]) * 1e3,
         "i_rms": np.sqrt(np.mean(i ** 2, axis=0)), "power": np.mean(v * i, axis=0),
         "T_coil": raw["Tv"][-1].copy(), "beyond": [], "port": {}}
    for k, r in enumerate(sysm.xrange):
        if r is not None and (x[:, k].min() < r[0] - 1e-12 or x[:, k].max() > r[1] + 1e-12):
            m["beyond"].append(sysm.labels[k])
    if sysm.Gu is not None:
        G1 = _interp_c(sysm.f, sysm.Gu, [fh[1]], 0.0)[0]          # (nprobe, nc)
        for q, name in enumerate(sysm.probe_names):
            m["port"][name] = float(abs(G1[q] @ U[1]) / SQ2)
    for k in range(nc):           # a port plug's own velocity is the port's air speed
        if sysm.kinds[k] == "plug":
            m["port"][sysm.labels[k]] = float(abs(U[1, k]) / SQ2)
    return m


def default_band(sysm: LSSystem, spec: LSSpec):
    lo = spec.f_lo or float(sysm.f[0])
    hi = spec.f_hi or float(min(sysm.f[-1], 1000.0))
    lo = max(lo, float(sysm.f[0]))
    hi = min(hi, float(sysm.f[-1]))
    return lo, max(hi, lo * 1.01)


def _grid(lo, hi, ppo):
    n = max(2, int(round(math.log2(hi / lo) * ppo)) + 1)
    return np.geomspace(lo, hi, n)


def _say(progress, frac: float, msg: str | None = None):
    """Report progress: progress(fraction, message) (a one-argument callback gets the fraction only)."""
    if progress is None:
        return
    try:
        progress(frac, msg)
    except TypeError:
        progress(frac)


def _parallel(fn, items, workers, progress=None, cancel=None, base=0.0, span=1.0, say=None):
    """fn over items in threads (the kernel releases the GIL); progress(fraction, message); cancel() stops early.
    say(done, total, item): the message after each finished item."""
    import os
    workers = workers or max(1, min((os.cpu_count() or 2) - 1, 8))
    out = [None] * len(items)
    if not ls_kernel.is_compiled():
        _say(progress, base, "Preparing the time-stepping solver (compiled once per session)…")
    ls_kernel.compiled()                          # compile once, before the threads
    if say is not None:
        _say(progress, base, say(0, len(items), None))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {}
        it = iter(enumerate(items))
        done = 0
        for _ in range(workers):
            nxt = next(it, None)
            if nxt is not None:
                futs[ex.submit(fn, nxt[1])] = nxt[0]
        while futs:
            from concurrent.futures import FIRST_COMPLETED, wait
            fin, _ = wait(list(futs), return_when=FIRST_COMPLETED)
            for fu in fin:
                k = futs.pop(fu)
                out[k] = fu.result()
                done += 1
                _say(progress, base + span * done / len(items), say(done, len(items), items[k]) if say else None)
                if cancel is not None and cancel():
                    continue
                nxt = next(it, None)
                if nxt is not None:
                    futs[ex.submit(fn, nxt[1])] = nxt[0]
    return out


def _strip(p):
    return {k: v for k, v in p.items() if k not in ("x", "u", "i", "v", "fl", "Tv")} if p else None


def _freq_say(prefix: str, what: str = "frequencies"):
    def say(done, total, f):
        last = f" (last {f:.0f} Hz)" if f is not None else ""
        return f"{prefix}{done} of {total} {what} done{last}"
    return say


def stepped_sine(sysm, freqs, vrms, spec, progress=None, cancel=None, base=0.0, span=1.0, prefix=None):
    pts = _parallel(lambda f0: _strip(sine_point(sysm, f0, vrms, spec.harmonics, spec.heating)), list(freqs),
                    spec.workers, progress, cancel, base, span,
                    say=_freq_say(prefix if prefix is not None else f"Stepped sine at {vrms:g} V: "))
    return [p for p in pts if p is not None]


def _table(pts, sysm):
    """Stepped-sine points -> arrays."""
    if not pts:
        return {}
    nc = sysm.nc
    out = {"f": np.array([p["f"] for p in pts]), "spl": np.array([p["spl"] for p in pts]),
           "spl_lin": np.array([p["spl_lin"] for p in pts]),
           "spl_fit": np.array([p["spl_fit"] for p in pts]), "thd": np.array([p["thd"] for p in pts]),
           "harm_db": np.array([p["harm_db"] for p in pts]), "harm_pct": np.array([p["harm_pct"] for p in pts]),
           "x_dc": np.array([p["x_dc"] for p in pts]).reshape(len(pts), nc),
           "x_peak": np.array([p["x_peak"] for p in pts]).reshape(len(pts), nc),
           "i_rms": np.array([p["i_rms"] for p in pts]).reshape(len(pts), nc),
           "power": np.array([p["power"] for p in pts]).reshape(len(pts), nc),
           "T_coil": np.array([p["T_coil"] for p in pts]).reshape(len(pts), nc),
           "settled": np.array([p["settled"] for p in pts]),
           "beyond": sorted({lab for p in pts for lab in p["beyond"]})}
    names = sorted({n for p in pts for n in p["port"]})
    out["port"] = {n: np.array([p["port"].get(n, np.nan) for p in pts]) for n in names}
    return out


# ---------------------------------------------------------------------------------------------------- analyses
LOAD_FIT_WARN = 0.2     # worst relative error of the load fit above which the results carry a warning


def analyse(sysm: LSSystem, spec: LSSpec, progress=None, cancel=None) -> dict:
    """Run one analysis; returns a JSON/npz-friendly dict (see the module notes)."""
    t0 = time.time()
    lo, hi = default_band(sysm, spec)
    res = {"analysis": spec.analysis, "spec": spec.to_dict(), "labels": list(sysm.labels),
           "kinds": list(sysm.kinds), "warnings": list(sysm.warnings) + _driver_warnings(sysm),
           "load": {"order": sysm.load.order, "max_err": sysm.load.max_err, "passive": sysm.load.passive},
           "band": [lo, hi]}
    a = spec.analysis
    if (sysm.load.max_err or 0.0) > LOAD_FIT_WARN:
        res["warnings"].append(
            f"The model of the box's air load fits this run only to within {100 * sysm.load.max_err:.0f} % (worst "
            f"point), so absolute levels and excursions can be off by several dB; compression and distortion are "
            f"measured against the same model and stay meaningful")
    if a in ("sine", "levels", "maxspl") and 2 * hi > sysm.f[-1] * (1 + 1e-9):
        res["warnings"].append(
            f"Above {sysm.f[-1] / 2:.0f} Hz the 2nd harmonic is past the run's top frequency "
            f"({sysm.f[-1]:.0f} Hz): distortion there is partly or not known"
            + (" (max SPL there is set by the amplifier or the excursion only)" if a == "maxspl" else "")
            + ". Run to a higher frequency for THD across the whole band")
    if a == "sine":
        pts = stepped_sine(sysm, _grid(lo, hi, spec.ppo), spec.level, spec, progress, cancel)
        res["sine"] = _table(pts, sysm)
        res["xmax"] = _xmax(sysm)
    elif a == "levels":
        fr = spec.level_freqs or auto_level_freqs(sysm, lo, hi)
        grid = _grid(lo, hi, spec.ppo)
        res["levels"] = []
        nL = len(spec.levels)
        for q, L in enumerate(spec.levels):
            if cancel is not None and cancel():
                break
            pts = stepped_sine(sysm, grid, L, spec, progress, cancel, q / nL, 1.0 / nL,
                               prefix=f"Level {q + 1} of {nL} ({L:g} V): ")
            res["levels"].append({"level": L, "sine": _table(pts, sysm)})
        res["level_freqs"] = list(fr)
        res["vs_level"] = _vs_level(res["levels"], fr)
        res["xmax"] = _xmax(sysm)
    elif a == "maxspl":
        res["maxspl"] = max_spl(sysm, _grid(lo, hi, spec.ppo), spec, progress, cancel)
    elif a == "twotone":
        res["twotone"] = two_tone(sysm, spec, lo, hi, progress, cancel)
    elif a == "multitone":
        res["multitone"] = multitone(sysm, spec, lo, hi, progress, cancel)
    elif a == "noise":
        res["noise"] = noise(sysm, spec, lo, hi, progress, cancel)
    elif a == "wav":
        res["wav"] = auralise(sysm, spec, progress, cancel)
    else:
        raise ValueError(f"unknown analysis '{a}'")
    res["seconds"] = time.time() - t0
    return res


def _driver_warnings(sysm):
    out, bare = [], []
    for d, lab, kind in zip(sysm.drivers, sysm.labels, sysm.kinds):
        if kind == "plug":
            continue
        for w in dls.warnings(d):
            out.append(f"{lab}: {w}")
        if not getattr(d, "large_signal", None):
            bare.append(lab)
    if bare:          # one note for all of them (a box with two radiators would otherwise repeat it three times)
        out.append(f"{', '.join(bare)}: no large-signal data: Bl, Kms and Le stay at their small-signal values "
                   "(only heating and port compression can show)")
    return out


def _xmax(sysm):
    return {lab: (float(d.Xmax) * 1e3 if getattr(d, "Xmax", None) else None)
            for d, lab, k in zip(sysm.drivers, sysm.labels, sysm.kinds) if k != "plug"}


def auto_level_freqs(sysm: LSSystem, lo, hi):
    """Three frequencies for the level study: near the bottom of the band, the lowest impedance peak region and
    the middle of the band (geometric)."""
    f = np.array([lo * 1.25, math.sqrt(lo * hi), min(hi, lo * 4)])
    return sorted({round(float(v), 1) for v in f})


def _vs_level(levels, freqs):
    out = {"f": list(freqs), "level": [L["level"] for L in levels], "spl": [], "spl_lin": [], "spl_fit": [],
           "thd": [], "x_peak": []}
    for fq in freqs:
        row = {"spl": [], "spl_lin": [], "spl_fit": [], "thd": [], "x_peak": []}
        for L in levels:
            s = L["sine"]
            if not s:
                for k in row:
                    row[k].append(np.nan)
                continue
            q = int(np.argmin(np.abs(np.log(s["f"] / fq))))
            row["spl"].append(float(s["spl"][q]))
            row["spl_lin"].append(float(s["spl_lin"][q]))
            row["spl_fit"].append(float((s.get("spl_fit") if s.get("spl_fit") is not None else s["spl_lin"])[q]))
            row["thd"].append(float(s["thd"][q]))
            row["x_peak"].append(float(np.max(s["x_peak"][q])))
        for k in row:
            out[k].append(row[k])
    return out


def compression_db(vl: dict, n: int) -> np.ndarray:
    """Compression (dB, output below the small-signal prediction) of the level study's n-th frequency, per level.
    Measured against the linear response with the fitted load the stepper uses ("spl_fit"), so a linear driver
    reads 0 dB at every level; results stored before that field fall back to the sampled-load "spl_lin"."""
    ref = vl.get("spl_fit") or vl["spl_lin"]
    return np.asarray(ref[n], float) - np.asarray(vl["spl"][n], float)


def max_spl(sysm, freqs, spec, progress=None, cancel=None):
    """Per frequency the amplifier level (bisection in log V) where THD reaches spec.thd_limit, capped at
    spec.v_max: the SPL there, the level, the THD, what limited it (THD / amplifier / excursion beyond the data)."""
    lim = spec.thd_limit

    def ok(p):
        # THD unknown (every harmonic above the run's top frequency): only the amplifier and the excursion limit
        return (not np.isfinite(p["thd"]) or p["thd"] < lim) and not p["beyond"]

    def one(f0):
        def at(v):
            return sine_point(sysm, f0, v, spec.harmonics, False)
        v_lo, p_lo = None, None
        v = min(1.0, spec.v_max)
        p = at(v)
        while ok(p) and v < spec.v_max:
            v_lo, p_lo = v, p
            v = min(v * 10 ** (3 / 20), spec.v_max)            # +3 dB steps
            p = at(v)
            if v >= spec.v_max:
                break
        if ok(p):
            return {"f": f0, "v": v, "spl": p["spl"], "thd": p["thd"], "limit": "amplifier",
                    "x_peak": float(np.max(p["x_peak"]))}
        if v_lo is None:
            return {"f": f0, "v": v, "spl": p["spl"], "thd": p["thd"],
                    "limit": "excursion" if p["beyond"] else "thd", "x_peak": float(np.max(p["x_peak"]))}
        v_hi = v
        for _ in range(5):
            vm = math.sqrt(v_lo * v_hi)
            pm = at(vm)
            if ok(pm):
                v_lo, p_lo = vm, pm
            else:
                v_hi = vm
        return {"f": f0, "v": v_lo, "spl": p_lo["spl"], "thd": p_lo["thd"],
                "limit": "excursion" if p["beyond"] else "thd", "x_peak": float(np.max(p_lo["x_peak"]))}
    pts = _parallel(one, list(freqs), spec.workers, progress, cancel,
                    say=_freq_say(f"Max SPL (searching the level for {spec.thd_limit:g} % THD): "))
    pts = [p for p in pts if p]
    return {"f": [p["f"] for p in pts], "spl": [float(p["spl"]) for p in pts], "v": [p["v"] for p in pts],
            "thd": [p["thd"] for p in pts], "limit": [p["limit"] for p in pts],
            "x_peak": [p["x_peak"] for p in pts], "thd_limit": lim}


# --------------------------------------------------------------------------------------------------- two tone
def two_tone(sysm, spec, lo, hi, progress=None, cancel=None):
    """IEC 60268-5 style intermodulation: f1 (low) at ratio x the amplitude of f2 (high), total rms = level.
    f2 sits on half-integer multiples of f1 so its sidebands never coincide with f1's harmonics."""
    f1 = spec.f1 or auto_f1(sysm, lo)
    r = spec.ratio
    v1 = spec.level * r / math.sqrt(1 + r * r)
    v2 = spec.level / math.sqrt(1 + r * r)
    cands = _grid(max(4 * f1, lo), hi, spec.ppo)
    f2s = sorted({(math.floor(c / f1) + 0.5) * f1 for c in cands})

    def one(f2):
        raw = sine_point(sysm, f1, 0.0, 2, False, tones=[(f1, v1), (f2, v2)])
        base = f1 / 4.0
        n_per = raw["n_per"]
        U = raw["u"]
        N = U.shape[0] - U.shape[0] % n_per
        U = U[-N:]
        Uf = np.fft.rfft(U, axis=0) * 2.0 / N
        F = np.fft.rfftfreq(N, 1.0 / raw["fs"])
        want = {"f2": f2, "f2-f1": f2 - f1, "f2+f1": f2 + f1, "f2-2f1": f2 - 2 * f1, "f2+2f1": f2 + 2 * f1}
        P = {}
        for name, fq in want.items():
            b = int(round(fq / (raw["fs"] / N)))
            Hq = _interp_c(sysm.f, sysm.Hon, [fq], sysm.tau)[0]
            P[name] = complex(Hq @ Uf[b]) if np.all(np.isfinite(Hq)) else np.nan
        p2 = abs(P["f2"])
        d2 = math.hypot(abs(P["f2-f1"]), abs(P["f2+f1"])) if np.isfinite(abs(P["f2+f1"])) else abs(P["f2-f1"])
        d3 = math.hypot(abs(P["f2-2f1"]), abs(P["f2+2f1"])) if np.isfinite(abs(P["f2+2f1"])) else abs(P["f2-2f1"])
        return {"f2": f2, "imd2": 100 * d2 / p2, "imd3": 100 * d3 / p2,
                "spl2": 20 * math.log10(p2 / SQ2 / P_REF + 1e-30), "settled": raw["settled"]}
    pts = [p for p in _parallel(one, f2s, spec.workers, progress, cancel,
                                say=_freq_say(f"Two-tone IMD (f1 = {f1:.0f} Hz): ", "upper tones")) if p]
    return {"f1": f1, "ratio": r, "f2": [p["f2"] for p in pts], "imd2": [p["imd2"] for p in pts],
            "imd3": [p["imd3"] for p in pts], "spl2": [p["spl2"] for p in pts]}


def auto_f1(sysm, lo):
    """The low tone: the lowest impedance peak of the first driver (where excursion is high), else 1.5 x the
    bottom of the band."""
    for k in range(sysm.nc):
        if sysm.act[k]:
            d = sysm.drivers[k]
            U, _ = sysm.linear(sysm.f)
            w = 2 * np.pi * sysm.f
            x = np.abs(U[:, k]) / w
            q = int(np.argmax(x[sysm.f >= lo])) + int(np.argmax(sysm.f >= lo))
            return float(max(sysm.f[q], lo))
    return 1.5 * lo


# --------------------------------------------------------------------------------------------------- multitone
def multitone(sysm, spec, lo, hi, progress=None, cancel=None):
    """A comb of tones (about 1/3 octave apart, random phases, total rms = level); the response at every other
    frequency bin is distortion. Returns the fundamental and the distortion spectra (SPL per bin) and the
    distortion averaged per third octave relative to the fundamental there (MTND, dB)."""
    rng = np.random.default_rng(7)
    df = lo / 8.0
    k_lo, k_hi = int(round(lo / df)), int(round(hi / df))
    ks = sorted({int(round(v)) | 1 for v in np.geomspace(k_lo, k_hi, max(4, int(math.log2(hi / lo) * 3) + 1))})
    tones = [(k * df, spec.level / math.sqrt(len(ks))) for k in ks]
    fs = max(SAMPLES_PER_HARMONIC * 3 * hi, sysm.min_fs())
    n_per = int(math.ceil(fs / df))
    fs = n_per * df
    h = 1.0 / fs
    disc = sysm.disc(h)
    ph = rng.uniform(0, 2 * np.pi, len(tones))
    amps = [SQ2 * vr * np.nan_to_num(_interp_c(sysm.f, sysm.T, [fq], 0.0)[0]) * np.exp(1j * p)
            for (fq, vr), p in zip(tones, ph)]
    state, xi = sysm.new_state()
    U_last = None
    n_rep = int(max(3, math.ceil(1.0 * df)))
    _say(progress, 0.0, f"Multitone: {len(tones)} tones, settling window 1 of {n_rep}")
    for rep in range(n_rep):     # settle: whole windows, at least three
        t = (rep * n_per + 1 + np.arange(n_per)) / fs
        env = np.minimum(1.0, t / (2.0 / lo)) if rep == 0 else np.ones_like(t)
        V = np.zeros((n_per, sysm.nc))
        for (fq, _), a in zip(tones, amps):
            V += env[:, None] * np.real(a[None, :] * np.exp(2j * np.pi * fq * t)[:, None])
        x, u, i, fl, Tv, v, nf = sysm.step(V, h, state, xi, disc, heating=False)
        U_last = u
        _say(progress, 0.95 * (rep + 1) / n_rep,
             f"Multitone: {len(tones)} tones, settling window {min(rep + 2, n_rep)} of {n_rep}")
        if cancel is not None and cancel():
            break
    Uf = np.fft.rfft(U_last, axis=0) * 2.0 / n_per
    F = np.arange(Uf.shape[0]) * df
    keep = (F >= df) & (F <= sysm.f[-1])
    Fk = F[keep]
    H = _interp_c(sysm.f, sysm.Hon, Fk, sysm.tau)
    P = np.einsum("fk,fk->f", H, Uf[keep])
    tone_bins = np.isin(np.round(Fk / df).astype(int), ks)
    spl = 20 * np.log10(np.abs(P) / SQ2 / P_REF + 1e-30)
    bands = []
    fc = 1000 * 2.0 ** (np.arange(-30, 13) / 3)
    for c in fc[(fc >= lo) & (fc <= hi)]:
        sel = (Fk >= c / 2 ** (1 / 6)) & (Fk < c * 2 ** (1 / 6))
        t_sel, d_sel = sel & tone_bins, sel & ~tone_bins
        if t_sel.any() and d_sel.any():
            pt = np.mean(np.abs(P[t_sel]) ** 2)
            pd = np.mean(np.abs(P[d_sel]) ** 2) * (d_sel.sum() / max(t_sel.sum(), 1))
            bands.append((float(c), float(10 * np.log10(pd / pt + 1e-30))))
    return {"f": Fk.tolist(), "spl": spl.tolist(), "tone": tone_bins.tolist(),
            "band_f": [b[0] for b in bands], "mtnd_db": [b[1] for b in bands], "n_tones": len(ks)}


# ------------------------------------------------------------------------------------------------------ noise
def pink_noise(n, fs, lo, hi, seed=3, crest=2.0):
    """Pink noise band-limited to [lo, hi] (2nd-order edges), unit rms, peaks clipped at crest x rms (IEC
    60268-1's program simulation noise has a crest factor of about 2)."""
    rng = np.random.default_rng(seed)
    nfft = int(2 ** math.ceil(math.log2(n)))
    F = np.fft.rfftfreq(nfft, 1.0 / fs)
    s = 1j * np.maximum(F, 1e-9)
    hp = (s / lo) ** 2 / ((s / lo) ** 2 + SQ2 * s / lo + 1)
    lp = 1.0 / ((s / hi) ** 2 + SQ2 * s / hi + 1)
    X = (rng.normal(size=len(F)) + 1j * rng.normal(size=len(F))) / np.sqrt(np.maximum(F, lo / 4)) * hp * lp
    X[0] = 0
    x = np.fft.irfft(X, nfft)[:n]
    x /= np.sqrt(np.mean(x ** 2))
    x = np.clip(x, -crest, crest)
    return x / np.sqrt(np.mean(x ** 2))


def _drive_signal(sysm, sig, fs):
    """Per-cone coil voltage (nsteps, nc) for an amplifier signal: through each coil's transfer T (FFT)."""
    n = len(sig)
    nfft = int(2 ** math.ceil(math.log2(n)))
    F = np.fft.rfftfreq(nfft, 1.0 / fs)
    S = np.fft.rfft(sig, nfft)
    T = np.nan_to_num(_interp_c(sysm.f, sysm.T, np.maximum(F, 1e-9), 0.0))
    V = np.fft.irfft(S[:, None] * T, nfft, axis=0)[:n]
    return V


def noise(sysm, spec, lo, hi, progress=None, cancel=None):
    """Pink noise at spec.level (V rms) for spec.duration seconds (heating sped up by spec.accel): coil
    temperature vs time, and the third-octave SPL of the last 2 s against the linear prediction at the same input
    (power compression)."""
    fs = max(SAMPLES_PER_HARMONIC * hi / 2, sysm.min_fs(), 8000.0)
    h = 1.0 / fs
    n = int(spec.duration * fs)
    sig = spec.level * pink_noise(n, fs, lo, hi)
    V = _drive_signal(sysm, sig, fs)
    disc = sysm.disc(h)
    state, xi = sysm.new_state()
    blk = int(fs)                                   # one second per call
    T_t, Tm, xs, us = [], [], [], []
    tail = int(min(2.0, spec.duration / 2) * fs)
    U_tail = []
    xpk = np.zeros(sysm.nc)
    for s0 in range(0, n, blk):
        if cancel is not None and cancel():
            break
        x, u, i, fl, Tv, v, nf = sysm.step(V[s0:s0 + blk], h, state, xi, disc, spec.accel)
        T_t.append(Tv[::max(1, len(Tv) // 20)])
        xpk = np.maximum(xpk, np.abs(x).max(axis=0))
        xs.append(x.mean(axis=0))
        if s0 + blk > n - tail:
            U_tail.append(u[max(0, (n - tail) - s0):])
        _say(progress, min(1.0, (s0 + blk) / n),
             f"Pink noise: {min(s0 + blk, n) / fs:.0f} of {n / fs:.0f} s of signal simulated "
             f"(heating × {spec.accel:g}: {min(s0 + blk, n) / fs * spec.accel / 60:.1f} min of use)")
    Tt = np.concatenate(T_t) if T_t else np.zeros((0, sysm.nc))
    t = np.linspace(0, spec.duration * spec.accel, len(Tt))
    out = {"t": t.tolist(), "Tv": Tt.tolist(), "x_peak": (xpk * 1e3).tolist(), "accel": spec.accel,
           "x_dc": (np.array(xs[-1]) * 1e3).tolist() if xs else []}
    if U_tail:
        U = np.concatenate(U_tail)
        m = len(U)
        p = sysm.pressure_of(U, fs, None)
        # linear prediction of the same tail
        nfft = int(2 ** math.ceil(math.log2(m)))
        F = np.fft.rfftfreq(nfft, 1.0 / fs)
        S = np.fft.rfft(sig[-m:], nfft)
        _, pl = sysm.linear(np.clip(F, sysm.f[0], sysm.f[-1]), 1.0, fitted=True)    # the stepper's own load
        pl = np.where((F >= sysm.f[0]) & (F <= sysm.f[-1]), pl, 0)
        plin = np.fft.irfft(S * pl, nfft)[:m]
        fc = 1000 * 2.0 ** (np.arange(-30, 13) / 3)
        fc = fc[(fc >= lo) & (fc <= hi)]
        Pn, Pl = np.abs(np.fft.rfft(p, nfft)) ** 2, np.abs(np.fft.rfft(plin, nfft)) ** 2
        comp = []
        for c in fc:
            sel = (F >= c / 2 ** (1 / 6)) & (F < c * 2 ** (1 / 6))
            if sel.any() and Pl[sel].sum() > 0:
                # positive = output below the linear prediction, as in the level study
                comp.append(float(10 * np.log10(Pl[sel].sum() / max(Pn[sel].sum(), 1e-300))))
            else:
                comp.append(float("nan"))
        out.update({"band_f": fc.tolist(), "compression_db": comp,
                    "spl_rms": float(20 * np.log10(np.sqrt(np.mean(p ** 2)) / P_REF + 1e-30)),
                    "spl_rms_lin": float(20 * np.log10(np.sqrt(np.mean(plin ** 2)) / P_REF + 1e-30))})
    return out


# -------------------------------------------------------------------------------------------------- auralise
def auralise(sysm, spec, progress=None, cancel=None, out_dir=None):
    """A WAV clip through the model at spec.level (V rms of the clip at the amplifier): the on-axis pressure at
    1 m, linear and with all nonlinearities, and with each one alone. Returns {variant: (fs, samples)}; written
    as WAV files by save()."""
    from scipy.io import wavfile
    fs_in, data = wavfile.read(spec.wav_path)
    data = np.asarray(data, float)
    if data.ndim > 1:
        data = data.mean(axis=1)
    data = data[: int(spec.wav_seconds * fs_in)]
    rms = np.sqrt(np.mean(data ** 2)) or 1.0
    sig = spec.level * data / rms
    fs = float(fs_in)
    while fs < max(sysm.min_fs(), 32 * min(sysm.f[-1], 2000.0)):
        fs *= 2
    up = int(round(fs / fs_in))
    if up > 1:
        from scipy.signal import resample_poly
        sig = resample_poly(sig, up, 1)
    variants = [("linear", {k: False for k in NONLIN}), ("all", {k: True for k in NONLIN})]
    for k in NONLIN:
        if _has_effect(sysm, k):
            variants.append((k, {q: (q == k) for q in NONLIN}))
    out = {}
    for q, (name, flags) in enumerate(variants):
        if cancel is not None and cancel():
            break
        _say(progress, q / len(variants), f"WAV: rendering '{name}' ({q + 1} of {len(variants)} versions)")
        s2 = LSSystem(sysm.f, sysm.Za, sysm.Hon, sysm.drivers, sysm.kinds, sysm.labels, sysm.T, list(sysm.dM),
                      sysm.Gu, sysm.probe_names, sysm.p_cd, flags, sysm.load, sysm.plug_area, sysm.port_k, sysm.tau)
        V = _drive_signal(s2, sig, fs)
        state, xi = s2.new_state()
        x, u, i, fl, Tv, v, nf = s2.step(V, 1.0 / fs, state, xi, s2.disc(1.0 / fs))
        # compression drivers: linear, added in the frequency domain
        n = len(sig)
        nfft = int(2 ** math.ceil(math.log2(n)))
        F = np.fft.rfftfreq(nfft, 1.0 / fs)
        extra = np.fft.rfft(sig, nfft) * np.nan_to_num(_interp_c(sysm.f, sysm.p_cd, np.maximum(F, 1e-9), sysm.tau))
        p = s2.pressure_of(u, fs, extra)
        if up > 1:
            from scipy.signal import resample_poly
            p = resample_poly(p, 1, up)
        out[name] = (int(fs_in), p)
        _say(progress, (q + 1) / len(variants))
    return {"variants": out, "fs": int(fs_in), "level": spec.level}


def _has_effect(sysm, key):
    if key == "port":
        return any(k == "plug" for k in sysm.kinds)
    if key == "thermal":
        return bool(sysm.th.any())
    if key in ("Bl", "Kms", "Le"):
        return any(getattr(d, "large_signal", None) and key in ((d.large_signal or {}).get("curves") or {})
                   for d in sysm.drivers)
    return False


# ------------------------------------------------------------------------------------------------- storage
def save(folder, name: str, res: dict) -> Path:
    """Store a result in the run's folder (large_signal/<name>.json, + WAVs for "wav")."""
    folder = Path(folder) / "large_signal"
    folder.mkdir(parents=True, exist_ok=True)
    res = dict(res)
    if "wav" in res:
        from scipy.io import wavfile
        files = {}
        peak = max((np.abs(p).max() for _, p in res["wav"]["variants"].values()), default=1.0) or 1.0
        for k, (fs, p) in res["wav"]["variants"].items():
            fn = folder / f"{name}_{k}.wav"
            wavfile.write(fn, fs, (0.89 * p / peak).astype(np.float32))
            files[k] = fn.name
        res["wav"] = {"files": files, "fs": res["wav"]["fs"], "level": res["wav"]["level"],
                      "peak_pa": float(peak)}
    path = folder / f"{name}.json"
    path.write_text(json.dumps(_jsonable(res), indent=1))
    return path


def load_results(folder) -> dict:
    """{name: result} stored for a run."""
    folder = Path(folder) / "large_signal"
    out = {}
    if folder.is_dir():
        for p in sorted(folder.glob("*.json")):
            try:
                out[p.stem] = json.loads(p.read_text())
            except (OSError, ValueError):
                pass
    return out


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, np.ndarray):
        return _jsonable(o.tolist())
    if isinstance(o, (np.floating, float)):
        v = float(o)
        return v if math.isfinite(v) else None
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, complex):
        return [o.real, o.imag]
    return o


def run(doc, run_id: str, spec: LSSpec, lib=None, name: str | None = None, progress=None, cancel=None) -> tuple:
    """Build the system of a stored run, analyze, store the result in the run's folder. (result, path)"""
    if spec.analysis == "wav":         # before the slow load fit: a missing clip is the user's to fix
        wp = (spec.wav_path or "").strip()
        if not wp:
            raise ValueError("pick a music clip (a WAV file) to play through the model first")
        if not Path(wp).is_file():
            raise ValueError(f"the music clip {wp} is not there (moved or renamed?)")
    sysm = from_run(doc, run_id, lib, spec.nonlin, spec.port_k, estimate_missing=spec.estimate_missing,
                    progress=progress)
    res = analyse(sysm, spec, progress, cancel)
    name = name or f"{spec.analysis}_{time.strftime('%Y%m%d-%H%M%S')}"
    path = save(doc.results_dir(run_id), name, res)
    return res, path
