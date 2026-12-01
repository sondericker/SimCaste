"""Analysis of a measured impulse response: gating, frequency response, time-domain views, room decay, spectrogram.

`analyze_measurement` returns a dict with the same layout the simulation analysis uses for the shared graphs
("freqs", "frequency", "time", "metrics", empty "ports"/"probes"/"drivers"), plus a "measure" section with the
measurement-only data. So every frequency/phase/time-domain graph of the Analyze workspace also works on measurements.

Conventions: levels are dB re a transfer of 1 (digital full scale in -> full scale out) unless a level offset is
given; time 0 is the onset of the impulse (the first arrival), so time of flight and sound-card latency are removed
from phase and group delay.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
from scipy.signal import butter, hilbert, sosfiltfilt, stft

from ..post.analysis import group_delay, minimum_phase, smooth_oct

C_SOUND = 343.0


@dataclass
class Gate:
    """Time window applied to the impulse response before the frequency response is computed."""
    auto: bool = True            # end the window just before the first reflection
    pre_ms: float = 0.5          # the window starts this long before the onset
    length_ms: float = 6.0       # manual gate length after the onset (used when auto is off)
    taper: float = 0.25          # fraction of the window used for the closing half-Hann fade


@dataclass
class MeasureOptions:
    gate: Gate = field(default_factory=Gate)
    f_lo: float = 10.0
    f_hi: float = 20000.0
    points_per_octave: int = 48
    level_offset_db: float = 0.0          # added to every level (e.g. to read approximate SPL)
    mic_cal: list | None = None           # [(f Hz, dB deviation of the mic)], subtracted from the response
    csd_slices: int = 40

    def key(self) -> dict:
        return asdict(self)


# ------------------------------------------------------------------ helpers
def spl_db(x):
    return 20 * np.log10(np.abs(x) + 1e-30)


def onset_index(h: np.ndarray) -> int:
    """First arrival: the first sample reaching 10 % of the peak, backed off a few samples to keep the rise."""
    a = np.abs(h)
    pk = int(np.argmax(a))
    first = int(np.argmax(a[:pk + 1] >= 0.1 * a[pk]))
    return max(first - 2, 0)


def envelope_db(h: np.ndarray) -> np.ndarray:
    env = np.abs(hilbert(h))
    return 20 * np.log10(env / (env.max() + 1e-30) + 1e-12)


def noise_floor_db(h: np.ndarray, frac: float = 0.15) -> float:
    """Level (dB re peak) of the last `frac` of the response, where only noise remains."""
    tail = h[int(len(h) * (1 - frac)):]
    return float(10 * np.log10(np.mean(tail ** 2) / (np.max(h ** 2) + 1e-30) + 1e-30))


def find_first_reflection(h: np.ndarray, fs: float, onset: int, max_ms: float = 100.0) -> int | None:
    """Index of the first strong reflection after the direct sound, or None.

    The envelope of the direct sound decays smoothly; a reflection makes it rise again. We follow the running minimum
    of a lightly smoothed envelope after the peak and report the first point that climbs 9 dB above it while still
    within 35 dB of the peak (well above the noise of a reasonable measurement)."""
    env = envelope_db(h)
    pk = int(np.argmax(np.abs(h)))
    w = max(int(0.0002 * fs), 1)                                   # 0.2 ms smoothing
    sm = np.convolve(env, np.ones(w) / w, mode="same")
    start = pk + max(int(0.0008 * fs), 3)                          # skip the main lobe of the direct sound
    stop = min(len(h), onset + int(max_ms * 1e-3 * fs))
    floor = noise_floor_db(h)
    thresh = max(-35.0, floor + 12.0)
    run_min = np.inf
    for i in range(start, stop):
        run_min = min(run_min, sm[i])
        if sm[i] > run_min + 9.0 and sm[i] > thresh:
            # walk back to where the rise left the decay floor (3 dB above it): the envelope of a reflection spreads a
            # little ahead of its arrival, so walking further would cut the gate needlessly short
            j = i
            while j > start and sm[j - 1] > run_min + 3.0:
                j -= 1
            return j
    return None


def gate_window(n: int, start: int, onset: int, end: int, taper: float, fs: float) -> np.ndarray:
    """Window over n samples: short raised-cosine rise from `start` to `onset`, flat, then a half-Hann fade that
    occupies the last `taper` fraction of [onset, end]."""
    w = np.zeros(n)
    end = min(max(end, onset + 4), n)
    rise = max(onset - start, 1)
    r = np.arange(start, onset)
    w[start:onset] = 0.5 * (1 - np.cos(np.pi * (r - start + 1) / rise))
    w[onset:end] = 1.0
    nf = max(int((end - onset) * taper), 2)
    k = np.arange(nf)
    w[end - nf:end] = 0.5 * (1 + np.cos(np.pi * (k + 1) / nf))
    return w


def _spectrum_on(f, seg, fs, t0_samples, nfft):
    """Complex spectrum of `seg` (whose sample 0 is t0_samples before time zero) at frequencies f."""
    S = np.fft.rfft(seg, nfft)
    fl = np.fft.rfftfreq(nfft, 1 / fs)
    S = S * np.exp(2j * np.pi * fl * t0_samples / fs)              # time reference at the onset
    return np.interp(f, fl, S.real) + 1j * np.interp(f, fl, S.imag)


def mic_correction_db(f, cal) -> np.ndarray:
    if not cal:
        return np.zeros_like(f)
    c = np.asarray(cal, float)
    c = c[np.argsort(c[:, 0])]
    return np.interp(np.log10(f), np.log10(np.maximum(c[:, 0], 1e-3)), c[:, 1])


def schroeder(h: np.ndarray, fs: float, onset: int) -> tuple[np.ndarray, np.ndarray, int]:
    """(t s, decay dB, end index): backward-integrated energy from the onset (ISO 3382-style).

    The mean noise power (from the end of the period) is subtracted first, and the integration stops where the
    smoothed decay first reaches 5 dB above that noise: past it the "decay" would only be noise, which bends the curve
    and inflates the reverberation time."""
    e = h[onset:] ** 2
    noise = float(np.mean(e[int(len(e) * 0.85):]))
    k = max(int(0.010 * fs), 1)                                    # 10 ms smoothing
    env = np.convolve(e, np.ones(k) / k, "same")
    pk = int(np.argmax(env))
    below = np.where(env[pk:] <= noise * 10 ** 0.5)[0]            # 5 dB above the noise
    end = pk + int(below[0]) if len(below) else len(e)
    end = int(np.clip(end, int(0.01 * fs), len(e)))
    ec = np.clip(e[:end] - noise, 0.0, None)
    tail = np.cumsum(ec[::-1])[::-1]
    d = 10 * np.log10(tail / (tail[0] + 1e-30) + 1e-30)
    return np.arange(len(d)) / fs, d, onset + end


def decay_time(t, d, lo, hi, factor):
    """Reverberation time from the linear fit of the decay between lo and hi dB (negative numbers), times factor
    (e.g. T20 = 3 x the time for 20 dB of decay). NaN if the decay doesn't reach hi."""
    m = (d <= lo) & (d >= hi)
    if m.sum() < 8 or d.min() > hi:
        return float("nan")
    slope, _ = np.polyfit(t[m], d[m], 1)
    return float(-60.0 / slope) if slope < 0 else float("nan")


def decay_range_db(h, fs, onset) -> float:
    """Peak-to-noise ratio of the (10 ms smoothed) energy envelope: how much decay can be evaluated."""
    e = h[onset:] ** 2
    noise = float(np.mean(e[int(len(e) * 0.85):])) + 1e-30
    k = max(int(0.010 * fs), 1)
    return float(10 * np.log10(np.max(np.convolve(e, np.ones(k) / k, "same")) / noise))


def rt_values(h, fs, onset) -> dict:
    """EDT, T20, T30 (s). Following ISO 3382, T20 needs >= 35 dB and T30 >= 45 dB of decay range above the noise
    (EDT >= 20 dB); with less, the value is NaN (shown as a gap) rather than a wrong number."""
    t, d, _ = schroeder(h, fs, onset)
    rng = decay_range_db(h, fs, onset)
    out = {"EDT": decay_time(t, d, 0.0, -10.0, 6) if rng >= 20 else float("nan"),
           "T20": decay_time(t, d, -5.0, -25.0, 3) if rng >= 35 else float("nan"),
           "T30": decay_time(t, d, -5.0, -35.0, 2) if rng >= 45 else float("nan"),
           "range_db": rng}
    return out


OCTAVES = (63, 125, 250, 500, 1000, 2000, 4000, 8000)


def rt_bands(h, fs, onset) -> dict:
    out = {}
    for fc in OCTAVES:
        if fc * np.sqrt(2) >= 0.45 * fs:
            break
        sos = butter(4, [fc / np.sqrt(2), fc * np.sqrt(2)], btype="band", fs=fs, output="sos")
        hb = sosfiltfilt(sos, h)
        out[fc] = rt_values(hb, fs, onset)
    return out


# ------------------------------------------------------------------ quality checks
def quality_checks(h, fs, onset, noise, meta, snr_db, floor_db) -> list[tuple[str, str]]:
    """[(level, message)] with level ok | warn | error: what could make this measurement wrong, and what to do."""
    out = []
    n = len(h)
    e = h ** 2
    pk = float(e.max()) + 1e-30
    nz = float(np.mean(np.asarray(noise) ** 2)) if noise is not None and np.isfinite(noise).all() else None
    # 1 time aliasing: the response is still decaying at the end of the period (it wraps into the next one)
    k = max(n // 20, 8)
    last = float(np.mean(e[-k:]))
    # still clearly decaying over the last 30 % of the period (a wrapped room tail), not a flat floor (noise, or
    # distortion products, which MLS spreads evenly through the period)
    seg = e[int(n * 0.7):]
    m = max(len(seg) // 6, 4)
    lv = [10 * np.log10(np.mean(seg[i:i + m]) + 1e-30) for i in range(0, len(seg) - m + 1, m)]
    decaying = len(lv) > 1 and lv[0] - lv[-1] > 2.0
    if nz is not None:                       # captures: and still well above the noise left after averaging
        aliased = decaying and last > 10 * nz and 10 * np.log10(last / pk) > -80
    else:
        aliased = decaying and 10 * np.log10(last / pk) > -60
    if aliased:
        out.append(("warn", "The response was still dying away at the end of each period, so its tail wrapped "
                            "around (time aliasing). Use a longer MLS."))
    # 2 distortion / non-linearity: MLS turns it into spikes spread through the period, visible before the onset
    pre_end = onset - int(0.002 * fs)
    is_sweep = (meta.get("settings") or {}).get("method") == "sweep"   # a sweep separates distortion out by itself
    if pre_end > int(0.004 * fs) and not aliased and not is_sweep:      # (an aliased tail also lands before the onset)
        pre = e[:pre_end]
        ref = nz if nz else float(np.median(pre)) + 1e-30
        spike = 10 * np.log10(float(pre.max()) / ref + 1e-30)
        if spike > 25 and 10 * np.log10(float(pre.max()) / pk) > -60:
            out.append(("warn", f"Spikes {10 * np.log10(float(pre.max()) / pk):.0f} dB below the peak appear before "
                                "the sound arrives: typical of distortion with MLS. Lower the level a little."))
    # 3 signal to noise
    if snr_db < 30:
        out.append(("warn", f"Signal to noise is only {snr_db:.0f} dB: raise the level, average more or measure when "
                            "it's quieter."))
    # 4 input level (captures)
    if meta.get("clipped"):
        out.append(("error", "The input clipped: the result is distorted. Lower the level or the input gain."))
    elif "peak_dbfs" in meta and meta["peak_dbfs"] < -40:
        out.append(("warn", f"The input peak was only {meta['peak_dbfs']:.0f} dBFS: raise the microphone gain."))
    # 5 polarity of the main arrival
    if h[int(np.argmax(np.abs(h)))] < 0:
        out.append(("warn", "The main peak is negative: the speaker (or the microphone) is wired in inverted "
                            "polarity."))
    # 6 two sound cards = two clocks
    st = meta.get("settings") or {}
    if meta.get("in_name") and meta.get("out_name") and meta["in_name"] != meta["out_name"]:
        out.append(("warn", "Input and output were different devices (two clocks): small drift can blur the high "
                            "frequencies. One interface for both is more accurate."))
    if not out:
        out.append(("ok", "No problems found."))
    return out


# ------------------------------------------------------------------ main entry
def analyze_measurement(ir: np.ndarray, fs: float, noise: np.ndarray | None = None, opts: MeasureOptions | None = None,
                        meta: dict | None = None, sim_overlay: tuple | None = None, extras: dict | None = None) -> dict:
    """Everything the measurement graphs need from one impulse response (one period, length L)."""
    opts = opts or MeasureOptions()
    g = opts.gate
    h = np.asarray(ir, np.float64)
    n = len(h)
    meta = dict(meta or {})
    onset = onset_index(h)
    pk = int(np.argmax(np.abs(h)))

    # ---- gate
    refl = find_first_reflection(h, fs, onset) if g.auto else None
    if g.auto:
        end = refl if refl is not None else onset + int(0.020 * fs)          # anechoic / loopback: 20 ms
        end = int(np.clip(end, onset + int(0.002 * fs), onset + int(0.100 * fs)))
    else:
        end = onset + int(max(g.length_ms, 0.5) * 1e-3 * fs)
    end = min(end, n)
    start = max(onset - int(max(g.pre_ms, 0.05) * 1e-3 * fs), 0)
    win = gate_window(n, start, onset, end, g.taper, fs)
    gate_ms = (end - onset) / fs * 1e3
    valid_lo = 1000.0 / gate_ms                                              # 1 / T: the gate's frequency resolution

    # ---- frequency responses on a log grid
    f_hi = min(opts.f_hi, 0.45 * fs)
    nf = int(np.ceil(np.log2(f_hi / opts.f_lo) * opts.points_per_octave)) + 1
    f = np.geomspace(opts.f_lo, f_hi, nf)
    nfft = 1 << int(np.ceil(np.log2(max(n, int(fs / 0.5)))))
    gated = (h * win)[start:end]
    Hg = _spectrum_on(f, gated, fs, onset - start, nfft)
    full_end = int(n * 0.9)
    full = h[start:full_end] * gate_window(full_end - start, 0, onset - start, full_end - start, 0.1, fs)
    Hf = _spectrum_on(f, full, fs, onset - start, nfft)
    corr = mic_correction_db(f, opts.mic_cal)
    # calibrated SPL: the input's dBFS-to-SPL constant (from an acoustic calibrator) plus the stimulus RMS level gives
    # the SPL a sine of the stimulus' RMS would produce (the usual convention for MLS / sweep measurements)
    st = meta.get("settings") or {}
    spl_k = meta.get("spl_k")
    calibrated = spl_k is not None and "level_dbfs" in st
    base = (float(spl_k) + float(st["level_dbfs"])) if calibrated else 0.0
    gain = 10 ** ((base + opts.level_offset_db - corr) / 20)
    Hg, Hf = Hg * gain, Hf * gain
    spl_g, spl_f = spl_db(Hg), spl_db(Hf)
    ph = np.unwrap(np.angle(Hg))
    mph = minimum_phase(f, np.abs(Hg))
    exc = ph - mph
    exc -= exc[np.argmin(np.abs(f - max(valid_lo, f[0])))]

    A = {"freqs": f, "ports": {}, "probes": {}, "drivers": {}, "channels": {}}
    A["frequency"] = {
        "spl": spl_g, "spl_smoothed": spl_g,
        "phase_deg": np.degrees(np.angle(Hg)), "phase_unwrapped_deg": np.degrees(ph),
        "min_phase_deg": np.degrees(mph), "excess_phase_deg": np.degrees(exc),
        "group_delay_ms": group_delay(f, ph) * 1e3, "excess_group_delay_ms": group_delay(f, exc) * 1e3,
        "contributions": {}, "contributions_phase_deg": {},
    }

    # ---- time domain (shared keys with the simulation analysis)
    t0 = max(onset - int(0.002 * fs), 0)
    t1 = min(n, onset + int(min(0.25, n / fs * 0.8) * fs))
    seg = h[t0:t1]
    norm = np.abs(h).max() + 1e-30
    step = np.cumsum(h[t0:t1] * win[t0:t1])
    env = envelope_db(h)
    T = {"t": (np.arange(t0, t1) - onset) / fs, "impulse": seg / norm, "step": step / (np.abs(step).max() + 1e-30),
         "etc": env[t0:t1]}
    # cumulative spectral decay of the gated response: right-sided windows starting at later and later times
    span = max(end - onset, int(0.002 * fs))
    starts = onset + (np.linspace(0, 0.85, opts.csd_slices) * span).astype(int)
    fgrid = np.geomspace(max(valid_lo, opts.f_lo), 0.8 * f_hi, 200)
    rise = max(int(0.0005 * fs), 4)
    csd = np.zeros((len(starts), len(fgrid)))
    gw = h * win
    fl = np.fft.rfftfreq(nfft, 1 / fs)
    for k, s0 in enumerate(starts):
        sg = gw.copy()
        sg[:s0] = 0
        r = np.arange(s0, min(s0 + rise, n))
        sg[r] *= 0.5 * (1 - np.cos(np.pi * (r - s0) / rise))
        csd[k] = spl_db(np.interp(fgrid, fl, np.abs(np.fft.rfft(sg, nfft))))
    csd -= csd[0].max()
    T.update({"csd_f": fgrid, "csd_t_ms": (starts - onset) / fs * 1e3, "csd": csd})
    A["time"] = T

    # ---- measurement-only data
    floor = noise_floor_db(h)
    if noise is not None and np.isfinite(noise).all():
        snr = float(10 * np.log10(np.sum(h ** 2) / (np.sum(np.asarray(noise) ** 2) + 1e-30)))
    else:
        snr = float(-floor)                    # peak-to-noise of the response itself
    td, dd, rt_end = schroeder(h, fs, onset)
    M = {
        "fs": fs, "n": n, "onset": onset, "peak": pk, "onset_ms": onset / fs * 1e3,
        "gate": {"start_ms": (start - onset) / fs * 1e3, "end_ms": gate_ms, "length_ms": gate_ms,
                 "auto": g.auto, "reflection_found": refl is not None, "valid_lo": valid_lo},
        "ir_t": (np.arange(n) - onset) / fs, "ir_db": env, "window": win, "ir": h / norm,
        "noise_floor_db": floor, "snr_db": snr, "spl_full": spl_f,
        "schroeder_t": td, "schroeder_db": dd, "rt": rt_values(h, fs, onset), "rt_bands": rt_bands(h, fs, onset),
        "meta": meta, "checks": quality_checks(h, fs, onset, noise, meta, snr, floor),
        "spl_calibrated": calibrated,
    }
    # noise vs signal spectra (what the averaging left behind)
    if noise is not None and np.isfinite(noise).all():
        Nn = _spectrum_on(f, np.asarray(noise)[start:full_end], fs, onset - start, nfft) * gain
        M["noise_spl"] = spl_db(Nn)
    # spectrogram: short-time spectra of the first part of the response, for the 2D map and the 3D landscape
    nper = int(2 ** np.round(np.log2(0.006 * fs)))                   # ~6 ms windows
    s0 = max(onset - nper, 0)
    s1 = min(n, onset + int(min(0.3, n / fs * 0.6) * fs))
    fs_, ts_, Z = stft(h[s0:s1], fs=fs, nperseg=nper, noverlap=int(nper * 0.85), boundary=None, padded=False)
    Zd = spl_db(Z)
    keep = (fs_ >= max(opts.f_lo, 2 * fs / nper)) & (fs_ <= f_hi)
    if keep.sum() > 4:
        fg = np.geomspace(fs_[keep][0], fs_[keep][-1], 160)
        Zl = np.array([np.interp(fg, fs_[keep], col) for col in Zd[keep].T])     # (nt, nf) on a log grid
        Zl -= Zl.max()
        M["spec_f"], M["spec_t_ms"], M["spec_db"] = fg, (ts_ + s0 / fs - onset / fs) * 1e3, Zl
    # harmonic distortion (log-sweep captures carry the harmonic impulse responses)
    if extras and "harm" in extras and np.size(extras["harm"]):
        from .sweep import harmonic_distortion
        sw = meta.get("sweep") or {}
        f1, f2 = float(sw.get("f1", 20.0)), float(sw.get("f2", f_hi))
        fd = f[(f >= max(2 * f1, valid_lo)) & (f <= f2 / 2)]
        if len(fd) > 4:
            D = harmonic_distortion(h, np.asarray(extras["harm"]), fs, fd, int(sw.get("pre", onset)),
                                    int(sw.get("harm_pre", 0)), f2)
            M["thd"] = {"f": fd, "thd_pct": D["thd_pct"], "h": D["h"]}
    if sim_overlay is not None:
        fs_sim, spl_sim, label = sim_overlay
        # align the simulated level to the measurement at the middle of the valid band
        fm = np.sqrt(max(valid_lo, f[0]) * min(2000.0, f_hi))
        off = np.interp(np.log(fm), np.log(f), spl_g) - np.interp(np.log(fm), np.log(fs_sim), spl_sim)
        M["sim"] = {"f": np.asarray(fs_sim), "spl": np.asarray(spl_sim) + off, "label": label, "offset_db": off}
    A["measure"] = M
    A["metrics"] = {"ref_band": (max(valid_lo, f[0]), f_hi), "drive_voltage": None}
    return A


def smoothed(f, y_db, frac):
    return smooth_oct(f, y_db, frac) if frac else y_db
