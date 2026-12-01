"""Maximum length sequences (MLS): generation, stimulus and exact deconvolution.

An MLS of order N is the output of an N-bit linear feedback shift register with a primitive feedback polynomial.
It repeats every L = 2^N - 1 samples. Mapped to +-1 it has two properties that make it an ideal measurement signal:

* a flat power spectrum (every frequency bin except DC carries the same energy), and
* a periodic autocorrelation that is a perfect spike:  R(0) = L,  R(k) = -1 for k != 0.

Playing the sequence periodically through a linear system h and recording one steady-state period y (= h circularly
convolved with s), the circular cross-correlation c = y (*) s is

    c = h (*) R = (L + 1) h - sum(h)       so       h = (c + sum(c)) / (L + 1)

(sum(c) = sum(h) because the sequence sums to -1). This is exact: no window, no regularisation. Noise uncorrelated with
the sequence is spread evenly over the whole period instead, so averaging A periods improves the signal-to-noise ratio
by 10 log10(A) dB.

The correlation is computed with FFTs (O(L log L)); for the power-of-two-minus-one lengths used here that is as fast
as the classic fast Hadamard transform and much simpler.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np

# Primitive feedback taps (1-indexed register stages) for a Fibonacci LFSR, orders 10-20. Each is verified to give the
# full period 2^N - 1 in the test-suite and again whenever a sequence is generated.
TAPS = {
    10: (10, 7),
    11: (11, 9),
    12: (12, 11, 10, 4),
    13: (13, 12, 11, 8),
    14: (14, 13, 12, 2),
    15: (15, 14),
    16: (16, 15, 13, 4),
    17: (17, 14),
    18: (18, 11),
    19: (19, 18, 17, 14),
    20: (20, 17),
}
MIN_ORDER, MAX_ORDER = min(TAPS), max(TAPS)


@lru_cache(maxsize=8)
def sequence(order: int) -> np.ndarray:
    """The MLS of `order` as float64 +-1 values (length 2^order - 1). Cached; treat the result as read-only."""
    if order not in TAPS:
        raise ValueError(f"MLS order must be {MIN_ORDER}-{MAX_ORDER}, got {order}")
    n = order
    L = (1 << n) - 1
    # Fibonacci LFSR shifting right: stage t of the register is bit (n - t); stage n is the output bit 0
    mask = 0
    for t in TAPS[n]:
        mask |= 1 << (n - t)
    state = 1
    out = np.empty(L, np.int8)
    for i in range(L):
        out[i] = state & 1
        fb = bin(state & mask).count("1") & 1
        state = (state >> 1) | (fb << (n - 1))
        if (state == 1 and i < L - 1) or state == 0:
            raise RuntimeError(f"MLS taps for order {n} are not primitive (period {i + 1})")
    if state != 1:
        raise RuntimeError(f"MLS taps for order {n} are not primitive (no return to the start state)")
    seq = 1.0 - 2.0 * out.astype(np.float64)      # bit 0 -> +1, bit 1 -> -1
    seq.setflags(write=False)
    return seq


def period_seconds(order: int, fs: float) -> float:
    return ((1 << order) - 1) / fs


def stimulus(order: int, averages: int, preroll: int = 1, level_dbfs: float = -12.0, fade_ms: float = 0.0,
             fs: float = 48000.0) -> np.ndarray:
    """The playback signal: `preroll` periods to bring the system (and room) to steady state, then `averages`
    periods that are recorded and averaged, plus one extra period so the last recorded period is complete even with
    the sound card's latency. Peak (= rms) level `level_dbfs` re full scale."""
    if averages < 1 or preroll < 0:
        raise ValueError("averages must be >= 1 and preroll >= 0")
    s = sequence(order) * (10 ** (level_dbfs / 20.0))
    x = np.tile(s, preroll + averages + 1)
    if fade_ms > 0:   # gentle start/stop protects tweeters from a hard click; inside preroll/extra period only
        n = min(int(fade_ms * 1e-3 * fs), len(s) // 2)
        if n > 1:
            ramp = 0.5 * (1 - np.cos(np.pi * np.arange(n) / n))
            x[:n] *= ramp
            x[-n:] *= ramp[::-1]
    return x.astype(np.float32)


def deconvolve(period: np.ndarray, order: int) -> np.ndarray:
    """Impulse response (length L) from one steady-state recorded period (or the average of several)."""
    s = sequence(order)
    y = np.asarray(period, np.float64)
    L = len(s)
    if len(y) != L:
        raise ValueError(f"expected one period of {L} samples, got {len(y)}")
    c = np.fft.irfft(np.fft.rfft(y) * np.conj(np.fft.rfft(s)), L)     # circular cross-correlation y (*) s
    return (c + c.sum()) / (L + 1)


def split_periods(recording: np.ndarray, order: int, preroll: int, averages: int, latency: int = 0) -> np.ndarray:
    """(averages, L) steady-state periods from a recording of `stimulus(...)`. `latency` (samples) shifts the read
    window; for circular deconvolution it may be anything up to one period: the response just appears delayed."""
    L = (1 << order) - 1
    start = preroll * L + max(int(latency), 0)
    need = start + averages * L
    rec = np.asarray(recording, np.float64)
    if len(rec) < need:
        raise ValueError(f"recording too short: {len(rec)} samples, need {need}")
    return rec[start:need].reshape(averages, L)


def measure_from_recording(recording: np.ndarray, order: int, preroll: int, averages: int,
                           latency: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """(impulse response, noise impulse estimate) from one recorded channel.

    The noise estimate is the deconvolved *difference* between the periods and their mean, scaled to what remains
    after averaging: noise_rms(averaged) = noise_rms(single) / sqrt(averages)."""
    P = split_periods(recording, order, preroll, averages, latency)
    mean = P.mean(axis=0)
    h = deconvolve(mean, order)
    if averages > 1:
        resid = P - mean                                    # per-period noise (zero-mean across periods)
        # deconvolve each residual and take the rms over periods; the factor makes it the noise of the mean
        nh = np.array([deconvolve(r, order) for r in resid])
        noise = np.sqrt((nh ** 2).sum(axis=0) / (averages - 1)) / np.sqrt(averages)
    else:
        noise = np.full_like(h, np.nan)
    return h, noise
