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
nearest to it (zone edges halfway between neighboring slots, the last one at the rim) and gets the matching share
q_i of the entrance area (and of the flow): w_i = q_i radius^2 / (2 kappa r_i). The exits share the throat the same
way: each sits at the center of an annulus of the throat with area share q_i.

Slot radii, Smith (1953): a flat diaphragm moving as a piston is orthogonal to every radial pressure mode of the
chamber, J0(g_m r / a) with J1(g_m) = 0 (g = 3.832, 7.016, 10.17...), so the modes are excited only by the slots
drawing air out. With slot flows q_i at radii x_i a, sum_i q_i J0(g_m x_i) = 0 for m = 1..N leaves the first N
modes unexcited. One slot: x = 2.405 / 3.832 = 0.628.

A dome (dome_height > 0, convex toward the plug): a spherical cap; the plug's underside is the concentric sphere
a depth d further out, the chamber's rim closes along the normal. Its radial modes are the thin spherical layer's
(P_nu(cos t), cap_modes), and a dome moving along its axis is no longer orthogonal to them (its normal velocity is
cos t), so Smith's condition gets a right-hand side (smith_radii_dome). Slot positions stay the projected radius
of the diaphragm point under the slot.

The ideal lumped response (Berggren et al. 2024, eq. 2.4; rigid piston, uniform chamber pressure, matched exit):
|p / u| = rho c / sqrt((k d)^2 + 1 / kappa^2), flat at rho c kappa up to the knee f = c / (2 pi d kappa) where the
chamber's compliance takes over.
"""
from __future__ import annotations

import functools
import math
from dataclasses import asdict, dataclass

import numpy as np

from ..constants import C0, RHO0

MODE_ZEROS = (3.831706, 7.015587, 10.173468, 13.323692, 16.470630)       # J1 zeros: the chamber's radial modes
_MM = ("radius", "depth", "plug_length", "throat_radius", "tube_length", "dome_height")
DOME_MAX = 0.6                 # the highest dome, as a fraction of its radius


@dataclass
class CDDesign:
    radius: float = 0.022          # diaphragm radius (m)
    depth: float = 0.0005          # compression chamber depth (m), normal to the diaphragm
    ratio: float = 10.0            # compression ratio: diaphragm area / slot entrance area
    slots: int = 2                 # annular slots; 0 = a central exit (one round channel)
    slot_radii: tuple = ()         # entrance radii as fractions of radius; empty = Smith's positions
    plug_length: float = 0.012     # from the chamber's top on the axis to the exit plane (m)
    throat_radius: float = 0.0127  # exit / throat radius (m)
    tube_length: float = 0.02      # the exit bore, from the exit plane to the throat (m)
    dome_height: float = 0.0       # the dome's rise at the centre, convex toward the plug (m); 0 = flat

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
        """The diaphragm's projected area (what moves air along the axis)."""
        return math.pi * self.radius ** 2

    def sphere(self):
        """(Rc, zc, theta0): the dome's radius of curvature, its center on the axis, its half angle; None if flat."""
        h, a = self.dome_height, self.radius
        if h <= 0:
            return None
        Rc = (a * a + h * h) / (2 * h)
        return Rc, h - Rc, math.asin(min(1.0, a / Rc))

    def volume(self) -> float:
        """The chamber's air volume (a constant gap: a slab, or a shell between concentric spheres)."""
        sph = self.sphere()
        if sph is None:
            return self.area * self.depth
        Rc, _zc, t0 = sph
        return 2 * math.pi / 3 * ((Rc + self.depth) ** 3 - Rc ** 3) * (1 - math.cos(t0))

    def effective_depth(self) -> float:
        """Chamber volume over the projected area: the depth of a flat chamber with the same compliance."""
        return self.volume() / self.area

    def entrance_area(self) -> float:
        return self.area / self.ratio

    def smith(self) -> tuple:
        """Smith's slot positions for this diaphragm (projected radius fractions)."""
        sph = self.sphere()
        if sph is None:
            return smith_radii(self.slots)
        return smith_radii_dome(self.slots, sph[2])

    def radii(self) -> np.ndarray:
        """Slot positions (m): the projected radius of the diaphragm point under each slot's center."""
        x = self.slot_radii or self.smith()
        return np.asarray(x, float) * self.radius

    def shares(self) -> np.ndarray:
        """Each slot's share of the entrance area and flow: the diaphragm zone nearest to it."""
        return zone_shares(self.radii() / self.radius)

    def areas(self) -> np.ndarray:
        """Each slot's entrance (and exit) area (m^2)."""
        return self.shares() * self.entrance_area()

    def _theta(self, r) -> np.ndarray:
        """Polar angle on the dome's sphere of the points with projected radius r."""
        t0 = self.sphere()[2]
        return np.arcsin(np.clip(np.asarray(r, float) / self.radius, 0, 1) * math.sin(t0))

    def widths(self) -> np.ndarray:
        """Slot entrance widths (m), along the plug's surface."""
        sph = self.sphere()
        if sph is None:
            return self.areas() / (2 * math.pi * self.radii())
        lo, hi = np.array(self._entrances()).T
        return (hi - lo) * (sph[0] + self.depth)

    def exits(self) -> tuple[np.ndarray, np.ndarray]:
        """(center radii, widths) of the slots at the exit plane (the same area as the entrances: no flare)."""
        q = self.shares()
        edges = np.concatenate([[0.0], np.cumsum(q)])
        rho = self.throat_radius * np.sqrt(0.5 * (edges[:-1] + edges[1:]))
        return rho, self.areas() / (2 * math.pi * rho)

    def central_radius(self) -> float:
        """Entrance radius of a central exit (slots = 0), measured from the axis."""
        if self.sphere() is None:
            return math.sqrt(self.entrance_area() / math.pi)
        u = self._entrances()[0][1]
        return float(self._plug_point(u)[0])

    def knee(self) -> float:
        """Frequency (Hz) where the chamber's compliance takes over (ideal model): c / (2 pi d_eff kappa)."""
        return C0 / (2 * math.pi * self.effective_depth() * self.ratio)

    def mode_frequency(self, m: int = 1) -> float:
        """The chamber's m-th radial mode (rigid edge): g_m c / (2 pi a) flat; the thin spherical layer's on a
        dome."""
        sph = self.sphere()
        if sph is None:
            return MODE_ZEROS[m - 1] * C0 / (2 * math.pi * self.radius)
        kR = cap_modes(sph[2], len(MODE_ZEROS))[0][m - 1]
        return kR / (sph[0] + self.depth / 2) * C0 / (2 * math.pi)

    # ------------------------------------------------------------------ the r-z profile
    def _plug_point(self, u) -> tuple:
        """A point of the plug's underside: u = the radius (flat) or the polar angle on the plug's sphere (dome)."""
        sph = self.sphere()
        if sph is None:
            return (float(u), self.depth)
        Rc, zc, _t0 = sph
        R = Rc + self.depth
        return (R * math.sin(u), zc + R * math.cos(u))

    def _u_rim(self) -> float:
        sph = self.sphere()
        return self.radius if sph is None else sph[2]

    def _entrances(self) -> list:
        """[(u_lo, u_hi)] of the slot entrances (or the central exit) on the plug's underside, ascending."""
        A, sph = self.areas() if self.slots else None, self.sphere()
        if self.slots == 0:
            At = self.entrance_area()
            if sph is None:
                return [(0.0, math.sqrt(At / math.pi))]
            R = sph[0] + self.depth                               # a spherical cap of area At
            return [(0.0, math.acos(max(-1.0, 1 - At / (2 * math.pi * R * R))))]
        r = self.radii()
        if sph is None:
            w = A / (2 * math.pi * r)
            return [(float(ri - wi / 2), float(ri + wi / 2)) for ri, wi in zip(r, w)]
        R = sph[0] + self.depth
        th = self._theta(r)
        # a band on the sphere between th -+ delta: 2 pi R^2 (cos(th - delta) - cos(th + delta)) = A
        s = A / (4 * math.pi * R * R * np.sin(th))
        if np.any(s >= 1):
            raise ValueError("a slot is wider than the dome allows: fewer slots or a lower ratio")
        dl = np.arcsin(s)
        return [(float(t - e), float(t + e)) for t, e in zip(th, dl)]

    def _run(self, u0: float, u1: float) -> list:
        """Plug points from u0 (excluded) to u1 (included); arcs on a dome as chords of at most 2.5 degrees,
        always generated in ascending order so that neighboring faces share exactly the same points."""
        lo, hi = min(u0, u1), max(u0, u1)
        if self.sphere() is None or hi - lo <= 0:
            pts = [self._plug_point(lo), self._plug_point(hi)]
        else:
            n = max(1, math.ceil((hi - lo) / math.radians(2.5)))
            pts = [self._plug_point(lo + (hi - lo) * k / n) for k in range(n + 1)]
        if u1 < u0:
            pts = pts[::-1]
        return pts[1:]

    def diaphragm(self) -> list:
        """The diaphragm's r-z profile from the axis to the rim."""
        sph = self.sphere()
        if sph is None:
            return [(0.0, 0.0), (self.radius, 0.0)]
        Rc, zc, t0 = sph
        n = max(2, math.ceil(t0 / math.radians(2.5)))
        return [(Rc * math.sin(t), zc + Rc * math.cos(t)) for t in np.linspace(0, t0, n + 1)]

    def layout(self) -> dict:
        """The r-z profile, shared by the 2D model and the drawing:
        'diaphragm' [(r, z)] axis -> rim; 'chamber' [((r, z), edge name)] (the face walk: the first point's name
        is the closing edge's); 'channels' [[((r, z), name)]] one walk per slot (or the central channel); 'plug'
        [(r, z)] the plug's underside from the rim to the axis; 'z_top' (the plug's underside on the axis), 'z2'
        (the exit plane), 'z3' (the end of the bore), 'exits' [(lo, hi)] at the exit plane."""
        rt = self.throat_radius
        ent = self._entrances()
        z_top = self._plug_point(0.0)[1]
        z2 = z_top + self.plug_length
        z3 = z2 + self.tube_length
        dia = self.diaphragm()
        rim = self._u_rim()
        ch = [(dia[0], "axis")] + [(p, "cone_front_0") for p in dia[1:]] + [(self._plug_point(rim), "plug")]
        cur = rim
        for lo, hi in sorted(ent, reverse=True):
            ch += [(p, "plug") for p in self._run(cur, hi)] if hi < cur else []
            ch += [(p, "interface") for p in self._run(hi, lo)]
            cur = lo
        if cur > 0:
            ch += [(p, "plug") for p in self._run(cur, 0.0)]
        plug = [p for p, _nm in ch[len(dia):]]
        chans, exits = [], []
        if self.slots == 0:
            lo, hi = ent[0]
            e = [self._plug_point(0.0)] + self._run(0.0, hi)
            chans.append([(e[0], "axis")] + [(p, "interface") for p in e[1:]] + [((rt, z2), "plug"),
                                                                                   ((0.0, z2), "interface")])
            exits.append((0.0, rt))
        else:
            rho, we = self.exits()
            for (lo, hi), pr, wr in zip(ent, rho, we):
                e = [self._plug_point(lo)] + self._run(lo, hi)
                chans.append([(e[0], "slot")] + [(p, "interface") for p in e[1:]] +
                             [((pr + wr / 2, z2), "slot"), ((pr - wr / 2, z2), "interface")])
                exits.append((pr - wr / 2, pr + wr / 2))
        return {"diaphragm": dia, "chamber": ch, "channels": chans, "plug": plug, "z_top": z_top, "z2": z2,
                "z3": z3, "exits": exits}

    def check(self):
        if min(self.radius, self.depth, self.plug_length, self.throat_radius, self.tube_length) <= 0:
            raise ValueError("every size must be positive")
        if self.tube_length < self.throat_radius * 0.999:
            raise ValueError("the exit bore must be at least as long as the throat radius")
        if self.ratio < 1:
            raise ValueError("the compression ratio must be at least 1")
        if not 0 <= self.slots <= len(MODE_ZEROS):
            raise ValueError(f"0 to {len(MODE_ZEROS)} slots")
        if not 0 <= self.dome_height <= DOME_MAX * self.radius * (1 + 1e-9) + 1e-12:   # (exactly 0.6 x is fine)
            raise ValueError(f"the dome's height must be 0 (flat) to {DOME_MAX:.1f} x its radius")
        if self.slot_radii and len(self.slot_radii) != self.slots:
            raise ValueError("give one radius per slot (or none for Smith's positions)")
        if self.entrance_area() > math.pi * self.throat_radius ** 2 * 1.0001:
            raise ValueError("the slots' area is larger than the throat's: lower the ratio or widen the throat")
        ent = self._entrances()
        if self.slots == 0:
            if ent[0][1] >= self._u_rim():
                raise ValueError("the central exit is as wide as the diaphragm")
            return
        r = self.radii()
        lo, hi = np.array(ent).T
        if lo[0] <= 0 or hi[-1] >= self._u_rim() or np.any(np.diff(r) <= 0) or np.any(lo[1:] <= hi[:-1]):
            raise ValueError("the slots overlap or leave the chamber: fewer slots or a lower ratio")
        rho, we = self.exits()
        if np.any(rho - we / 2 <= 0) or np.any((rho + we / 2)[:-1] >= (rho - we / 2)[1:]) or \
                rho[-1] + we[-1] / 2 >= self.throat_radius:
            raise ValueError("the slot exits don't fit in the throat")
        lay = self.layout()
        walls = []
        for c in lay["channels"]:
            pts = [p for p, _ in c]
            walls.append(((pts[0], pts[-1]), (pts[-3], pts[-2])))      # (inner wall, outer wall)
        for (_i0, o0), (i1, _o1) in zip(walls[:-1], walls[1:]):
            if _segments_cross(o0, i1):
                raise ValueError("two slots cross inside the plug: a longer plug or fewer slots")
        sph = self.sphere()
        if sph is not None:                                            # walls must stay inside the plug
            Rc, zc, _t0 = sph
            R = Rc + self.depth
            for wall in (w for pair in walls for w in pair):
                (r0, z0), (r1, z1) = wall
                for t in np.linspace(0.02, 1, 25):
                    r, z = r0 + t * (r1 - r0), z0 + t * (z1 - z0)
                    if r < R and z < zc + math.sqrt(R * R - r * r) - 1e-9:
                        raise ValueError("a slot runs back into the chamber: a longer plug")

    # ------------------------------------------------------------------ the 2D model
    def axi_design(self, losses: bool = True, tube_length: float | None = None, absorber_z: float = 1.0):
        """The axisymmetric model (fem.axisym.AxiDesign): chamber, slots and tube glued, the diaphragm as source 0
        (moving along the axis), the chamber and slots as narrow regions (with losses), the tube with wall
        losses."""
        import netgen.occ as occ
        from ..fem import axisym
        self.check()
        if tube_length is not None and tube_length != self.tube_length:
            from dataclasses import replace
            return replace(self, tube_length=tube_length).axi_design(losses, absorber_z=absorber_z)
        lay = self.layout()
        d, rt, z2, z3 = self.depth, self.throat_radius, lay["z2"], lay["z3"]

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
            faces.append(face(lay["channels"][0], "channel"))
        else:
            rho, we = self.exits()
            for i, (c, wi, wei) in enumerate(zip(lay["channels"], self.widths(), we)):
                faces.append(face(c, f"slot{i}"))
                narrow[f"slot{i}"] = float(min(wi, wei))
        faces.append(face(lay["chamber"], "chamber"))
        narrow["chamber"] = float(d)
        # the tube: its floor is the plug's top (interfaces over the exits), walls, the absorber
        tb = [((0, z2), "axis")]
        cur = 0.0
        for lo, hi in lay["exits"]:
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


def _segments_cross(a, b) -> bool:
    """Do segments a = (p, q) and b cross (proper intersection)?"""
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    (p1, p2), (q1, q2) = a, b
    return (orient(p1, p2, q1) * orient(p1, p2, q2) < 0) and (orient(q1, q2, p1) * orient(q1, q2, p2) < 0)


@functools.lru_cache(maxsize=64)
def cap_modes(theta0: float, n: int, nodes: int = 600):
    """Radial modes of a thin layer on a spherical cap of half angle theta0 (rigid rim): the Laplace-Beltrami
    problem (1/sin t) (sin t psi')' + (kR)^2 psi = 0, psi'(theta0) = 0 (exact: psi = P_nu(cos t),
    (kR)^2 = nu (nu + 1)), by linear finite elements in t. theta0 -> 0 gives the flat disc (J0, kR theta0 -> g_m).
    Returns (kR (n,), t (nodes,), psi (nodes, n) with psi(0) = 1)."""
    from scipy.linalg import eigh
    t = np.linspace(0.0, theta0, nodes)
    h = np.diff(t)
    sm = np.sin(0.5 * (t[1:] + t[:-1]))
    K = np.zeros((nodes, nodes))
    M = np.zeros((nodes, nodes))
    for e in range(nodes - 1):
        i = slice(e, e + 2)
        K[i, i] += sm[e] / h[e] * np.array([[1.0, -1.0], [-1.0, 1.0]])
        M[i, i] += sm[e] * h[e] / 6 * np.array([[2.0, 1.0], [1.0, 2.0]])
    lam, vec = eigh(K, M, subset_by_index=[1, n])
    psi = vec / vec[0]
    return np.sqrt(lam), t, psi


@functools.lru_cache(maxsize=64)
def smith_radii_dome(n: int, theta0: float) -> tuple:
    """Smith's slot positions (projected radius fractions) for a dome of half angle theta0 moving along its axis.
    Its normal velocity (cos t) is not orthogonal to the layer's modes, so the slots must drain exactly what the
    dome puts into each: sum_i q_i psi_m(t_i) = int cos t psi_m dA / int cos t dA, m = 1..n, with q_i the projected
    zone shares (each zone's flow)."""
    if n <= 0:
        return ()
    from scipy.interpolate import CubicSpline
    from scipy.optimize import fsolve
    kR, t, psi = cap_modes(float(theta0), max(n, 1))
    w = np.cos(t) * np.sin(t)
    tr = lambda y: float(np.sum(0.5 * (y[1:] + y[:-1]) * np.diff(t)))       # noqa: E731
    b = np.array([tr(w * psi[:, m]) for m in range(n)]) / tr(w)
    spl = [CubicSpline(t, psi[:, m]) for m in range(n)]
    s0 = math.sin(theta0)

    def eqs(x):
        x = np.sort(np.clip(x, 1e-3, 0.999))
        q = zone_shares(x)
        ti = np.arcsin(x * s0)
        return [float(np.sum(q * spl[m](ti)) - b[m]) for m in range(n)]
    x, _info, ok, _msg = fsolve(eqs, np.array(smith_radii(n)), full_output=True)
    x = np.sort(x)
    if ok != 1 or np.any(x <= 0) or np.any(x >= 1) or max(abs(v) for v in eqs(x)) > 1e-8:
        raise ValueError(f"no Smith positions found for {n} slots on this dome")
    return tuple(float(v) for v in x)


def zone_shares(x) -> np.ndarray:
    """Area shares of the diaphragm zones nearest to slots at radii x (fractions, sorted): edges halfway between
    neighbors, the last at the rim."""
    x = np.asarray(x, float)
    b = np.concatenate([[0.0], 0.5 * (x[1:] + x[:-1]), [1.0]])
    return np.diff(b ** 2)


@functools.lru_cache(maxsize=32)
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
    """|p / u| of the ideal lumped model (Berggren et al. 2024): rho c / sqrt((k d)^2 + 1 / kappa^2) (d the
    effective depth: chamber volume / projected area), kappa the
    design's compression ratio (the waveguide as wide as the slots), or `ratio` (e.g. the throat's own
    compression, diaphragm area / throat area, for a throat wider than the slots)."""
    k = 2 * np.pi * np.asarray(f, float) / C0
    return RHO0 * C0 / np.sqrt((k * design.effective_depth()) ** 2 + 1.0 / (ratio or design.ratio) ** 2)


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


def twoport(design: CDDesign, f, losses: bool = True, ppw: float = 6.0, tick=None, cancel=None,
            with_result: bool = False):
    """The acoustic two-port from the diaphragm (mean pressure on it, its volume velocity) to the exit plane (mean
    pressure, volume velocity at the end of the exit bore, the throat): p_d = A p_t + B U_t, U_d = C p_t + D U_t,
    from two solves with the bore ended by rho c and by 2 rho c. Returned as a record ({"f", "A", "B", "C", "D"}
    with [re, im] pairs). with_result: (record, the rho c solve as a CDResult, i.e. what simulate() gives)."""
    from ..fem import axisym
    f = np.asarray(f, float)
    Sd, St = design.area, math.pi * design.throat_radius ** 2
    sols, first = [], None
    for z in (1.0, 2.0):
        sw = axisym.sweep(design.axi_design(losses, absorber_z=z), f, ppw=ppw, tick=tick,
                          cancel=cancel)
        pt = sw.Pt[:, 0]
        if first is None:
            first = CDResult(sw.freqs, sw.Za[:, 0, 0], pt, sw.convergence_db)
        sols.append((sw.Za[:, 0, 0] / Sd, pt, pt * St / (z * RHO0 * C0)))
    (pd1, pt1, ut1), (pd2, pt2, ut2) = sols
    det = pt1 * ut2 - pt2 * ut1
    A = (pd1 * ut2 - pd2 * ut1) / det
    B = (pt1 * pd2 - pt2 * pd1) / det
    C = Sd * (ut2 - ut1) / det
    D = Sd * (pt1 - pt2) / det
    pair = lambda v: [[float(x.real), float(x.imag)] for x in v]      # noqa: E731
    rec = {"f": [float(x) for x in f], "A": pair(A), "B": pair(B), "C": pair(C), "D": pair(D)}
    return (rec, first) if with_result else rec


def driver_record(design: CDDesign, motor: dict, tp: dict, name: str) -> dict:
    """A library record for the designed driver: the motor's T/S values (datasheet units, the user's), the design,
    its solved two-port. Marked as a design (source), never as a product's data."""
    rec = {k: v for k, v in motor.items() if k not in ("id", "manufacturer", "model", "kind", "source", "verified",
                                                         "generic", "notes", "builtin")}
    rec.update({
        "id": "designed-" + "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-"),
        "manufacturer": "Designed", "model": name, "kind": "compression",
        "Sd_cm2": round(design.area * 1e4, 4), "throat_diameter_mm": round(2e3 * design.throat_radius, 3),
        "front_chamber_cm3": round(design.volume() * 1e6, 4),
        "plug_length_mm": round(design.plug_length * 1e3, 3),
        "cd_design": design.to_record(), "cd_twoport": tp,
        "source": "SimCaste compression driver designer: simulated design, not a product",
        "verified": False, "generic": False,
        "notes": "Designed in SimCaste: the chamber and phase plug are solved (2D, with viscothermal losses); the "
                 "motor values are the designer's inputs."})
    return rec
