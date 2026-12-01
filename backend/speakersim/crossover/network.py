"""Passive crossover networks: ladders of R, L and C between the amplifier and a driver.

A network is a list of parts, from the amplifier towards the driver. Each part is a dict with a "type" and its
values in SI units (henry, farad, ohm); "on": False bypasses it (a series part becomes a wire, a shunt part opens).

    series_L {L, dcr}   series_C {C}   series_R {R}          in the signal path
    shunt_C {C}   shunt_L {L, dcr}   shunt_R {R}             across the line, to the return
    lpad {Rs, Rp}                                            series Rs, then Rp across the driver side
    zobel {R, C}                                             R and C in series, across the line
    bsc {L, R, dcr}                                          L in parallel with R, in series (baffle-step)
    notch {R, L, C, dcr}                                     R, L and C in series, across the line (resonance trap)

The network is a two-port; each part's ABCD (chain) matrix multiplies into the whole. With the driver's complex
impedance ZL as the load, the voltage at the driver is V_amp * ZL / (A ZL + B) and the amplifier sees
(A ZL + B) / (C ZL + D). Everything is per frequency, so the driver's real impedance curve (its resonance peak and
rising voice-coil inductance) shapes the response exactly as it does in a real passive crossover.
"""
from __future__ import annotations

import numpy as np

# (label, kind of placement, {value key: (label, unit, display scale)})
PARTS = {
    "series_L": ("Series coil", "series", {"L": ("L", "mH", 1e3), "dcr": ("DCR", "Ω", 1.0)}),
    "series_C": ("Series capacitor", "series", {"C": ("C", "µF", 1e6)}),
    "series_R": ("Series resistor", "series", {"R": ("R", "Ω", 1.0)}),
    "shunt_C": ("Shunt capacitor", "shunt", {"C": ("C", "µF", 1e6)}),
    "shunt_L": ("Shunt coil", "shunt", {"L": ("L", "mH", 1e3), "dcr": ("DCR", "Ω", 1.0)}),
    "shunt_R": ("Shunt resistor", "shunt", {"R": ("R", "Ω", 1.0)}),
    "lpad": ("L-pad (level)", "both", {"Rs": ("Series R", "Ω", 1.0), "Rp": ("Parallel R", "Ω", 1.0)}),
    "zobel": ("Zobel (impedance flattener)", "shunt", {"R": ("R", "Ω", 1.0), "C": ("C", "µF", 1e6)}),
    "bsc": ("Baffle-step circuit", "series", {"L": ("L", "mH", 1e3), "R": ("R", "Ω", 1.0),
                                             "dcr": ("DCR", "Ω", 1.0)}),
    "notch": ("Resonance notch", "shunt", {"R": ("R", "Ω", 1.0), "L": ("L", "mH", 1e3), "C": ("C", "µF", 1e6),
                                          "dcr": ("DCR", "Ω", 1.0)}),
}
# typical coil resistance for an air-core coil (ohm per mH), used when a template creates a coil
DCR_PER_MH = 0.35


def _z(kind, v, s):
    """Impedance of one element at complex frequency s (j omega)."""
    if kind == "L":
        return s * v["L"] + v.get("dcr", 0.0)
    if kind == "C":
        return 1.0 / (s * max(v["C"], 1e-15))
    return v["R"] * np.ones_like(s)


def _series(Z):
    one, zero = np.ones_like(Z), np.zeros_like(Z)
    return np.array([[one, Z], [zero, one]])


def _shunt(Y):
    one, zero = np.ones_like(Y), np.zeros_like(Y)
    return np.array([[one, zero], [Y, one]])


def part_abcd(p: dict, s: np.ndarray) -> np.ndarray:
    """(2, 2, nf) chain matrix of one part."""
    t = p["type"]
    on = p.get("on", True)
    one = np.ones_like(s)
    if not on:
        return np.array([[one, 0 * one], [0 * one, one]])
    R = lambda k: max(float(p.get(k, 0.0)), 1e-9)    # noqa: E731
    if t == "series_L":
        return _series(s * p["L"] + p.get("dcr", 0.0))
    if t == "series_C":
        return _series(1.0 / (s * max(p["C"], 1e-15)))
    if t == "series_R":
        return _series(R("R") * one)
    if t == "shunt_C":
        return _shunt(s * p["C"])
    if t == "shunt_L":
        return _shunt(1.0 / (s * max(p["L"], 1e-12) + p.get("dcr", 0.0)))
    if t == "shunt_R":
        return _shunt(1.0 / R("R") * one)
    if t == "lpad":
        return np.einsum("ijf,jkf->ikf", _series(R("Rs") * one), _shunt(1.0 / R("Rp") * one)) \
            if float(p.get("Rs", 0.0)) > 0 else _shunt(1.0 / R("Rp") * one)
    if t == "zobel":
        return _shunt(1.0 / (R("R") + 1.0 / (s * max(p["C"], 1e-15))))
    if t == "bsc":
        zl = s * max(p["L"], 1e-12) + p.get("dcr", 0.0)
        return _series(zl * R("R") / (zl + R("R")))
    if t == "notch":
        z = R("R") + s * max(p["L"], 1e-12) + p.get("dcr", 0.0) + 1.0 / (s * max(p["C"], 1e-15))
        return _shunt(1.0 / z)
    raise ValueError(f"unknown crossover part {t!r}")


def abcd(net: list, f: np.ndarray) -> np.ndarray:
    s = 2j * np.pi * np.asarray(f, float)
    M = np.array([[np.ones_like(s), np.zeros_like(s)], [np.zeros_like(s), np.ones_like(s)]])
    for p in net or []:
        M = np.einsum("ijf,jkf->ikf", M, part_abcd(p, s))
    return M


def solve(net: list, f: np.ndarray, Zload: np.ndarray) -> dict:
    """{"H": V_driver / V_amp, "Zin": impedance the amplifier sees, "I_in": amplifier current per volt}."""
    M = abcd(net, f)
    A, B, C, D = M[0, 0], M[0, 1], M[1, 0], M[1, 1]
    ZL = np.asarray(Zload, complex)
    num = A * ZL + B
    H = ZL / num
    Zin = num / (C * ZL + D)
    return {"H": H, "Zin": Zin, "I_in": 1.0 / Zin}


def scale_of(t: str, key: str) -> tuple[str, float]:
    """(unit, display scale) of a part value."""
    lab, unit, k = PARTS[t][2][key]
    return unit, k


def describe(p: dict) -> str:
    """'Series coil 1.20 mH (0.42 Ω)' style text."""
    name, _, vals = PARTS[p["type"]]
    bits = []
    for key, (lab, unit, k) in vals.items():
        if key == "dcr":
            continue
        v = float(p.get(key, 0.0)) * k
        bits.append(f"{lab} {v:.3g} {unit}" if len(vals) > 1 else f"{v:.3g} {unit}")
    if "dcr" in vals and p.get("dcr"):
        bits.append(f"DCR {float(p['dcr']):.2f} Ω")
    return f"{name}: " + ", ".join(bits)


# ------------------------------------------------------------------ standard (preferred) values
E12 = np.array([1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2])
E24 = np.array([1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2,
                6.8, 7.5, 8.2, 9.1])


def _nearest(v: float, series) -> float:
    if v <= 0:
        return v
    dec = 10 ** np.floor(np.log10(v))
    cand = np.concatenate([series * dec / 10, series * dec, series * dec * 10])
    return float(cand[np.argmin(np.abs(np.log(cand / v)))])


def standard_value(key: str, v: float) -> float:
    """Nearest value you can buy: capacitors E12, resistors E24, coils in 0.05 mH steps (0.01 mH below 0.5 mH)."""
    if key == "C":
        return _nearest(v, E12)
    if key in ("R", "Rs", "Rp"):
        return _nearest(v, E24)
    if key == "L":
        step = 0.01e-3 if v < 0.5e-3 else 0.05e-3
        return max(round(v / step) * step, step)
    return v


def round_to_standard(net: list) -> list:
    out = []
    for p in net:
        q = dict(p)
        for key in PARTS[p["type"]][2]:
            if key in q and key != "dcr":
                q[key] = standard_value(key, float(q[key]))
        out.append(q)
    return out
