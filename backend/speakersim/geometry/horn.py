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
- "rosse":        R-OSSE (M. Batik, "R-OSSE Acoustic Waveguide", rev. 6, Dec. 2022): a parametric profile [x(t), y(t)],
                  t in [0, 1], whose mouth rolls back towards the baffle. R = mouth_radius, r0 = throat_radius, the
                  other parameters (a, a0 in degrees, k, r, m, b, q) in `rosse`; the length follows from them.
- "freeform":     the user's own profile: (z, r) points from throat to mouth (a CSV from CAD), in `points`.

The body is a block: the profile inside, a cylinder of radius am + rim outside, a flat front ring of width `rim`
(rounded by `roundover` if > 0, a quarter circle at the mouth). With `shell` > 0 it is a horn-shaped shell instead:
the outside follows the inside at that wall thickness (the envelope of circles of radius `shell` rolled along the
inner wall, so the thickness is measured square to the wall), with a front flange `rim` wide and `shell` thick when
the rim reaches beyond the wall. R-OSSE and folded-back free-form walls keep the block. Records are in mm (keys
ending _mm).
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

C_AIR = 343.0
PROFILES = ("os", "exponential", "tractrix", "conical", "rosse", "freeform")
_MM = ("throat_radius", "mouth_radius", "length", "rim", "roundover", "shell")
SHELL_RANGE = (0.001, 0.03)          # wall thickness of a shaped horn (m)


def offset_envelope(zs, fs, t: float, zq):
    """Outside of a wall f(z) (samples zs, fs) at distance t square to it, at the depths zq: the upper envelope of
    circles of radius t centered on the wall (no self-crossing where the wall bends faster than 1 / t)."""
    zs = np.asarray(zs, float); fs = np.asarray(fs, float); zq = np.atleast_1d(np.asarray(zq, float))
    d = zq[:, None] - zs[None, :]
    with np.errstate(invalid="ignore"):
        v = fs[None, :] + np.sqrt(np.maximum(t * t - d * d, 0.0))
    v = np.where(np.abs(d) <= t, v, -np.inf)
    return np.max(v, axis=1)


def _check_shell(shell: float):
    if shell and not (SHELL_RANGE[0] - 1e-12 <= shell <= SHELL_RANGE[1] + 1e-12):
        raise ValueError(f"the horn's wall must be {SHELL_RANGE[0] * 1000:.0f} to {SHELL_RANGE[1] * 1000:.0f} mm "
                         "thick")
# the paper's worked example (an approximation of the "ST260" waveguide): R = 130 mm, r0 = 12.7 mm
ROSSE_DEFAULTS = {"a": 39.0, "a0": 7.5, "k": 1.8, "r": 0.3, "b": 0.3, "m": 0.8, "q": 3.7}


def rosse_curve(R: float, r0: float, a: float, a0: float, k: float, r: float, m: float, b: float, q: float,
                t=None):
    """R-OSSE profile (x along the axis from the throat, y from the axis) at parameter t in [0, 1], exactly as in
    Batik, "R-OSSE Acoustic Waveguide", rev. 6 (Dec. 2022), p. 4. Angles in degrees, lengths in any one unit.
    Returns (x, y, L)."""
    t = np.linspace(0.0, 1.0, 201) if t is None else np.asarray(t, float)
    k1 = (k * r0) ** 2
    k2 = 2 * k * r0 * math.tan(math.radians(a0))
    k3 = math.tan(math.radians(a)) ** 2
    L = (math.sqrt(k2 ** 2 - 4 * k3 * (k1 - (R + r0 * (k - 1)) ** 2)) - k2) / (2 * k3)
    x1 = lambda tt: L * (np.sqrt(r * r + m * m) - np.sqrt(r * r + (tt - m) ** 2))  # noqa: E731
    x2 = b * x1(1.0) * t ** 2
    y1 = np.sqrt(k1 + k2 * L * t + k3 * L * L * t * t) - r0 * (k - 1)
    y2 = R + L * (1 - np.sqrt(1 + k3 * (t - 1) ** 2))
    return x1(t) - x2, (1 - t ** q) * y1 + t ** q * y2, L


def read_profile_csv(path, scale: float = 1e-3):
    """(z, r) points (m) from a CSV / text file of 'axial distance, radius' rows from throat to mouth (mm unless
    `scale` says otherwise; ';', ',', tab or space separated; header and comment lines skipped)."""
    pts = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        parts = [x for x in line.replace(";", " ").replace(",", " ").replace("\t", " ").split() if x]
        try:
            z, r = float(parts[0]), float(parts[1])
        except (IndexError, ValueError):
            continue
        pts.append((z * scale, r * scale))
    if len(pts) < 3:
        raise ValueError("a profile needs at least three (axial distance, radius) rows")
    return pts


def write_profile_csv(horn, path, n: int = 201, scale: float = 1e3):
    """The inner profile as 'z_mm, r_mm' rows throat -> mouth (reads back with read_profile_csv)."""
    rows = ["z_mm,r_mm"] + [f"{z * scale:.6f},{r * scale:.6f}" for r, z in horn.inner(n)]
    Path(path).write_text("\n".join(rows) + "\n", encoding="utf-8")
    return Path(path)


@dataclass
class Horn:
    kind: str = "horn"
    profile: str = "os"
    throat_radius: float = 0.0127      # m
    mouth_radius: float = 0.075
    length: float = 0.06               # ignored for "tractrix" (it follows from the radii)
    rim: float = 0.012                 # width of the front ring outside the mouth
    roundover: float = 0.0             # mouth roundover radius (<= rim)
    rosse: dict | None = None          # R-OSSE parameters other than R and r0 (angles in degrees)
    points: list | None = None         # free-form profile [(z, r)] in m, throat -> mouth
    shell: float = 0.0                 # wall thickness of a horn-shaped body (0: a block)

    def __post_init__(self):
        if self.profile == "rosse":
            self.rosse = {**ROSSE_DEFAULTS, **(self.rosse or {})}
        if self.profile == "freeform" and self.points:
            pts = [(float(z), float(r)) for z, r in self.points]
            z0 = pts[0][0]
            self.points = [(z - z0, r) for z, r in pts]           # the throat at z = 0
            self.throat_radius, self.mouth_radius = self.points[0][1], max(r for _, r in self.points)
            self.length = max(z for z, _ in self.points)

    def to_record(self) -> dict:
        d = asdict(self)
        for k in _MM:
            d[f"{k}_mm"] = round(d.pop(k) * 1000.0, 4)
        pts = d.pop("points")
        if pts:
            d["points_mm"] = [[round(z * 1000.0, 4), round(r * 1000.0, 4)] for z, r in pts]
        if not d.get("rosse"):
            d.pop("rosse", None)
        return d

    @staticmethod
    def from_record(d: dict) -> "Horn":
        d = dict(d or {})
        kw = {k: float(d[f"{k}_mm"]) / 1000.0 for k in _MM if f"{k}_mm" in d}
        if "profile" in d:
            kw["profile"] = str(d["profile"])
        if d.get("rosse"):
            kw["rosse"] = {k: float(v) for k, v in d["rosse"].items()}
        if d.get("points_mm"):
            kw["points"] = [(float(z) / 1000.0, float(r) / 1000.0) for z, r in d["points_mm"]]
        h = Horn(**kw)
        h.check_values()
        return h

    def check_values(self):
        if self.profile not in PROFILES:
            raise ValueError(f"unknown horn profile {self.profile!r}")
        if self.profile == "freeform":
            if not self.points or len(self.points) < 3:
                raise ValueError("a free-form profile needs at least three points")
            if any(r <= 0 for _, r in self.points) or self.length <= 0:
                raise ValueError("a free-form profile needs positive radii and some length")
        if not (0 < self.throat_radius < self.mouth_radius):
            raise ValueError("the horn's mouth must be wider than its throat")
        if self.profile == "rosse":
            p = self.rosse
            if not (0 < p["a"] < 89 and 0 <= p["a0"] < 89 and p["k"] > 0 and p["r"] > 0 and 0 <= p["m"] <= 1
                    and p["q"] > 0):
                raise ValueError("R-OSSE parameters out of range (0 < a < 89 deg, k, r, q > 0, 0 <= m <= 1)")
        elif self.profile != "tractrix" and not self.length > 0:
            raise ValueError("the horn needs a positive length")
        if self.rim < 0 or not (0 <= self.roundover <= max(self.rim, 0.0) + 1e-12):
            raise ValueError("the roundover can't be larger than the rim")
        _check_shell(self.shell)

    @property
    def shaped(self) -> bool:
        """A horn-shaped shell (not a block): a wall thickness is set and the wall doesn't roll back."""
        return self.shell > 0 and self.profile != "rosse" and not (self.profile == "freeform" and self.folds_back)

    def shell_outer(self, n: int = 41):
        """A shaped horn's outside [(r, z)] from the front face (r_front, L) down to the baffle (r, 0), with the
        flange step when the rim reaches beyond the wall."""
        corners, wall = self.shell_parts(n)
        return corners + wall

    def shell_parts(self, n: int = 41):
        """(corners, wall): the front face / flange corners (straight lines between them) and the smooth outside
        wall from the front down to the baffle; corners[-1] -> wall[0] is a straight line too."""
        L, am, t = self.depth, self.mouth_radius, self.shell
        prof = np.asarray(self.inner(max(4 * n, 161)), float)
        env = lambda z: offset_envelope(prof[:, 1], prof[:, 0], t, z)        # noqa: E731
        r_front = max(am + max(self.rim, 0.0), float(env(L)[0]))
        z_top = L
        corners = []
        if r_front > float(env(L)[0]) + 1e-4:            # a flange: front face, down its thickness, then in
            z_top = max(L - t, 0.0)
            corners = [(r_front, L), (r_front, z_top)]
        zq = np.sort(z_top * np.sin(np.linspace(0, np.pi / 2, n)))[::-1]       # denser near the front
        wall = [(float(a), float(b)) for a, b in zip(env(zq), zq)]
        return corners, wall

    # ---------------------------------------------------------------- shape
    def _rosse(self, t=None):
        p = self.rosse
        return rosse_curve(self.mouth_radius, self.throat_radius, p["a"], p["a0"], p["k"], p["r"], p["m"], p["b"],
                           p["q"], t)

    def _curve(self, n: int = 201):
        """(r, z) of the inner wall throat -> mouth for the parametric profiles (may fold back towards the baffle)."""
        if self.profile == "rosse":
            x, y, _ = self._rosse(np.linspace(0.0, 1.0, n))
            return y, x
        z, r = np.array(self.points, float).T
        return r, z

    def _monotonic(self):
        """(z, r) of the curve up to its furthest point from the baffle (where a roll-back starts), z increasing."""
        r, z = self._curve(801)
        i = int(np.argmax(z))
        z, r = z[:i + 1], r[:i + 1]
        keep = np.r_[True, np.diff(z) > 0]
        return z[keep], r[keep]

    @property
    def folds_back(self) -> bool:
        """True when the mouth curls back towards the baffle (R-OSSE)."""
        if self.profile not in ("rosse", "freeform"):
            return False
        r, z = self._curve(801)
        return bool(z[-1] < z.max() - 1e-6)

    @property
    def depth(self) -> float:
        """Throat to mouth (m): the furthest the wall reaches from the baffle."""
        if self.profile == "tractrix":
            a, am = self.throat_radius, self.mouth_radius
            s = math.sqrt(am * am - a * a)
            return am * math.log((am + s) / a) - s
        if self.profile in ("rosse", "freeform"):
            return float(self._curve(801)[1].max())
        return self.length

    def radius_at(self, z):
        """Wall radius at axial distance z. For a profile that rolls back, the part before the roll-back."""
        z = np.clip(np.asarray(z, float), 0.0, self.depth)
        if self.profile in ("rosse", "freeform"):
            zz, rr = self._monotonic()
            return np.interp(z, zz, rr)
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
        if self.profile == "rosse":
            return 2.0 * float(self.rosse["a"])
        z = np.array([self.depth * 0.98, self.depth])
        r = self.radius_at(z)
        return float(2 * math.degrees(math.atan2(r[1] - r[0], z[1] - z[0])))

    def mouth_frequency(self) -> float:
        """Where the mouth is about a wavelength around (k am = 1): the horn controls directivity above about
        here and lets go below."""
        return C_AIR / (2 * math.pi * self.mouth_radius)

    def inner(self, n: int = 41):
        """The inner profile [(r, z)] throat -> mouth (for R-OSSE including its roll-back)."""
        if self.profile in ("rosse", "freeform"):
            if self.profile == "rosse":
                r, z = self._curve(max(n, 121))
            else:
                r, z = self._curve()
            return [(float(a), float(b)) for a, b in zip(r, z)]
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
        if self.profile in ("rosse", "freeform") and (self.folds_back or self.profile == "rosse"):
            # the wall ends where it ends (rolled back for R-OSSE): out to the body's outer radius there, then down
            r_end, z_end = pts[-1]
            R_out = max(am, r_end) + max(self.rim, 1e-3)
            pts += [(R_out, z_end), (R_out, 0.0)]
            a = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))
            return pts if a > 0 else pts[::-1]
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
        if self.shaped:
            pts += self.shell_outer(n)
        else:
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
        if getattr(self, "shell", 0) and getattr(self, "profile", "") in ("rosse", "freeform") and not self.shaped:
            out.append("this waveguide's wall rolls back on itself, so it is built as a solid block: its shell "
                       "thickness is not used")
        return out


_RECT_MM = ("throat_radius", "mouth_width", "mouth_height", "length", "rim", "vane", "vane_start", "shell")
MAX_CELLS = 8


@dataclass
class RectHorn:
    """Rectangular waveguide with its own horizontal and vertical coverage: a round throat (radius a0) that opens
    into a rectangular mouth W x H. In each plane the wall follows an OS profile, w(z) = sqrt(a0^2 + (z tan t_h)^2)
    and h(z) likewise, so the throat starts parallel to the axis and each plane reaches its own constant angle.
    The cross-section is a superellipse |x / w|^n + |y / h|^n = 1 whose exponent grows from 2 (round, at the
    throat) to `squareness` at the mouth (2 = elliptical mouth, 10 = nearly a rectangle). The body is a block
    W + 2 rim by H + 2 rim with a flat front. `rotation` turns it about the driver's axis (0: the width runs
    horizontally, i.e. the width is the horizontal coverage). Local frame: x along the width, y along the height,
    z along the axis from the baffle.

    Multi-cell: cells_w x cells_h cells split by thin vanes (thickness `vane`) from depth `vane_start` to the mouth.
    A vane sits at a fixed fraction of the opening (x = u w(z), u = -1 + 2k / cells_w), so it fans out with the walls
    and each cell aims at its own part of the coverage."""
    kind: str = "rect"
    throat_radius: float = 0.0127
    mouth_width: float = 0.20
    mouth_height: float = 0.10
    length: float = 0.08
    rim: float = 0.012
    squareness: float = 6.0
    rotation: float = 0.0
    cells_w: int = 1
    cells_h: int = 1
    vane: float = 0.003
    vane_start: float = 0.0
    shell: float = 0.0                 # wall thickness of a horn-shaped body (0: a block)

    profile = "os"
    roundover = 0.0

    def to_record(self) -> dict:
        d = asdict(self)
        for k in _RECT_MM:
            d[f"{k}_mm"] = round(d.pop(k) * 1000.0, 4)
        return d

    @staticmethod
    def from_record(d: dict) -> "RectHorn":
        d = dict(d or {})
        kw = {k: float(d[f"{k}_mm"]) / 1000.0 for k in _RECT_MM if f"{k}_mm" in d}
        for k in ("squareness", "rotation"):
            if k in d:
                kw[k] = float(d[k])
        for k in ("cells_w", "cells_h"):
            if k in d:
                kw[k] = int(d[k])
        h = RectHorn(**kw)
        h.check_values()
        return h

    def check_values(self):
        a = self.throat_radius
        if not (0 < a < 0.5 * self.mouth_width and a < 0.5 * self.mouth_height):
            raise ValueError("the horn's mouth must be wider and taller than its throat")
        if not self.length > 0:
            raise ValueError("the horn needs a positive length")
        if self.rim < 0:
            raise ValueError("the flange can't be negative")
        if not (2.0 <= self.squareness <= 20.0):
            raise ValueError("the mouth squareness must be between 2 (oval) and 20 (rectangle)")
        _check_shell(self.shell)
        if not (1 <= self.cells_w <= MAX_CELLS and 1 <= self.cells_h <= MAX_CELLS):
            raise ValueError(f"cells across and up must be 1 to {MAX_CELLS}")
        if self.multicell:
            if not (0.0005 <= self.vane <= 0.02):
                raise ValueError("the vanes must be 0.5 to 20 mm thick")
            if not (0.0 <= self.vane_start <= 0.9 * self.length):
                raise ValueError("the vanes must start within the first 90 % of the length")
            w, h = (float(v) for v in self.half_widths(self.vane_start))
            if (self.cells_w > 1 and 2 * w / self.cells_w <= 2 * self.vane) or \
                    (self.cells_h > 1 and 2 * h / self.cells_h <= 2 * self.vane):
                raise ValueError("the cells are too narrow where the vanes start: start them deeper or use "
                                 "fewer cells")

    @property
    def multicell(self) -> bool:
        return self.cells_w > 1 or self.cells_h > 1

    def min_vane_start(self) -> float | None:
        """The shallowest depth (m) where every cell is wider than two vanes (None: they never fit, even at
        90 % of the length)."""
        for z in np.linspace(0.0, 0.9 * self.length, 181):
            w, h = (float(v) for v in self.half_widths(z))
            if (self.cells_w <= 1 or 2 * w / self.cells_w > 2.4 * self.vane) and \
                    (self.cells_h <= 1 or 2 * h / self.cells_h > 2.4 * self.vane):
                return float(z)
        return None

    def vanes(self) -> list[tuple[int, float]]:
        """[(direction 0 = across the width / 1 = across the height, fraction u)]: vane k sits at
        x = u w(z) (direction 0) or y = u h(z) (direction 1)."""
        out = [(0, -1 + 2 * k / self.cells_w) for k in range(1, self.cells_w)]
        return out + [(1, -1 + 2 * k / self.cells_h) for k in range(1, self.cells_h)]

    @property
    def depth(self) -> float:
        return self.length

    @property
    def mouth_radius(self) -> float:
        """Radius of the circle with the mouth's area (for rules of thumb that want one size)."""
        return math.sqrt(self.area(self.length) / math.pi)

    def _tans(self):
        a, L = self.throat_radius, self.length
        return (math.sqrt(max((self.mouth_width / 2) ** 2 - a * a, 0.0)) / L,
                math.sqrt(max((self.mouth_height / 2) ** 2 - a * a, 0.0)) / L)

    def half_widths(self, z):
        """(w, h): half width and half height of the opening at z (m)."""
        z = np.clip(np.asarray(z, float), 0.0, self.length)
        a = self.throat_radius
        tw, th = self._tans()
        return np.sqrt(a * a + (z * tw) ** 2), np.sqrt(a * a + (z * th) ** 2)

    def exponent(self, z):
        t = np.clip(np.asarray(z, float) / self.length, 0.0, 1.0)
        return 2.0 + (self.squareness - 2.0) * t * t

    def section(self, z: float, m: int = 72) -> np.ndarray:
        """(m, 2) points (x, y) round the opening at z, counter-clockwise."""
        w, h = (float(v) for v in self.half_widths(z))
        return superellipse(w, h, float(self.exponent(z)), m)

    def area(self, z) -> float:
        from scipy.special import gamma
        w, h = self.half_widths(z)
        n = self.exponent(z)
        return 4 * w * h * gamma(1 + 1 / n) ** 2 / gamma(1 + 2 / n)

    def coverage(self) -> tuple[float, float]:
        """Nominal included angles (degrees) at the mouth: (horizontal = across the width, vertical)."""
        tw, th = self._tans()
        return 2 * math.degrees(math.atan(tw)), 2 * math.degrees(math.atan(th))

    def mouth_frequency(self) -> tuple[float, float]:
        """Where each plane of the mouth is about a wavelength around (k w = 1): control of the horizontal /
        vertical directivity from about here up."""
        return C_AIR / (2 * math.pi * self.mouth_width / 2), C_AIR / (2 * math.pi * self.mouth_height / 2)

    def cutoff(self) -> float:
        return 0.0

    @property
    def shaped(self) -> bool:
        return self.shell > 0

    def outer_half_widths(self, z):
        """A shaped horn's outside (half width, half height) at z: each plane's wall offset by the thickness."""
        zs = np.linspace(0.0, self.length, 241)
        w, h = self.half_widths(zs)
        zq = np.clip(np.asarray(z, float), 0.0, self.length)
        shp = np.shape(zq)
        zf = np.ravel(zq)
        return (offset_envelope(zs, w, self.shell, zf).reshape(shp),
                offset_envelope(zs, h, self.shell, zf).reshape(shp))

    def flange(self) -> tuple[float, float, float] | None:
        """(half width, half height, thickness) of a shaped horn's front flange; None if the rim doesn't reach
        beyond the wall."""
        if not self.shaped:
            return None
        wo, ho = (float(v) for v in self.outer_half_widths(self.length))
        X, Y = self.mouth_width / 2 + self.rim, self.mouth_height / 2 + self.rim
        if X <= wo + 1e-4 and Y <= ho + 1e-4:
            return None
        return max(X, wo), max(Y, ho), min(self.shell, self.length)

    def outer_section(self, z: float, m: int = 72) -> np.ndarray:
        w, h = (float(v) for v in self.outer_half_widths(z))
        return superellipse(w, h, float(self.exponent(z)), m)

    @property
    def outer(self) -> tuple[float, float]:
        """Half width and half height of the block (a shaped horn: of its front, the widest part)."""
        if self.shaped:
            wo, ho = (float(v) for v in self.outer_half_widths(self.length))
            fl = self.flange()
            return (max(wo, fl[0]), max(ho, fl[1])) if fl else (wo, ho)
        r = max(self.rim, 1e-3)
        return self.mouth_width / 2 + r, self.mouth_height / 2 + r

    def contains_local(self, x, y, z, min_half=(0.0, 0.0)) -> np.ndarray:
        """True inside the body (local coordinates). min_half: least half thickness of the vanes across each
        direction (a grid makes them at least one cube thick)."""
        X, Y = self.outer
        w, h = self.half_widths(z)
        n = self.exponent(z)
        inside_box = (z >= 0) & (z <= self.length) & (np.abs(x) <= X) & (np.abs(y) <= Y)
        if self.shaped:
            wo, ho = self.outer_half_widths(z)
            with np.errstate(divide="ignore", invalid="ignore"):
                body = (np.abs(x) / wo) ** n + (np.abs(y) / ho) ** n <= 1.0
                fl = self.flange()
                if fl is not None:
                    nL = float(self.exponent(self.length))
                    body |= (z >= self.length - fl[2]) & ((np.abs(x) / fl[0]) ** nL + (np.abs(y) / fl[1]) ** nL <= 1.0)
            inside_box = inside_box & body
        with np.errstate(divide="ignore", invalid="ignore"):
            opening = (np.abs(x) / w) ** n + (np.abs(y) / h) ** n <= 1.0
        solid = inside_box & ~opening
        if self.multicell:
            deep = inside_box & (z >= self.vane_start)
            for d, u in self.vanes():
                half = max(0.5 * self.vane, min_half[d])
                solid |= deep & (np.abs((x if d == 0 else y) - u * (w if d == 0 else h)) < half)
        return solid

    def fit(self, radiating_radius: float) -> list[str]:
        return Horn.fit(self, radiating_radius)


def superellipse(w: float, h: float, n: float, m: int = 72) -> np.ndarray:
    """(m, 2) points round |x / w|^n + |y / h|^n = 1, counter-clockwise."""
    t = np.linspace(0.0, 2 * np.pi, m, endpoint=False)
    c, s = np.cos(t), np.sin(t)
    return np.c_[w * np.sign(c) * np.abs(c) ** (2 / n), h * np.sign(s) * np.abs(s) ** (2 / n)]


def from_record(d: dict | None):
    if not d:
        return None
    return RectHorn.from_record(d) if d.get("kind") == "rect" else Horn.from_record(d)


def is_rect(horn) -> bool:
    return isinstance(horn, RectHorn)


def starting_rect_horn(radiating_radius: float, horizontal_deg: float = 90.0, vertical_deg: float = 50.0) -> RectHorn:
    """A rectangular waveguide sized for this driver: the width like starting_horn's mouth for the horizontal
    angle, the same depth, the height from the vertical angle."""
    a0 = radiating_radius
    w = max(min(3.5 * a0, a0 + 0.12), a0 + 0.02)
    L = math.sqrt(w * w - a0 * a0) / math.tan(math.radians(horizontal_deg / 2))
    h = math.sqrt(a0 * a0 + (L * math.tan(math.radians(vertical_deg / 2))) ** 2)
    h = max(h, a0 + 0.005)
    return RectHorn(throat_radius=a0, mouth_width=2 * w, mouth_height=2 * h, length=L, rim=max(0.01, 0.15 * w))


def starting_horn(radiating_radius: float, coverage_deg: float = 90.0) -> Horn:
    """An OS waveguide sized for this driver: throat = its radiating radius, about 90 degrees, mouth around 3.5 x
    the throat but at most 12 cm wider in radius (directivity control from roughly c / (2 pi am) up)."""
    a0 = radiating_radius
    am = max(min(3.5 * a0, a0 + 0.12), a0 + 0.02)          # big cones: a buildable size, not 3.5 x
    L = math.sqrt(am * am - a0 * a0) / math.tan(math.radians(coverage_deg / 2))
    return Horn(profile="os", throat_radius=a0, mouth_radius=am, length=L, rim=max(0.01, 0.15 * am))


# -------------------------------------------------------------------- templates: cone-loaded mid horns
MID_TEMPLATES = {
    "conical": "PA conical, 90° (holds the pattern)",
    "os": "Waveguide (OS), 90° (holds the pattern)",
    "exponential": "Exponential (loads the cone)",
    "tractrix": "Tractrix (loads the cone, short)",
}
MID_LOADING = 0.6           # loading horns: cut-off at this fraction of the band's lower edge
KEELE = 25300.0             # Keele's rule: a horn holds angle theta (deg) down to f = KEELE / (theta * mouth width m)


def pattern_frequency(horn) -> float:
    """Keele's rule: the lowest frequency (Hz) at which a horn of this mouth width holds its coverage angle."""
    return KEELE / (max(horn.coverage(), 10.0) * 2 * horn.mouth_radius)


def mid_horn(kind: str, throat_radius: float, f_low: float, coverage_deg: float = 90.0) -> Horn:
    """A horn for a cone midrange whose throat is the cone's frame opening, for a band that starts at f_low (Hz).
    Two purposes:
    - "conical", "os": hold the coverage angle down to f_low; the mouth width follows Keele's rule
      (KEELE / (angle f_low)): big for low f_low, that is the physics;
    - "exponential", "tractrix": load the cone (more level, less excursion) from f_low; the cut-off sits at
      MID_LOADING f_low and the mouth is a wavelength around at the cut-off (the tractrix rule). These narrow the
      beam only well above f_low.
    The mouth is at least 1.4 x the throat (a smaller one hardly changes a cone this size)."""
    a0 = throat_radius
    t = math.tan(math.radians(coverage_deg / 2))
    if kind in ("conical", "os"):
        am = max(KEELE / (coverage_deg * f_low) / 2, 1.4 * a0)
        rim = max(0.012, 0.05 * am)
        if kind == "conical":
            return Horn(profile="conical", throat_radius=a0, mouth_radius=am, length=(am - a0) / t, rim=rim)
        return Horn(profile="os", throat_radius=a0, mouth_radius=am, length=math.sqrt(am * am - a0 * a0) / t,
                    rim=rim)
    fc = MID_LOADING * f_low
    am = max(C_AIR / (2 * math.pi * fc), 1.4 * a0)
    rim = max(0.012, 0.05 * am)
    if kind == "tractrix":
        return Horn(profile="tractrix", throat_radius=a0, mouth_radius=am, length=0.0, rim=rim, roundover=rim)
    if kind == "exponential":                  # flare rate m = 2 pi fc / c sets the length
        return Horn(profile="exponential", throat_radius=a0, mouth_radius=am,
                    length=math.log(am / a0) * C_AIR / (2 * math.pi * fc), rim=rim, roundover=rim)
    raise ValueError(f"unknown mid horn template {kind!r}")


def band_fit(horn, f_low: float) -> list[str]:
    """Problems with a round horn for a band starting at f_low (Hz): a flared horn (cut-off) must load from f_low;
    a conical horn or a waveguide must hold its angle down to f_low (Keele)."""
    if is_rect(horn):
        return []
    fc = horn.cutoff()
    if fc > 0:
        if fc > 0.75 * f_low:
            return [f"the flare's cut-off ({fc:.0f} Hz) is too close to the band's lower edge ({f_low:.0f} Hz): "
                    f"it loads the cone only from about {1.4 * fc:.0f} Hz"]
        return []
    fp = pattern_frequency(horn)
    if fp > 1.15 * f_low:
        return [f"the mouth holds its {horn.coverage():.0f}° only from about {fp:.0f} Hz, above the band's lower "
                f"edge ({f_low:.0f} Hz): make it wider"]
    return []


# -------------------------------------------------------------------- 1-D reference (Webster)
def webster_throat_impedance(horn: Horn, f, n: int = 3000):
    """Normalized throat impedance Z / (rho c / S_throat) from Webster's horn equation, solved as a chain of n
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


def outer_radius(horn) -> float:
    """Radius of a circle round the body seen along the axis."""
    if is_rect(horn):
        return float(math.hypot(*horn.outer))
    if horn.shaped:
        return float(max(r for r, _ in horn.shell_outer(11)))
    return horn.mouth_radius + max(horn.rim, 1e-3)


def local_frame(axis, rotation_deg: float = 0.0):
    """(ew, eh, a): unit vectors along the horn's width, height and axis. The height follows +Y (up) projected on
    the baffle (+Z when the driver fires up or down), turned by rotation_deg about the axis."""
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    up = np.array([0.0, 1.0, 0.0])
    eh = up - (up @ a) * a
    if np.linalg.norm(eh) < 1e-6:
        up = np.array([0.0, 0.0, 1.0])
        eh = up - (up @ a) * a
    eh /= np.linalg.norm(eh)
    ew = np.cross(eh, a)
    t = math.radians(rotation_deg)
    ew, eh = math.cos(t) * ew + math.sin(t) * eh, -math.sin(t) * ew + math.cos(t) * eh
    return ew, eh, a


def contains_world(horn, P, front_center, axis, cell: float = 0.0) -> np.ndarray:
    """True where the points P (..., 3) are inside the horn's body placed at the driver's frame plane. cell: grid
    spacing when rasterizing (vanes are kept at least one cube thick)."""
    d = np.asarray(P, float) - np.asarray(front_center, float)
    if cell > 0 and getattr(horn, "shaped", False) and horn.shell < 1.5 * cell:
        import dataclasses
        horn = dataclasses.replace(horn, shell=1.5 * cell)         # no leaks through a wall thinner than the grid
    if is_rect(horn):
        ew, eh, a = local_frame(axis, horn.rotation)
        mh = (0.0, 0.0)
        if cell > 0 and horn.multicell:
            # a vane at least one cube thick across its normal (no diagonal leaks): half = h |n|_1 / 2, the normal
            # tilted by the vane's largest flare angle
            tw, th = horn._tans()
            mh = tuple(0.5 * cell * (np.abs(e).sum() + t * np.abs(a).sum()) / math.sqrt(1 + t * t)
                       for e, t in ((ew, tw), (eh, th)))
        return horn.contains_local(d @ ew, d @ eh, d @ a, mh)
    a = np.asarray(axis, float) / np.linalg.norm(axis)
    z = d @ a
    r = np.linalg.norm(d - z[..., None] * a, axis=-1)
    return contains(horn, r, z)


def _rect_rings(horn: RectHorn, m: int, k: int, eps: float):
    """Sections for the loft: k levels throat -> mouth (denser near the throat), plus one at -eps and one at
    L + eps, so the cut tool passes cleanly through the body's back and front faces."""
    L = horn.length
    zs = L * (1 - np.cos(np.linspace(0, np.pi / 2, k)))
    out = [(-eps, horn.section(0.0, m))]
    out += [(float(z), horn.section(float(z), m)) for z in zs]
    out.append((L + eps, horn.section(L, m)))
    return out


def _vane_rings(horn: RectHorn, d: int, u: float, k: int = 16, eps: float = 1e-3):
    """Rectangle sections of one vane slab (spanning the whole block across), vane_start -> mouth + eps."""
    X, Y = horn.outer
    t = 0.5 * horn.vane
    out = []
    for z in np.linspace(horn.vane_start, horn.length + eps, k):
        w, h = (float(v) for v in horn.half_widths(min(z, horn.length)))
        if d == 0:
            c = u * w
            xy = np.array([[c - t, -Y - eps], [c + t, -Y - eps], [c + t, Y + eps], [c - t, Y + eps]])
        else:
            c = u * h
            xy = np.array([[-X - eps, c - t], [X + eps, c - t], [X + eps, c + t], [-X - eps, c + t]])
        out.append((float(z), xy))
    return out


def _loft_manifold(rings):
    """A closed manifold through planar rings [(z, (m, 2) points)] (same m, convex enough for fan caps)."""
    import manifold3d as mf
    m = len(rings[0][1])
    c0 = rings[0][1].mean(axis=0)
    c1 = rings[-1][1].mean(axis=0)
    V = np.vstack([np.c_[xy, np.full(m, z)] for z, xy in rings] + [[[c0[0], c0[1], rings[0][0]]],
                                                                  [[c1[0], c1[1], rings[-1][0]]]])
    nr = len(rings)
    F = []
    for i in range(nr - 1):
        for j in range(m):
            p, q = i * m + j, i * m + (j + 1) % m
            F += [[p, q, q + m], [p, q + m, p + m]]
    c0, c1 = nr * m, nr * m + 1
    for j in range(m):
        F.append([c0, (j + 1) % m, j])
        F.append([c1, (nr - 1) * m + j, (nr - 1) * m + (j + 1) % m])
    F = np.asarray(F, np.int64)
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    if np.einsum("ij,ij->i", a, np.cross(b, c)).sum() < 0:       # outward normals
        F = F[:, ::-1]
    tool = mf.Manifold(mf.Mesh64(vert_properties=V.astype(np.float64), tri_verts=F.astype(np.uint64)))
    if tool.status() != mf.Error.NoError:
        raise ValueError(f"rectangular horn loft is not closed ({tool.status().name})")
    return tool


def _outer_rings(horn: RectHorn, m: int, k: int):
    """A shaped rectangular horn's outside: sections baffle -> mouth."""
    L = horn.length
    zs = L * (1 - np.cos(np.linspace(0, np.pi / 2, k)))
    return [(float(z), horn.outer_section(float(z), m)) for z in zs]


def _flange_rings(horn: RectHorn, m: int):
    X, Y, t = horn.flange()
    n = float(horn.exponent(horn.length))
    xy = superellipse(X, Y, n, m)
    return [(horn.length - t, xy), (horn.length, xy)]


def rect_mesh_local(horn: RectHorn, m: int = 96, k: int = 24, eps: float = 1e-3):
    """The body as a closed manifold in local coordinates (manifold3d): block (or the horn-shaped outside) minus the
    loft, plus the vanes."""
    import manifold3d as mf
    tool = _loft_manifold(_rect_rings(horn, m, k, eps))
    X, Y = horn.outer
    if horn.shaped:
        block = _loft_manifold(_outer_rings(horn, m, k))
        if horn.flange() is not None:
            block = block + _loft_manifold(_flange_rings(horn, m))
    else:
        block = mf.Manifold.cube([2 * X, 2 * Y, horn.length]).translate([-X, -Y, 0.0])
    body = block - tool
    for d, u in horn.vanes():
        body = body + (_loft_manifold(_vane_rings(horn, d, u, eps=eps)) ^ block)
    return body


def manifold_body(horn, front_center, axis, segments: int):
    """The horn body as a manifold3d solid at the placement."""
    if not is_rect(horn):
        from .cone import manifold_revolve
        return manifold_revolve(horn.polygon(), front_center, axis, segments)
    ew, eh, a = local_frame(axis, horn.rotation)
    M = np.column_stack([ew, eh, a, np.asarray(front_center, float)])
    m = max(48, int(math.ceil(segments / 8.0)) * 8)
    return rect_mesh_local(horn, m=m).transform(M)


def surface_mesh(horn, front_center, axis, segments: int = 120):
    """(V, F) triangles of the placed body (for drawing and STL export)."""
    mesh = manifold_body(horn, front_center, axis, segments).to_mesh()
    return np.asarray(mesh.vert_properties)[:, :3], np.asarray(mesh.tri_verts, np.int64)


def write_stl(horn, path, units_scale: float = 1000.0):
    """The body as a binary STL in millimeters (throat at the origin, axis +Z), for a 3D printer or CAM."""
    import struct
    V, F = surface_mesh(horn, (0, 0, 0), (0, 0, 1), 240)
    V = V * units_scale
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    nrm = np.cross(b - a, c - a)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-30)
    with open(path, "wb") as fh:
        fh.write(b"SimCaste horn body (mm)".ljust(80, b" "))
        fh.write(struct.pack("<I", len(F)))
        rec = np.zeros(len(F), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
        rec["n"], rec["v"] = nrm, np.stack([a, b, c], 1)
        fh.write(rec.tobytes())
    return str(path)


def write_step(horn, path):
    """The body as a STEP solid in millimeters (throat at the origin, axis +Z), for CAD."""
    s = occ_solid(horn, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    import netgen.occ as occ
    s = s.Scale(occ.Pnt(0, 0, 0), 1000.0)
    s.WriteStep(str(path))
    return str(path)


def extent(horn, front_center, axis):
    """(lo, hi) corners of a box around the horn placed at the driver's frame plane."""
    c = np.asarray(front_center, float)
    a = np.asarray(axis, float) / np.linalg.norm(axis)
    if is_rect(horn):                       # the block's eight corners
        ew, eh, a = local_frame(axis, horn.rotation)
        X, Y = horn.outer
        P = np.array([c + sx * X * ew + sy * Y * eh + z * a for sx in (-1, 1) for sy in (-1, 1)
                      for z in (0.0, horn.depth)])
        return P.min(axis=0), P.max(axis=0)
    R = outer_radius(horn)
    # a disc of radius R in the plane normal to a: per coordinate the half-width is R * sqrt(1 - a_k^2)
    w = R * np.sqrt(np.clip(1 - a * a, 0, 1))
    ends = np.array([c, c + horn.depth * a])
    return ends.min(axis=0) - w, ends.max(axis=0) + w


RECT_OCC = (48, 12)          # points per section, sections: the OCC loft (smooth splines through them)


def _occ_rect(horn: RectHorn, front_center, axis):
    """Block minus a loft through superellipse sections (periodic splines), built directly in world coordinates."""
    import netgen.occ as occ
    ew, eh, a = local_frame(axis, horn.rotation)
    c = np.asarray(front_center, float)

    def P(x, y, z):
        q = c + x * ew + y * eh + z * a
        return occ.Pnt(*map(float, q))

    wires = []
    for z, xy in _rect_rings(horn, RECT_OCC[0], RECT_OCC[1], 1e-3):
        wires.append(occ.Wire(occ.SplineInterpolation([P(x, y, z) for x, y in xy], periodic=True)))
    tool = occ.ThruSections(wires, True)
    X, Y = horn.outer
    if horn.shaped:
        box = occ.ThruSections([occ.Wire(occ.SplineInterpolation([P(x, y, z) for x, y in xy], periodic=True))
                                for z, xy in _outer_rings(horn, RECT_OCC[0], RECT_OCC[1])], True)
        if horn.flange() is not None:
            box = box + occ.ThruSections([occ.Wire(occ.SplineInterpolation([P(x, y, z) for x, y in xy],
                                                                            periodic=True))
                                          for z, xy in _flange_rings(horn, RECT_OCC[0])], True)
    else:
        rect = [(-X, -Y), (X, -Y), (X, Y), (-X, Y)]
        box = occ.ThruSections([occ.Wire([occ.Segment(P(*rect[i], z), P(*rect[(i + 1) % 4], z)) for i in range(4)])
                                for z in (0.0, horn.length)], True)
    s = box - tool
    for d, u in horn.vanes():
        vw = [occ.Wire([occ.Segment(P(*xy[i], z), P(*xy[(i + 1) % 4], z)) for i in range(4)])
              for z, xy in _vane_rings(horn, d, u, k=6)]
        s = s + (occ.ThruSections(vw, True) * box)
    for f in s.faces:
        f.name = "wall"
    return s


def _smooth_section(horn, n: int = 41):
    """(profile, roundover, outer radius, depth) of a round horn's half-section for a spline body; None where the
    polygon must be used (R-OSSE / free-form walls that end on their own)."""
    if horn.profile in ("rosse", "freeform") and (horn.folds_back or horn.profile == "rosse"):
        return None
    L, am = horn.depth, horn.mouth_radius
    ro = min(horn.roundover, horn.rim)
    prof = [(float(r), float(z)) for r, z in horn.inner(n)]
    rnd = []
    if ro > 0:
        corner = np.array([am, L])
        while len(prof) > 2 and np.hypot(*(np.array(prof[-1]) - corner)) < ro:
            prof.pop()
        A, C = np.array(prof[-1]), np.array([am + ro, L])
        rnd = [tuple(A)] + [tuple((1 - s) ** 2 * A + 2 * (1 - s) * s * corner + s * s * C)
                            for s in np.linspace(0, 1, 11)[1:]]
    if len(prof) < 3 or abs(prof[0][1]) > 1e-9:
        return None
    outer = horn.shell_parts() if horn.shaped else None
    return prof, [(float(r), float(z)) for r, z in rnd], am + max(horn.rim, 1e-3), L, outer


def occ_solid(horn, front_center, axis):
    """The horn body as an OpenCASCADE solid at the placement (faces 'wall')."""
    import netgen.occ as occ
    from .cone import _place
    if is_rect(horn):
        return _occ_rect(horn, front_center, axis)
    wp = occ.WorkPlane()
    sec = _smooth_section(horn)
    folded = horn.profile in ("rosse", "freeform") and (horn.folds_back or horn.profile == "rosse")
    if sec is None and folded:
        # an R-OSSE (or free-form) wall that rolls back at the mouth: the wall as one spline too. As a polygon, the
        # bands near the lip lie almost flat, a fraction of a mm apart, and netgen's surface mesher gives up on them
        # ("boundary mesh is overlapping")
        prof = [(float(r), float(z)) for r, z in horn.inner(41)]
        r_end, z_end = prof[-1]
        R_out = max(horn.mouth_radius, r_end) + max(horn.rim, 1e-3)
        wp.MoveTo(*prof[0])
        wp.Spline([occ.gp_Pnt2d(*q) for q in prof[1:]], name="wall")
        wp.LineTo(R_out, z_end, name="wall")
        wp.LineTo(R_out, 0.0, name="wall")
    elif sec is None:
        pts = horn.polygon()
        wp.MoveTo(*pts[0])
        for q in pts[1:]:
            wp.LineTo(*q, name="wall")
    else:
        # the flare as one spline: one smooth face instead of dozens of narrow conical bands (netgen's surface mesher
        # can give up on those bands, and how it fails depends on where the horn sits)
        prof, rnd, R_out, L, outer = sec
        wp.MoveTo(*prof[0])
        wp.Spline([occ.gp_Pnt2d(*q) for q in prof[1:]], name="wall")
        if len(rnd) > 1:
            wp.Spline([occ.gp_Pnt2d(*q) for q in rnd[1:]], name="wall")
        if outer is not None:            # horn-shaped: front face, the flange step, then the outside as one spline
            corners, wall = outer
            for q in corners + wall[:1]:
                if math.hypot(q[0] - wp.cur_loc.x, q[1] - wp.cur_loc.y) > 1e-7:
                    wp.LineTo(*q, name="wall")
            wp.Spline([occ.gp_Pnt2d(*q) for q in wall[1:]], name="wall")
        else:
            if abs(R_out - wp.cur_loc.x) > 1e-6:
                wp.LineTo(R_out, L, name="wall")
            wp.LineTo(R_out, 0.0, name="wall")
    wp.Close(name="wall")
    s = wp.Face().Revolve(occ.Axis(occ.Pnt(0, 0, 0), occ.Dir(0, 1, 0)), 360)
    if s.mass < 0:
        s = s.Reversed()
    for f in s.faces:
        f.name = "wall"
    return _place(s, occ, np.asarray(front_center, float), np.asarray(axis, float))
