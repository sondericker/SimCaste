"""Exponential (logarithmic) sine sweep measurement (Farina's method).

The sweep x(t) = sin( 2 pi f1 T / ln(f2/f1) * (exp(t ln(f2/f1) / T) - 1) ) glides from f1 to f2 in T seconds,
spending the same time in every octave. Its inverse filter is the time-reversed sweep with a -6 dB/octave amplitude
envelope, so that x convolved with the inverse is a band-limited impulse.

Convolving the recording with the inverse filter gives the linear impulse response at the sound's arrival time, and,
because the frequency rises exponentially, the k-th harmonic distortion of the system lands as a separate impulse
response *earlier* in time, by dt_k = T ln(k) / ln(f2/f1). Each can be cut out on its own: the linear response is
clean of distortion, and the harmonic responses give the distortion versus frequency.
"""
from __future__ import annotations

import numpy as np


def sweep(f1: float, f2: float, T: float, fs: float) -> np.ndarray:
    n = int(round(T * fs))
    t = np.arange(n) / fs
    R = np.log(f2 / f1)
    return np.sin(2 * np.pi * f1 * T / R * (np.exp(t * R / T) - 1.0))


def inverse_filter(f1: float, f2: float, T: float, fs: float) -> np.ndarray:
    """Time-reversed sweep with a -6 dB/octave envelope, normalised so sweep * inverse has unit gain in the band."""
    x = sweep(f1, f2, T, fs)
    n = len(x)
    t = np.arange(n) / fs
    R = np.log(f2 / f1)
    inv = x[::-1] * np.exp(-t * R / T)
    # normalise: the magnitude of the combined response at a mid-band frequency is 1
    nfft = 1 << int(np.ceil(np.log2(2 * n)))
    H = np.fft.rfft(x, nfft) * np.fft.rfft(inv, nfft)
    f = np.fft.rfftfreq(nfft, 1 / fs)
    band = (f > f1 * 2) & (f < f2 / 2)
    return inv / np.median(np.abs(H[band]))


def harmonic_delay(k: int, f1: float, f2: float, T: float) -> float:
    return T * np.log(k) / np.log(f2 / f1)


def fade(x: np.ndarray, fs: float, f1: float, f2: float, T: float) -> np.ndarray:
    """Short fade-in (a few cycles of f1) and fade-out (1 ms) so the sweep starts and stops without clicks."""
    x = x.copy()
    n_in = min(int(3 / f1 * fs), len(x) // 10)
    n_out = min(int(0.001 * fs), len(x) // 20)
    if n_in > 1:
        x[:n_in] *= 0.5 * (1 - np.cos(np.pi * np.arange(n_in) / n_in))
    if n_out > 1:
        x[-n_out:] *= 0.5 * (1 + np.cos(np.pi * np.arange(n_out) / n_out))
    return x


def stimulus(f1: float, f2: float, T: float, fs: float, repeats: int = 1, gap_s: float = 1.0,
             level_dbfs: float = -12.0) -> tuple[np.ndarray, int]:
    """(signal, samples per block): `repeats` faded sweeps, each followed by `gap_s` of silence (for the room decay)."""
    x = fade(sweep(f1, f2, T, fs), fs, f1, f2, T) * 10 ** (level_dbfs / 20.0)
    block = len(x) + int(gap_s * fs)
    out = np.zeros(block * repeats + int(0.2 * fs))     # small tail: the last block can be read whole with latency
    for r in range(repeats):
        out[r * block:r * block + len(x)] = x
    return out.astype(np.float32), block


def deconvolve(recording: np.ndarray, f1: float, f2: float, T: float, fs: float, repeats: int, block: int,
               level_dbfs: float, n_ir: int, n_harm: int = 5) -> dict:
    """Impulse responses from a recording of `stimulus(...)`.

    Returns {"ir": linear IR (n_ir samples, starting `pre` samples before the arrival of the direct sound),
    "noise": noise estimate of the averaged IR (or NaN with 1 repeat), "harm": (n_harm-1, n_h) harmonic IRs for
    k = 2..n_harm, "harm_pre": samples before each harmonic's arrival, "lat": samples from block start to the linear
    arrival (sound card latency + time of flight)}."""
    # Regularised spectral inverse of the sweep actually played (Kirkeby): flat inside the sweep band, rolled off
    # outside it. Unlike the plain time-reversed filter it leaves no fade-in / fade-out artefacts at negative times,
    # which is where the harmonic responses are read.
    x = fade(sweep(f1, f2, T, fs), fs, f1, f2, T) * 10 ** (level_dbfs / 20.0)
    rec = np.asarray(recording, np.float64)
    nfft = 1 << int(np.ceil(np.log2(2 * block + len(x))))
    X = np.fft.rfft(x, nfft)
    fq = np.fft.rfftfreq(nfft, 1 / fs)
    p = np.abs(X) ** 2
    pin = np.median(p[(fq > 2 * f1) & (fq < f2 / 2)])
    edge = np.clip(np.minimum(np.log2(np.maximum(fq, 1e-6) / f1), np.log2(f2 / np.maximum(fq, 1e-6))) / 0.5, 0, 1)
    eps = pin * (1e-4 + (1 - 0.5 * (1 - np.cos(np.pi * edge))) * 10.0)   # tiny in band, large outside
    Iv = np.conj(X) / (p + eps)
    outs = []
    for r in range(repeats):
        seg = rec[r * block:(r + 1) * block]
        if len(seg) < block:
            raise ValueError("recording too short for the sweeps")
        outs.append(np.fft.irfft(np.fft.rfft(seg, nfft) * Iv, nfft))
    D = np.mean(outs, axis=0)                       # circular: negative times (harmonics) wrap to the end
    lat = int(np.argmax(np.abs(D[:block])))
    pre = min(int(0.005 * fs), 2048)                # keep some samples before the arrival
    start = lat - pre
    idx = np.arange(start, start + n_ir)
    ir = np.take(D, idx, mode="wrap")
    if repeats > 1:
        resid = np.array([np.take(o, idx, mode="wrap") - ir for o in outs])
        noise = np.sqrt((resid ** 2).sum(axis=0) / (repeats - 1)) / np.sqrt(repeats)
    else:
        noise = np.full(n_ir, np.nan)
    # harmonic responses: each sits dt_k before the linear one; keep a window up to the next harmonic
    harm, n_h = [], None
    for k in range(2, n_harm + 1):
        dk = int(round(harmonic_delay(k, f1, f2, T) * fs))
        dnext = int(round(harmonic_delay(k + 1, f1, f2, T) * fs))
        span = max(int(0.5 * (dnext - dk)), 64)
        n_h = span if n_h is None else min(n_h, span)
    hpre = min(int(0.001 * fs), n_h // 4)
    for k in range(2, n_harm + 1):
        dk = int(round(harmonic_delay(k, f1, f2, T) * fs))
        s0 = lat - dk - hpre
        harm.append(np.take(D, np.arange(s0, s0 + n_h), mode="wrap"))
    return {"ir": ir, "noise": noise, "harm": np.array(harm), "harm_pre": hpre, "lat": lat, "pre": pre}


def harmonic_distortion(ir: np.ndarray, harm: np.ndarray, fs: float, f: np.ndarray, pre: int, hpre: int,
                        f2: float) -> dict:
    """{"thd_pct", "h": {k: % of the fundamental}} at excitation frequencies f. The k-th harmonic response is read at
    k * f (where the harmonic is) and compared with the linear response at f."""
    nfft = 1 << int(np.ceil(np.log2(max(len(ir), 16384))))
    fl = np.fft.rfftfreq(nfft, 1 / fs)
    w = len(harm[0]) if len(harm) else 256
    m = min(pre + w, len(ir))                      # the same window length as the harmonics, for a fair ratio
    lw = np.ones(m)
    nt = max(w // 4, 2)
    lw[-nt:] = 0.5 * (1 + np.cos(np.pi * np.arange(nt) / nt))
    L = np.interp(f, fl, np.abs(np.fft.rfft(ir[:m] * lw, nfft)))
    out, tot = {}, np.zeros_like(f)
    for i, h in enumerate(harm):
        k = i + 2
        win = np.ones(len(h))
        nt = max(len(h) // 4, 2)
        win[-nt:] = 0.5 * (1 + np.cos(np.pi * np.arange(nt) / nt))
        H = np.abs(np.fft.rfft(h * win, nfft))
        Hk = np.interp(k * f, fl, H, right=np.nan)
        Hk[k * f > f2] = np.nan                    # the harmonic is above the sweep: not measured
        pct = 100 * Hk / (L + 1e-30)
        out[k] = pct
        tot = tot + np.nan_to_num(pct) ** 2
    thd = np.sqrt(tot)
    thd[np.isnan(out.get(2, np.full_like(f, np.nan)))] = np.nan
    return {"thd_pct": thd, "h": out}
