"""Porous absorbers (open-cell foam, fibre fill) as equivalent fluids.

Each model returns the complex effective density rho_e(w) and bulk modulus
K_e(w), used in the Helmholtz operator  div(1/rho grad p) + w^2/K p = 0.
Time convention e^{+jwt} (engineering): lossy media have Im(k) < 0.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from ..constants import C0, ETA, GAMMA, P0, PRANDTL, RHO0


@dataclass
class PorousMaterial:
    id: str
    name: str
    model: str = "miki"  # "miki" | "jca"
    sigma: float = 10000.0  # flow resistivity, Pa.s/m^2 (= N.s/m^4)
    porosity: float = 0.98
    tortuosity: float = 1.05
    visc_length: float = 100e-6  # Lambda, m
    therm_length: float = 200e-6  # Lambda', m
    notes: str = ""

    def rho_k(self, f: float | np.ndarray):
        if self.model == "miki":
            return miki(f, self.sigma)
        return jca(f, self.sigma, self.porosity, self.tortuosity, self.visc_length, self.therm_length)

    def to_dict(self):
        return asdict(self)


def miki(f, sigma):
    """Miki (1990) correction of Delany-Bazley. Valid roughly 0.01 < f/sigma < 1."""
    f = np.asarray(f, dtype=float)
    w = 2 * np.pi * f
    X = f / sigma
    zc = RHO0 * C0 * (1 + 0.070 * X**-0.632 - 1j * 0.107 * X**-0.632)
    kc = (w / C0) * (1 + 0.109 * X**-0.618 - 1j * 0.160 * X**-0.618)
    rho = zc * kc / w
    K = zc * w / kc
    return rho, K


def jca(f, sigma, phi, alpha_inf, lam, lam_p):
    """Johnson-Champoux-Allard equivalent fluid (rigid frame)."""
    f = np.asarray(f, dtype=float)
    w = 2 * np.pi * f
    G = np.sqrt(1 + 4j * alpha_inf**2 * ETA * RHO0 * w / (sigma**2 * lam**2 * phi**2))
    rho = (alpha_inf * RHO0 / phi) * (1 + sigma * phi / (1j * w * RHO0 * alpha_inf) * G)
    Gp = np.sqrt(1 + 1j * RHO0 * w * PRANDTL * lam_p**2 / (16 * ETA))
    K = (GAMMA * P0 / phi) / (GAMMA - (GAMMA - 1) / (1 + 8 * ETA / (1j * lam_p**2 * PRANDTL * w * RHO0) * Gp))
    return rho, K


BUILTIN_FOAMS = [
    PorousMaterial("pu-foam-light", "Open-cell PU foam (light, ~10k rayl/m)", "jca", 10000, 0.98, 1.05, 150e-6, 300e-6,
                   "Typical acoustic open-cell polyurethane."),
    PorousMaterial("pu-foam-dense", "Open-cell PU foam (dense, ~25k rayl/m)", "jca", 25000, 0.97, 1.1, 80e-6, 160e-6),
    PorousMaterial("polyfill", "Polyester fibre fill (loose)", "miki", 4000, notes="Delany-Bazley-Miki; loose polyfill."),
    PorousMaterial("mineral-wool", "Mineral wool 40 kg/m3", "miki", 20000),
]
