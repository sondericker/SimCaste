"""Analytic lumped-element references used to validate the FEM engine."""
from __future__ import annotations

import numpy as np

from ..constants import C0, RHO0
from ..drivers.model import Driver


def closed_box(drv: Driver, Vb: float, f: np.ndarray, V: float = 2.83, r: float = 1.0, space: str = "4pi"):
    """Closed box, piston radiation into free space (4pi) or half space (2pi).

    Valid for ka << 1 (box small vs wavelength). Returns dict of complex arrays.
    """
    w = 2 * np.pi * f
    k = w / C0
    a = drv.piston_radius
    Sd = drv.Sd
    m1 = 8.0 / 3.0 * RHO0 * a**3  # radiation/box-side air mass per side
    Cab = Vb / (RHO0 * C0**2)
    omega_frac = 4 if space == "4pi" else 2
    Rrad = RHO0 * C0 * Sd * (k * a) ** 2 / (omega_frac / 2) / 2
    Zmech = drv.Rms + Rrad + 1j * w * (drv.Mmd + 2 * m1) + 1 / (1j * w * drv.Cms) + Sd**2 / (1j * w * Cab)
    Ze = drv.Ze(w)
    u = drv.Bl * V / (Ze * Zmech + drv.Bl**2)
    I = (V - drv.Bl * u) / Ze
    q = Sd * u
    p = 1j * w * RHO0 * q / (omega_frac * np.pi * r) * np.exp(-1j * k * r)
    fc = 1 / (2 * np.pi * np.sqrt((drv.Mmd + 2 * m1) * (1 / (1 / drv.Cms + Sd**2 / Cab))))
    return {"p": p, "u": u, "Z": V / I, "x": u / (1j * w), "fc": fc}


def port_end_correction(r: float) -> float:
    """Total port end correction: flush-flanged outer end (0.85 r) + free inner end (0.61 r)."""
    return (0.85 + 0.61) * r


def vented_box(drv: Driver, Vb: float, port_r: float, port_len: float, f: np.ndarray, V: float = 2.83,
               r: float = 1.0, Ql: float = np.inf):
    """Vented box, driver and port radiating into free space (4pi), lossless port.

    Lumped model (ka << 1): box compliance Cab, port mass Map with end
    corrections, radiation resistance on cone and port, no mutual coupling
    between cone and port. Ql = box leakage Q (inf for the lossless FEM case).
    Returns dict with p (1 m), u, Z, x, port volume velocity Up, fb, Vb.
    """
    w = 2 * np.pi * f
    k = w / C0
    a = drv.piston_radius
    Sd = drv.Sd
    m1 = 8.0 / 3.0 * RHO0 * a**3
    Cab = Vb / (RHO0 * C0**2)
    Sp = np.pi * port_r**2
    Map = RHO0 * (port_len + port_end_correction(port_r)) / Sp
    Ra = RHO0 * C0 * k**2 / (4 * np.pi)  # acoustic radiation resistance of a small monopole, 4pi
    Zp = 1j * w * Map + Ra
    Yb = 1j * w * Cab
    if np.isfinite(Ql):
        wb = 1 / np.sqrt(Map * Cab)
        Yb = Yb + 1 / (Ql / (wb * Cab))  # leak conductance
    Zbox = 1 / (Yb + 1 / Zp)  # box pressure per unit volume velocity drawn in by the cone back
    Zmech = drv.Rms + Ra * Sd**2 + 1j * w * (drv.Mmd + 2 * m1) + 1 / (1j * w * drv.Cms) + Sd**2 * Zbox
    Ze = drv.Ze(w)
    u = drv.Bl * V / (Ze * Zmech + drv.Bl**2)
    I = (V - drv.Bl * u) / Ze
    Uc = Sd * u
    Up = -Uc * Zbox / Zp  # port volume velocity, outward
    p = 1j * w * RHO0 * (Uc + Up) / (4 * np.pi * r) * np.exp(-1j * k * r)
    fb = 1 / (2 * np.pi * np.sqrt(Map * Cab))
    return {"p": p, "u": u, "Z": V / I, "x": u / (1j * w), "Up": Up, "fb": fb, "Vb": Vb}


def port_length_for(fb: float, Vb: float, port_r: float) -> float:
    """Physical port length that tunes a box of net volume Vb to fb."""
    Sp = np.pi * port_r**2
    return C0**2 * Sp / ((2 * np.pi * fb) ** 2 * Vb) - port_end_correction(port_r)


def infinite_baffle(drv: Driver, f: np.ndarray, V: float = 2.83) -> dict:
    """The driver on an infinite baffle (both sides open to half space), driven at V volts: cone velocity u,
    acceleration a = j w u and electrical impedance Z. The air load on the cone is the low-frequency mass of both
    sides (as closed_box); the device previews multiply their pressure per unit acceleration by a."""
    w = 2 * np.pi * np.asarray(f, float)
    k = w / C0
    a_r = drv.piston_radius
    m1 = 8.0 / 3.0 * RHO0 * a_r ** 3
    Rrad = RHO0 * C0 * drv.Sd * (k * a_r) ** 2          # both sides, half space each (low ka)
    Zmech = drv.Rms + Rrad + 1j * w * (drv.Mmd + 2 * m1) + 1 / (1j * w * drv.Cms)
    Ze = drv.Ze(w)
    u = drv.Bl * V / (Ze * Zmech + drv.Bl ** 2)
    return {"u": u, "a": 1j * w * u, "Z": V / ((V - drv.Bl * u) / Ze)}
