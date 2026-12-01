"""Combining measurements: spatial averages (vector or RMS) and near-field / far-field merges.

The results are ordinary measurements (an impulse response plus a record), so every graph works on them:
* a **vector average** aligns the impulse responses at their onsets and averages them sample by sample;
* an **RMS average** power-averages the magnitude responses (the usual spatial average for a listening area);
* a **near/far merge** joins a near-field measurement (bass, free of room reflections) to a gated far-field one
  (everything above the gate limit), level-matched and cross-faded around a splice frequency.
RMS averages and merges have only a magnitude, so their impulse response is the minimum-phase one with that
magnitude: time-domain graphs then show how a minimum-phase system with that response would behave.
"""
from __future__ import annotations

import numpy as np

from .analysis import onset_index

LEAD = 256          # samples before the onset in combined impulse responses


def vector_average(irs: list[np.ndarray]) -> np.ndarray:
    """Average impulse responses after aligning their onsets (same sample rate required)."""
    if len(irs) < 2:
        raise ValueError("choose at least two measurements to average")
    n = min(len(x) for x in irs)
    out = np.zeros(n)
    for x in irs:
        x = np.asarray(x, np.float64)
        o = onset_index(x)
        out += np.roll(x, LEAD - o)[:n]
    return out / len(irs)


def rms_average_db(curves_db: list[np.ndarray]) -> np.ndarray:
    """Power average of level curves in dB (on a common frequency grid)."""
    if len(curves_db) < 2:
        raise ValueError("choose at least two measurements to average")
    P = np.mean([10 ** (np.asarray(c) / 10) for c in curves_db], axis=0)
    return 10 * np.log10(P + 1e-30)


def merge_near_far(f, near_db, far_db, splice_hz: float, width_oct: float = 1 / 3,
                   match_oct: float = 1 / 3) -> tuple[np.ndarray, float]:
    """(merged dB, offset applied to the near-field dB). The near field is shifted to match the far field over
    `match_oct` around the splice, then the two are cross-faded (raised cosine in log frequency) over `width_oct`."""
    f = np.asarray(f, float)
    lo, hi = splice_hz * 2 ** (-match_oct / 2), splice_hz * 2 ** (match_oct / 2)
    m = (f >= lo) & (f <= hi)
    if m.sum() < 2:
        raise ValueError("the splice frequency is outside the measured range")
    off = float(np.mean(np.asarray(far_db)[m] - np.asarray(near_db)[m]))
    x = np.log2(f / splice_hz) / width_oct + 0.5                       # 0 .. 1 across the cross-fade
    w = np.clip(x, 0, 1)
    w = 0.5 - 0.5 * np.cos(np.pi * w)                                  # 0 = near field, 1 = far field
    return (1 - w) * (np.asarray(near_db) + off) + w * np.asarray(far_db), off


def minimum_phase_ir(f, mag_db, fs: float, n: int = 1 << 16) -> np.ndarray:
    """Minimum-phase impulse response (n samples, onset at LEAD) whose magnitude follows `mag_db` at frequencies f.
    Outside the given range the magnitude is held at the end values with a gentle roll-off, so the result stays
    well behaved. Built with the real cepstrum."""
    fl = np.fft.rfftfreq(n, 1 / fs)
    f = np.asarray(f, float)
    m = np.interp(np.log10(np.maximum(fl, 1e-3)), np.log10(f), np.asarray(mag_db, float))
    m = m - np.where(fl < f[0], 12 * np.log2(f[0] / np.maximum(fl, 1e-3)), 0.0)        # 12 dB/oct below
    m = m - np.where(fl > f[-1], 24 * np.log2(np.maximum(fl, 1e-3) / f[-1]), 0.0)      # 24 dB/oct above
    logmag = m / 20 * np.log(10)
    cep = np.fft.irfft(logmag, n)
    fold = np.zeros(n)
    fold[0] = cep[0]
    fold[1:n // 2] = 2 * cep[1:n // 2]
    fold[n // 2] = cep[n // 2]
    H = np.exp(np.fft.rfft(fold, n))
    h = np.fft.irfft(H, n)
    return np.roll(h, LEAD)
