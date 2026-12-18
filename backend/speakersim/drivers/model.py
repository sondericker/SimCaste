"""Driver models.

Four kinds:
  * ``woofer``: moving-coil cone driver described by Thiele-Small parameters.
    The cone is a two-sided piston (front + back face) coupled to the FEM air
    load; voice coil Re + jwLe (optionally an L2/R2 semi-inductance branch).
  * ``tweeter``: the same T/S model as a one-sided piston (a dome with a sealed
    back chamber).
  * ``passive``: passive radiator (drone cone): a two-sided piston on its suspension with no motor (Sd, moving
    mass, compliance, mechanical losses, Xmax). Tuned by an add-on mass per placement (``with_added_mass``).
  * ``compression``: compression driver at a horn throat. Datasheets for these
    rarely give T/S data, so it is modeled as a one-sided pressure source with a
    matched (rho*c) source impedance, i.e. a plane-wave-tube calibrated
    generator, band-limited by high-/low-pass roll-offs.

All parameters are SI. Datasheet units are converted at the library boundary.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Optional

import numpy as np

from ..constants import C0, P_REF, RHO0


@dataclass
class Driver:
    id: str
    manufacturer: str
    model: str
    kind: str = "woofer"  # "woofer" | "tweeter" (one-sided dome, sealed back) | "passive" (radiator) | "compression"
    nominal_impedance: Optional[float] = None
    # --- Thiele-Small (woofer) ---
    Re: Optional[float] = None  # ohm
    Le: Optional[float] = None  # H
    L2: Optional[float] = None  # H (semi-inductance branch, optional)
    R2: Optional[float] = None  # ohm
    Bl: Optional[float] = None  # T.m
    Mms: Optional[float] = None  # kg, includes air load (datasheet convention)
    Mmd: Optional[float] = None  # kg, diaphragm only (no air load)
    Cms: Optional[float] = None  # m/N
    Rms: Optional[float] = None  # kg/s
    Sd: Optional[float] = None  # m^2
    Fs: Optional[float] = None  # Hz
    Qms: Optional[float] = None
    Qes: Optional[float] = None
    Qts: Optional[float] = None
    Vas: Optional[float] = None  # m^3
    Xmax: Optional[float] = None  # m (one-way linear)
    Xmech: Optional[float] = None  # m
    max_added_mass: Optional[float] = None  # kg, passive radiators: the most add-on mass the maker allows
    # --- Physical ---
    nominal_diameter: Optional[float] = None  # m
    cutout_diameter: Optional[float] = None  # m
    mounting_depth: Optional[float] = None  # m
    displacement_volume: Optional[float] = None  # m^3
    power_aes: Optional[float] = None  # W
    sensitivity_db: Optional[float] = None  # dB (conditions in notes)
    # --- Compression driver ---
    throat_diameter: Optional[float] = None  # m
    pwt_sensitivity_db: Optional[float] = None  # dB SPL in plane wave tube at 1 mW
    f_low: Optional[float] = None  # Hz, -3 dB high-pass corner (diaphragm resonance region)
    f_high: Optional[float] = None  # Hz, -3 dB low-pass corner
    front_chamber: Optional[float] = None  # m^3, air between the diaphragm and the phase plug (with T/S: motor model)
    rear_chamber: Optional[float] = None  # m^3, sealed air behind the diaphragm (if Cms is the bare suspension)
    rear_fill: Optional[str] = None  # what fills the rear chamber: None / "light" (fiber) / "dense" (foam); ESTIMATED
    plug_length: Optional[float] = None  # m, length of the phase plug's channels (a tube of the throat's area)
    chamber_exit_radius: Optional[float] = None  # m, a central exit's radius (adds the chamber's radial-flow mass)
    # datasheet plane-wave-tube response {"f": [Hz], "db": [dB SPL], "watts": input power into the nominal impedance}
    pwt_curve: Optional[dict] = None
    # Le/L2/R2 fitted to a measured impedance curve (drivers/vc_fit.py): {curve, band_Hz, rms_pct, datasheet}
    vc_fit: Optional[dict] = None
    # compression driver from the designer (geometry/cd_design.py): the diaphragm-to-throat acoustic two-port from
    # its 2D solve {"f": [Hz], "A"/"B"/"C"/"D": [[re, im]]} and the design itself (both: a design, not a product)
    cd_twoport: Optional[dict] = None
    cd_design: Optional[dict] = None
    # --- Cone shape (optional): JSON record of geometry.cone.ConeShape in mm, with its own "source"
    # (measured / datasheet / estimated). Used by the real-cone geometry (MeshSettings.cone_model).
    cone: Optional[dict] = None
    # --- Large signal (optional): Bl(x), Kms(x), Le(x), L2(x), R2(x) curves and thermal constants, each labelled
    # measured / datasheet / estimated with its source (drivers/large_signal.py)
    large_signal: Optional[dict] = None
    # --- Provenance ---
    source: str = ""
    verified: bool = False
    generic: bool = False
    notes: str = ""
    warnings: list = field(default_factory=list)

    # ------------------------------------------------------------------ derived
    @property
    def piston_radius(self) -> float:
        if self.kind == "compression":
            return 0.5 * self.throat_diameter
        return math.sqrt(self.Sd / math.pi)

    def cone_shape(self):
        """The cone's shape (geometry.cone.ConeShape): from the record when given, else estimated from Sd (marked
        'estimated'). None for compression drivers."""
        from ..geometry import cone as _cone
        if self.kind == "compression" or not self.Sd:
            return None
        if self.cone:
            return _cone.ConeShape.from_record(self.cone)
        return _cone.estimate(self.Sd)

    def air_load_mass(self) -> float:
        """Radiation mass of a baffled piston, one side: 8/3 rho a^3."""
        a = self.piston_radius
        return 8.0 / 3.0 * RHO0 * a**3

    def complete(self) -> "Driver":
        """Fill in derived T/S parameters and check consistency. Returns self."""
        if self.kind == "compression":
            self._complete_compression()
            return self
        if self.kind == "passive":
            self._complete_passive()
            return self
        self.warnings = []
        w = 2 * math.pi
        if self.Sd is None:
            raise ValueError(f"{self.id}: Sd is required")
        # Route 1: Fs, Qms, Qes, Re, Vas (+Sd) -> mechanical params
        if self.Cms is None and self.Vas is not None:
            self.Cms = self.Vas / (RHO0 * C0**2 * self.Sd**2)
        if self.Mms is None and self.Fs is not None and self.Cms is not None:
            self.Mms = 1.0 / ((w * self.Fs) ** 2 * self.Cms)
        if self.Cms is None and self.Fs is not None and self.Mms is not None:
            self.Cms = 1.0 / ((w * self.Fs) ** 2 * self.Mms)
        if self.Fs is None and self.Mms and self.Cms:
            self.Fs = 1.0 / (w * math.sqrt(self.Mms * self.Cms))
        if self.Mms is None or self.Cms is None:
            raise ValueError(f"{self.id}: need (Mms or Vas) with Fs, or Mms and Cms")
        ws = w * self.Fs
        if self.Rms is None and self.Qms is not None:
            self.Rms = ws * self.Mms / self.Qms
        if self.Bl is None and self.Qes is not None and self.Re is not None:
            self.Bl = math.sqrt(ws * self.Mms * self.Re / self.Qes)
        if self.Re is None or self.Bl is None or self.Rms is None:
            raise ValueError(f"{self.id}: need Re, Bl (or Qes) and Rms (or Qms)")
        if self.Le is None:
            self.Le = 0.0
            self.warnings.append("Le not given; assumed 0")
        # Derived Q / Vas for display + consistency checks against datasheet values
        qms = ws * self.Mms / self.Rms
        qes = ws * self.Mms * self.Re / self.Bl**2
        qts = qms * qes / (qms + qes)
        vas = RHO0 * C0**2 * self.Sd**2 * self.Cms
        for name, given, calc in (("Qms", self.Qms, qms), ("Qes", self.Qes, qes),
                                  ("Qts", self.Qts, qts), ("Vas", self.Vas, vas)):
            if given is not None and abs(calc - given) / given > 0.08:
                self.warnings.append(f"{name}: datasheet {given:.4g} vs derived {calc:.4g} (>8% mismatch)")
        self.Qms, self.Qes, self.Qts, self.Vas = self.Qms or qms, self.Qes or qes, self.Qts or qts, self.Vas or vas
        if self.Mmd is None:
            sides = 1.0 if self.kind == "tweeter" else 2.0   # a dome tweeter's back is sealed: air on one side
            self.Mmd = self.Mms - sides * self.air_load_mass()
            if self.Mmd <= 0:
                raise ValueError(f"{self.id}: Mmd <= 0 after removing air load; check Mms/Sd")
        return self

    @property
    def is_passive(self) -> bool:
        return self.kind == "passive"

    def _complete_passive(self):
        """A passive radiator: Sd, a mass (Mms with its air load, or Mmd), a compliance (Cms, Vas or Fs) and losses
        (Rms or Qms). Mms follows the driver convention: it includes the air load of both sides."""
        self.warnings = []
        w = 2 * math.pi
        if self.Sd is None:
            raise ValueError(f"{self.id}: Sd is required")
        if self.Mms is None and self.Mmd is not None:
            self.Mms = self.Mmd + 2.0 * self.air_load_mass()
        if self.Cms is None and self.Vas is not None:
            self.Cms = self.Vas / (RHO0 * C0**2 * self.Sd**2)
        if self.Mms is None and self.Fs and self.Cms:
            self.Mms = 1.0 / ((w * self.Fs) ** 2 * self.Cms)
        if self.Cms is None and self.Fs and self.Mms:
            self.Cms = 1.0 / ((w * self.Fs) ** 2 * self.Mms)
        if self.Mms is None or self.Cms is None:
            raise ValueError(f"{self.id}: a passive radiator needs Sd, a moving mass (Mms or Mmd) and a compliance "
                             "(Cms or Vas), or Fs with one of them")
        fs = 1.0 / (w * math.sqrt(self.Mms * self.Cms))
        if self.Fs is not None and abs(fs - self.Fs) / self.Fs > 0.08:
            self.warnings.append(f"Fs: datasheet {self.Fs:.4g} vs derived {fs:.4g} (>8% mismatch)")
        self.Fs = self.Fs or fs
        if self.Rms is None and self.Qms:
            self.Rms = w * fs * self.Mms / self.Qms
        if self.Rms is None:
            raise ValueError(f"{self.id}: a passive radiator needs Qms or Rms")
        self.Qms = self.Qms or w * fs * self.Mms / self.Rms
        self.Vas = self.Vas or RHO0 * C0**2 * self.Sd**2 * self.Cms
        if self.Mmd is None:
            self.Mmd = self.Mms - 2.0 * self.air_load_mass()
            if self.Mmd <= 0:
                raise ValueError(f"{self.id}: Mmd <= 0 after removing the air load; check Mms / Sd")
        self.Bl, self.Re, self.Le, self.Qes, self.Qts = 0.0, None, None, None, None

    def with_added_mass(self, m: float) -> "Driver":
        """A copy with add-on mass m (kg) on the cone (a passive radiator's tuning weights): Mms, Mmd and Fs move,
        the compliance and Rms stay (Qms follows)."""
        from dataclasses import replace
        if not m:
            return self
        d = replace(self, Mms=self.Mms + m, Mmd=self.Mmd + m, warnings=list(self.warnings))
        d.Fs = 1.0 / (2 * math.pi * math.sqrt(d.Mms * d.Cms))
        d.Qms = 2 * math.pi * d.Fs * d.Mms / d.Rms
        if self.max_added_mass is not None and m > self.max_added_mass * 1.001:
            d.warnings.append(f"add-on mass {m * 1e3:.0f} g is over the maker's {self.max_added_mass * 1e3:.0f} g")
        return d

    def _complete_compression(self):
        self.warnings = []
        if self.throat_diameter is None:
            raise ValueError(f"{self.id}: throat_diameter required")
        # the motor (drivers/compression.py two-port) when the T/S data is there; diaphragm mass = Mms (the air
        # load on a compression driver's diaphragm is the front chamber, modelled on its own)
        w = 2 * math.pi
        if self.Mmd is None and self.Mms is not None:
            self.Mmd = self.Mms
        if self.Mms is None and self.Mmd is not None:
            self.Mms = self.Mmd
        if self.Cms is None and self.Fs and self.Mms:
            self.Cms = 1.0 / ((w * self.Fs) ** 2 * self.Mms)
        if self.Fs is None and self.Mms and self.Cms:
            self.Fs = 1.0 / (w * math.sqrt(self.Mms * self.Cms))
        if self.Bl is None and self.Qes and self.Re and self.Fs and self.Mms:
            self.Bl = math.sqrt(w * self.Fs * self.Mms * self.Re / self.Qes)
        if self.Rms is None and self.Qms and self.Fs and self.Mms:
            self.Rms = w * self.Fs * self.Mms / self.Qms
        motor = [self.Re, self.Bl, self.Mms, self.Cms, self.Sd]
        if all(motor) and self.Rms is None:
            self.warnings.append("Rms / Qms not given: the motor model is not used")
        if all(motor) and self.Rms and not self.front_chamber:
            self.warnings.append("front chamber volume not given: the motor model is not used")
        if self.Le is None and self.Re:
            self.Le = 0.0
        if self.pwt_sensitivity_db is None:
            self.pwt_sensitivity_db = 118.0
            if not self.pwt_curve and not (self.Bl and self.Re and self.front_chamber):
                self.warnings.append("PWT sensitivity unknown; assumed 118 dB/1mW")
        self.f_low = self.f_low or 500.0
        self.f_high = self.f_high or 18000.0

    # --------------------------------------------------------- frequency models
    def Ze(self, w: np.ndarray) -> np.ndarray:
        """Blocked electrical impedance Re + jwLe [+ (jwL2 || R2)] (a passive radiator: 1, it has no coil)."""
        if self.kind == "passive":
            return np.ones_like(np.asarray(w, float), dtype=complex)
        z = self.Re + 1j * w * (self.Le or 0.0)
        if self.L2 and self.R2:
            zl2 = 1j * w * self.L2
            z = z + zl2 * self.R2 / (zl2 + self.R2)
        return z

    def Zm(self, w: np.ndarray) -> np.ndarray:
        """In-vacuo mechanical impedance (diaphragm mass without air load)."""
        return self.Rms + 1j * w * self.Mmd + 1.0 / (1j * w * self.Cms)

    def cd_source_pressure(self, f: np.ndarray, p_elec: float) -> np.ndarray:
        """Free-field source pressure p_s for the compression-driver generator.

        With a matched source impedance rho*c, the pressure delivered into an
        infinite plane wave tube is p_s/2, so p_s = 2 * p_pwt * sqrt(P/1mW).
        Band-limited by 2nd-order Butterworth high-pass (f_low) and low-pass (f_high).
        """
        p_pwt = P_REF * 10 ** (self.pwt_sensitivity_db / 20.0)
        s = 1j * f
        hp = (s / self.f_low) ** 2 / ((s / self.f_low) ** 2 + math.sqrt(2) * s / self.f_low + 1)
        lp = 1.0 / ((s / self.f_high) ** 2 + math.sqrt(2) * s / self.f_high + 1)
        return 2.0 * p_pwt * math.sqrt(p_elec / 1e-3) * hp * lp

    # ------------------------------------------------------------- serialise
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Driver":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)
