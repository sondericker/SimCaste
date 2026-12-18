"""Loading devices: parts added in front of a placed driver (the driver goes in the box first, then the device is
attached to it). First kind: the phase plug, a fixed solid of revolution on the driver's axis.

Coordinates are the cone's (geometry/cone.py): r from the axis, z along the axis with the frame plane at z = 0 and
the cone below it (z < 0). Records are in mm (keys ending _mm), like the cone shape.

Mounts:
- "pole": on the pole piece, through the open center of a cone without a dust cap (the classic bullet plug). Its
  base sits on the pole top; its sides must clear the cone's inner edge as the cone moves +-Xmax.
- "front": held in front of the cone (from the frame or the baffle; supports are thin and not modeled). Its
  base must stay clear of the cone, dust cap and surround at +Xmax.
- "conformal": its underside follows the cone (dust cap, cone) at `gap` out to base_radius, so the cone drives a
  thin layer of air; with `slots` > 0 annular slots of `slot_width` cut through it (at the centers of equal cone
  areas, or at `slot_radii`), the classic compression plug for a cone: every part of the cone reaches a slot after
  about the same short path.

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
MOUNTS = ("pole", "front", "conformal")
PROFILES = ("ogive", "ellipse", "cone")
_MM = ("length", "base_radius", "gap", "rounding", "slot_width")
MAX_SLOTS = 6
MIN_EDGE_DEG = 10.0       # degrees: the sharpest knife edge a conformal plug may end in at its rim
MIN_THICKNESS = 0.0003    # m: the thinnest a conformal plug may get inside its rim (to build it and to mesh it)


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
    slots: int = 0                # "conformal": annular slots through the plug
    slot_width: float = 0.004
    slot_radii: tuple = ()        # slot centre radii (m); empty = centres of equal cone areas

    def to_record(self) -> dict:
        d = asdict(self)
        for k in _MM:
            d[f"{k}_mm"] = round(d.pop(k) * 1000.0, 4)
        d["slot_radii_mm"] = [round(x * 1000.0, 4) for x in d.pop("slot_radii")]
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
        if "slots" in d:
            kw["slots"] = int(d["slots"])
        if d.get("slot_radii_mm"):
            kw["slot_radii"] = tuple(float(x) / 1000.0 for x in d["slot_radii_mm"])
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
        if self.slots:
            if self.mount != "conformal":
                raise ValueError("only a plug that follows the cone can have slots")
            if not (1 <= self.slots <= MAX_SLOTS) or self.slot_width < 5e-4:
                raise ValueError(f"1 to {MAX_SLOTS} slots of at least 0.5 mm")
            if self.slot_radii and len(self.slot_radii) != self.slots:
                raise ValueError("one radius per slot")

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
        """z of the plug's base in the cone's coordinates (conformal: the highest point of its underside, where the
        top profile starts)."""
        if self.mount == "pole":
            return float(geom.z_pole_top)
        if self.mount == "conformal":
            return float(self.underside(geom)[:, 1].max())
        r = np.linspace(0.0, min(self.base_radius, geom.r_sur), 41)
        return float(max(geom.z_front(x) for x in r) + self.gap)

    def underside(self, geom, n: int = 61) -> np.ndarray:
        """Conformal mount: the underside [(r, z)] from the axis out to base_radius, `gap` over the cone at rest."""
        r = np.linspace(0.0, self.base_radius, n)
        return np.c_[r, [geom.z_front(x) + self.gap for x in r]]

    def slot_centres(self, geom) -> np.ndarray:
        """Center radii of the slots: given, or the centers of equal shares of the cone's area under the plug."""
        if not self.slots:
            return np.zeros(0)
        if self.slot_radii:
            return np.asarray(self.slot_radii, float)
        n = self.slots
        return self.base_radius * np.sqrt((np.arange(n) + 0.5) / n)

    def polygons(self, geom, n: int = 24) -> list:
        """The plug's half-section as closed polygons [[(r, z), ...], ...] counter-clockwise (several pieces when
        slots cut it into rings)."""
        if self.mount != "conformal" or not self.slots:
            return [self.polygon(geom, n)]
        import manifold3d as mf
        P = self.polygon(geom, n)
        lo = min(q[1] for q in P) - 0.01
        hi = max(q[1] for q in P) + 0.01
        w = self.slot_width
        edges = [e for rc in self.slot_centres(geom) for e in (rc - w / 2, rc + w / 2) if e > 0]
        P = snap_to_edges(P, edges)
        cs = mf.CrossSection([[(float(a), float(b)) for a, b in P]])
        for rc in self.slot_centres(geom):
            a, b = max(rc - w / 2, 0.0), rc + w / 2
            cs = cs - mf.CrossSection([[(a, lo), (b, lo), (b, hi), (a, hi)]])
        out = []
        for poly in cs.to_polygons():
            Q = [(float(x), float(y)) for x, y in poly]
            if sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(Q, Q[1:] + Q[:1])) < 0:
                Q = Q[::-1]
            out.append(Q)
        return [merge_tiny_steps(P) for P in out]

    def thinnest(self, geom) -> tuple:
        """Conformal mount: (thickness m, radius m, needed m) at the plug's thinnest place against what it needs
        there, between its underside and top (slots left out). It needs MIN_THICKNESS, less toward the rim, where it
        may end in a knife edge of at least MIN_EDGE_DEG."""
        rb = self.base_radius
        r = np.linspace(0.0, rb, 400)[:-1]
        if self.slots:
            w = self.slot_width
            keep = np.ones(len(r), bool)
            for rc in self.slot_centres(geom):
                keep &= np.abs(r - rc) > w / 2
            r = r[keep]
        if not len(r):
            return math.inf, 0.0, 0.0
        U = self.underside(geom, 241)
        z0 = float(U[:, 1].max())
        s = np.linspace(0.0, self.length, 400)
        rs = self.radius_at(s)                  # falls with s: interpolate s(r) on the rising order
        s_at = np.interp(r, rs[::-1], s[::-1])
        t = z0 + s_at - np.interp(r, U[:, 0], U[:, 1])
        need = np.minimum(MIN_THICKNESS, (rb - r) * math.tan(math.radians(MIN_EDGE_DEG)))
        i = int(np.argmin(t - need))
        return float(t[i]), float(r[i]), float(need[i])

    def top(self, geom) -> float:
        """The plug's highest z."""
        P = self.polygons(geom)
        if not any(len(q) for q in P):
            raise ValueError("the slots leave no plug: make them narrower or fewer")
        return max(q[1] for Q in P for q in Q)

    def contains(self, geom, r, z) -> np.ndarray:
        """True where (r, z) is inside the plug (any piece)."""
        from matplotlib.path import Path as MPath
        r, z = np.broadcast_arrays(np.asarray(r, float), np.asarray(z, float))
        pts = np.c_[r.ravel(), z.ravel()]
        inside = np.zeros(len(pts), bool)
        for P in self.polygons(geom, 48):
            inside |= MPath(np.asarray(P)).contains_points(pts)
        return inside.reshape(r.shape)

    def polygon(self, geom, n: int = 24):
        """The plug's half-section [(r, z), ...] (closed along the axis), counter-clockwise; a slotted conformal plug
        without its slots (see polygons)."""
        if self.mount == "conformal":
            U = self.underside(geom)
            z0 = float(U[:, 1].max())
            s = np.linspace(0.0, self.length, n)
            rr = self.radius_at(s)
            pts = [(float(a), float(b)) for a, b in U]
            if z0 - U[-1, 1] > 1e-9:
                pts.append((float(self.base_radius), z0))
            pts += [(float(ri), float(z0 + si)) for ri, si in zip(rr, s)][1:]
            if pts[-1][0] > 1e-9:
                pts.append((0.0, z0 + self.length))
            pts = [p for i, p in enumerate(pts) if i == 0 or np.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]) > 1e-9]
            a = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))
            return pts if a > 0 else pts[::-1]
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
        P = np.vstack([dense(np.array(Q), step) for Q in self.polygons(geom, n=48)])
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
                out.append("a pole-mounted plug needs a cone with an open center (no dust cap); this cone has a "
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
            if self.mount == "conformal" and self.slots:
                rc = self.slot_centres(geom)
                w = self.slot_width
                # every ring the slots leave (the centre piece and the rim ring too) at least 2 mm wide
                rings = np.diff(np.r_[0.0, np.sort(rc), self.base_radius]) - \
                    np.r_[w / 2, np.full(len(rc) - 1, w), w / 2]
                if np.any(rings < 0.002 - 1e-9):
                    out.append("the slots overlap, or run off the plug: keep them inside it, 2 mm apart at least")
            if self.mount == "conformal" and self.base_radius > geom.r_sur:
                out.append("a plug that follows the cone can't reach past the surround")
            if self.mount == "conformal":
                t, r_thin, need = self.thinnest(geom)
                if t < need:
                    out.append(f"the plug is only {max(t, 0.0) * 1000:.2f} mm thick {r_thin * 1000:.1f} mm from its "
                               "axis, too thin to build or to solve: make it taller (Length) or the gap smaller")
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
    """A starting bullet plug for this cone: on the pole through an open center, or in front of the dust cap."""
    a = math.sqrt(geom.Sd / math.pi)
    if geom.r_hole > 0:
        rb = geom.r_pole if geom.r_pole > 0 else 0.8 * geom.r_hole      # flush with the pole piece
        return PhasePlug(mount="pole", profile="ogive", base_radius=rb,
                         length=(geom.z_edge - geom.z_pole_top) + 0.5 * a, gap=0.0005)
    return PhasePlug(mount="front", profile="ogive", base_radius=max(geom.r_cap, 0.3 * a), length=0.6 * a,
                     gap=xmax + 0.002)


def smooth_runs(pts, corner_deg: float = 25.0) -> list[list]:
    """A closed polygon [(r, z)] split at its corners (turns sharper than corner_deg): the smooth runs between them,
    each from one corner to the next (the last one ends at the first point)."""
    P = [tuple(map(float, q)) for q in pts]
    if len(P) > 1 and math.hypot(P[0][0] - P[-1][0], P[0][1] - P[-1][1]) < 1e-12:
        P = P[:-1]
    n = len(P)
    cos_c = math.cos(math.radians(corner_deg))

    def turn(i):
        a, b, c = P[i - 1], P[i], P[(i + 1) % n]
        u, v = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
        nu, nv = math.hypot(*u), math.hypot(*v)
        if nu < 1e-12 or nv < 1e-12:
            return False
        if max(nu, nv) > 4.0 * min(nu, nv):
            return True           # a long straight piece meeting finely sampled curve: a spline through both overshoots
        return (u[0] * v[0] + u[1] * v[1]) / (nu * nv) < cos_c
    corners = [i for i in range(n) if turn(i)] or [0]
    runs = []
    for k, i in enumerate(corners):
        j = corners[(k + 1) % len(corners)]
        idx = list(range(i, j + 1)) if j > i else list(range(i, n)) + list(range(0, j + 1))
        runs.append([P[m] for m in idx])
    return runs


def snap_to_edges(P, edges, tol: float = 6e-4):
    """The outline P [(r, z)] with a vertex exactly where it crosses each r = edge (a slot's side) and none within
    `tol` of it in r: a slot cut just past a sample leaves a stub of a fraction of a mm (a sliver face netgen can't
    mesh). The dropped samples change the shape by less than the chord over 2*tol."""
    if not edges:
        return P
    out = []
    n = len(P)
    for i in range(n):
        a, b = P[i], P[(i + 1) % n]
        out.append(a)
        lo, hi = sorted((a[0], b[0]))
        cross = [e for e in edges if lo < e < hi]
        cross.sort(reverse=b[0] < a[0])
        for e in cross:                               # in order along the segment
            t = (e - a[0]) / (b[0] - a[0])
            out.append((float(e), float(a[1] + t * (b[1] - a[1]))))
    keep = []
    for q in out:
        on_edge = any(abs(q[0] - e) < 1e-12 for e in edges)
        near = any(abs(q[0] - e) < tol for e in edges)
        if on_edge or not near or q[0] < 1e-12:
            keep.append(q)
    return [q for i, q in enumerate(keep) if i == 0 or q != keep[i - 1]]


def merge_tiny_steps(out) -> list:
    """A closed (r, z) polygon without exact repeats and without isolated tiny steps."""
    out = [tuple(map(float, q)) for q in out]
    # drop exact repeats, then merge isolated tiny steps: where a slot meets a curved base the outline can take a
    # step of a few hundredths of a mm between normal-length segments, a face that narrow is one netgen can't mesh
    # (finely sampled outlines, all steps short, are left alone); points on the axis are kept
    pts2 = [out[0]]
    for q in out[1:]:
        if math.hypot(q[0] - pts2[-1][0], q[1] - pts2[-1][1]) > 1e-9:
            pts2.append(q)
    while len(pts2) > 3 and math.hypot(pts2[-1][0] - pts2[0][0], pts2[-1][1] - pts2[0][1]) <= 1e-9:
        pts2.pop()
    changed = True
    while changed and len(pts2) > 4:
        changed = False
        m = len(pts2)
        L = [math.hypot(pts2[(k + 1) % m][0] - pts2[k][0], pts2[(k + 1) % m][1] - pts2[k][1]) for k in range(m)]
        for k in range(m):
            if L[k] < MIN_STEP and L[k] < 0.3 * max(L[k - 1], L[(k + 1) % m]):
                drop = (k + 1) % m if abs(pts2[(k + 1) % m][0]) > 1e-12 else k
                if abs(pts2[drop][0]) < 1e-12:
                    continue                    # both on the axis: leave it
                del pts2[drop]
                changed = True
                break
    return pts2


def blunt_apexes(pts, max_deg: float = 35.0) -> list:
    """A closed (r, z) polygon with every sharp point on the axis (a needle tip, half-angle under max_deg) cut flat at
    its neighbour's height. netgen can't mesh such a needle (it crashes or gives up on the surface); the flat is a
    millimeter or so across, far below any wavelength the solvers resolve."""
    P = [tuple(map(float, q)) for q in pts]
    n = len(P)
    t = math.tan(math.radians(max_deg))
    out = list(P)
    for i, (r, z) in enumerate(P):
        if abs(r) > 1e-9:
            continue
        for j in ((i - 1) % n, (i + 1) % n):
            rj, zj = P[j]
            if rj > 1e-9 and rj < t * abs(zj - z):
                out[i] = (0.0, zj)               # the tip comes down to the neighbour: a small flat top
    return merge_tiny_steps(out)


MIN_STEP = 1.5e-4      # m: outline points closer than this are merged (far below any wavelength solved)


def smooth_outline(wp, occ, pts, corner_deg: float = 25.0):
    """Draw a closed (r, z) polygon on a WorkPlane as lines between its corners and one spline along each smooth run.
    A revolved polygon is a stack of narrow conical bands; where they are a fraction of a mm wide (a base that follows
    a dome, the lip of a waveguide) netgen's surface mesher gives up ("boundary mesh is overlapping")."""
    runs = smooth_runs(blunt_apexes(pts), corner_deg)
    pieces = []
    for run in runs:
        # a spline face of revolution that reaches the axis has a degenerate pole netgen can't mesh: the last
        # segment at the axis stays a straight (conical) piece
        head, tail = [], []
        if len(run) > 3 and abs(run[0][0]) < 1e-9:
            head, run = [run[:2]], run[1:]
        if len(run) > 3 and abs(run[-1][0]) < 1e-9:
            tail, run = [run[-2:]], run[:-1]
        pieces += head + [run] + tail
    wp.MoveTo(*pieces[0][0])
    for run in pieces:
        if len(run) <= 2:
            wp.LineTo(*run[-1], name="wall")
        else:
            wp.Spline([occ.gp_Pnt2d(*q) for q in run[1:]], name="wall")
    return wp


def revolved_volume(pts) -> float:
    """Volume (m^3) of a closed (r, z) polygon revolved round the z axis (Pappus)."""
    P = [tuple(map(float, q)) for q in pts]
    tot = 0.0
    for (x0, y0), (x1, y1) in zip(P, P[1:] + P[:1]):
        tot += (x0 + x1) * (x0 * y1 - x1 * y0)
    return abs(math.pi * tot / 3.0)


def revolve_outline(occ, pts):
    """A closed (r, z) polygon revolved into an OpenCASCADE solid (local y = axis). Smooth runs become splines
    (smooth_outline); if a spline strays from the polygon (the solid's volume off by more than 1 %), the polygon itself
    is used, with its needle tips blunted."""
    want = revolved_volume(blunt_apexes(pts))

    def rev(draw):
        wp = occ.WorkPlane()
        draw(wp)
        s = wp.Face().Revolve(occ.Axis(occ.Pnt(0, 0, 0), occ.Dir(0, 1, 0)), 360)
        return s.Reversed() if s.mass < 0 else s

    try:
        s = rev(lambda wp: smooth_outline(wp, occ, pts))
        if want <= 0 or abs(s.mass - want) <= 0.01 * want:
            return s
    except Exception:  # noqa: BLE001 - fall back to the polygon
        pass

    def poly(wp):
        P = blunt_apexes(pts)
        wp.MoveTo(*P[0])
        for q in P[1:]:
            wp.LineTo(*q, name="wall")
        wp.Close(name="wall")
    return rev(poly)


def occ_solid(plug: PhasePlug, geom, front_center, axis):
    """The plug as an OpenCASCADE solid at the placement (faces 'wall')."""
    import netgen.occ as occ

    from .cone import _place
    solids = []
    for pts in plug.polygons(geom):
        solids.append(revolve_outline(occ, pts))
    s = solids[0] if len(solids) == 1 else occ.Glue(solids)
    for f in s.faces:
        f.name = "wall"
    return _place(s, occ, np.asarray(front_center, float), np.asarray(axis, float))


def _base_z(plug: PhasePlug, geom) -> float:
    """The plug's lowest z (its base) in the driver's frame."""
    return min(q[1] for P in plug.polygons(geom) for q in P)


def manifold_body(plug: PhasePlug, geom, front_center, axis, segments: int = 120):
    """The plug as a manifold3d solid at the placement (all its rings when slots cut it)."""
    from .cone import manifold_revolve
    body = None
    for P in plug.polygons(geom):
        part = manifold_revolve(P, front_center, axis, segments)
        body = part if body is None else body + part
    return body


def write_stl(plug: PhasePlug, geom, path, units_scale: float = 1000.0):
    """The plug as a binary STL in millimeters (base at z = 0, axis +Z), for a 3D printer or a lathe drawing."""
    import struct
    mesh = manifold_body(plug, geom, (0.0, 0.0, -_base_z(plug, geom)), (0.0, 0.0, 1.0), 240).to_mesh()
    V = np.asarray(mesh.vert_properties)[:, :3] * units_scale
    F = np.asarray(mesh.tri_verts, np.int64)
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    nrm = np.cross(b - a, c - a)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-30)
    with open(path, "wb") as fh:
        fh.write(b"SimCaste phase plug (mm)".ljust(80, b" "))
        fh.write(struct.pack("<I", len(F)))
        rec = np.zeros(len(F), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
        rec["n"], rec["v"] = nrm, np.stack([a, b, c], 1)
        fh.write(rec.tobytes())
    return str(path)


def write_step(plug: PhasePlug, geom, path):
    """The plug as a STEP solid in millimeters (base at z = 0, axis +Z), for CAD."""
    import netgen.occ as occ
    s = occ_solid(plug, geom, (0.0, 0.0, -_base_z(plug, geom)), (0.0, 0.0, 1.0))
    s = s.Scale(occ.Pnt(0, 0, 0), 1000.0)
    s.WriteStep(str(path))
    return str(path)


# -------------------------------------------------------------------- design read-outs
C_AIR = 343.0


def _front_air(geom, plug, cells: int = 160, z_top: float | None = None):
    """The air in front of the cone at rest, in the (r, z) section up to the mouth plane (the highest point of the
    front profile), on a square grid. Returns (r, z, air mask [nz, nr], h, z_front(r))."""
    pts = np.array([q for _n, seg in geom.segments(n_cone=61, n_roll=31, n_cap=31) for q in seg])
    h = geom.r_sur / cells
    r = (np.arange(int(np.ceil(geom.r_sur / h))) + 0.5) * h
    zf = np.interp(r, pts[:, 0], pts[:, 1])
    z_lo, z_m = float(pts[:, 1].min()), float(pts[:, 1].max())
    if plug is not None and plug.mount == "conformal":     # its top stands out: the mouth plane is over it
        z_m = max(z_m, plug.top(geom) + h)
    if z_top is not None:
        z_m = max(z_m, z_top)
    nz = max(2, int(np.ceil((z_m - z_lo) / h)))
    z = z_m - (np.arange(nz)[::-1] + 0.5) * (z_m - z_lo) / nz
    R, Z = np.meshgrid(r, z)
    air = Z > zf[None, :]
    if plug is not None:
        if plug.mount == "conformal":
            air &= ~plug.contains(geom, R, Z)
        else:
            s = Z - plug.base_z(geom)
            air &= ~((s >= 0) & (s <= plug.length) & (R <= plug.radius_at(s)))
    return r, z, air, h, zf


def _path_spread(geom, plug, z_top: float | None = None) -> float:
    """Spread (max - min, m) of the shortest air paths from the moving surface to the mouth plane, around the plug:
    a 16-neighbor Dijkstra on the section grid (paths in the meridional plane; < 1 % from the exact length)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    r, z, air, h, zf = _front_air(geom, plug, z_top=z_top)
    nz, nr = air.shape
    idx = -np.ones(air.shape, int)
    idx[air] = np.arange(int(air.sum()))
    rows, cols, wts = [], [], []
    moves = [(0, 1, ()), (1, 0, ()), (1, 1, ((0, 1), (1, 0))), (1, -1, ((0, -1), (1, 0))),
             (1, 2, ((0, 1), (1, 1))), (2, 1, ((1, 0), (1, 1))), (1, -2, ((0, -1), (1, -1))),
             (2, -1, ((1, 0), (1, -1)))]
    for di, dj, via in moves:
        i0, i1 = 0, nz - di
        j0, j1 = max(0, -dj), nr - max(0, dj)
        ok = air[i0:i1, j0:j1] & air[i0 + di:i1 + di, j0 + dj:j1 + dj]
        for vi, vj in via:
            ok &= air[i0 + vi:i1 + vi, j0 + vj:j1 + vj]
        a = idx[i0:i1, j0:j1][ok]
        b = idx[i0 + di:i1 + di, j0 + dj:j1 + dj][ok]
        rows.append(a); cols.append(b); wts.append(np.full(a.size, h * math.hypot(di, dj)))
    n = int(air.sum())
    G = coo_matrix((np.concatenate(wts), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n)).tocsr()
    top = idx[-1][idx[-1] >= 0]
    d = dijkstra(G, directed=False, indices=top, min_only=True)
    # the lowest air cell of every column over the moving surface
    w = geom.taper(r)
    vals = []
    for j in range(nr):
        if w[j] < 0.05:
            continue
        col = np.nonzero(air[:, j])[0]
        if not col.size:
            continue
        k = idx[col[0], j]
        if np.isfinite(d[k]):
            vals.append(d[k] + (z[col[0]] - zf[j]))
    return float(max(vals) - min(vals)) if vals else 0.0


def _air_volume(geom, plug, z_top: float | None = None) -> float:
    r, z, air, h, _zf = _front_air(geom, plug, z_top=z_top)
    dz = z[1] - z[0] if len(z) > 1 else h
    return float((air * (2 * math.pi * r)[None, :]).sum() * h * dz)


def readouts(geom, plug) -> dict:
    """Design numbers for a plug on this cone, against the bare cone:
    - volume_bare / volume: air in front of the cone at rest up to the mouth plane (m^3);
    - path_bare / path: spread of the shortest paths from the moving surface to the mouth plane (m), and f_path_* =
      c / (2 spread), around where those path differences start to cancel;
    - chamber (front mount): the air under the plug's base over the cone: volume, exit ring area, compression
      (moving area covered / exit area), low-pass corner c S / (2 pi V) and the first radial mode 2.405 c / (2 pi rb)
      (pressure release at the rim); None for a pole mount."""
    # a plug that stands out past the cone's rim moves the mouth plane: the bare cone is measured to the same plane
    zt = plug.top(geom) + geom.r_sur / 160 if plug.mount == "conformal" else None
    out = {"volume_bare": _air_volume(geom, None, zt), "volume": _air_volume(geom, plug),
           "path_bare": _path_spread(geom, None, zt), "path": _path_spread(geom, plug), "chamber": None}
    for k in ("bare", ""):
        p = out["path_" + k if k else "path"]
        out["f_path_" + k if k else "f_path"] = C_AIR / (2 * p) if p > 1e-6 else float("inf")
    if plug.mount == "conformal":
        rb = min(plug.base_radius, geom.r_sur)
        rr = np.linspace(0.0, rb, 401)
        inside = np.ones_like(rr, bool)
        for rc in plug.slot_centres(geom):
            inside &= np.abs(rr - rc) >= plug.slot_width / 2
        V = float(np.trapezoid(2 * math.pi * rr * plug.gap * inside, rr))
        S = float(sum(math.pi * ((rc + plug.slot_width / 2) ** 2 - max(rc - plug.slot_width / 2, 0) ** 2)
                      for rc in plug.slot_centres(geom)) + 2 * math.pi * rb * plug.gap)
        covered = float(np.trapezoid(2 * math.pi * rr * geom.taper(rr), rr))
        # the layer's first resonance: the stretch from the axis to the first exit is closed at the axis (a quarter
        # wave), the others are open at both ends (half waves)
        w2 = plug.slot_width / 2
        edges = [0.0] + [e for rc in sorted(plug.slot_centres(geom)) for e in (max(rc - w2, 0.0), rc + w2)] + [rb]
        stretches = [(edges[2 * i + 1] - edges[2 * i], i == 0) for i in range(len(edges) // 2)]
        f_mode = min((C_AIR / ((4 if first else 2) * L) for L, first in stretches if L > 1e-6), default=float("inf"))
        out["chamber"] = {
            "volume": V, "exit_area": S, "covered": covered,
            "compression": covered / S if S > 0 else float("inf"),
            "f_lowpass": C_AIR * S / (2 * math.pi * V) if V > 0 else float("inf"),
            "f_mode": f_mode,
        }
    elif plug.mount == "front":
        rb = min(plug.base_radius, geom.r_sur)
        z0 = plug.base_z(geom)
        rr = np.linspace(0.0, rb, 201)
        zf = np.array([geom.z_front(x) for x in rr])
        hgt = np.clip(z0 - zf, 0.0, None)
        V = float(np.trapezoid(2 * math.pi * rr * hgt, rr))
        S = float(2 * math.pi * rb * hgt[-1])
        covered = float(np.trapezoid(2 * math.pi * rr * geom.taper(rr), rr))
        out["chamber"] = {
            "volume": V, "exit_area": S, "covered": covered,
            "compression": covered / S if S > 0 else float("inf"),
            "f_lowpass": C_AIR * S / (2 * math.pi * V) if V > 0 else float("inf"),
            "f_mode": 2.405 * C_AIR / (2 * math.pi * rb),
        }
    return out


# -------------------------------------------------------------------- templates and equal-path optimisation
TEMPLATES = {
    "bullet": "Bullet (on the pole, or over the dust cap)",
    "cap": "Dome over the dust cap",
    "conformal": "Follows the cone (thin air layer, exit at the rim)",
    "rings": "Ring slots (compression plug for a cone)",
}


# Named phase plug types, by the driver they go on: (key, name, what it is). Cone drivers (woofers / mid-woofers)
# take the four cone families; a dome tweeter a plug held in front of the dome or a conformal ring-slot plug over it.
# A compression driver's plug is inside it (geometry/cd_design.py: CD_PLUG_TYPES).
PLUG_TYPES = {
    "woofer": [
        ("bullet", "Bullet plug on the pole piece",
         "The classic mid-woofer plug: a fixed bullet through the open center of the cone, in place of the dust "
         "cap. Removes the cavity of the cap and smooths the top of the response."),
        ("cap", "Dust-cap plug",
         "A rounded plug held just in front of the dust cap: fills the dip the cap's cavity makes at the top of "
         "the band without changing the cone."),
        ("conformal", "Conformal plug",
         "A plug whose underside follows the cone at a small gap, so the cone drives a thin layer of air that "
         "leaves at the rim: the start of a cone compression plug."),
        ("rings", "Ring-slot compression plug",
         "A conformal plug with annular slots, so every part of the cone reaches an exit after the same short "
         "path: the plug used in cone mid horns."),
    ],
    "tweeter": [
        ("dome_center", "Center plug in front of the dome",
         "A small bullet held in front of the dome's center (from the faceplate): it blocks the center's late "
         "path and widens the top octave."),
        ("dome_ring", "Ring-slot plug over the dome",
         "A conformal plug over the dome with a ring slot: a short horn throat for the dome, as on horn-loaded "
         "dome tweeters."),
    ],
}


def plug_types(kind: str) -> list:
    """[(key, name, what)] for a driver kind ('woofer', 'tweeter'); [] when none apply."""
    return PLUG_TYPES.get(kind, [])


def plug_type_of(plug: "PhasePlug", kind: str) -> str | None:
    """Best guess of which named type a plug is (for showing it)."""
    if kind == "tweeter":
        return "dome_ring" if plug.mount == "conformal" else "dome_center"
    if plug.mount == "pole":
        return "bullet"
    if plug.mount == "front":
        return "cap"
    return "rings" if plug.slots else "conformal"


def template(kind: str, geom, xmax: float = 0.0, compression: float = 2.0) -> PhasePlug:
    """A starting plug of one family for this cone (Xmax: the driver's one-way excursion, m)."""
    a = math.sqrt(geom.Sd / math.pi)
    gap = xmax + 0.0015
    if kind == "bullet":
        return bullet_for(geom, xmax)
    if kind == "dome_center":         # held in front of the dome's top
        rb = 0.45 * a
        return PhasePlug(mount="front", profile="ogive", base_radius=rb, length=1.2 * rb, gap=xmax + 0.001)
    if kind == "dome_ring":
        kind = "rings"
    if kind == "cap":
        rb = max(1.15 * geom.r_cap, 0.3 * a)
        return PhasePlug(mount="front", profile="ellipse", base_radius=rb, length=0.6 * rb, gap=xmax + 0.002)
    rb = 0.95 * geom.r_cone
    p = PhasePlug(mount="conformal", profile="ellipse", base_radius=rb, length=0.25 * rb, gap=gap)
    if kind == "conformal":
        return p
    if kind != "rings":
        raise ValueError(f"unknown plug template {kind!r}")
    n = 1 if a < 0.025 else (2 if a < 0.09 else 3)     # a dome tweeter: one ring
    p.slots = n
    # slot width for the compression asked: exits = slots + the rim ring of the layer
    rr = np.linspace(0.0, rb, 401)
    covered = float(np.trapezoid(2 * math.pi * rr * geom.taper(rr), rr))
    rc = p.slot_centres(geom)
    S_slots = max(covered / compression - 2 * math.pi * rb * gap, 1e-6)
    w = S_slots / (2 * math.pi * float(rc.sum()))
    spacing = float(np.min(np.diff(np.r_[0.0, rc, rb]))) if n else rb
    p.slot_width = float(np.clip(w, 0.002, max(0.002, 0.8 * spacing)))
    return p


def solid_volume(geom, plug: PhasePlug) -> float:
    """The plug's own volume (m^3), Pappus over its pieces."""
    v = 0.0
    for P in plug.polygons(geom, 48):
        x, y = np.asarray(P, float).T
        cr = x * np.roll(y, -1) - np.roll(x, -1) * y
        v += abs(math.pi / 3 * float(np.sum(cr * (x + np.roll(x, -1)))))
    return v


def equalise(geom, plug: PhasePlug, xmax: float = 0.0, iters: int = 150, progress=None,
             keep_volume: float = 0.8) -> tuple:
    """Reshape the plug so the shortest paths from the moving surface to the mouth plane are as equal as possible
    (smallest spread): a bullet / front plug by its length and base radius, a plug that follows the cone by its slot
    positions and height. Plugs that would not fit the cone, or that keep less than keep_volume of the plug's own
    volume (a plug in front of a cone only lengthens paths: without this it would shrink away), are not accepted.
    Returns (plug, spread before, after)."""
    from dataclasses import replace

    from scipy.optimize import minimize
    start = replace(plug)
    if plug.mount == "conformal" and plug.slots:
        x0 = np.r_[plug.slot_centres(geom) / plug.base_radius, plug.length / plug.base_radius]

        def make(x):
            rc = np.sort(np.clip(x[:-1], 0.0, 1.0)) * plug.base_radius
            return replace(plug, slot_radii=tuple(float(v) for v in rc),
                           length=float(np.clip(x[-1], 0.05, 1.5)) * plug.base_radius)
        step = 0.08
    else:
        x0 = np.array([1.0, 1.0])

        def make(x):
            return replace(plug, length=float(start.length * np.clip(x[0], 0.2, 3.0)),
                           base_radius=float(start.base_radius * np.clip(x[1], 0.3, 2.0)))
        step = 0.15
    count = [0]
    v0 = solid_volume(geom, plug)

    def cost(x):
        q = make(x)
        count[0] += 1
        if progress:
            progress(min(count[0] / iters, 1.0))
        try:
            q.check_values()
            bad = len(q.fit(geom, xmax)) + (solid_volume(geom, q) < keep_volume * v0)
            return _path_spread(geom, q) + 0.05 * bad
        except ValueError:
            return 1.0
    before = _path_spread(geom, plug)
    simplex = np.vstack([x0] + [x0 + step * np.eye(len(x0))[i] for i in range(len(x0))])
    res = minimize(cost, x0, method="Nelder-Mead",
                   options={"maxfev": iters, "initial_simplex": simplex, "xatol": 1e-3, "fatol": 1e-5})
    best = make(res.x)
    if best.fit(geom, xmax) or solid_volume(geom, best) < keep_volume * v0 or _path_spread(geom, best) >= before:
        return plug, before, before
    return best, before, _path_spread(geom, best)
