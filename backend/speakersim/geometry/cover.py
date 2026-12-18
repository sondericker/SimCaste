"""Slotted covers (slot loading): a part attached to a placed driver, like the horn. A spacer ring stands on the
baffle round the driver and holds a plate a little in front of the cone; the shallow chamber between them opens to
the room only through the plate's openings.

Coordinates as for horns: z along the driver's axis, z = 0 at the baffle (the driver's frame plane), the cover in
front (z > 0); x, y across it along the local frame of horn.local_frame (y = height, turned by `rotation`).

- chamber: z in [0, depth), r < chamber_radius (plus the air in front of the cone below the baffle)
- plate:   z in [depth, depth + plate), r < chamber_radius + rim, with the openings cut through it
- ring:    z in [0, depth), chamber_radius <= r < chamber_radius + rim

Opening patterns (all inside r < open_radius):
- "parallel": `count` slots of width `slot_width` along y, spread evenly across x
- "annular":  `count` rings of width `slot_width`, evenly spread in radius; `bridges` spokes hold the rings
- "radial":   `count` slots of width `slot_width` from inner_radius to open_radius
- "center":   one round hole of radius open_radius

Records are in mm (keys ending _mm), like the horn's.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

C_AIR = 343.0
PATTERNS = ("parallel", "annular", "radial", "center")
PATTERN_NAMES = {"parallel": "Parallel slots", "annular": "Ring slots", "radial": "Radial slots",
                 "center": "Central hole"}
_MM = ("chamber_depth", "chamber_radius", "plate", "rim", "slot_width", "open_radius", "inner_radius")
MAX_COUNT = 24
MODE_ZERO = 3.8317            # first zero of J1: the chamber's first radial mode (rigid rim), k Rc = 3.832


@dataclass
class Cover:
    kind: str = "cover"
    pattern: str = "parallel"
    chamber_depth: float = 0.005     # m, baffle -> back of the plate
    chamber_radius: float = 0.08
    plate: float = 0.006             # plate thickness (= the openings' length)
    rim: float = 0.012               # ring width outside the chamber
    slot_width: float = 0.008
    count: int = 5
    open_radius: float = 0.075       # openings stay inside this radius (the hole's radius for "center")
    inner_radius: float = 0.015      # radial slots start here
    bridges: int = 3                 # spokes holding ring slots ("annular")
    rotation: float = 0.0            # deg about the axis

    # ------------------------------------------------------------------ records
    def to_record(self) -> dict:
        d = asdict(self)
        for k in _MM:
            d[f"{k}_mm"] = round(d.pop(k) * 1000.0, 4)
        return d

    @staticmethod
    def from_record(d: dict) -> "Cover":
        d = dict(d or {})
        kw = {k: float(d[f"{k}_mm"]) / 1000.0 for k in _MM if f"{k}_mm" in d}
        for k in ("count", "bridges"):
            if k in d:
                kw[k] = int(d[k])
        if "pattern" in d:
            kw["pattern"] = str(d["pattern"])
        if "rotation" in d:
            kw["rotation"] = float(d["rotation"])
        c = Cover(**kw)
        c.check_values()
        return c

    def check_values(self):
        if self.pattern not in PATTERNS:
            raise ValueError(f"unknown cover pattern {self.pattern!r}")
        for k, lo in (("chamber_depth", 5e-4), ("plate", 5e-4), ("rim", 1e-3), ("chamber_radius", 3e-3)):
            if getattr(self, k) < lo:
                raise ValueError(f"the cover's {k.replace('_', ' ')} must be at least {lo * 1000:g} mm")
        if not (0 < self.open_radius <= self.chamber_radius + 1e-9):
            raise ValueError("the openings must lie over the chamber (open radius <= chamber radius)")
        if self.pattern != "center":
            if self.slot_width < 5e-4:
                raise ValueError("the slots must be at least 0.5 mm wide")
            if not (1 <= self.count <= MAX_COUNT):
                raise ValueError(f"the number of slots must be 1 to {MAX_COUNT}")
        if self.pattern == "radial" and not (0 <= self.inner_radius < self.open_radius - 1e-3):
            raise ValueError("the radial slots must start inside the open radius")
        if self.pattern == "annular" and not (0 <= self.bridges <= 12):
            raise ValueError("the ring slots need 0 to 12 bridges")
        if self.open_area() <= 0:
            raise ValueError("the cover has no openings")

    # ------------------------------------------------------------------ shape
    @property
    def depth(self) -> float:
        return self.chamber_depth + self.plate

    @property
    def outer_radius(self) -> float:
        return self.chamber_radius + self.rim

    def ring_radii(self) -> np.ndarray:
        """Center radii of the ring slots: evenly spread, the outer one's edge on open_radius."""
        n = self.count
        R = self.open_radius - 0.5 * self.slot_width
        return R * (np.arange(n) + 1.0) / n if n > 1 else np.array([R])

    def slot_centres(self) -> np.ndarray:
        """x of the parallel slots: evenly spread across the open circle."""
        n = self.count
        p = 2 * self.open_radius / n
        return (np.arange(n) - (n - 1) / 2.0) * p

    def openings_mask(self, x, y) -> np.ndarray:
        """True where (x, y) (local, m) is open in the plate."""
        x, y = np.asarray(x, float), np.asarray(y, float)
        r = np.hypot(x, y)
        inside = r < self.open_radius
        w2 = 0.5 * self.slot_width
        if self.pattern == "center":
            return inside
        if self.pattern == "parallel":
            m = np.zeros(np.broadcast(x, y).shape, bool)
            for xc in self.slot_centres():
                m |= np.abs(x - xc) < w2
            return m & inside
        if self.pattern == "radial":
            m = np.zeros(np.broadcast(x, y).shape, bool)
            for j in range(self.count):
                t = 2 * math.pi * j / self.count
                along = x * math.cos(t) + y * math.sin(t)
                m |= (np.abs(-x * math.sin(t) + y * math.cos(t)) < w2) & (along > 0)
            return m & inside & (r >= self.inner_radius)
        m = np.zeros(np.broadcast(x, y).shape, bool)          # annular
        for rc in self.ring_radii():
            m |= np.abs(r - rc) < w2
        for j in range(self.bridges):
            t = 2 * math.pi * (j + 0.5) / self.bridges + math.pi / 2
            along = x * math.cos(t) + y * math.sin(t)
            m &= ~((np.abs(-x * math.sin(t) + y * math.cos(t)) < w2) & (along > 0))
        return m & (r < self.open_radius + 1e-12)

    def openings_2d(self, segments: int = 96):
        """The openings as a manifold3d CrossSection (local x, y, m), exact up to the circle facets."""
        import manifold3d as mf
        cs = mf.CrossSection
        R = self.open_radius
        circ = cs.circle(R, segments)
        w = self.slot_width
        if self.pattern == "center":
            return circ
        if self.pattern == "parallel":
            out = None
            for xc in self.slot_centres():
                s = cs.square([w, 4 * R], True).translate([float(xc), 0.0])
                out = s if out is None else out + s
            return out ^ circ
        if self.pattern == "radial":
            out = None
            for j in range(self.count):
                s = cs.square([2 * R, w], False).translate([0.0, -w / 2]).rotate(360.0 * j / self.count)
                out = s if out is None else out + s
            out = out ^ circ
            if self.inner_radius > 0:
                out = out - cs.circle(self.inner_radius, segments)
            return out
        out = None
        for rc in self.ring_radii():
            ring = cs.circle(float(rc) + w / 2, segments)
            if rc - w / 2 > 1e-6:
                ring = ring - cs.circle(float(rc) - w / 2, segments)
            out = ring if out is None else out + ring
        for j in range(self.bridges):
            ang = 360.0 * (j + 0.5) / self.bridges + 90.0
            out = out - cs.square([2 * R + w, w], False).translate([0.0, -w / 2]).rotate(ang)
        return out

    def open_area(self) -> float:
        a = self.openings_2d(192)
        return float(a.area()) if not a.is_empty() else 0.0

    # ------------------------------------------------------------------ estimates
    def chamber_volume(self) -> float:
        """The chamber in front of the baffle (m^3); the air in front of the cone below the baffle comes on top."""
        return math.pi * self.chamber_radius ** 2 * self.chamber_depth

    def compression(self, radiating_radius: float) -> float:
        """Radiating area / open area (the slot-loading 'compression ratio')."""
        return math.pi * radiating_radius ** 2 / max(self.open_area(), 1e-12)

    def resonance(self, extra_volume: float = 0.0) -> float:
        """About where the chamber (a spring) and the air in the openings (a mass) resonate (Hz): the response
        rolls off above it. End corrections ~0.9 x slot width (round hole: 1.7 x radius)."""
        S = self.open_area()
        end = 0.85 * self.open_radius * 2 if self.pattern == "center" else 0.9 * self.slot_width
        L = self.plate + end
        V = self.chamber_volume() + extra_volume
        return C_AIR / (2 * math.pi) * math.sqrt(S / (V * L))

    def first_mode(self) -> float:
        """The chamber's first radial resonance (Hz): a rigid-rimmed thin disc of air, k R = 3.832."""
        return MODE_ZERO * C_AIR / (2 * math.pi * self.chamber_radius)

    def fit(self, radiating_radius: float, protrusion: float = 0.0) -> list[str]:
        """Plain-language problems with this cover on a driver (empty: fits). protrusion: how far the cone or its
        surround stands in front of the frame plane (m)."""
        out = []
        if self.chamber_radius < 0.9 * radiating_radius:
            out.append(f"the chamber ({self.chamber_radius * 2000:.0f} mm across) is narrower than the cone "
                       f"({radiating_radius * 2000:.0f} mm): the ring sits on the moving part")
        if self.chamber_depth < protrusion + 1e-3:
            out.append(f"the plate is {self.chamber_depth * 1000:.1f} mm from the baffle, but the cone stands "
                       f"{protrusion * 1000:.1f} mm out: give the chamber at least {protrusion * 1000 + 1:.1f} mm")
        if self.pattern == "annular" and self.bridges == 0 and self.count >= 1:
            out.append("with no bridges the plate's rings between the slots float free: fine to simulate (exact "
                       "in 2D), but a real cover needs bridges to hold them")
        return out

    # ------------------------------------------------------------------ axisymmetric equivalent
    @property
    def exact_axisym(self) -> bool:
        return self.pattern == "center" or (self.pattern == "annular" and self.bridges == 0)

    def rz_rings(self) -> list[tuple[float, float]]:
        """Open (r_in, r_out) bands of the plate for the axisymmetric preview: exact for a central hole and ring
        slots (bridges left out), else rings with the same open area spread over the same radii."""
        if self.pattern == "center":
            return [(0.0, self.open_radius)]
        w = self.slot_width
        if self.pattern == "annular":
            return [(max(rc - w / 2, 0.0), rc + w / 2) for rc in self.ring_radii()]
        r0 = self.inner_radius if self.pattern == "radial" else 0.0
        S = self.open_area()
        n = max(1, min(self.count, int((self.open_radius - r0) / (2 * w)) or 1))
        mids = r0 + (self.open_radius - r0) * (np.arange(n) + 0.5) / n
        # each band takes its share of the area in proportion to its radius: widths equal
        dw = S / (2 * math.pi * float(mids.sum()))
        return [(max(m - dw / 2, 0.0), m + dw / 2) for m in mids]

    def rz_polygons(self, under: float = 1e-3) -> list[list[tuple[float, float]]]:
        """Closed (r, z) polygons of the cover's solid in a half-plane (the ring reaches `under` below the baffle,
        as the horn does, so no edge lies along the baffle line)."""
        d, t, Rc, Ro = self.chamber_depth, self.plate, self.chamber_radius, self.outer_radius
        bands = sorted(self.rz_rings())
        solid, r = [], 0.0                    # plate pieces between the open bands
        for a, b in bands:
            if a > r + 1e-6:
                solid.append((r, a))
            r = max(r, b)
        polys = []
        for a, b in solid:
            polys.append([(a, d), (b, d), (b, d + t), (a, d + t)])
        re = r if r < Rc - 1e-6 else Rc       # the ring and the plate outside the last opening: one piece
        if r >= Rc - 1e-6:
            polys.append([(Rc, -under), (Ro, -under), (Ro, d + t), (Rc, d + t)])
        else:
            polys.append([(Rc, -under), (Ro, -under), (Ro, d + t), (re, d + t), (re, d), (Rc, d)])
        return polys


def from_record(d: dict | None):
    return Cover.from_record(d) if d else None


def starting_cover(radiating_radius: float, pattern: str = "parallel", compression: float = 3.0,
                   chamber_radius: float = None) -> Cover:
    """A sensible first cover for a driver: chamber over the cone (chamber_radius: e.g. the frame opening; default
    the radiating radius), plate a little in front, openings sized for the given compression ratio (radiating area /
    open area)."""
    a = chamber_radius or radiating_radius
    c = Cover(pattern=pattern, chamber_radius=a, rim=max(0.008, 0.15 * a),
              chamber_depth=float(np.clip(0.08 * a, 0.003, 0.012)), plate=float(np.clip(0.08 * a, 0.004, 0.012)),
              open_radius=0.92 * a, inner_radius=0.2 * a,
              count={"parallel": 5, "annular": 3, "radial": 8, "center": 1}[pattern])
    target = math.pi * radiating_radius ** 2 / compression
    if pattern == "center":
        c.open_radius = min(math.sqrt(target / math.pi), c.chamber_radius)
        c.check_values()
        return c
    lo, hi = 5e-4, 2 * c.open_radius / c.count
    for _ in range(40):                       # slot width for the target open area
        c.slot_width = 0.5 * (lo + hi)
        if c.open_area() < target:
            lo = c.slot_width
        else:
            hi = c.slot_width
    c.slot_width = round(c.slot_width * 2000) / 2000          # 0.5 mm steps
    c.check_values()
    return c


def describe(c: Cover) -> str:
    n = PATTERN_NAMES[c.pattern]
    if c.pattern == "center":
        return f"{n} ({c.open_radius * 2000:.0f} mm)"
    return f"{c.count} {n.lower()} ({c.slot_width * 1000:.1f} mm)"


# ------------------------------------------------------------------ placed solids
def contains_world(cover: Cover, P, front_center, axis, cell: float = 0.0) -> np.ndarray:
    """True where the points P (..., 3) are inside the cover's solid at the driver's frame plane."""
    from .horn import local_frame
    ew, eh, a = local_frame(axis, cover.rotation)
    d = np.asarray(P, float) - np.asarray(front_center, float)
    x, y, z = d @ ew, d @ eh, d @ a
    r = np.hypot(x, y)
    body = (z >= 0) & (z < cover.depth) & (r < cover.outer_radius)
    chamber = (z < cover.chamber_depth) & (r < cover.chamber_radius)
    hole = (z >= cover.chamber_depth) & cover.openings_mask(x, y)
    return body & ~chamber & ~hole


def _frame(cover, front_center, axis):
    from .horn import local_frame
    ew, eh, a = local_frame(axis, cover.rotation)
    return ew, eh, a, np.asarray(front_center, float)


def manifold_body(cover: Cover, front_center, axis, segments: int = 96):
    """The cover as a manifold3d solid at the placement."""
    import manifold3d as mf
    seg = max(48, int(segments))
    eps = 1e-3
    disc = mf.CrossSection.circle(cover.outer_radius, seg).extrude(cover.depth)
    chamber = mf.CrossSection.circle(cover.chamber_radius, seg).extrude(cover.chamber_depth + eps) \
        .translate([0.0, 0.0, -eps])
    holes = cover.openings_2d(seg).extrude(cover.plate + 2 * eps).translate([0.0, 0.0, cover.chamber_depth - eps])
    body = disc - chamber - holes
    ew, eh, a, c = _frame(cover, front_center, axis)
    return body.transform(np.column_stack([ew, eh, a, c]))


def surface_mesh(cover: Cover, front_center, axis, segments: int = 120):
    mesh = manifold_body(cover, front_center, axis, segments).to_mesh()
    return np.asarray(mesh.vert_properties)[:, :3], np.asarray(mesh.tri_verts, np.int64)


def write_stl(cover: Cover, path, units_scale: float = 1000.0):
    """The cover as a binary STL in millimeters (baffle side at z = 0, axis +Z), for a 3D printer or CAM."""
    import struct
    V, F = surface_mesh(cover, (0, 0, 0), (0, 0, 1), 240)
    V = V * units_scale
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    nrm = np.cross(b - a, c - a)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-30)
    with open(path, "wb") as fh:
        fh.write(b"SimCaste slotted cover (mm)".ljust(80, b" "))
        fh.write(struct.pack("<I", len(F)))
        rec = np.zeros(len(F), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
        rec["n"], rec["v"] = nrm, np.stack([a, b, c], 1)
        fh.write(rec.tobytes())
    return str(path)


def write_step(cover: Cover, path):
    """The cover as a STEP solid in millimeters (baffle side at z = 0, axis +Z), for CAD."""
    import netgen.occ as occ
    s = occ_solid(cover, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    s = s.Scale(occ.Pnt(0, 0, 0), 1000.0)
    s.WriteStep(str(path))
    return str(path)


def extent(cover: Cover, front_center, axis):
    """(lo, hi) corners of a box around the placed cover."""
    c = np.asarray(front_center, float)
    a = np.asarray(axis, float) / np.linalg.norm(axis)
    w = cover.outer_radius * np.sqrt(np.clip(1 - a * a, 0, 1))
    ends = np.array([c, c + cover.depth * a])
    return ends.min(axis=0) - w, ends.max(axis=0) + w


def occ_solid(cover: Cover, front_center, axis):
    """The cover as an OpenCASCADE solid at the placement (faces 'wall'): a cylinder minus the chamber minus the
    openings (prisms through the plate)."""
    import netgen.occ as occ
    ew, eh, a, c = _frame(cover, front_center, axis)
    eps = 1e-3
    A = occ.Dir(*map(float, a))
    s = occ.Cylinder(occ.Pnt(*map(float, c)), A, cover.outer_radius, cover.depth)
    s = s - occ.Cylinder(occ.Pnt(*map(float, c - eps * a)), A, cover.chamber_radius, cover.chamber_depth + eps)
    z0 = cover.chamber_depth - eps

    def P(x, y):
        return occ.Pnt(*map(float, c + x * ew + y * eh + z0 * a))

    plus, minus = [], []
    for poly in cover.openings_2d(96).to_polygons():
        poly = np.asarray(poly, float)
        if len(poly) < 3:
            continue
        n = len(poly)
        f = occ.Face(occ.Wire([occ.Segment(P(*poly[i]), P(*poly[(i + 1) % n])) for i in range(n)]))
        area2 = float(np.sum(poly[:, 0] * np.roll(poly[:, 1], -1) - np.roll(poly[:, 0], -1) * poly[:, 1]))
        prism = f.Extrude(occ.Vec(*map(float, (cover.plate + 2 * eps) * a)))
        (plus if area2 > 0 else minus).append(prism)
    if plus:
        tool = occ.Glue(plus) if len(plus) > 1 else plus[0]
        for m in minus:
            tool = tool - m
        s = s - tool
    for f in s.faces:
        f.name = "wall"
    return s


# ------------------------------------------------------------------ helpers for the solvers
def cone_protrusion(geom) -> float:
    """How far a real cone (geometry/cone.ConeGeometry, z = 0 at the frame plane) stands in front of the baffle
    (m); 0 for a flat piston (None)."""
    if geom is None:
        return 0.0
    return max(0.0, max(z for _n, seg in geom.segments() for _r, z in seg))


def min_gap(cover: Cover, geom=None) -> float:
    """Narrowest air passage (m) a solver has to resolve: the slots and the chamber between cone and plate."""
    g = cover.chamber_depth - cone_protrusion(geom)
    if cover.pattern != "center":
        g = min(g, cover.slot_width)
    return max(g, 1e-4)


def front_parts(pl):
    """[(part, module)] standing on the baffle in front of a placement: its horn and/or slotted cover; each module
    has extent, occ_solid, manifold_body and contains_world with the same signatures."""
    from . import horn as hornmod
    from . import cover as covmod
    out = []
    if getattr(pl, "horn", None) is not None:
        out.append((pl.horn, hornmod))
    if getattr(pl, "cover", None) is not None:
        out.append((pl.cover, covmod))
    if getattr(pl, "front_plug", None) is not None:      # a phase plug in front of a dome tweeter
        from . import front_plug as fpm
        out.append((pl.front_plug, fpm))
    return out


def part_maxh(part, h_min: float, h_max: float) -> float:
    """Mesh size on a front part's faces: a horn by its throat, a cover by its slots and chamber."""
    if getattr(part, "kind", "") == "cover":
        return max(h_min, min(h_max, 1.5 * min_gap(part)))
    h = 2 * part.throat_radius
    if getattr(part, "shaped", False) and getattr(part, "shell", 0) > 0:
        # a horn-shaped shell: its inside and outside are curved surfaces a few mm apart; triangles much larger than
        # the wall cut through the other side ("boundary mesh is overlapping", or a crash)
        h = min(h, 2.5 * part.shell)
    return max(h_min, min(h_max, h))


def outer_radius(cover: Cover) -> float:
    return cover.outer_radius
