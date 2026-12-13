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


# -------------------------------------------------------------------- design read-outs
C_AIR = 343.0


def _front_air(geom, plug, cells: int = 160):
    """The air in front of the cone at rest, in the (r, z) section up to the mouth plane (the highest point of the
    front profile), on a square grid. Returns (r, z, air mask [nz, nr], h, z_front(r))."""
    pts = np.array([q for _n, seg in geom.segments(n_cone=61, n_roll=31, n_cap=31) for q in seg])
    h = geom.r_sur / cells
    r = (np.arange(int(np.ceil(geom.r_sur / h))) + 0.5) * h
    zf = np.interp(r, pts[:, 0], pts[:, 1])
    z_lo, z_m = float(pts[:, 1].min()), float(pts[:, 1].max())
    nz = max(2, int(np.ceil((z_m - z_lo) / h)))
    z = z_m - (np.arange(nz)[::-1] + 0.5) * (z_m - z_lo) / nz
    R, Z = np.meshgrid(r, z)
    air = Z > zf[None, :]
    if plug is not None:
        s = Z - plug.base_z(geom)
        air &= ~((s >= 0) & (s <= plug.length) & (R <= plug.radius_at(s)))
    return r, z, air, h, zf


def _path_spread(geom, plug) -> float:
    """Spread (max - min, m) of the shortest air paths from the moving surface to the mouth plane, around the plug:
    a 16-neighbour Dijkstra on the section grid (paths in the meridional plane; < 1 % from the exact length)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    r, z, air, h, zf = _front_air(geom, plug)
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


def _air_volume(geom, plug) -> float:
    r, z, air, h, _zf = _front_air(geom, plug)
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
    out = {"volume_bare": _air_volume(geom, None), "volume": _air_volume(geom, plug),
           "path_bare": _path_spread(geom, None), "path": _path_spread(geom, plug), "chamber": None}
    for k in ("bare", ""):
        p = out["path_" + k if k else "path"]
        out["f_path_" + k if k else "f_path"] = C_AIR / (2 * p) if p > 1e-6 else float("inf")
    if plug.mount == "front":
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
