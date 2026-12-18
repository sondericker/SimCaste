"""Crossover synthesis and templates.

Passive filters are synthesized exactly: an n-th order ladder (alternating series and shunt parts) driven by the
amplifier and loaded by a resistance R has a transfer function 1 / D(s) whose coefficients depend on the part
values. Matching D(s) to the target alignment's polynomial (Butterworth or Linkwitz-Riley) gives n equations in n
unknowns, solved numerically in a normalized prototype (R = 1, w0 = 1) and then scaled. A high-pass is the
low-pass prototype with s -> 1/s: coils become capacitors and capacitors coils.

The designs assume a resistive load, as every textbook table does. A real driver is not resistive, which is why
the Crossover workspace evaluates them against the driver's actual impedance curve, and why a Zobel (to flatten a
woofer's rising impedance) or a resonance notch (for a tweeter) is often added.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from numpy.polynomial import polynomial as P
from scipy.optimize import least_squares

from .network import DCR_PER_MH

# the short names used everywhere in the app (BW = Butterworth, LR = Linkwitz-Riley, number = order)
FILTER_NAMES = {("bw", 1): "BW1 · 6 dB/oct", ("bw", 2): "BW2 · 12 dB/oct", ("bw", 3): "BW3 · 18 dB/oct",
                ("bw", 4): "BW4 · 24 dB/oct", ("lr", 2): "LR2 · 12 dB/oct", ("lr", 4): "LR4 · 24 dB/oct",
                ("lr", 8): "LR8 · 48 dB/oct"}
FILTER_TIP = "BW = Butterworth, LR = Linkwitz-Riley; the number is the order"


def target_poly(kind: str, order: int) -> np.ndarray:
    """Denominator D(s) of the normalized low-pass (w0 = 1), lowest power first, D(0) = 1."""
    if kind == "lr":
        b = target_poly("bw", order // 2)
        return P.polymul(b, b)
    poles = [np.exp(1j * np.pi * (2 * k + order + 1) / (2 * order)) for k in range(order)]
    d = np.array([1.0 + 0j])
    for p in poles:
        d = P.polymul(d, np.array([-p, 1.0]) / (-p))
    return d.real


def _ladder_poly(x: np.ndarray) -> np.ndarray:
    """1/H of a low-pass ladder (series L, shunt C, series L, ...; values x, normalized) into a 1-ohm load."""
    A, B = np.array([1.0]), np.array([0.0])
    C, D = np.array([0.0]), np.array([1.0])
    for k, v in enumerate(x):
        e = np.array([0.0, v])                       # x s
        if k % 2 == 0:                               # series: [[1, xs], [0, 1]]
            B, D = P.polyadd(P.polymul(A, e), B), P.polyadd(P.polymul(C, e), D)
        else:                                        # shunt: [[1, 0], [xs, 1]]
            A, C = P.polyadd(A, P.polymul(B, e)), P.polyadd(C, P.polymul(D, e))
    return P.polyadd(A, B)                           # 1/H = A + B / R, R = 1


def prototype(kind: str, order: int) -> np.ndarray:
    """Normalized ladder values (R = 1, w0 = 1) for the low-pass."""
    tgt = target_poly(kind, order)

    def res(lx):
        d = _ladder_poly(np.exp(lx))
        d = np.pad(d, (0, max(0, len(tgt) - len(d))))[:len(tgt)]
        return (d[1:] - tgt[1:]) / np.maximum(np.abs(tgt[1:]), 1e-9)
    best = None
    for start in (0.0, -0.5, 0.5, -1.0, 1.0):
        r = least_squares(res, np.full(order, start), xtol=1e-14, ftol=1e-14, gtol=1e-14)
        if best is None or r.cost < best.cost:
            best = r
        if best.cost < 1e-20:
            break
    return np.exp(best.x)


def passive_filter(kind: str, order: int, fc: float, R: float, high: bool, dcr_per_mh: float = DCR_PER_MH) -> list:
    """Ladder parts (amplifier first) for a low- or high-pass at fc into a resistive load R."""
    w0 = 2 * np.pi * fc
    out = []
    for k, x in enumerate(prototype(kind, order)):
        series = k % 2 == 0
        if not high:
            if series:
                L = x * R / w0
                out.append({"type": "series_L", "L": float(L), "dcr": float(round(dcr_per_mh * L * 1e3, 3))})
            else:
                out.append({"type": "shunt_C", "C": float(x / (R * w0))})
        else:
            if series:
                out.append({"type": "series_C", "C": float(1.0 / (x * R * w0))})
            else:
                L = R / (x * w0)
                out.append({"type": "shunt_L", "L": float(L), "dcr": float(round(dcr_per_mh * L * 1e3, 3))})
    return out


# ------------------------------------------------------------------ helper parts with defaults from the driver
def zobel_for(drv) -> dict:
    """R = 1.25 Re, C = Le / R^2: cancels the voice coil inductance's rise, so the filter sees about R."""
    R = 1.25 * drv.Re
    Le = max(getattr(drv, "Le", 0.0) or 0.0, 0.05e-3)
    return _plain({"type": "zobel", "R": R, "C": Le / R ** 2})


def notch_for(drv) -> dict:
    """Series R-L-C across the driver, tuned to Fs, that cancels the impedance peak at resonance."""
    w = 2 * np.pi * drv.Fs
    Qes, Qms = max(drv.Qes, 0.05), max(drv.Qms, 0.2)
    return _plain({"type": "notch", "R": drv.Re + drv.Re * Qes / Qms, "L": drv.Re * Qes / w,
                   "C": 1.0 / (w * drv.Re * Qes), "dcr": 0.0})


def lpad_for(atten_db: float, R: float) -> dict:
    """L-pad that drops the level by atten_db while the network still sees about R."""
    a = 10 ** (-max(atten_db, 0.0) / 20)
    if a >= 0.999:
        return {"type": "lpad", "Rs": 0.0, "Rp": 1e6}
    return _plain({"type": "lpad", "Rs": R * (1 - a), "Rp": R * a / (1 - a)})


def bsc_for(R: float, baffle_w: float, step_db: float = 4.0) -> dict:
    """L parallel R in series with the woofer: cuts the treble by step_db with the shelf starting at the baffle-step
    frequency (about 115 / baffle width)."""
    fbs = 115.0 / max(baffle_w, 0.1)
    Rb = R * (10 ** (step_db / 20) - 1)
    L = R * Rb / ((R + Rb) * 2 * np.pi * fbs)
    return _plain({"type": "bsc", "L": L, "R": Rb, "dcr": round(DCR_PER_MH * L * 1e3, 3)})


def _plain(d: dict) -> dict:
    return {k: (float(v) if isinstance(v, (int, float, np.floating)) and not isinstance(v, bool) else v)
            for k, v in d.items()}


def new_part(t: str, drv=None, R: float = 8.0, fc: float = 2500.0, baffle_w: float = 0.25) -> dict:
    """A part with sensible starting values (from the channel's driver and the crossover frequency)."""
    return _plain(_new_part(t, drv, R, fc, baffle_w))


def _new_part(t, drv, R, fc, baffle_w):
    w = 2 * np.pi * fc
    if t == "series_L":
        L = R / w
        return {"type": t, "L": L, "dcr": round(DCR_PER_MH * L * 1e3, 3)}
    if t == "shunt_L":
        L = R / w
        return {"type": t, "L": L, "dcr": round(DCR_PER_MH * L * 1e3, 3)}
    if t in ("series_C", "shunt_C"):
        return {"type": t, "C": 1.0 / (w * R)}
    if t in ("series_R", "shunt_R"):
        return {"type": t, "R": R if t == "shunt_R" else 1.0}
    if t == "lpad":
        return lpad_for(3.0, R)
    if t == "zobel":
        return zobel_for(drv) if drv is not None and getattr(drv, "Re", None) else {"type": t, "R": R, "C": 10e-6}
    if t == "bsc":
        return bsc_for(R, baffle_w)
    if t == "notch":
        return (notch_for(drv) if drv is not None and all(getattr(drv, k, None) for k in ("Re", "Fs", "Qes", "Qms"))
                else {"type": t, "R": R, "L": 1e-3, "C": 10e-6, "dcr": 0.0})
    raise ValueError(t)


# ------------------------------------------------------------------ templates
@dataclass
class XOTemplate:
    id: str
    title: str
    mode: str                  # "active" (one amplifier channel per way, DSP / active filters) | "passive"
    filt: tuple                # (kind, order) for both ways
    tweeter_polarity: int      # the polarity that sums flat for this alignment
    summary: str
    extras: list = field(default_factory=list)   # passive extras: "zobel_low", "bsc_low", "lpad_high", "notch_high"


XO_TEMPLATES = [
    XOTemplate("active_lr4", "Active LR4 · 24 dB/oct", "active", ("lr", 4), 1,
               "The modern DSP default: steep, both ways in phase, sums flat. One amplifier channel per way."),
    XOTemplate("active_lr2", "Active LR2 · 12 dB/oct", "active", ("lr", 2), -1,
               "Gentler slopes, more overlap; the tweeter is wired inverted so the two ways add in phase."),
    XOTemplate("active_bw3", "Active BW3 · 18 dB/oct", "active", ("bw", 3), 1,
               "Flat summed magnitude with a 3 dB peak in power response; a classic analogue choice."),
    XOTemplate("active_lr8", "Active LR8 · 48 dB/oct", "active", ("lr", 8), 1,
               "Brick-wall DSP slopes: the drivers hardly overlap. Good when the tweeter must be protected."),
    XOTemplate("passive_1", "Passive 1st order · 6 dB/oct", "passive", ("bw", 1), 1,
               "One coil and one capacitor. Very simple and time-coherent, but the drivers overlap widely."),
    XOTemplate("passive_lr2", "Passive LR2 · 12 dB/oct", "passive", ("lr", 2), -1,
               "The usual hi-fi starting point: two parts per way, tweeter wired inverted, flat sum."),
    XOTemplate("passive_bw2", "Passive BW2 · 12 dB/oct", "passive", ("bw", 2), -1,
               "Two parts per way with a slightly higher Q: a +3 dB bump at the crossover, often used when the "
               "drivers already roll off naturally."),
    XOTemplate("passive_bw3", "Passive BW3 · 18 dB/oct", "passive", ("bw", 3), 1,
               "Three parts per way: steeper tweeter protection, flat summed magnitude."),
    XOTemplate("passive_lr4", "Passive LR4 · 24 dB/oct", "passive", ("lr", 4), 1,
               "Four parts per way: steep and in phase. Sensitive to the drivers' real impedance, so a Zobel "
               "is usually needed on the woofer."),
    XOTemplate("passive_hifi", "Passive hi-fi, LR2 (complete)", "passive", ("lr", 2), -1,
               "A complete, buildable starting point: 2nd-order LR filters, a Zobel to flatten the woofer, a "
               "baffle-step coil and an L-pad that levels the tweeter (a 3-way's mid gets its own Zobel and L-pad).",
               ["zobel_low", "bsc_low", "lpad_high"]),
]
XO_BY_ID = {t.id: t for t in XO_TEMPLATES}


def apply_template(tpl: XOTemplate, fc: float, channels: list, drivers: dict, loads: dict,
                   baffle_w: float = 0.25, voltage: float = 2.83, fc_lo: float | None = None) -> dict:
    """A crossover dict from a template.

    channels: [{"name", "drivers": [instance ids], "wiring", "role": "low" | "mid" | "high"}];
    drivers: {channel name: Driver (the channel's driver model)}; loads: {channel name: nominal ohms of the channel}.
    fc: the crossover into the high way (a 2-way's only one); fc_lo: with a mid way, the woofer-to-mid crossover
    (default fc / 6). The mid way is a band-pass (high-pass at fc_lo, low-pass at fc); with an alignment whose
    tweeter is wired inverted (even orders) each crossover point inverts the way above it, so a 3-way is
    woofer +, mid -, tweeter +.
    """
    kind, order = tpl.filt
    has_mid = any(ch.get("role") == "mid" for ch in channels)
    if has_mid:
        fc_lo = float(fc_lo) if fc_lo else float(fc) / 6.0
        fc_lo = min(fc_lo, float(fc) / 1.5)          # keep the band-pass a band
    tp = int(tpl.tweeter_polarity)
    out_ch = []
    for ch in channels:
        role = ch.get("role", "low")
        mid = has_mid and role == "mid"
        high = role == "high"
        name = ch["name"]
        R = float(loads.get(name, 8.0))
        drv = drivers.get(name)
        pol = (tp * tp if has_mid else tp) if high else (tp if mid else 1)
        c = {"name": name, "drivers": list(ch["drivers"]), "wiring": ch.get("wiring", "parallel"), "role": role,
             "gain_db": 0.0, "delay_s": 0.0, "polarity": pol, "hp": None, "lp": None}
        f_low = fc_lo if has_mid else fc             # where the low way hands over
        if tpl.mode == "active":
            if high:
                c["hp"] = [kind, order, float(fc)]
            elif mid:
                c["hp"] = [kind, order, float(fc_lo)]
                c["lp"] = [kind, order, float(fc)]
            else:
                c["lp"] = [kind, order, float(f_low)]
        else:
            if high:
                net = passive_filter(kind, order, fc, R, True)
            elif mid:   # band-pass: the low-pass ladder from the amplifier, then the high-pass one
                net = passive_filter(kind, order, fc, R, False) + passive_filter(kind, order, fc_lo, R, True)
            else:
                net = passive_filter(kind, order, f_low, R, False)
            if not high and not mid and "bsc_low" in tpl.extras:
                net = [bsc_for(R, baffle_w)] + net
            # a Zobel needs the voice coil's Re, a notch the resonance: a compression driver has no T/S data
            if not high and "zobel_low" in tpl.extras and drv is not None and getattr(drv, "Re", None):
                net = net + [zobel_for(drv)]
            if high and "notch_high" in tpl.extras and drv is not None and getattr(drv, "Re", None) \
                    and getattr(drv, "Fs", None) and getattr(drv, "Qes", None) and getattr(drv, "Qms", None):
                net = net + [notch_for(drv)]
            if (high or mid) and "lpad_high" in tpl.extras:
                net = net + [lpad_for(0.0, R)]
            c["network"] = net
        out_ch.append(c)
    out = {"enabled": True, "type": tpl.mode, "voltage": float(voltage), "template": tpl.id, "fc": float(fc),
           "channels": out_ch}
    if has_mid:
        out["fc_lo"] = float(fc_lo)
    return out
