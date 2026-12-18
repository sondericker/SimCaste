"""Instant (lumped / 1-D) predictions and starting alignments for the box wizard.

These are fast approximations for designing interactively; the FEM run is the
reference. All models: driver + enclosure into free space (4pi), 1 m, rms.

  sealed     closed-box (lumped/reference.closed_box)
  ported     vented box with leakage Ql (lumped/reference.vented_box)
  tl         1-D lossy transmission line: driver back at the closed end,
             radiating mouth (Z_in = Z0 (Zr + j Z0 tan kL)/(Z0 + j Zr tan kL))
  bandpass4  sealed rear chamber + vented front chamber, port output only
  passive    sealed box + passive radiator(s) (lumped/reference.passive_radiator_box, Small 1974)
  paraflex   1-D two-line network (Hovorka): cone front -> HTR line, cone back -> LTR line,
             both meet at a junction feeding the shared segment that radiates from the mouth
             (transfer matrices; the cone sees p_front - p_back)

Alignments (Small / Thiele approximations):
  sealed     Qtc target:  Vb = Vas / ((Qtc/Qts)^2 - 1)
  ported     QB3-like:    Vb = 15 Qts^2.87 Vas,  fb = 0.42 Fs Qts^-0.9
  tl         line tuned to Fs: L = c / (4 Fs), area ~ Sd
  bandpass4  rear as sealed Qtc 0.707, front = rear, fb = 1.4 Fs
  passive    as ported (QB3-like volume and tuning); the radiator's add-on mass sets fb
  paraflex   LTR tuned a little below Fs (0.85 Fs), HTR ~1.7 octaves higher (3.2 x),
             line areas ~1.5 Sd (thesis case: 29.5 / 95 Hz with Fs 34 Hz)
"""
from __future__ import annotations

import numpy as np

from ..constants import C0, P_REF, RHO0
from ..drivers.model import Driver
from .reference import closed_box, passive_radiator_box, port_end_correction, vented_box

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
    elif kind in ("ported", "passive"):
        if Qts > 0.5:
            notes.append(f"Qts {Qts:.2f} is high for a ported box; expect a peaky response.")
        if Qts < 0.2:
            notes.append(f"Qts {Qts:.2f} is very low; consider a horn or a small sealed box.")
        out["volume"] = 15 * Qts ** 2.87 * Vas
        out["fb"] = 0.42 * Fs * Qts ** -0.9
        if kind == "passive":
            notes.append("A passive radiator works like a port with a spring: its add-on mass sets the tuning. "
                         "Give it 1.5-2x the woofer's cone area and more excursion.")
    elif kind == "tl":
        out["line_length"] = C0 / (4 * Fs)
        out["line_area"] = drv.Sd * 1.1
        out["volume"] = out["line_length"] * out["line_area"]
        notes.append("Line tuned to the driver's resonance (quarter wavelength at Fs).")
    elif kind == "bandpass4":
        rear = Vas / ((0.707 / Qts) ** 2 - 1) if Qts < 0.65 else Vas
        out.update(rear_volume=rear, front_volume=rear, volume=2 * rear, fb=1.4 * Fs)
    elif kind == "paraflex":
        fb = 0.85 * Fs
        out.update(fb=fb, f_htr=3.2 * fb, line_length=C0 / (4 * fb), line_area=1.5 * drv.Sd)
        out["volume"] = out["line_length"] * out["line_area"] * 1.4
        notes.append("Long line tuned just below Fs; short line about 1.7 octaves higher.")
    return out


def _line(k, Z0, L):
    """ABCD matrix entries of a uniform line: [p1, U1] = [[A, B], [C, D]] [p2, U2]."""
    c, s = np.cos(k * L), np.sin(k * L)
    return c, 1j * Z0 * s, 1j * s / Z0, c


def paraflex_network(f, Sd, L_htr, S_htr, L_ltr, S_ltr, L_sh, S_sh, loss=0.02):
    """Acoustic two-line network. Returns (Zbox, mouth_per_U): the load the cone sees
    (p_front - p_back per unit cone volume velocity) and the mouth volume velocity per unit
    cone volume velocity. L_htr/L_ltr are the lengths up to the junction (shared part excluded)."""
    w = 2 * np.pi * np.asarray(f, float)
    k = w / C0 * (1 - 1j * loss)
    k0 = w / C0
    a_m = np.sqrt(S_sh / np.pi)
    Zs0 = RHO0 * C0 / S_sh
    Zr = Zs0 * ((k0 * a_m) ** 2 / 2 + 1j * 0.61 * k0 * a_m)
    As, Bs, Cs, Ds = _line(k, Zs0, L_sh)
    Zj = (As * Zr + Bs) / (Cs * Zr + Ds)  # looking from the junction into the shared segment
    Ah, Bh, Ch, Dh = _line(k, RHO0 * C0 / S_htr, L_htr)
    Al, Bl, Cl, Dl = _line(k, RHO0 * C0 / S_ltr, L_ltr)
    Y = 1 / Zj + Ch / Dh + Cl / Dl

    def solve(Uf, Ub):
        pj = (Uf / Dh + Ub / Dl) / Y
        Uhj = (Uf - Ch * pj) / Dh
        Ulj = (Ub - Cl * pj) / Dl
        pf = Ah * pj + Bh * Uhj
        pb = Al * pj + Bl * Ulj
        Um = (Uhj + Ulj) / (Cs * Zr + Ds)
        return pf, pb, Um

    # the cone pushes +U into the HTR (front) and draws -U from the LTR (back)
    pf, pb, Um = solve(1.0, -1.0)
    return pf - pb, Um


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
    elif kind == "passive":
        # p: pr (the radiator, Driver), pr_mass (add-on mass per radiator, kg), n_pr
        n = int(p.get("n_pr", 1))
        prd = p["pr"].with_added_mass(max(float(p.get("pr_mass", 0.0)), 0.0))
        r = passive_radiator_box(drv, prd, p["volume"], f, V=V, n_pr=n)
        pr, u, Z = r["p"], r["u"], r["Z"]
        out["pr_x_peak_mm"] = np.abs(r["x_pr"]) * np.sqrt(2) * 1e3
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
    elif kind == "paraflex":
        S_sh = p.get("mouth_area", p["line_area"])
        Zbox, mU = paraflex_network(f, drv.Sd, p["htr_length"] - p["shared_length"], p.get("htr_area", p["line_area"]),
                                    p["line_length"] - p["shared_length"], p["line_area"], p["shared_length"], S_sh,
                                    p.get("line_loss", 0.02))
        # _drive adds the cone's own front radiation; here the front is enclosed, which is a tiny term
        u, Z = _drive(drv, Zbox, w, V)
        Qm = drv.Sd * u * mU
        pr = 1j * w * RHO0 * Qm / (4 * np.pi) * np.exp(-1j * k)
        out["port_v_peak"] = np.abs(Qm) / S_sh * np.sqrt(2)
    else:
        raise ValueError(kind)
    out["spl"] = 20 * np.log10(np.abs(pr) / P_REF + 1e-30)
    # the cone's own front share (the rest is the port, radiator, line mouth); an enclosed cone has none
    out["p_cone"] = (np.zeros(len(f), complex) if kind in ("bandpass4", "paraflex")
                     else 1j * w * RHO0 * drv.Sd * u / (4 * np.pi) * np.exp(-1j * k))
    out["phase"] = np.degrees(np.angle(pr))
    out["Z"] = np.abs(Z)
    out["Zc"] = np.asarray(Z, complex) * np.ones(len(f))
    out["x_peak_mm"] = np.abs(u / (1j * w)) * np.sqrt(2) * 1e3
    return out


def voltage_for_power(drv: Driver, watts: float) -> float:
    """Rms voltage for a nominal electrical power into the nominal impedance."""
    return float(np.sqrt(watts * (drv.nominal_impedance or drv.Re * 1.25)))


def rated_impedance(f, Z, f_lo=None) -> float:
    """Rated (nominal) impedance as IEC 60268-5 sets it: the largest of 2, 4, 6, 8, 16 ohm whose 80 % the modulus
    never falls below in the speaker's range (from f_lo, e.g. its F3, up)."""
    f, z = np.asarray(f, float), np.abs(np.asarray(Z))
    m = f >= (f_lo or f[0])
    zmin = float(np.min(z[m] if m.any() else z))
    return max([r for r in (2.0, 4.0, 6.0, 8.0, 16.0) if 0.8 * r <= zmin + 1e-9] or [2.0])


def spl_1w(spl_283, rated_ohm) -> float:
    """Sensitivity at 1 W into the rated impedance from the level at 2.83 V (2.83 V is 1 W into 8 ohm)."""
    return float(spl_283 + 20 * np.log10(np.sqrt(rated_ohm) / 2.83))


def midband(f, spl, lo: float = 500.0, hi: float = 2000.0) -> float:
    """Log-frequency mean level over the midband (500 Hz to 2 kHz): a full-range speaker's sensitivity, above
    its baffle step and around the woofer-to-tweeter handover."""
    f, spl = np.asarray(f, float), np.asarray(spl, float)
    m = (f >= lo) & (f <= hi)
    if m.sum() < 2:
        return float(np.interp(np.sqrt(lo * hi), f, spl))
    lf = np.log(f[m])
    return float(np.trapezoid(spl[m], lf) / (lf[-1] - lf[0]))


def rolloff_below(f, spl, level, i0, span=2.0):
    """The frequency where the response, followed down from index i0, falls below level and stays below it for
    the octave beneath (span: frequency ratio; or down to the first point): the low roll-off. A narrower dip that
    comes back up (a line's half-wave notch, a port's dip) is stepped over; it is ripple, not the bass limit."""
    f, spl = np.asarray(f, float), np.asarray(spl, float)
    for i in range(int(i0), 0, -1):
        if spl[i - 1] < level <= spl[i]:
            fc = float(np.exp(np.interp(level, [spl[i - 1], spl[i]], np.log([f[i - 1], f[i]]))))
            j = int(np.searchsorted(f, fc / span))
            if np.all(spl[j:i] < level):
                return fc
    return None


def f3(f, spl, fs_driver):
    """(-3 dB frequency, reference level): reference = mean SPL from 3x to 6x the
    driver's Fs (above any sensible alignment's roll-off), searched downward."""
    lo, hi = 3 * fs_driver, min(6 * fs_driver, f[-1])
    m = (f >= lo) & (f <= hi)
    if not m.any():
        m = f >= f[len(f) // 2]
    ref = float(np.mean(spl[m]))
    # downward from the band's loudest point: a response still rising through the band (horn loading) starts
    # below ref - 3 at the band's bottom, and a search from there found no crossing ("F3 -")
    idx = np.where(m)[0]
    i0 = int(idx[np.argmax(spl[m])])
    return rolloff_below(f, spl, ref - 3, i0), ref
