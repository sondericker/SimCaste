"""Loading devices: parts added in front of a placed driver (the driver goes in the box first, then the device is
attached to it). First kind: the phase plug, a fixed solid of revolution on the driver's axis.

Coordinates are the cone's (geometry/cone.py): r from the axis, z along the axis with the frame plane at z = 0 and
the cone below it (z < 0). Records are in mm (keys ending _mm), like the cone shape.

Mounts:
- "pole": on the pole piece, through the open centre of a cone without a dust cap (the classic bullet plug). Its
  base sits on the pole top; its sides must clear the cone's inner edge as the cone moves +-Xmax.
- "front": held in front of the cone (from the frame or the baffle; supports are thin and not modelled). Its
  base must stay clear of the cone, dust cap and surround at +Xmax.

Profiles (base radius rb, length L from the base to the tip):
- "ogive": tangent ogive, r(s) = sqrt(q^2 - s^2) + rb - q with q = (rb^2 + L^2) / (2 rb) (vertical at the base);
- "ellipse": r(s) = rb sqrt(1 - (s / L)^2);
- "cone": r(s) = rb (1 - s / L).
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

KINDS = ("phase_plug",)
MOUNTS = ("pole", "front")
PROFILES = ("ogive", "ellipse", "cone")
_MM = ("length", "base_radius", "gap", "rounding")


@dataclass
class PhasePlug:
    kind: str = "phase_plug"
    mount: str = "pole"
    profile: str = "ogive"
    length: float = 0.04          # base to tip, m
    base_radius: float = 0.015    # m
    gap: float = 0.002            # "front": axial clearance over the cone at rest; "pole": radial clearance to the
                                  # cone's inner edge (m)
    rounding: float = 0.0         # tip rounding radius (m), 0 = sharp

    def to_record(self) -> dict:
        d = asdict(self)
        for k in _MM:
            d[f"{k}_mm"] = round(d.pop(k) * 1000.0, 4)
        return d

    @staticmethod
    def from_record(d: dict) -> "PhasePlug":
        d = dict(d or {})
        kw = {}
        for k in _MM:
            if f"{k}_mm" in d:
                kw[k] = float(d.pop(f"{k}_mm")) / 1000.0
        for k in ("kind", "mount", "profile"):
            if k in d:
                kw[k] = str(d[k])
        p = PhasePlug(**kw)
        p.check_values()
        return p

    def check_values(self):
        if self.kind not in KINDS:
            raise ValueError(f"unknown device kind {self.kind!r}")
        if self.mount not in MOUNTS:
            raise ValueError(f"unknown plug mount {self.mount!r}")
        if self.profile not in PROFILES:
            raise ValueError(f"unknown plug profile {self.profile!r}")
        if not (self.length > 0 and self.base_radius > 0 and self.gap >= 0):
            raise ValueError("the plug needs a positive length and base radius")

    # ---------------------------------------------------------------- shape
    def radius_at(self, s):
        """Plug radius at height s above its base (0 <= s <= length)."""
        s = np.clip(np.asarray(s, float), 0.0, self.length)
        rb, L = self.base_radius, self.length
        if self.profile == "cone":
            r = rb * (1 - s / L)
        elif self.profile == "ellipse":
            r = rb * np.sqrt(np.clip(1 - (s / L) ** 2, 0.0, 1.0))
        else:
            q = (rb * rb + L * L) / (2 * rb)
            r = np.sqrt(np.clip(q * q - s ** 2, 0.0, None)) + rb - q     # tangent to the base, point at the tip
        return np.clip(r, 0.0, None)

    def base_z(self, geom) -> float:
        """z of the plug's base in the cone's coordinates."""
        if self.mount == "pole":
            return float(geom.z_pole_top)
        r = np.linspace(0.0, min(self.base_radius, geom.r_sur), 41)
        return float(max(geom.z_front(x) for x in r) + self.gap)

    def polygon(self, geom, n: int = 24):
        """The plug's half-section [(r, z), ...] (closed along the axis), counter-clockwise."""
        z0 = self.base_z(geom)
        s = np.linspace(0.0, self.length, n)
        r = self.radius_at(s)
        pts = [(0.0, z0)] + [(float(ri), float(z0 + si)) for ri, si in zip(r, s)]
        if pts[-1][0] > 1e-9:
            pts.append((0.0, z0 + self.length))
        pts = [p for i, p in enumerate(pts) if i == 0 or np.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]) > 1e-9]
        a = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))
        return pts if a > 0 else pts[::-1]

    def min_gap(self, geom) -> float:
        """Narrowest air gap (m) between the plug and the moving cone at rest (the cone's front profile): what a
        solver has to resolve across."""
        prof = np.array([q for _n, seg in geom.segments(n_cone=41, n_roll=21, n_cap=21) for q in seg])
        # the profile as dense points (segments subdivided) against the plug outline (also dense)
        def dense(P, step):
            out = [P[0]]
            for a_, b_ in zip(P[:-1], P[1:]):
                n = max(1, int(np.ceil(np.hypot(*(b_ - a_)) / step)))
                out += [a_ + (b_ - a_) * (k / n) for k in range(1, n + 1)]
            return np.array(out)
        step = max(1e-4, 0.01 * self.base_radius)
        C = dense(prof, step)
        P = dense(np.array(self.polygon(geom, n=48)), step)
        if self.mount == "pole":        # the pole piece itself is not the gap: only the moving surface counts
            C = C[C[:, 0] > geom.r_hole - 1e-9]
        if not len(C):
            return float("inf")
        d = np.sqrt(((P[:, None, :] - C[None, :, :]) ** 2).sum(-1))
        return float(d.min())

    # ---------------------------------------------------------------- checks
    def fit(self, geom, xmax: float = 0.0) -> list[str]:
        """Problems with this plug on this cone (empty = fits). xmax: the driver's one-way excursion (m)."""
        out = []
        margin = 0.0005
        if self.mount == "pole":
            if geom.r_hole <= 0:
                out.append("a pole-mounted plug needs a cone with an open centre (no dust cap); this cone has a "
                           "dust cap: mount the plug in front instead")
                return out
            # the cone's inner edge sweeps z_inner -+ xmax at r_hole: the plug must be thinner there
            zs = np.linspace(geom.z_inner - xmax, geom.z_inner + xmax, 9) - self.base_z(geom)
            rr = self.radius_at(zs[(zs >= 0) & (zs <= self.length)]) if np.any((zs >= 0) & (zs <= self.length)) \
                else np.zeros(1)
            clear = geom.r_hole - float(rr.max())
            if clear < max(self.gap, margin):
                out.append(f"the plug is {max(0.0, -clear) * 1000 + max(self.gap, margin) * 1000:.1f} mm too wide "
                           "where the cone's inner edge passes it (at +-Xmax)")
        else:
            if self.gap <= xmax + margin:
                out.append(f"the gap over the cone ({self.gap * 1000:.1f} mm) must be larger than Xmax "
                           f"({xmax * 1000:.1f} mm) plus 0.5 mm, or the cone hits the plug")
            if self.base_radius > geom.r_sur * 1.5:
                out.append("the plug is much wider than the cone")
        return out


def from_record(d: dict | None):
    if not d:
        return None
    if d.get("kind", "phase_plug") == "phase_plug":
        return PhasePlug.from_record(d)
    raise ValueError(f"unknown device kind {d.get('kind')!r}")


def bullet_for(geom, xmax: float = 0.0) -> PhasePlug:
    """A starting bullet plug for this cone: on the pole through an open centre, or in front of the dust cap."""
    a = math.sqrt(geom.Sd / math.pi)
    if geom.r_hole > 0:
        rb = geom.r_pole if geom.r_pole > 0 else 0.8 * geom.r_hole      # flush with the pole piece
        return PhasePlug(mount="pole", profile="ogive", base_radius=rb,
                         length=(geom.z_edge - geom.z_pole_top) + 0.5 * a, gap=0.0005)
    return PhasePlug(mount="front", profile="ogive", base_radius=max(geom.r_cap, 0.3 * a), length=0.6 * a,
                     gap=xmax + 0.002)


def occ_solid(plug: PhasePlug, geom, front_center, axis):
    """The plug as an OpenCASCADE solid at the placement (faces 'wall')."""
    import netgen.occ as occ

    from .cone import _place
    pts = plug.polygon(geom)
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
