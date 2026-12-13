"""Compression driver designer (P2): a flat diaphragm, a thin compression chamber, a phase plug with annular slots
(or a central exit) converging into the throat, and the plane-wave tube a compression driver is measured on.

Geometry in r-z (SI, the axis at r = 0, the diaphragm at z = 0 moving along +z):

    chamber   0 <= r <= radius, 0 <= z <= depth                    (a narrow region: viscothermal slit model)
    slots     N annular channels through the plug, from the chamber's top at radius r_i (width w_i) to the exit
              plane z = depth + plug_length at radius rho_i, each a straight quadrilateral in r-z with the same
              area at both ends (no flare inside the plug: w_exit = w_i r_i / rho_i)  (narrow regions)
    bore      the driver's exit bore: 0 <= r <= throat_radius above the exit plane, tube_length long (at least the
              throat radius, so the slots' cross modes have died out at its end: e^-3.83 = 2 %). Its end is the
              driver's throat, where the two-port is taken; simulate() ends it with an absorber (rho c: an endless
              plane-wave tube from there on, as a datasheet's PWT measurement)

Compression ratio kappa = diaphragm area / total slot entrance area. Each slot drains the zone of the diaphragm
nearest to it (zone edges halfway between neighbouring slots, the last one at the rim) and gets the matching share
q_i of the entrance area (and of the flow): w_i = q_i radius^2 / (2 kappa r_i). The exits share the throat the same
way: each sits at the centre of an annulus of the throat with area share q_i.

Slot radii, Smith (1953): a flat diaphragm moving as a piston is orthogonal to every radial pressure mode of the
chamber, J0(g_m r / a) with J1(g_m) = 0 (g = 3.832, 7.016, 10.17...), so the modes are excited only by the slots
drawing air out. With slot flows q_i at radii x_i a, sum_i q_i J0(g_m x_i) = 0 for m = 1..N leaves the first N
modes unexcited. One slot: x = 2.405 / 3.832 = 0.628.

The ideal lumped response (Berggren et al. 2024, eq. 2.4; rigid piston, uniform chamber pressure, matched exit):
|p / u| = rho c / sqrt((k d)^2 + 1 / kappa^2), flat at rho c kappa up to the knee f = c / (2 pi d kappa) where the
chamber's compliance takes over.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

from ..constants import C0, RHO0

MODE_ZEROS = (3.831706, 7.015587, 10.173468, 13.323692, 16.470630)       # J1 zeros: the chamber's radial modes
_MM = ("radius", "depth", "plug_length", "throat_radius", "tube_length")


@dataclass
class CDDesign:
    radius: float = 0.022          # diaphragm radius (m)
    depth: float = 0.0005          # compression chamber depth (m)
    ratio: float = 10.0            # compression ratio: diaphragm area / slot entrance area
    slots: int = 2                 # annular slots; 0 = a central exit (one round channel)
    slot_radii: tuple = ()         # entrance radii as fractions of radius; empty = Smith's positions
    plug_length: float = 0.012     # from the chamber to the exit plane (m)
    throat_radius: float = 0.0127  # exit / throat radius (m)
    tube_length: float = 0.02      # the exit bore, from the exit plane to the throat (m)

    def to_record(self) -> dict:
        d = asdict(self)
        out = {k: v for k, v in d.items() if k not in _MM and k != "slot_radii"}
        for k in _MM:
            out[f"{k}_mm"] = round(d[k] * 1e3, 4)
        out["slot_radii"] = [round(float(x), 5) for x in d["slot_radii"]]
        return out

    @staticmethod
    def from_record(d: dict) -> "CDDesign":
        kw = {k: float(d[f"{k}_mm"]) * 1e-3 for k in _MM if f"{k}_mm" in d}
        if "ratio" in d:
            kw["ratio"] = float(d["ratio"])
        if "slots" in d:
            kw["slots"] = int(d["slots"])
        if d.get("slot_radii"):
            kw["slot_radii"] = tuple(float(x) for x in d["slot_radii"])
        c = CDDesign(**kw)
        c.check()
        return c

    # ------------------------------------------------------------------ derived sizes
    @property
    def area(self) -> float:
        return math.pi * self.radius ** 2

    def entrance_area(self) -> float:
        return self.area / self.ratio

    def radii(self) -> np.ndarray:
        """Slot entrance radii (m)."""
        x = self.slot_radii or smith_radii(self.slots)
        return np.asarray(x, float) * self.radius

    def shares(self) -> np.ndarray:
        """Each slot's share of the entrance area and flow: the diaphragm zone nearest to it."""
        return zone_shares(self.radii() / self.radius)

    def widths(self) -> np.ndarray:
        """Slot entrance widths (m)."""
        return self.shares() * self.radius ** 2 / (2 * self.ratio * self.radii())

    def exits(self) -> tuple[np.ndarray, np.ndarray]:
        """(centre radii, widths) of the slots at the exit plane."""
        q = self.shares()
        edges = np.concatenate([[0.0], np.cumsum(q)])
        rho = self.throat_radius * np.sqrt(0.5 * (edges[:-1] + edges[1:]))
        return rho, self.widths() * self.radii() / rho

    def central_radius(self) -> float:
        """Entrance radius of a central exit (slots = 0)."""
        return math.sqrt(self.entrance_area() / math.pi)

    def knee(self) -> float:
        """Frequency (Hz) where the chamber's compliance takes over (ideal model): c / (2 pi d kappa)."""
        return C0 / (2 * math.pi * self.depth * self.ratio)

    def mode_frequency(self, m: int = 1) -> float:
        """The chamber's m-th radial mode (rigid edge): g_m c / (2 pi a)."""
        return MODE_ZEROS[m - 1] * C0 / (2 * math.pi * self.radius)

    def check(self):
        if min(self.radius, self.depth, self.plug_length, self.throat_radius, self.tube_length) <= 0:
            raise ValueError("every size must be positive")
        if self.tube_length < self.throat_radius * 0.999:
            raise ValueError("the exit bore must be at least as long as the throat radius")
        if self.ratio < 1:
            raise ValueError("the compression ratio must be at least 1")
        if not 0 <= self.slots <= len(MODE_ZEROS):
            raise ValueError(f"0 to {len(MODE_ZEROS)} slots")
        if self.slot_radii and len(self.slot_radii) != self.slots:
            raise ValueError("give one radius per slot (or none for Smith's positions)")
        if self.entrance_area() > math.pi * self.throat_radius ** 2 * 1.0001:
            raise ValueError("the slots' area is larger than the throat's: lower the ratio or widen the throat")
        if self.slots == 0:
            if self.central_radius() >= self.radius:
                raise ValueError("the central exit is as wide as the diaphragm")
            return
        r, w = self.radii(), self.widths()
        lo, hi = r - w / 2, r + w / 2
        if lo[0] <= 0 or hi[-1] >= self.radius or np.any(np.diff(r) <= 0) or np.any(lo[1:] <= hi[:-1]):
            raise ValueError("the slots overlap or leave the chamber: fewer slots or a lower ratio")
        rho, we = self.exits()
        if np.any(rho - we / 2 <= 0) or np.any((rho + we / 2)[:-1] >= (rho - we / 2)[1:]) or \
                rho[-1] + we[-1] / 2 >= self.throat_radius:
            raise ValueError("the slot exits don't fit in the throat")

    # ------------------------------------------------------------------ the 2D model
    def axi_design(self, losses: bool = True, tube_length: float | None = None, absorber_z: float = 1.0):
        """The axisymmetric model (fem.axisym.AxiDesign): chamber, slots and tube glued, the diaphragm as source 0,
        the chamber and slots as narrow regions (with losses), the tube with wall losses."""
        import netgen.occ as occ
        from ..fem import axisym
        self.check()
        a, d, L, rt = self.radius, self.depth, self.plug_length, self.throat_radius
        z1, z2 = d, d + L
        z3 = z2 + (self.tube_length if tube_length is None else tube_length)

        def face(pts_names, name):
            wp = occ.WorkPlane()
            wp.MoveTo(*pts_names[0][0])
            for (p, nm) in pts_names[1:]:
                wp.LineTo(*p, name=nm)
            wp.LineTo(*pts_names[0][0], name=pts_names[0][1])
            f = wp.Face()
            if f.mass < 0:
                f = f.Reversed()
            f.name = name
            return f

        faces, narrow = [], {}
        if self.slots == 0:
            rh = self.central_radius()
            top = [((a, z1), "plug"), ((rh, z1), "plug"), ((0, z1), "interface")]
            chan = face([((0, z1), "axis"), ((rh, z1), "interface"), ((rt, z2), "plug"), ((0, z2), "interface")],
                         "channel")
            faces.append(chan)
            exits = [(0.0, rt)]
        else:
            r, w = self.radii(), self.widths()
            rho, we = self.exits()
            top = [((a, z1), "plug")]
            for ri, wi in sorted(zip(r, w), reverse=True):
                top += [((ri + wi / 2, z1), "plug"), ((ri - wi / 2, z1), "interface")]
            top.append(((0, z1), "plug"))
            for i, (ri, wi, pi, wei) in enumerate(zip(r, w, rho, we)):
                q = [((ri - wi / 2, z1), "slot"), ((ri + wi / 2, z1), "interface"), ((pi + wei / 2, z2), "slot"),
                     ((pi - wei / 2, z2), "interface")]
                faces.append(face(q, f"slot{i}"))
                narrow[f"slot{i}"] = float(min(wi, wei))
            exits = [(pi - wei / 2, pi + wei / 2) for pi, wei in zip(rho, we)]
        # the chamber: diaphragm, rim, the plug's underside (interfaces under the slot entrances), axis
        # the walk: (0,0) -> (a,0) diaphragm, -> (a, z1) rim, then along the top back to (0, z1), down the axis
        ch = [((0, 0), "axis"), ((a, 0), "cone_front_0"), ((a, z1), "plug")]
        for p, nm in top[1:]:
            ch.append((p, nm))
        faces.append(face(ch, "chamber"))
        narrow["chamber"] = float(d)
        # the tube: its floor is the plug's top (interfaces over the exits), walls, the absorber
        tb = [((0, z2), "axis")]
        cur = 0.0
        for lo, hi in exits:
            if lo > cur + 1e-12:
                tb.append(((lo, z2), "plug"))
            tb.append(((hi, z2), "interface"))
            cur = hi
        if rt > cur + 1e-12:
            tb.append(((rt, z2), "plug"))
        tb += [((rt, z3), "tube"), ((0, z3), "absorber")]
        faces.append(face(tb, "tube"))
        air = occ.Glue(faces)
        des = axisym.AxiDesign(air, z3, False, [axisym.AxiSource(0)], narrow=narrow if losses else {},
                               edge_maxh={"plug": max(d / 1.5, 1e-4), "slot": max(min(narrow.values()) / 2, 1e-4)})
        des.wall_losses = losses
        des.absorber_z = absorber_z
        return des


def zone_shares(x) -> np.ndarray:
    """Area shares of the diaphragm zones nearest to slots at radii x (fractions, sorted): edges halfway between
    neighbours, the last at the rim."""
    x = np.asarray(x, float)
    b = np.concatenate([[0.0], 0.5 * (x[1:] + x[:-1]), [1.0]])
    return np.diff(b ** 2)


def smith_radii(n: int) -> tuple:
    """Slot radii (fractions of the diaphragm radius) that leave the chamber's first n radial modes unexcited, each
    slot draining its nearest diaphragm zone: sum_i q_i J0(g_m x_i) = 0, m = 1..n."""
    if n <= 0:
        return ()
    from scipy.optimize import fsolve
    from scipy.special import j0
    g = np.array(MODE_ZEROS[:n])
    x0 = (np.arange(n) + 0.6) / (n + 0.1)

    def eqs(x):
        x = np.sort(np.clip(x, 1e-3, 0.999))
        q = zone_shares(x)
        return [float(np.sum(q * j0(gm * x))) for gm in g]
    x, _info, ok, _msg = fsolve(eqs, x0, full_output=True)
    x = np.sort(x)
    if ok != 1 or np.any(x <= 0) or np.any(x >= 1) or max(abs(v) for v in eqs(x)) > 1e-8:
        raise ValueError(f"no Smith positions found for {n} slots")
    return tuple(float(v) for v in x)


def ideal(design: CDDesign, f, ratio: float | None = None) -> np.ndarray:
    """|p / u| of the ideal lumped model (Berggren et al. 2024): rho c / sqrt((k d)^2 + 1 / kappa^2), kappa the
    design's compression ratio (the waveguide as wide as the slots), or `ratio` (e.g. the throat's own
    compression, diaphragm area / throat area, for a throat wider than the slots)."""
    k = 2 * np.pi * np.asarray(f, float) / C0
    return RHO0 * C0 / np.sqrt((k * design.depth) ** 2 + 1.0 / (ratio or design.ratio) ** 2)


def throat_ratio(design: CDDesign) -> float:
    """Diaphragm area over throat area."""
    return design.area / (math.pi * design.throat_radius ** 2)


@dataclass
class CDResult:
    f: np.ndarray
    Za: np.ndarray        # (nf,) mechanical load on the diaphragm per unit velocity (N s/m)
    Pt: np.ndarray        # (nf,) mean pressure at the tube's end per unit diaphragm velocity (Pa s/m)
    convergence_db: float = None


def simulate(design: CDDesign, f, losses: bool = True, ppw: float = 6.0, tick=None, cancel=None,
             check: bool = False) -> CDResult:
    from ..fem import axisym
    sw = axisym.sweep(design.axi_design(losses), f, ppw=ppw, tick=tick, cancel=cancel, check=check)
    return CDResult(sw.freqs, sw.Za[:, 0, 0], sw.Pt[:, 0], sw.convergence_db)


def with_motor(drv, res: CDResult, V: float = 2.83) -> dict:
    """The design driven by a motor (a Driver with Re, Le, Bl, Mmd or Mms, Cms, Rms; rear_chamber if any) at V volts
    into the endless plane-wave tube: {"p" (Pa), "spl" (dB), "impedance", "velocity", "excursion"}."""
    from ..constants import P_REF
    w = 2 * np.pi * res.f
    Zeb = drv.Ze(w)
    Zm = drv.Rms + 1j * w * (drv.Mmd or drv.Mms) + 1.0 / (1j * w * drv.Cms)
    if getattr(drv, "rear_chamber", None):
        Zm = Zm + drv.Sd ** 2 * RHO0 * C0 ** 2 / (1j * w * drv.rear_chamber)
    u = drv.Bl * V / Zeb / (Zm + drv.Bl ** 2 / Zeb + res.Za)
    p = res.Pt * u
    return {"p": p, "spl": 20 * np.log10(np.maximum(np.abs(p), 1e-30) / P_REF),
            "impedance": Zeb + drv.Bl ** 2 / (Zm + res.Za), "velocity": u, "excursion": u / (1j * w)}


def twoport(design: CDDesign, f, losses: bool = True, ppw: float = 6.0, tick=None, cancel=None) -> dict:
    """The acoustic two-port from the diaphragm (mean pressure on it, its volume velocity) to the exit plane (mean
    pressure, volume velocity at the end of the exit bore, the throat): p_d = A p_t + B U_t, U_d = C p_t + D U_t,
    from two solves with the bore ended by rho c and by 2 rho c. Returned as a record ({"f", "A", "B", "C", "D"}
    with [re, im] pairs)."""
    from ..fem import axisym
    f = np.asarray(f, float)
    Sd, St = design.area, math.pi * design.throat_radius ** 2
    sols = []
    for z in (1.0, 2.0):
        sw = axisym.sweep(design.axi_design(losses, absorber_z=z), f, ppw=ppw, tick=tick,
                          cancel=cancel)
        pt = sw.Pt[:, 0]
        sols.append((sw.Za[:, 0, 0] / Sd, pt, pt * St / (z * RHO0 * C0)))
    (pd1, pt1, ut1), (pd2, pt2, ut2) = sols
    det = pt1 * ut2 - pt2 * ut1
    A = (pd1 * ut2 - pd2 * ut1) / det
    B = (pt1 * pd2 - pt2 * pd1) / det
    C = Sd * (ut2 - ut1) / det
    D = Sd * (pt1 - pt2) / det
    pair = lambda v: [[float(x.real), float(x.imag)] for x in v]      # noqa: E731
    return {"f": [float(x) for x in f], "A": pair(A), "B": pair(B), "C": pair(C), "D": pair(D)}


def driver_record(design: CDDesign, motor: dict, tp: dict, name: str) -> dict:
    """A library record for the designed driver: the motor's T/S values (datasheet units, the user's), the design,
    its solved two-port. Marked as a design (source), never as a product's data."""
    rec = {k: v for k, v in motor.items() if k not in ("id", "manufacturer", "model", "kind", "source", "verified",
                                                         "generic", "notes", "builtin")}
    rec.update({
        "id": "designed-" + "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-"),
        "manufacturer": "Designed", "model": name, "kind": "compression",
        "Sd_cm2": round(design.area * 1e4, 4), "throat_diameter_mm": round(2e3 * design.throat_radius, 3),
        "front_chamber_cm3": round(design.area * design.depth * 1e6, 4),
        "plug_length_mm": round(design.plug_length * 1e3, 3),
        "cd_design": design.to_record(), "cd_twoport": tp,
        "source": "SimCaste compression driver designer: simulated design, not a product",
        "verified": False, "generic": False,
        "notes": "Designed in SimCaste: the chamber and phase plug are solved (2D, with viscothermal losses); the "
                 "motor values are the designer's inputs."})
    return rec
