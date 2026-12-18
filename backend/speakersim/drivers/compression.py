"""Compression drivers as a source at the throat (the "source module").

A compression driver is seen from its throat as a Thevenin source: an open-circuit pressure p_s and a source
impedance z_s (specific, Pa s/m, over the throat area St). Whatever is in front of the throat (a horn, a plane-wave
tube, a waveguide in a cabinet) is a load z_L, and the throat then gets

    volume velocity  U = p_s St / (z_s + z_L),       throat pressure  p_t = p_s z_L / (z_s + z_L).

The solvers (3D FEM, transient, analytic) drive every compression driver as a MATCHED source (z_s = rho c) per unit
p_s and store the mean throat pressure Pt of that solve (SweepResult.Pt). That gives the load the horn presents,
z_L = rho c Pt / (1 - Pt), and any other source is then applied after the solve (no re-solve): the matched
excitation that makes the same throat flow is

    s_eq = p_s (rho c + z_L) / (z_s + z_L).

Valid while the throat carries a plane wave (below the throat's first cross mode, k a = 3.83).

Source models, best first:
  * designed: a driver from the compression driver designer (geometry/cd_design.py) carries the acoustic two-port
    from its diaphragm to its throat, solved in 2D (`cd_twoport`: chamber, phase plug slots, their viscothermal
    losses and the chamber's radial modes), in place of the lumped chamber + channel chain below; with its motor
    (T/S data) it is a motor model like the next one.
  * motor: the driver's T/S data (Re, Le, Bl, Mms or Mmd, Cms or Fs, Rms or Qms, Sd) plus its front chamber volume
    (between the diaphragm and the phase plug, `front_chamber`), optionally its rear chamber (`rear_chamber`), the
    phase plug's channel length (`plug_length`) and, for a central exit, its radius (`chamber_exit_radius`). A
    two-port chain: voice coil -> diaphragm -> front chamber compliance (shunt) -> the air running radially through
    the chamber to the exit (mass) -> the channels as a plane-wave tube of the throat's area -> throat. It also gives the electrical
    impedance and the diaphragm's excursion with the real load. With a datasheet plane-wave-tube curve as well, the
    curve calibrates the level (the model keeps the phase and the impedance).
  * pwt curve: the datasheet's plane-wave-tube response (`pwt_curve`: f, dB at `watts` into the nominal impedance)
    with a matched source impedance (Cinanni's method when nothing else is known); minimum phase from the curve.
  * generic: the PWT sensitivity with 2nd-order roll-offs at f_low / f_high and a matched source (as before).
"""
from __future__ import annotations

import math

import numpy as np

from ..constants import C0, P_REF, RHO0

Z0 = RHO0 * C0


def throat_area(drv) -> float:
    return math.pi * (0.5 * drv.throat_diameter) ** 2


def has_motor(drv) -> bool:
    """True when the driver has the T/S data and the front chamber (or a designed two-port) the source needs."""
    if not all(getattr(drv, k, None) for k in ("Re", "Bl", "Mmd", "Cms", "Rms", "Sd")):
        return False
    return bool(getattr(drv, "front_chamber", None) or getattr(drv, "cd_twoport", None))


def designed(drv) -> bool:
    return bool(getattr(drv, "cd_twoport", None))


def model_name(drv) -> str:
    if has_motor(drv) and designed(drv):
        return "designed"
    if has_motor(drv):
        return "motor + PWT curve" if getattr(drv, "pwt_curve", None) else "motor"
    return "PWT curve" if getattr(drv, "pwt_curve", None) else "generic"


def _volts_ref(drv, watts: float) -> float:
    R = drv.nominal_impedance or drv.Re or 8.0
    return math.sqrt(watts * R)


# ------------------------------------------------------------------ the two-port (motor model)
def chamber_flow_mass(r_diaphragm: float, depth: float, r_exit: float) -> float:
    """Acoustic mass (kg/m^4) of the air running radially through a thin front chamber of the given depth from the
    whole diaphragm (uniform inflow) to a central exit of radius r_exit: from the flow's kinetic energy,
    rho / (2 pi depth) * integral_{r_exit}^{a} ((a^2 - r^2) / (a^2 - r_exit^2))^2 dr / r."""
    a, b = float(r_diaphragm), float(r_exit)
    if a <= b or depth <= 0:
        return 0.0
    r = np.geomspace(b, a, 2001)
    g = ((a * a - r * r) / (a * a - b * b)) ** 2 / r
    return RHO0 * float(np.trapezoid(g, r)) / (2 * math.pi * depth)


def _radial_mass(drv, f):
    """j w M of the chamber's radial flow (when the exit radius is known), else 0."""
    b = getattr(drv, "chamber_exit_radius", None)
    if not b:
        return 0.0
    M = chamber_flow_mass(math.sqrt(drv.Sd / math.pi), drv.front_chamber / drv.Sd, b)
    return 1j * 2 * np.pi * np.asarray(f, float) * M


def _channel(drv, f):
    """ABCD of the phase plug's channels as a plane-wave tube of length plug_length and the throat's area:
    p_in = A p_out + B U_out, U_in = C p_out + D U_out (identity without a length)."""
    f = np.asarray(f, float)
    L = getattr(drv, "plug_length", None) or 0.0
    kL = 2 * np.pi * f / C0 * L
    Zc = Z0 / throat_area(drv)
    return np.cos(kL), 1j * Zc * np.sin(kL), 1j * np.sin(kL) / Zc, np.cos(kL)


def _chain(drv, f):
    """(p1, Z1, ABCD): the Thevenin source at the chamber's exit (diaphragm source with the chamber compliance in
    shunt and the radial flow's mass in series) and the channels to the throat."""
    P_d, Z_d, Z_c, _Zeb, _Zm = _two_port(drv, f)
    if designed(drv):                     # the chamber and plug are inside the solved two-port
        return P_d, Z_d, twoport_abcd(drv.cd_twoport, f)
    p1 = P_d * Z_c / (Z_d + Z_c)
    Z1 = Z_d * Z_c / (Z_d + Z_c) + _radial_mass(drv, f)
    return p1, Z1, _channel(drv, f)


# rear chamber fill (ESTIMATED, typical values for loosely packed fiber / open-cell foam): the air's compression
# moves toward isothermal (the chamber acts bigger) and the fill takes energy out (a loss factor on its stiffness)
REAR_FILL = {None: (1.0, 0.0), "none": (1.0, 0.0), "light": (1.15, 0.12), "dense": (1.3, 0.3)}
REAR_FILL_NAMES = {"none": "None (air)", "light": "Light (fiber)", "dense": "Dense (foam)"}


def rear_chamber_z(drv, w):
    """The rear chamber's mechanical impedance on the diaphragm (N s/m), with its fill; 0 without a rear chamber."""
    Vr = getattr(drv, "rear_chamber", None)
    if not Vr:
        return 0.0
    k, eta = REAR_FILL.get(getattr(drv, "rear_fill", None), (1.0, 0.0))
    return drv.Sd ** 2 * RHO0 * C0 ** 2 * (1 + 1j * eta) / (1j * w * Vr * k)


def _two_port(drv, f):
    """(P_d, Z_d, Z_c, Zeb, Zm): the diaphragm side as an acoustic source per 1 V (P_d = Bl / (Zeb Sd), Z_d =
    (Zm + Bl^2 / Zeb) / Sd^2), the front chamber's compliance Z_c (shunt), the blocked coil and the mechanics."""
    w = 2 * np.pi * np.asarray(f, float)
    Zeb = drv.Ze(w)
    Zm = drv.Rms + 1j * w * drv.Mmd + 1.0 / (1j * w * drv.Cms)
    Zm = Zm + rear_chamber_z(drv, w)
    Sd = drv.Sd
    P_d = drv.Bl / (Zeb * Sd)
    Z_d = (Zm + drv.Bl ** 2 / Zeb) / Sd ** 2
    Z_c = RHO0 * C0 ** 2 / (1j * w * drv.front_chamber) if drv.front_chamber else None
    return P_d, Z_d, Z_c, Zeb, Zm


def twoport_abcd(tp: dict, f):
    """The designed two-port's A, B, C, D at f (interpolated in log f on the real and imaginary parts; held at the
    ends)."""
    f = np.asarray(f, float)
    lf, lq = np.log(np.asarray(tp["f"], float)), np.log(f)
    out = []
    for k in "ABCD":
        v = np.asarray(tp[k], float)
        out.append(np.interp(lq, lf, v[:, 0]) + 1j * np.interp(lq, lf, v[:, 1]))
    return tuple(out)


def _motor_source(drv, f):
    """(p_s, z_s) per 1 V from the two-port: Thevenin at the throat."""
    p1, Z1, (A, B, C, D) = _chain(drv, f)
    den = A + Z1 * C
    return p1 / den, (B + Z1 * D) / den * throat_area(drv)


# ------------------------------------------------------------------ PWT curve
def _min_phase(f, mag_db, fq):
    """Minimum phase (radians) at fq of a magnitude response given on f (Bode's gain-phase integral on a log grid;
    mag_db already carries its end slopes, see _curve)."""
    u = np.linspace(np.log(f[0]), np.log(f[-1]), 4096)
    L = np.interp(u, np.log(f), mag_db * math.log(10) / 20)             # ln|H|
    dL = np.gradient(L, u)
    out = np.zeros(len(fq))
    for i, x in enumerate(np.log(fq)):
        v = u - x
        with np.errstate(divide="ignore"):
            kern = np.log(1.0 / np.tanh(np.abs(v) / 2 + 1e-12))
        out[i] = np.trapezoid(dL * kern, u) / math.pi
    return out


def _end_slope(lf, db, lo: bool):
    """dB per unit ln f over the last third of an octave at one end of a curve (clipped to +-24 dB/oct)."""
    span = math.log(2) / 3
    sel = lf <= lf[0] + span if lo else lf >= lf[-1] - span
    if sel.sum() < 2:
        sel = np.arange(len(lf)) < 2 if lo else np.arange(len(lf)) >= len(lf) - 2
    k = np.polyfit(lf[sel], db[sel], 1)[0]
    lim = 24 / math.log(2)
    return float(np.clip(k, -lim, lim))


def _curve(drv, f):
    """The PWT curve at f as dB per 1 V; beyond the measured range it carries on at its end slopes."""
    c = drv.pwt_curve
    lf0 = np.log(np.asarray(c["f"], float))
    db = np.asarray(c["db"], float) - 20 * math.log10(_volts_ref(drv, float(c.get("watts") or 1.0)))
    lf = np.log(np.asarray(f, float))
    y = np.interp(lf, lf0, db)
    y = np.where(lf < lf0[0], db[0] + _end_slope(lf0, db, True) * (lf - lf0[0]), y)
    y = np.where(lf > lf0[-1], db[-1] + _end_slope(lf0, db, False) * (lf - lf0[-1]), y)
    return y


def _curve_source(drv, f):
    """(p_s, z_s) per 1 V from the PWT curve alone: matched source, p_s = 2 p_t, minimum phase."""
    c = drv.pwt_curve
    fc = np.asarray(c["f"], float)
    db = _curve(drv, f)
    grid = np.geomspace(min(fc[0], np.min(f)) / 100, max(fc[-1], np.max(f)) * 100, 800)
    ph = _min_phase(grid, _curve(drv, grid), np.asarray(f, float))
    p_t = P_REF * 10 ** (db / 20) * np.exp(1j * ph)
    return 2.0 * p_t, np.full(len(np.atleast_1d(f)), Z0, complex)


# ------------------------------------------------------------------ public
def source(drv, f):
    """(p_s, z_s) at the throat per 1 V rms at the terminals: open-circuit pressure (Pa) and specific source
    impedance (Pa s/m)."""
    f = np.asarray(f, float)
    if has_motor(drv):
        p_s, z_s = _motor_source(drv, f)
        if getattr(drv, "pwt_curve", None):           # the measured level calibrates the model's
            p_t = p_s * Z0 / (z_s + Z0)
            target = _curve(drv, f)
            have = 20 * np.log10(np.maximum(np.abs(p_t), 1e-30) / P_REF)
            p_s = p_s * 10 ** ((target - have) / 20)
        return p_s, z_s
    if getattr(drv, "pwt_curve", None):
        return _curve_source(drv, f)
    R = drv.nominal_impedance or 8.0
    return drv.cd_source_pressure(f, 1.0 / R), np.full(len(f), Z0, complex)


def pwt_pressure(drv, f, volts: float = 1.0):
    """The pressure the driver makes in an endless plane-wave tube of the throat's size (z_L = rho c)."""
    p_s, z_s = source(drv, f)
    return volts * p_s * Z0 / (z_s + Z0)


def load_from_pt(Pt):
    """The throat load z_L (specific) from the mean throat pressure of a matched unit-p_s solve."""
    Pt = np.asarray(Pt, complex)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(np.abs(1 - Pt) > 1e-9, Z0 * Pt / (1 - Pt), 1e9 * Z0)


def equivalent_excitation(drv, f, zL):
    """s_eq per 1 V: the matched-source excitation that gives this driver's throat flow into the load zL."""
    p_s, z_s = source(drv, f)
    return p_s * (Z0 + zL) / (z_s + zL)


def electrical(drv, f, zL, V):
    """With a motor model: the coil and diaphragm under the load zL at the terminal voltage V (complex, per f):
    {"impedance", "current", "velocity" (diaphragm), "excursion", "Za_self" (mechanical load on the diaphragm)};
    None without one."""
    if not has_motor(drv):
        return None
    w = 2 * np.pi * np.asarray(f, float)
    P_d, Z_d, Z_c, Zeb, Zm = _two_port(drv, f)
    Z_A = zL / throat_area(drv)
    if designed(drv):                                   # the load seen from the diaphragm through the solved plug
        A, B, C, D = twoport_abcd(drv.cd_twoport, f)
        Zp = (A * Z_A + B) / (C * Z_A + D)
    else:
        A, B, C, D = _channel(drv, f)
        Z_A = (A * Z_A + B) / (C * Z_A + D) + _radial_mass(drv, f)   # the throat load seen from the chamber
        Zp = Z_c * Z_A / (Z_c + Z_A)                   # front chamber in parallel with it
    Zmech_load = drv.Sd ** 2 * Zp
    Zin = Zeb + drv.Bl ** 2 / (Zm + Zmech_load)
    I = V / Zin
    u = drv.Bl * I / (Zm + Zmech_load)
    return {"impedance": Zin, "current": I, "velocity": u, "excursion": u / (1j * w), "Za_self": Zmech_load,
            "Za_eff": Zmech_load, "voltage": V, "power_in": np.real(V * np.conj(I))}

