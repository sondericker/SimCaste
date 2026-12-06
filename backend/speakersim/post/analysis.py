"""Scientific analysis of an evaluated response (output of post.response.evaluate).

Everything here is post-processing: instant, drive-dependent, no FEM solve.
Amplitudes are rms (drive voltage is rms, e.g. 2.83 V); excursion and port
velocity are reported as PEAK (= rms * sqrt 2) since that is what Xmax and
port-noise limits refer to.

Sections
  frequency  SPL, phase, group delay, minimum phase, excess phase / group delay
  directivity  CTA-2034-A spinorama (On-axis, Listening Window, Early
             Reflections, Sound Power, Predicted In-Room, SP DI / ER DI),
             true sound power + DI from the full sphere, -6 dB beamwidth,
             normalised polar maps
  electrical  impedance (mag, phase, R, X), current, real/apparent power,
             acoustic power, efficiency
  mechanical  excursion, velocity, acceleration, Xmax margin
  ports      volume velocity, peak air velocity, Mach number, port SPL share
  limits     max SPL vs frequency (excursion / thermal / port velocity)
  time       impulse, step, energy-time curve, cumulative spectral decay
  metrics    F3/F6/F10, sensitivity, ripple, resonances (f, Q), Zmin, fb
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..constants import C0, P_REF, RHO0
from .response import impulse_response, spl

SQ2 = np.sqrt(2.0)


@dataclass
class AnalysisOptions:
    ref_band: tuple | None = None  # (f_lo, f_hi) for sensitivity / F3; default = upper third of range (log)
    port_velocity_limit: float = 17.0  # m/s peak (~5 % Mach): onset of audible port noise
    thermal_power: dict = field(default_factory=dict)  # driver label -> W (default: driver power_aes)
    smoothing_oct: float = 0.0  # fractional-octave smoothing applied to magnitude curves (0 = none)
    csd_slices: int = 40
    csd_span_ms: float | None = None  # default: scales with lowest frequency


def _db_pow_avg(curves):
    """Power average of complex pressures (list/array over first axis) -> dB SPL."""
    c = np.asarray(curves)
    return 10 * np.log10(np.mean(np.abs(c) ** 2, axis=0) / P_REF ** 2 + 1e-30)


def smooth_oct(f, y_db, frac):
    """Fractional-octave smoothing of a dB curve (power domain, rectangular window in log f)."""
    if not frac:
        return y_db
    from .refine import log_weights
    p = 10 ** (np.asarray(y_db) / 10)
    lf = np.log2(f)
    wt = log_weights(f)          # extra points around sharp resonances must not count extra
    out = np.empty_like(p)
    half = frac / 2
    for i, x in enumerate(lf):
        m = (lf >= x - half) & (lf <= x + half)
        out[i] = np.average(p[m], weights=wt[m])
    return 10 * np.log10(out)


def minimum_phase(f, mag):
    """Minimum phase (rad) from magnitude on a log-spaced grid via the real cepstrum
    on a dense linear grid (magnitude held flat outside the simulated band)."""
    fmax = f[-1]
    # linear grid 0..2 fmax with a step <= f0/16 so the lowest octave is well resolved
    n = 2 ** int(np.ceil(np.log2(64 * fmax / f[0])))
    n = min(max(n, 4096), 2 ** 20)
    fl = np.linspace(0, 2 * fmax, n // 2 + 1)
    lmag = np.log(np.maximum(mag, 1e-12))
    lm = np.interp(fl, f, lmag)
    # continue the end slopes (log-log) outside the band: a roll-off that is cut
    # off flat would add a spurious all-pass-like phase error near the band edges
    for sl, ends in ((slice(0, 4), "lo"), (slice(-4, None), "hi")):
        x, y = np.log(f[sl]), lmag[sl]
        k = np.polyfit(x, y, 1)[0]
        if ends == "lo":
            m = (fl < f[0]) & (fl > 0)
            lm[m] = lmag[0] + k * (np.log(fl[m]) - np.log(f[0]))
            lm[0] = lm[1] if len(lm) > 1 else lm[0]
        else:
            m = fl > f[-1]
            lm[m] = lmag[-1] + min(k, 0.0) * (np.log(fl[m]) - np.log(f[-1]))
    lm = np.maximum(lm, np.log(1e-12))
    full = np.r_[lm, lm[-2:0:-1]]
    cep = np.fft.ifft(full).real
    win = np.zeros(n)
    win[0] = 1
    win[1:n // 2] = 2
    win[n // 2] = 1
    mp = np.fft.fft(cep * win)
    return np.interp(f, fl, np.unwrap(np.angle(np.exp(mp[:n // 2 + 1]))))


def group_delay(f, phase_unwrapped):
    return -np.gradient(phase_unwrapped, 2 * np.pi * f)


# --------------------------------------------------------------------------- directivity
def _arc_index(angles, a):
    i = int(np.argmin(np.abs(((angles - a) + 180) % 360 - 180)))
    return i


def spinorama(res: dict) -> dict:
    """CTA-2034-A curves from the horizontal / vertical orbits.

    Listening window: 0, +-10 V, +-10/20/30 H.  Early reflections: mean of
    floor (V -20,-30,-40), ceiling (V 40,50,60), front wall (H 0,+-10..30),
    side walls (H +-40..80), rear wall (H 180, +-90) groups.  Sound power: the
    true radiated power from the full sphere when available, otherwise the
    standard's area-weighted orbit estimate.  PIR = 0.12 LW + 0.44 ER + 0.44 SP
    (power weights).  Values are power averages (dB)."""
    ang = np.asarray(res["angles"])
    H, V = np.asarray(res["horizontal"]), np.asarray(res["vertical"])
    h = lambda a: H[_arc_index(ang, a)]  # noqa: E731
    v = lambda a: V[_arc_index(ang, a)]  # noqa: E731
    on = res["on_axis"]
    lw = _db_pow_avg([on, v(10), v(-10), h(10), h(-10), h(20), h(-20), h(30), h(-30)])
    groups = {
        "Floor bounce": _db_pow_avg([v(-20), v(-30), v(-40)]),
        "Ceiling bounce": _db_pow_avg([v(40), v(50), v(60)]),
        "Front wall": _db_pow_avg([on, h(10), h(-10), h(20), h(-20), h(30), h(-30)]),
        "Side walls": _db_pow_avg([h(a) for a in (40, 50, 60, 70, 80, -40, -50, -60, -70, -80)]),
        "Rear wall": _db_pow_avg([h(90), h(-90), h(180)]),
    }
    er = 10 * np.log10(np.mean([10 ** (g / 10) for g in groups.values()], axis=0))
    sph = res.get("sphere")
    if sph is not None and len(sph):
        sp_db = _db_pow_avg(sph)
        sp_method = "full sphere"
    else:
        # CTA-2034 orbit weighting (sin-of-polar-angle area weights over both orbits)
        w = np.abs(np.sin(np.radians(np.where(np.abs(ang) <= 90, 90 - np.abs(ang), np.abs(ang) - 90)))) + 1e-3
        pw = (np.sum(w[:, None] * np.abs(H) ** 2, 0) + np.sum(w[:, None] * np.abs(V) ** 2, 0)) / (2 * w.sum())
        sp_db = 10 * np.log10(pw / P_REF ** 2 + 1e-30)
        sp_method = "orbit-weighted estimate"
    pir = 10 * np.log10(0.12 * 10 ** (lw / 10) + 0.44 * 10 ** (er / 10) + 0.44 * 10 ** (sp_db / 10))
    return {"on_axis": spl(on), "listening_window": lw, "early_reflections": er, "er_groups": groups,
            "sound_power": sp_db, "pir": pir, "sp_di": lw - sp_db, "er_di": lw - er,
            "di": spl(on) - sp_db, "sound_power_method": sp_method}


def beamwidth(f, angles, arc, level_db=-6.0):
    """Full angle where the response (normalised to on-axis) first drops below level_db, per frequency."""
    ang = np.asarray(angles)
    i0 = _arc_index(ang, 0.0)
    on = np.abs(arc[i0])
    norm = 20 * np.log10(np.abs(arc) / (on[None] + 1e-30) + 1e-30)
    out = np.full(len(f), 360.0)
    order = np.argsort(ang)
    a_s = ang[order]
    for j in range(len(f)):
        y = norm[order, j]
        pos = a_s >= 0
        neg = a_s <= 0
        edges = []
        for side, (aa, yy) in enumerate(((a_s[pos], y[pos]), (-a_s[neg][::-1], y[neg][::-1]))):
            idx = np.where(yy < level_db)[0]
            if len(idx) == 0:
                edges.append(180.0)
                continue
            k = idx[0]
            if k == 0:
                edges.append(0.0)
                continue
            a0, a1, y0, y1 = aa[k - 1], aa[k], yy[k - 1], yy[k]
            edges.append(a0 + (level_db - y0) * (a1 - a0) / (y1 - y0 + 1e-30))
        out[j] = edges[0] + edges[1]
    return np.minimum(out, 360.0)


def polar_map(angles, arc):
    """Normalised (to on-axis) SPL map, angles x freq, dB."""
    i0 = _arc_index(np.asarray(angles), 0.0)
    return 20 * np.log10(np.abs(arc) / (np.abs(arc[i0])[None] + 1e-30) + 1e-30)


# --------------------------------------------------------------------------- metrics
def find_resonances(f, y, kind="max", prominence=0.15):
    """Peaks (or dips) of a positive curve with -3 dB (1/sqrt2) bandwidth Q estimate.
    Returns list of dicts {f, value, Q}."""
    f = np.asarray(f, float)
    y = np.asarray(y, float)
    ok = np.isfinite(y) & np.isfinite(f) & (f > 0)
    if ok.sum() < 3:
        return []
    f, y = f[ok], np.maximum(y[ok], 1e-30)
    z = y if kind == "max" else 1.0 / y
    out = []
    lz = np.log(z)
    for i in range(1, len(z) - 1):
        if z[i] >= z[i - 1] and z[i] > z[i + 1]:
            # prominence in log units vs the lower of the neighbouring minima
            left = lz[:i].min() if i else lz[i]
            right = lz[i + 1:].min()
            if lz[i] - max(left, right) < prominence:
                continue
            # parabolic refinement in log f
            x = np.log(f[i - 1:i + 2])
            try:
                a, b, c = np.polyfit(x, lz[i - 1:i + 2], 2)
            except (np.linalg.LinAlgError, ValueError):
                a, b, c = 0.0, 0.0, lz[i]
            fp = float(np.exp(-b / (2 * a))) if a < 0 else float(f[i])
            zp = float(np.exp(c - b * b / (4 * a))) if a < 0 else float(z[i])
            half = zp / SQ2
            fl = _cross(f[:i + 1][::-1], z[:i + 1][::-1], half)
            fh = _cross(f[i:], z[i:], half)
            Q = fp / (fh - fl) if fl and fh and fh > fl else None
            out.append({"f": fp, "value": zp if kind == "max" else 1 / zp, "Q": Q})
    return out


def _cross(f, z, level):
    for k in range(1, len(z)):
        if z[k] < level <= z[k - 1] or z[k] > level >= z[k - 1]:
            return float(np.exp(np.interp(np.log(level), np.log([z[k - 1], z[k]])[::(1 if z[k] > z[k - 1] else -1)],
                                          np.log([f[k - 1], f[k]])[::(1 if z[k] > z[k - 1] else -1)])))
    return None


def corner_frequencies(f, spl_db, ref_band, drops=(3, 6, 10)):
    lo, hi = ref_band
    m = (f >= lo) & (f <= hi)
    from .refine import log_weights
    ref = float(np.average(spl_db[m], weights=log_weights(f)[m])) if m.any() else float(np.max(spl_db))
    out = {"reference_db": ref}
    i_start = int(np.argmax(m)) if m.any() else int(np.argmax(spl_db))
    for d in drops:
        level = ref - d
        fc = None
        for i in range(i_start, 0, -1):
            if spl_db[i - 1] < level <= spl_db[i]:
                fc = float(np.exp(np.interp(level, [spl_db[i - 1], spl_db[i]], np.log([f[i - 1], f[i]]))))
                break
        out[f"F{d}"] = fc
    out["ripple_db"] = float(np.ptp(spl_db[m])) if m.any() else None
    return out


# --------------------------------------------------------------------------- time domain
def time_domain(f, p, slices=40, span_ms=None):
    t, h, step = impulse_response(f, p)
    peak = np.argmax(np.abs(h))
    # energy-time curve: analytic-signal envelope in dB re peak
    from scipy.signal import hilbert
    env = np.abs(hilbert(h))
    etc = 20 * np.log10(env / (env.max() + 1e-30) + 1e-12)
    # cumulative spectral decay: right-sided windows starting at successive delays after the peak
    fs = 1 / (t[1] - t[0])
    span = (span_ms or min(300.0, 3.0 / f[0] * 1000)) / 1000  # ~3 periods of the lowest frequency
    # slices start at the impulse ONSET (first arrival), not the peak: truncating at the
    # peak would create a step that injects spurious low-frequency energy
    a = np.abs(h[:peak + 1])
    onset = int(np.argmax(a >= 0.02 * a.max()))
    onset = max(onset - int(0.001 * fs), 0)
    starts = onset + (np.linspace(0, span, slices) * fs).astype(int)
    n = len(h)
    fgrid = np.geomspace(f[0], 0.8 * f[-1], 200)  # above 0.8 fmax the band-limiting taper dominates
    csd = np.zeros((slices, len(fgrid)))
    rise = max(int(0.0005 * fs), 4)
    for k, s0 in enumerate(starts):
        seg = h.copy()
        seg[:s0] = 0
        r = np.arange(s0, min(s0 + rise, n))
        seg[r] *= 0.5 * (1 - np.cos(np.pi * (r - s0) / rise))  # short raised-cosine onset
        tail = np.arange(n)
        fade = tail > n * 0.9
        seg[fade] *= 0.5 * (1 + np.cos(np.pi * (tail[fade] - n * 0.9) / (n * 0.1)))
        S = np.fft.rfft(seg)
        fl = np.fft.rfftfreq(n, 1 / fs)
        csd[k] = 20 * np.log10(np.interp(fgrid, fl, np.abs(S)) + 1e-30)
    csd -= csd[0].max()
    return {"t": t - t[peak], "impulse": h / (np.abs(h).max() + 1e-30), "step": step / (np.abs(step).max() + 1e-30),
            "etc": etc, "csd_f": fgrid, "csd_t_ms": (starts - onset) / fs * 1000, "csd": csd}


# --------------------------------------------------------------------------- main entry
def analyze(res: dict, drivers: list, labels: list, opts: AnalysisOptions | None = None) -> dict:
    """drivers/labels: library Driver objects and source labels in source order."""
    opts = opts or AnalysisOptions()
    f = np.asarray(res["freqs"])
    w = 2 * np.pi * f
    on = res["on_axis"]
    A = {"freqs": f}
    if res.get("fem_fmax"):   # hybrid run: the 3D solver covers up to here, the analytic model above
        A["fem_fmax"] = float(res["fem_fmax"])
    A["channels"] = {}
    for name, ch in (res.get("channels") or {}).items():   # crossover channels (what the amplifier sees)
        Zc = np.asarray(ch["impedance"])
        A["channels"][name] = {"Z_mag": np.abs(Zc), "Z_phase_deg": np.degrees(np.angle(Zc)),
                               "current_A": np.abs(np.asarray(ch["current"])), "wiring": ch.get("wiring", ""),
                               "drivers": list(ch.get("drivers", []))}

    # ---- frequency response ---------------------------------------------------
    spl_on = spl(on)
    ph = np.unwrap(np.angle(on))
    mph = minimum_phase(f, np.abs(on))
    exc = ph - mph
    exc -= exc[0]
    A["frequency"] = {
        "spl": spl_on, "spl_smoothed": smooth_oct(f, spl_on, opts.smoothing_oct),
        "phase_deg": np.degrees(np.angle(on)), "phase_unwrapped_deg": np.degrees(ph),
        "min_phase_deg": np.degrees(mph), "excess_phase_deg": np.degrees(exc),
        "group_delay_ms": group_delay(f, ph) * 1e3, "excess_group_delay_ms": group_delay(f, exc) * 1e3,
        "contributions": {k: spl(v) for k, v in res["contrib_on_axis"].items()},
        "contributions_phase_deg": {k: np.degrees(np.angle(v)) for k, v in res["contrib_on_axis"].items()},
    }

    # ---- directivity ---------------------------------------------------------
    sp = spinorama(res)
    ang = np.asarray(res["angles"])
    A["directivity"] = {
        **sp,
        "angles": ang,
        "horizontal_map": polar_map(ang, res["horizontal"]),
        "vertical_map": polar_map(ang, res["vertical"]),
        "horizontal_spl": spl(np.asarray(res["horizontal"])),
        "vertical_spl": spl(np.asarray(res["vertical"])),
        "beamwidth_h": beamwidth(f, ang, np.asarray(res["horizontal"])),
        "beamwidth_v": beamwidth(f, ang, np.asarray(res["vertical"])),
    }
    sph = res.get("sphere")
    if sph is not None and len(sph):
        A["directivity"]["balloon_dirs"] = res["sphere_dirs"]
        A["directivity"]["balloon_spl"] = spl(sph)  # (n_dir, nf)

    # ---- acoustic power -------------------------------------------------------
    # W = 4 pi r^2 <|p|^2>/(rho c) at r = 1 m (curves are normalised to 1 m)
    omega = res.get("solid_angle", 4 * np.pi)  # 4pi free field, 2pi on the floor, ...
    W_ac = omega * 10 ** (sp["sound_power"] / 10) * P_REF ** 2 / (RHO0 * C0)
    A["acoustic"] = {"power_W": W_ac, "power_level_dB": 10 * np.log10(W_ac / 1e-12 + 1e-30)}

    # ---- electrical / mechanical per driver ----------------------------------
    A["drivers"] = {}
    P_tot = np.zeros(len(f))
    for lab, d in res["drivers"].items():
        drv = drivers[labels.index(lab)]
        Z = d["impedance"]
        I = d["current"]
        x_pk = np.abs(d["excursion"]) * SQ2
        P_el = np.real(d["voltage"] * np.conj(I))
        P_tot += P_el
        zres = find_resonances(f, np.abs(Z), "max")
        zmin_i = int(np.nanargmin(np.abs(Z)))
        A["drivers"][lab] = {
            "Z_mag": np.abs(Z), "Z_phase_deg": np.degrees(np.angle(Z)), "R": Z.real, "X": Z.imag,
            "current_A": np.abs(I), "power_W": P_el, "apparent_VA": np.abs(d["voltage"] * np.conj(I)),
            "excursion_mm": x_pk * 1e3, "velocity_ms": np.abs(d["velocity"]) * SQ2,
            "acceleration_g": np.abs(d["velocity"]) * SQ2 * w / 9.81,
            "xmax_mm": drv.Xmax * 1e3 if drv.Xmax else None,
            "xmax_margin_db": 20 * np.log10(drv.Xmax / np.maximum(x_pk, 1e-12)) if drv.Xmax else None,
            "impedance_peaks": zres, "Z_min": float(np.abs(Z)[zmin_i]), "Z_min_f": float(f[zmin_i]),
            "Re": drv.Re,
        }
    for P_cd in (res.get("cd_power") or {}).values():      # compression drivers: |V|^2 / R
        P_tot = P_tot + P_cd
    A["acoustic"]["electrical_power_W"] = P_tot
    A["acoustic"]["efficiency_pct"] = 100 * W_ac / np.maximum(P_tot, 1e-30)

    # ---- ports / probes -------------------------------------------------------
    A["ports"], A["probes"] = {}, {}
    # probes exist only in the 3D model: above the hybrid switchover they fade to zero (-600 dB), so mark that range
    # as "no data" (NaN) instead (graphs then stop where the 3D solver stops)
    cut = res.get("fem_fmax")
    bad = f > float(cut) / 1.12 if cut else np.zeros(len(f), bool)

    def _nan(x):
        x = np.array(x, dtype=float if not np.iscomplexobj(x) else complex, copy=True)
        if bad.any():
            x[..., bad] = np.nan
        return x
    for name, pr in res.get("probes", {}).items():
        if pr["kind"] == "disc":
            u_pk = np.abs(pr["u"]) * SQ2
            # far-field SPL of the port alone as a monopole into 4pi at 1 m (rms)
            p_port = 1j * w * RHO0 * pr["Q"] / (4 * np.pi)
            A["ports"][name] = {"Q": _nan(pr["Q"]), "velocity_peak_ms": _nan(u_pk), "mach": _nan(u_pk / C0),
                                "spl_monopole": _nan(spl(p_port)), "area_m2": pr["area"], "role": pr["role"]}
        elif pr["kind"] == "point":
            A["probes"][name] = {"kind": "point", "spl": _nan(spl(pr["p"])),
                                 "phase_deg": _nan(np.degrees(np.angle(pr["p"]))), "role": pr["role"]}
        elif pr["kind"] == "line":
            A["probes"][name] = {"kind": "line", "s": pr["s"], "length": pr["length"], "role": pr["role"],
                                 "p_spl": _nan(spl(pr["p"])),  # (n_s, nf)
                                 "u_db": _nan(20 * np.log10(np.abs(pr["u"]) * SQ2 + 1e-12)),  # dB re 1 m/s peak
                                 "u_peak_ms": _nan(np.abs(pr["u"]) * SQ2)}

    # ---- max SPL limits ---------------------------------------------------------
    A["limits"] = max_spl(f, spl_on, res, drivers, labels, A, opts)

    # ---- time domain ------------------------------------------------------------
    A["time"] = time_domain(f, on, opts.csd_slices, opts.csd_span_ms)

    # ---- summary metrics --------------------------------------------------------
    band = opts.ref_band or default_ref_band(f, A)
    cf = corner_frequencies(f, spl_on, band)
    # the amplifier level: the largest drive across drivers and frequencies (with a crossover the first driver
    # may be filtered to ~0 V at the lowest frequency, which used to read "0.00 V")
    vmax = res.get("drive_voltage") or max((float(np.nanmax(np.abs(d["voltage"]))) for d in res["drivers"].values()),
                                           default=None)
    A["metrics"] = {**cf, "ref_band": band,
                    "sensitivity_db": cf["reference_db"],
                    "drive_voltage": vmax,
                    "max_spl_db": float(np.nanmax(A["limits"]["spl_max"])) if A["limits"] else None}
    for lab, d in A["drivers"].items():
        peaks = d["impedance_peaks"]
        if len(peaks) >= 2:  # vented: tuning = impedance minimum between the two lowest peaks
            m = (f > peaks[0]["f"]) & (f < peaks[1]["f"])
            if m.any():
                i = np.where(m)[0][np.argmin(d["Z_mag"][m])]
                A["metrics"]["fb_" + lab] = float(f[i])
        if peaks:
            A["metrics"]["f_res_" + lab] = peaks[0]["f"]
    return A


def default_ref_band(f, A):
    """Passband reference: the octave starting at 2.5x the lowest system resonance
    (impedance peak), which sits above the alignment's roll-off for sealed and
    vented boxes alike; falls back to the upper third of the range (log)."""
    peaks = [d["impedance_peaks"][0]["f"] for d in A["drivers"].values() if d["impedance_peaks"]]
    if peaks:
        lo = 2.5 * min(peaks)
        hi = min(2 * lo, f[-1])
        if hi > lo * 1.2:
            return (float(lo), float(hi))
    return (float(np.exp(np.log(f[0]) + 2 / 3 * np.log(f[-1] / f[0]))), float(f[-1]))


def max_spl(f, spl_on, res, drivers, labels, A, opts) -> dict:
    """Max on-axis SPL vs frequency: drive voltage scaled until the first limit is hit."""
    if not res["drivers"]:
        return {}
    V_ref = np.array([np.abs(d["voltage"]) for d in res["drivers"].values()]).max(axis=0)
    limits = {}
    v_exc = np.full(len(f), np.inf)
    v_th = np.full(len(f), np.inf)
    for lab, d in A["drivers"].items():
        drv = drivers[labels.index(lab)]
        if drv.Xmax:
            v_exc = np.minimum(v_exc, V_ref * drv.Xmax * 1e3 / np.maximum(d["excursion_mm"], 1e-9))
        P_rated = opts.thermal_power.get(lab) or drv.power_aes
        if P_rated:
            # rated power P into the nominal impedance (AES convention): V = sqrt(P * Rnom)
            v_th = np.minimum(v_th, np.sqrt(P_rated * (drv.nominal_impedance or drv.Re * 1.25)) * np.ones(len(f)))
    if np.isfinite(v_exc).any():
        limits["excursion"] = v_exc
    if np.isfinite(v_th).any():
        limits["thermal"] = v_th
    v_port = np.full(len(f), np.inf)
    for name, pt in A["ports"].items():
        u = pt["velocity_peak_ms"]
        lim = np.where(np.isfinite(u), V_ref * opts.port_velocity_limit / np.maximum(np.nan_to_num(u), 1e-9), np.inf)
        v_port = np.minimum(v_port, lim)
    if A["ports"]:
        limits["port_velocity"] = v_port
    if not limits:
        return {}
    stack = np.vstack(list(limits.values()))
    v_max = stack.min(axis=0)
    which = np.array(list(limits.keys()))[stack.argmin(axis=0)]
    gain = 20 * np.log10(v_max / V_ref)
    return {"voltage_limits": limits, "v_max": v_max, "limiting": which.tolist(),
            "spl_max": spl_on + gain,
            "spl_max_by_limit": {k: spl_on + 20 * np.log10(v / V_ref) for k, v in limits.items()},
            "port_velocity_limit": opts.port_velocity_limit}
