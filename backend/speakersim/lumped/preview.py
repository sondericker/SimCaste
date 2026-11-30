"""Instant (lumped / 1-D) predictions and starting alignments for the box wizard.

These are fast approximations for designing interactively; the FEM run is the
reference. All models: driver + enclosure into free space (4pi), 1 m, rms.

  sealed     closed-box (lumped/reference.closed_box)
  ported     vented box with leakage Ql (lumped/reference.vented_box)
  tl         1-D lossy transmission line: driver back at the closed end,
             radiating mouth (Z_in = Z0 (Zr + j Z0 tan kL)/(Z0 + j Zr tan kL))
  bandpass4  sealed rear chamber + vented front chamber, port output only

Alignments (Small / Thiele approximations):
  sealed     Qtc target:  Vb = Vas / ((Qtc/Qts)^2 - 1)
  ported     QB3-like:    Vb = 15 Qts^2.87 Vas,  fb = 0.42 Fs Qts^-0.9
  tl         line tuned to Fs: L = c / (4 Fs), area ~ Sd
  bandpass4  rear as sealed Qtc 0.707, front = rear, fb = 1.4 Fs
"""
from __future__ import annotations

import numpy as np

from ..constants import C0, P_REF, RHO0
from ..drivers.model import Driver
from .reference import closed_box, port_end_correction, vented_box

FREQS = np.geomspace(10, 400, 300)


def suggest(kind: str, drv: Driver) -> dict:
    """Starting design for a driver: {volume, fb, line_length, line_area, notes}."""
    Qts, Vas, Fs = drv.Qts, drv.Vas, drv.Fs
    notes = []
    out = {"notes": notes}
    if kind == "sealed":
        qtc = 0.707
        if Qts >= 0.6:
            qtc = min(1.1, Qts * 1.35)
            notes.append(f"Qts {Qts:.2f} is high for a sealed box; aiming for Qtc {qtc:.2f}.")
        out["volume"] = Vas / ((qtc / Qts) ** 2 - 1)
        out["qtc"] = qtc
    elif kind == "ported":
        if Qts > 0.5:
            notes.append(f"Qts {Qts:.2f} is high for a ported box; expect a peaky response.")
        if Qts < 0.2:
            notes.append(f"Qts {Qts:.2f} is very low; consider a horn or a small sealed box.")
        out["volume"] = 15 * Qts ** 2.87 * Vas
        out["fb"] = 0.42 * Fs * Qts ** -0.9
    elif kind == "tl":
        out["line_length"] = C0 / (4 * Fs)
        out["line_area"] = drv.Sd * 1.1
        out["volume"] = out["line_length"] * out["line_area"]
        notes.append("Line tuned to the driver's resonance (quarter wavelength at Fs).")
    elif kind == "bandpass4":
        rear = Vas / ((0.707 / Qts) ** 2 - 1) if Qts < 0.65 else Vas
        out.update(rear_volume=rear, front_volume=rear, volume=2 * rear, fb=1.4 * Fs)
    return out


def _radiation_resistance(w):
    return RHO0 * C0 * (w / C0) ** 2 / (4 * np.pi)  # small monopole, 4pi


def _drive(drv, Zbox_acoustic, w, V):
    """Driver with an acoustic load Zbox on the cone back (front radiates into 4pi)."""
    a = drv.piston_radius
    m1 = 8.0 / 3.0 * RHO0 * a ** 3
    Zmech = (drv.Rms + _radiation_resistance(w) * drv.Sd ** 2 + 1j * w * (drv.Mmd + 2 * m1)
             + 1 / (1j * w * drv.Cms) + drv.Sd ** 2 * Zbox_acoustic)
    Ze = drv.Ze(w)
    u = drv.Bl * V / (Ze * Zmech + drv.Bl ** 2)
    I = (V - drv.Bl * u) / Ze
    return u, V / I


def predict(kind: str, drv: Driver, p: dict, V: float = 2.83, f=FREQS) -> dict:
    """{f, spl, phase, Z, x_peak_mm, port_v_peak (or None)} for the wizard preview.

    p keys: volume (m^3), fb, port_area, port_length (ported/bandpass), Ql,
    line_length, line_area, line_loss (tl), rear_volume, front_volume (bandpass)."""
    w = 2 * np.pi * f
    k = w / C0
    out = {"f": f, "port_v_peak": None}
    if kind == "sealed":
        r = closed_box(drv, p["volume"], f, V=V)
        pr, u, Z = r["p"], r["u"], r["Z"]
    elif kind == "ported":
        r_eq = np.sqrt(p["port_area"] / np.pi)
        r = vented_box(drv, p["volume"], r_eq, p["port_length"], f, V=V, Ql=p.get("Ql", 10.0))
        pr, u, Z = r["p"], r["u"], r["Z"]
        out["port_v_peak"] = np.abs(r["Up"]) / p["port_area"] * np.sqrt(2)
    elif kind == "tl":
        L, S = p["line_length"], p["line_area"]
        alpha = p.get("line_loss", 0.03)  # damping (stuffing): imaginary part of k relative
        kc = k * (1 - 1j * alpha)
        Z0 = RHO0 * C0 / S
        a_m = np.sqrt(S / np.pi)
        Zr = Z0 * ((k * a_m) ** 2 / 2 + 1j * 0.61 * k * a_m)  # unflanged-ish mouth load
        t = np.tan(kc * L)
        Zin = Z0 * (Zr + 1j * Z0 * t) / (Z0 + 1j * Zr * t)
        u, Z = _drive(drv, Zin, w, V)
        Uc = drv.Sd * u
        Qm = -Uc / (np.cos(kc * L) + 1j * (Zr / Z0) * np.sin(kc * L))  # mouth outflow
        pr = 1j * w * RHO0 * (Uc + Qm) / (4 * np.pi) * np.exp(-1j * k)
        out["port_v_peak"] = np.abs(Qm) / S * np.sqrt(2)
    elif kind == "bandpass4":
        Cr = p["rear_volume"] / (RHO0 * C0 ** 2)
        Cf = p["front_volume"] / (RHO0 * C0 ** 2)
        A, L = p["port_area"], p["port_length"]
        r_eq = np.sqrt(A / np.pi)
        Map = RHO0 * (L + port_end_correction(r_eq)) / A
        Zp = 1j * w * Map + _radiation_resistance(w)
        Zf = 1 / (1j * w * Cf + 1 / Zp)
        Zr_ = 1 / (1j * w * Cr)
        u, Z = _drive(drv, Zf + Zr_, w, V)
        Up = drv.Sd * u * Zf / Zp
        pr = 1j * w * RHO0 * Up / (4 * np.pi) * np.exp(-1j * k)
        out["port_v_peak"] = np.abs(Up) / A * np.sqrt(2)
    else:
        raise ValueError(kind)
    out["spl"] = 20 * np.log10(np.abs(pr) / P_REF + 1e-30)
    out["phase"] = np.degrees(np.angle(pr))
    out["Z"] = np.abs(Z)
    out["x_peak_mm"] = np.abs(u / (1j * w)) * np.sqrt(2) * 1e3
    return out


def voltage_for_power(drv: Driver, watts: float) -> float:
    """Rms voltage for a nominal electrical power into the nominal impedance."""
    return float(np.sqrt(watts * (drv.nominal_impedance or drv.Re * 1.25)))


def f3(f, spl, fs_driver):
    """(-3 dB frequency, reference level): reference = mean SPL from 3x to 6x the
    driver's Fs (above any sensible alignment's roll-off), searched downward."""
    lo, hi = 3 * fs_driver, min(6 * fs_driver, f[-1])
    m = (f >= lo) & (f <= hi)
    if not m.any():
        m = f >= f[len(f) // 2]
    ref = float(np.mean(spl[m]))
    i0 = int(np.argmax(m))
    for i in range(i0, 0, -1):
        if spl[i - 1] < ref - 3 <= spl[i]:
            return float(np.exp(np.interp(ref - 3, [spl[i - 1], spl[i]], np.log([f[i - 1], f[i]])))), ref
    return None, ref
