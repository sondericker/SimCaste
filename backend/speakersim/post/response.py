"""Drive-dependent responses evaluated from a stored SweepResult (no FEM needed).

Gives SPL (on-axis + polars, normalised to 1 m), per-driver contributions,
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

    def complex_voltage(self, f):
        s = 1j * f
        v = self.voltage * self.polarity * 10 ** (self.gain_db / 20) * np.exp(-2j * np.pi * f * self.delay_s)
        v = v * np.ones_like(f, dtype=complex)
        if self.hp:
            v = v * _filter(self.hp, f, high=True)
        if self.lp:
            v = v * _filter(self.lp, f, high=False)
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


def evaluate(sweep: SweepResult, drivers: list[Driver], drives: list[Drive]) -> dict:
    """drivers/drives are in source order (same as sweep.source_labels)."""
    f = sweep.freqs
    w = 2 * np.pi * f
    kinds = sweep.source_kinds
    widx = [j for j, k in enumerate(kinds) if k != "compression"]
    cidx = [j for j, k in enumerate(kinds) if k == "compression"]
    nf, nw, nc = len(f), len(widx), len(cidx)

    V = np.array([drives[j].complex_voltage(f) for j in range(len(kinds))])  # (nsrc, nf)
    u = np.zeros((nw, nf), complex)
    s = np.zeros((nc, nf), complex)
    for c, j in enumerate(cidx):
        d = drivers[j]
        R = d.nominal_impedance or 8.0
        # p_s scales with voltage: power |V|^2/R; keep the drive phase
        unit = d.cd_source_pressure(f, 1.0 ** 2 / R)  # per 1 V rms
        s[c] = V[j] * unit
    Zm = np.array([drivers[j].Zm(w) for j in widx])
    Ze = np.array([drivers[j].Ze(w) for j in widx])
    Bl = np.array([drivers[j].Bl for j in widx])
    for i in range(nf):
        if nw == 0:
            break
        A = np.diag(Zm[:, i] + Bl**2 / Ze[:, i]) + sweep.Za[i]
        rhs = Bl * V[widx, i] / Ze[:, i]
        if nc:
            rhs = rhs - sweep.D[i] @ s[:, i]
        u[:, i] = np.linalg.solve(A, rhs)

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
    }
    for k, j in enumerate(widx):
        I = (V[j] - Bl[k] * u[k]) / Ze[k]
        with np.errstate(divide="ignore", invalid="ignore"):
            Z = np.where(np.abs(I) > 0, V[j] / I, np.nan)
        out["drivers"][sweep.source_labels[j]] = {
            "velocity": u[k], "excursion": u[k] / (1j * w), "current": I, "impedance": Z,
            "power_in": 0.5 * 0 + np.real(V[j] * np.conj(I)),
        }
    return out


def spl(p):
    return 20 * np.log10(np.abs(p) / P_REF + 1e-30)


def group_delay(f, p):
    ph = np.unwrap(np.angle(p))
    return -np.gradient(ph, 2 * np.pi * f)


def impulse_response(f, p, fs=None, n=None):
    """Band-limited impulse + step response from a log-spaced complex response.

    The response is interpolated (magnitude in dB, unwrapped phase) onto a
    linear grid, tapered above the highest simulated frequency, and inverse
    FFT'd. Returns t, h, step.
    """
    fmax = f[-1]
    fs = fs or 4 * fmax
    n = n or int(2 ** np.ceil(np.log2(fs / (f[0] / 2))))
    fl = np.fft.rfftfreq(n, 1 / fs)
    mag = np.interp(fl, f, np.abs(p), left=0, right=0)
    ph = np.interp(fl, f, np.unwrap(np.angle(p)))
    win = np.ones_like(fl)
    hi = fl > 0.8 * fmax
    win[hi] = 0.5 * (1 + np.cos(np.pi * np.clip((fl[hi] - 0.8 * fmax) / (0.2 * fmax), 0, 1)))
    lo = fl < f[0]
    win[lo] = 0
    Hl = mag * win * np.exp(1j * ph)
    h = np.fft.irfft(Hl, n) * fs
    t = np.arange(n) / fs
    step = np.cumsum(h) / fs
    return t, h, step
