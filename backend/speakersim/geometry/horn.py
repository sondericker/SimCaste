"""Round horns and waveguides: a solid of revolution on the baffle in front of a driver (the driver goes in the
box first; the horn is attached to its placement, like a phase plug).

Coordinates: r from the driver's axis, z along it with z = 0 at the baffle (the driver's frame plane) and the horn
in front (z > 0). The throat sits at z = 0 over the driver's radiating area; the mouth at z = length.

Profiles r(z), throat radius a0, mouth radius am, length L:
- "conical":      r = a0 + (am - a0) z / L
- "exponential":  r = a0 exp(m z),  m = ln(am / a0) / L           (cut-off f_c = m c / (2 pi))
- "tractrix":     the mouth radius sets the cut-off (f_c = c / (2 pi am)); z(r) = am ln((am + s) / r) - s with
                  s = sqrt(am^2 - r^2), measured back from the mouth: the length follows from a0 and am
- "os":           oblate spheroidal waveguide (Geddes), r = sqrt(a0^2 + (z tan t)^2), tan t = sqrt(am^2 - a0^2) / L:
                  starts parallel to the axis (no throat diffraction), then a constant coverage angle t

The body is a block: the profile inside, a cylinder of radius am + rim outside, a flat front ring of width `rim`
(rounded by `roundover` if > 0, a quarter circle at the mouth). Records are in mm (keys ending _mm).
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

C_AIR = 343.0
PROFILES = ("os", "exponential", "tractrix", "conical")
_MM = ("throat_radius", "mouth_radius", "length", "rim", "roundover")


@dataclass
class Horn:
    kind: str = "horn"
    profile: str = "os"
    throat_radius: float = 0.0127      # m
    mouth_radius: float = 0.075
    length: float = 0.06               # ignored for "tractrix" (it follows from the radii)
    rim: float = 0.012                 # width of the front ring outside the mouth
    roundover: float = 0.0             # mouth roundover radius (<= rim)

    def to_record(self) -> dict:
        d = asdict(self)
        for k in _MM:
            d[f"{k}_mm"] = round(d.pop(k) * 1000.0, 4)
        return d

    @staticmethod
    def from_record(d: dict) -> "Horn":
        d = dict(d or {})
        kw = {k: float(d[f"{k}_mm"]) / 1000.0 for k in _MM if f"{k}_mm" in d}
        if "profile" in d:
            kw["profile"] = str(d["profile"])
        h = Horn(**kw)
        h.check_values()
        return h

    def check_values(self):
        if self.profile not in PROFILES:
            raise ValueError(f"unknown horn profile {self.profile!r}")
        if not (0 < self.throat_radius < self.mouth_radius):
            raise ValueError("the horn's mouth must be wider than its throat")
        if self.profile != "tractrix" and not self.length > 0:
            raise ValueError("the horn needs a positive length")
        if self.rim < 0 or not (0 <= self.roundover <= max(self.rim, 0.0) + 1e-12):
            raise ValueError("the roundover can't be larger than the rim")

    # ---------------------------------------------------------------- shape
    @property
    def depth(self) -> float:
        """Throat to mouth (m)."""
        if self.profile == "tractrix":
            a, am = self.throat_radius, self.mouth_radius
            s = math.sqrt(am * am - a * a)
            return am * math.log((am + s) / a) - s
        return self.length

    def radius_at(self, z):
        z = np.clip(np.asarray(z, float), 0.0, self.depth)
        a0, am, L = self.throat_radius, self.mouth_radius, self.depth
        if self.profile == "conical":
            return a0 + (am - a0) * z / L
        if self.profile == "exponential":
            return a0 * np.exp(math.log(am / a0) / L * z)
        if self.profile == "os":
            t = math.sqrt(am * am - a0 * a0) / L
            return np.sqrt(a0 * a0 + (z * t) ** 2)
        # tractrix: invert z(r) (monotonic) on a fine table
        r = np.geomspace(a0, am, 2001)
        s = np.sqrt(np.clip(am * am - r * r, 0.0, None))
        zz = L - (am * np.log((am + s) / r) - s)      # 0 at the throat, L at the mouth
        return np.interp(z, zz, r)

    def cutoff(self) -> float:
        """Webster cut-off (Hz) of the exponential / tractrix flare; 0 for conical and OS (no cut-off: they load
        down to where the mouth lets go)."""
        if self.profile == "exponential":
            return math.log(self.mouth_radius / self.throat_radius) / self.depth * C_AIR / (2 * math.pi)
        if self.profile == "tractrix":
            return C_AIR / (2 * math.pi * self.mouth_radius)
        return 0.0

    def coverage(self) -> float:
        """Nominal included angle (degrees) at the mouth: twice the wall angle there."""
        z = np.array([self.depth * 0.98, self.depth])
        r = self.radius_at(z)
        return float(2 * math.degrees(math.atan2(r[1] - r[0], z[1] - z[0])))

    def mouth_frequency(self) -> float:
        """Where the mouth is about a wavelength around (k am = 1): the horn controls directivity above about
        here and lets go below."""
        return C_AIR / (2 * math.pi * self.mouth_radius)

    def inner(self, n: int = 41):
        """The inner profile [(r, z)] throat -> mouth."""
        z = np.linspace(0.0, self.depth, n)
        if self.profile in ("exponential", "tractrix"):        # more points where the flare turns
            z = self.depth * (1 - (1 - np.linspace(0, 1, n)) ** 1.5)
        r = self.radius_at(z)
        return [(float(a), float(b)) for a, b in zip(r, z)]

    def polygon(self, n: int = 41):
        """The body's half-section [(r, z)] counter-clockwise: profile, front ring (rounded), outer cylinder,
        back on the baffle."""
        L, am = self.depth, self.mouth_radius
        ro = min(self.roundover, self.rim)
        prof = self.inner(n)
        pts = list(prof)
        if ro > 0:
            # roundover: leave the profile `ro` before the mouth corner and curve onto the front face through it
            # (quadratic Bezier with the corner as control point: tangent to the wall, then to the face)
            corner = np.array([am, L])
            while len(pts) > 2 and np.hypot(*(np.array(pts[-1]) - corner)) < ro:
                pts.pop()
            A, C = np.array(pts[-1]), np.array([am + ro, L])
            for t in np.linspace(0, 1, 11)[1:]:
                q = (1 - t) ** 2 * A + 2 * (1 - t) * t * corner + t * t * C
                pts.append((float(q[0]), float(q[1])))
        R_out = am + max(self.rim, 1e-3)
        pts += [(R_out, L), (R_out, 0.0)]
        a = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))
        return pts if a > 0 else pts[::-1]

    def fit(self, radiating_radius: float) -> list[str]:
        """Problems with this horn on a driver whose radiating area has this radius (m)."""
        out = []
        a = radiating_radius
        if self.throat_radius < 0.9 * a:
            out.append(f"the throat ({self.throat_radius * 2000:.0f} mm across) is narrower than the driver's "
                       f"radiating area ({a * 2000:.0f} mm): part of it would be covered")
        elif self.throat_radius > 1.25 * a:
            out.append("the throat is much wider than the driver: a step at the throat reflects sound")
        return out


def from_record(d: dict | None):
    return Horn.from_record(d) if d else None


def starting_horn(radiating_radius: float, coverage_deg: float = 90.0) -> Horn:
    """An OS waveguide sized for this driver: throat = its radiating radius, about 90 degrees, mouth around 3.5 x
    the throat but at most 12 cm wider in radius (directivity control from roughly c / (2 pi am) up)."""
    a0 = radiating_radius
    am = max(min(3.5 * a0, a0 + 0.12), a0 + 0.02)          # big cones: a buildable size, not 3.5 x
    L = math.sqrt(am * am - a0 * a0) / math.tan(math.radians(coverage_deg / 2))
    return Horn(profile="os", throat_radius=a0, mouth_radius=am, length=L, rim=max(0.01, 0.15 * am))


# -------------------------------------------------------------------- 1-D reference (Webster)
def webster_throat_impedance(horn: Horn, f, n: int = 3000):
    """Normalised throat impedance Z / (rho c / S_throat) from Webster's horn equation, solved as a chain of n
    short cylinders (converges to Webster as n grows; n = 3000 is well under 0.1 dB here), the mouth radiating as a
    piston in an infinite baffle. A plane-wave model: right for long horns below the first cross mode; a check."""
    from scipy.special import j1, struve
    f = np.atleast_1d(np.asarray(f, float))
    z = np.linspace(0.0, horn.depth, n + 1)
    zm = 0.5 * (z[1:] + z[:-1])
    S = np.pi * horn.radius_at(zm) ** 2               # each segment's area at its middle
    k = 2 * np.pi * f / C_AIR
    am = horn.mouth_radius
    ka = 2 * k * am
    Z = ((1 - 2 * j1(ka) / ka) + 1j * (2 * struve(1, ka) / ka)) / (np.pi * am * am)   # acoustic, x rho c
    dz = horn.depth / n
    c, sn = np.cos(k * dz), np.sin(k * dz)
    for Si in S[::-1]:                                 # mouth -> throat
        Z = (c * Z + 1j * sn / Si) / (1j * Si * sn * Z + c)
    return Z * np.pi * horn.throat_radius ** 2


# -------------------------------------------------------------------- the horn as a part on a placement
def contains(horn: Horn, r, z) -> np.ndarray:
    """True where (r, z) (arrays, the horn's coordinates) is inside the horn's body: even-odd test on its
    half-section."""
    P = np.asarray(horn.polygon(), float)
    r = np.asarray(r, float); z = np.asarray(z, float)
    inside = np.zeros(np.broadcast(r, z).shape, bool)
    for (r0, z0), (r1, z1) in zip(P, np.roll(P, -1, axis=0)):
        if z0 == z1:
            continue
        cross = ((z0 <= z) & (z < z1)) | ((z1 <= z) & (z < z0))
        rx = r0 + (z - z0) * (r1 - r0) / (z1 - z0)
        inside ^= cross & (r < rx)
    return inside


def outer_radius(horn: Horn) -> float:
    return horn.mouth_radius + max(horn.rim, 1e-3)


def extent(horn: Horn, front_center, axis):
    """(lo, hi) corners of a box around the horn placed at the driver's frame plane."""
    c = np.asarray(front_center, float)
    a = np.asarray(axis, float) / np.linalg.norm(axis)
    R = outer_radius(horn)
    # a disc of radius R in the plane normal to a: per coordinate the half-width is R * sqrt(1 - a_k^2)
    w = R * np.sqrt(np.clip(1 - a * a, 0, 1))
    ends = np.array([c, c + horn.depth * a])
    return ends.min(axis=0) - w, ends.max(axis=0) + w


def occ_solid(horn: Horn, front_center, axis):
    """The horn body as an OpenCASCADE solid at the placement (faces 'wall')."""
    import netgen.occ as occ
    from .cone import _place
    pts = horn.polygon()
    wp = occ.WorkPlane()
    wp.MoveTo(*pts[0])
    for q in pts[1:]:
        wp.LineTo(*q, name="wall")
    wp.Close(name="wall")
    s = wp.Face().Revolve(occ.Axis(occ.Pnt(0, 0, 0), occ.Dir(0, 1, 0)), 360)
    if s.mass < 0:
        s = s.Reversed()
    for f in s.faces:
        f.name = "wall"
    return _place(s, occ, np.asarray(front_center, float), np.asarray(axis, float))
