"""Places on an imported model where a driver can go, found from its display surface.

`holes`: the openings of the model's walls, one entry per hole: the rims a hole has on both faces of its wall, its
rebate and its chamfers are one hole; slots beside each other (or in front of one cut-out) are one group.
`panels`: the flat walls, outside and inside, at any angle, each with its roomiest free spot.
`match`: which hole suits which driver.

Both lists hold dicts with the same placement fields (metres):
    center   middle of the wall at the place;   fire: unit vector a driver there fires along
    front    point on the wall face it fires out of;   back: on the other face;   wall: thickness there
    u, v     in-plane unit vectors (across, up)
    outside  True when the side it fires to is open (the outside, or out of a horn's mouth)"""
from __future__ import annotations

import numpy as np

from .tessellate import DisplaySurface, face_openings

MAX_WALL = 0.06
DEFAULT_WALL = 0.018


def _unit(v):
    v = np.asarray(v, float)
    return v / (np.linalg.norm(v) or 1.0)


def plane_axes(n):
    """(across, up) for a wall with normal n: up as near the vertical (+y) as the wall allows, across to the right
    of someone looking at the wall from the side it fires to."""
    n = _unit(n)
    up = np.array([0.0, 1.0, 0.0]) if abs(n[1]) < 0.9 else np.array([0.0, 0.0, -1.0 if n[1] > 0 else 1.0])
    v = _unit(up - (up @ n) * n)
    return np.cross(v, n), v


class _Rays:
    def __init__(self, s: DisplaySurface):
        import trimesh
        self.m = trimesh.Trimesh(np.asarray(s.points, float), np.asarray(s.tris), process=False)
        self.lo, self.hi = s.points.min(0), s.points.max(0)
        self.far = float(np.linalg.norm(self.hi - self.lo)) * 2 + 1.0

    def hits(self, o, d):
        """Sorted distances along d from o."""
        try:
            locs, _r, _i = self.m.ray.intersects_location([o], [d], multiple_hits=True)
        except Exception:  # noqa: BLE001
            return np.zeros(0)
        return np.sort((locs - o) @ d) if len(locs) else np.zeros(0)

    def free(self, o, d, skip):
        h = self.hits(o, d)
        h = h[h > skip]
        return float(h[0]) if len(h) else self.far

    def exit(self, o, d):
        """Distance to the bounding box's side along d."""
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.where(d > 1e-9, (self.hi - o) / d, np.where(d < -1e-9, (self.lo - o) / d, np.inf))
        return float(max(0.0, np.min(t)))

    def wall(self, pts, n):
        """(mean offset of the wall's middle from pts along n, thickness) from the rim points, or None. Each ray
        starts 1 cm or more outside the wall, on either side, so a point on a face is fine."""
        mid, thick = [], []
        for p in pts:
            t = self.hits(p - n * MAX_WALL * 1.5, n) - MAX_WALL * 1.5
            t = t[np.abs(t) <= MAX_WALL]
            if len(t) < 2:
                continue
            t = t[np.r_[True, np.diff(t) > 5e-4]]          # faces on top of each other count once
            # the pair of faces around (or nearest to) the rim plane
            best = None
            for a, b in zip(t[:-1], t[1:]):
                w = b - a
                if 0.002 <= w <= MAX_WALL:
                    d = 0.0 if a - 1e-3 <= 0 <= b + 1e-3 else min(abs(a), abs(b))
                    if best is None or (d, w) < best[0]:
                        best = ((d, w), (a + b) / 2, w)
            if best is not None and best[0][0] < 0.02:
                mid.append(best[1]); thick.append(best[2])
        return (float(np.median(mid)), float(np.median(thick))) if mid else None


def _fire(rays, c, n, half, start=None):
    """(unit vector, open?): toward the side a driver here would fire. An open side (the ray leaves the model) wins;
    with both open, the nearer way out; with neither, the longer free path."""
    f = rays.free(c, n, half + 1e-3), rays.free(c, -n, half + 1e-3)
    op = f[0] >= rays.far, f[1] >= rays.far
    if op[0] != op[1]:
        return (n if op[0] else -n), True
    if op[0]:
        return (n if rays.exit(c, n) <= rays.exit(c, -n) else -n), True
    return (n if f[0] >= f[1] else -n), False


def _place(c, fire, thick):
    u, v = plane_axes(fire)
    return {"center": c, "fire": fire, "front": c + fire * thick / 2, "back": c - fire * thick / 2, "wall": thick,
            "u": u, "v": v}


def holes(s: DisplaySurface, min_diameter: float = 0.03) -> list[dict]:
    """See the module text. Extra fields: diameter (equivalent, of the hole's narrowest rim; all slots together for a
    group), rim (the widest rim: a rebate or chamfer), through (False: only marked on a solid panel), round, count (separate holes in the group), slots (a group of
    slots), outlines (the rim of each, (N, 3) points in order). Driver-like holes first (round and open, then slot groups, round inside, the rest), larger first."""
    rims = []
    for fid in np.unique(s.face_id):
        if fid >= 0:
            rims += [o for o in face_openings(s, int(fid)) if 2 * o["radius"] >= min_diameter * 0.8]
    if not rims:
        return []
    rays = _Rays(s)
    # 1) rims of one hole: parallel, close along the normal, concentric, of similar size
    rims.sort(key=lambda o: -o["area"])
    hs = []
    for o in rims:
        c, n = np.asarray(o["center"], float), _unit(o["normal"])
        for h in hs:
            d = c - h["c"]
            along = d @ h["n"]
            if abs(h["n"] @ n) > 0.97 and abs(along) < MAX_WALL and o["area"] > 0.35 * h["rims"][0]["area"] \
                    and np.linalg.norm(d - along * h["n"]) < 0.2 * h["rims"][0]["radius"] + 0.002 \
                    and abs(o["elongation"] - h["rims"][0]["elongation"]) < 0.5:
                h["rims"].append(o)
                break
        else:
            hs.append({"n": n, "c": c, "rims": [o]})
    for h in hs:
        o = min(h["rims"], key=lambda o: o["area"])
        h.update(area=o["area"], d=2 * o["radius"], round=all(r["circular"] for r in h["rims"]), o=o,
                 rim=2 * h["rims"][0]["radius"], c=np.asarray(o["center"], float))
    # 2) slots beside each other, or inside one larger cut-out of the same wall, work together
    par = list(range(len(hs)))

    def root(i):
        while par[i] != i:
            i = par[i]
        return i
    for i, a in enumerate(hs):
        for j in range(i):
            b = hs[j]
            d = a["c"] - b["c"]
            along = d @ b["n"]
            if abs(a["n"] @ b["n"]) < 0.97 or abs(along) > MAX_WALL:
                continue
            across = np.linalg.norm(d - along * b["n"])
            ratio = min(a["area"], b["area"]) / max(a["area"], b["area"])
            if not a["round"] and not b["round"]:
                beside = ratio > 0.6 and across < 1.6 * max(a["d"], b["d"])
                inside = across + 0.35 * a["d"] < b["d"] / 2 + 0.01
                if beside or inside:
                    par[root(i)] = root(j)
    groups = {}
    for i, h in enumerate(hs):
        groups.setdefault(root(i), []).append(h)
    out = []
    for g in groups.values():
        g.sort(key=lambda h: -h["area"])
        n = g[0]["n"]
        cover = g[0] if len(g) > 2 and g[0]["area"] > 1.4 * g[1]["area"] else None    # a cut-out behind slots
        parts = [h for h in g if h is not cover]
        area = sum(h["area"] for h in parts)
        c = cover["c"] if cover is not None else sum(h["c"] * h["area"] for h in parts) / area
        # the wall, measured just outside the rims
        rim = []
        for h in (g if cover is None else [cover]):
            w = h["rims"][0]
            P = np.asarray(w["points"], float)
            for k in np.linspace(0, len(P), 12, endpoint=False).astype(int):
                r = P[k] - w["center"]
                rim.append(w["center"] + r * (1 + 0.004 / (np.linalg.norm(r) or 1.0)))
        got = rays.wall(rim[:24], n)
        depth = [np.asarray(r["center"], float) @ n for h in g for r in h["rims"]]
        if got is not None:
            mid = float(np.median([p @ n for p in rim[:24]])) + got[0]
            thick = got[1]
        else:
            lo, hi = min(depth), max(depth)
            thick = hi - lo if hi - lo > 0.003 else DEFAULT_WALL
            mid = (lo + hi) / 2
        c = c + (mid - c @ n) * n
        votes = [_fire(rays, h["c"] + (mid - h["c"] @ n) * n, n, thick / 2) for h in parts]
        opened = [f for f, o in votes if o] or [f for f, _o in votes]
        fire = n if sum(float(f @ n) for f in opened) >= 0 else -n
        rnd = len(g) == 1 and g[0]["round"]
        # cut through, or only marked on a solid panel (a shallow recess where the driver goes)?
        solid = [bool(len(t) and (np.abs(t - MAX_WALL) < thick / 2 + 2e-3).any())
                 for t in (rays.hits(h["c"] + (mid - h["c"] @ n) * n - n * MAX_WALL, n) for h in parts)]
        out.append({**_place(c, fire, thick), "outside": any(o for _f, o in votes), "round": rnd,
                    "diameter": float(2 * np.sqrt(area / np.pi)), "rim": float(g[0]["rim"]), "count": len(parts),
                    "slots": len(parts) > 1, "through": not all(solid), "kind": "hole",
                    "outlines": [np.asarray(h["o"]["points"], float) for h in parts]})

    def rank(h):
        k = 0 if h["round"] and h["outside"] else 1 if h["slots"] else 2 if h["round"] else 3
        return k, -h["diameter"]
    return sorted([h for h in out if h["diameter"] >= min_diameter], key=rank)


def match(hole, hole_diameter: float, fire=None) -> float | None:
    """How badly a hole suits a driver that needs `hole_diameter` (its cut-out), 0 = exactly; None when it doesn't.
    fire: the way the speaker's first driver fires; holes on the opposite side (terminal cups) don't suit."""
    if fire is not None and float(np.dot(fire, hole["fire"])) < -0.1:
        return None
    q = hole["diameter"] / max(hole_diameter, 1e-6)
    if hole["round"]:
        lo, hi = (0.5, 1.6) if hole["outside"] else (0.85, 1.2)
        return float(abs(np.log(q))) + (0.0 if hole["outside"] else 0.6) if lo < q < hi else None
    if hole["slots"]:
        return 0.4 + 0.2 * float(abs(np.log(q))) if 0.4 < q < 1.5 else None
    return None                          # a single window, port or mouth: only when chosen


def hole_for(drv) -> float:
    """The cut-out a driver needs (m): the datasheet's, else estimated from its cone or its size."""
    if getattr(drv, "cutout_diameter", None):
        return float(drv.cutout_diameter)
    if drv.kind in ("tweeter", "compression"):
        return 0.7 * float(drv.nominal_diameter) if getattr(drv, "nominal_diameter", None) else \
            max(2.0 * drv.piston_radius, 0.045)
    return 2.2 * drv.piston_radius


def panels(s: DisplaySurface, min_clear: float = 0.025, limit: int = 26, skip=()) -> list[dict]:
    """Flat walls a driver could go on, the roomiest first; the two faces of a wall are one panel. Extra fields:
    clear (radius of the largest free circle around its centre, clear of edges and holes), size (across, up).
    skip: holes already listed; the disc a marked hole encloses is not a panel of its own."""
    rays = _Rays(s)
    P = np.asarray(s.points, float)
    found = []
    for fid in np.unique(s.face_id):
        t = s.tris[s.face_id == fid]
        if fid < 0 or not len(t):
            continue
        a, b, c = P[t[:, 0]], P[t[:, 1]], P[t[:, 2]]
        nn = np.cross(b - a, c - a)
        ar = np.linalg.norm(nn, axis=1) / 2
        if ar.sum() < np.pi * min_clear ** 2:
            continue
        k = int(np.argmax(ar))
        n = nn[k] / (2 * ar[k])
        off = (np.vstack([a, b, c]) - a[k]) @ n
        if np.abs(off).max() > 5e-4:                     # a curved CAD face
            continue
        u, v = plane_axes(n)
        o = a[k]
        tri = np.stack([np.stack([(q - o) @ u, (q - o) @ v], 1) for q in (a, b, c)], 1)      # (M, 3, 2)
        e = np.sort(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
        ue, cnt = np.unique(e, axis=0, return_counts=True)
        ue = ue[cnt == 1]
        if not len(ue):
            continue
        E = np.stack([np.stack([(P[ue[:, i]] - o) @ u, (P[ue[:, i]] - o) @ v], 1) for i in (0, 1)], 1)
        lo, hi = tri.reshape(-1, 2).min(0), tri.reshape(-1, 2).max(0)
        if min(hi - lo) < 2 * min_clear:
            continue
        best = _roomiest(tri, E, lo, hi)
        if best is None or best[1] < min_clear:
            continue
        found.append({"c": o + best[0][0] * u + best[0][1] * v, "n": n, "clear": best[1],
                      "size": (float(hi[0] - lo[0]), float(hi[1] - lo[1])), "area": float(ar.sum())})
    found.sort(key=lambda p: -p["clear"] * np.sqrt(p["area"]))
    out = []
    for p in found:
        got = _wall_at(rays, p["c"], p["n"], 0.5 * p["clear"])
        c = p["c"] + got[0] * p["n"]
        thick = got[1]
        if any(np.linalg.norm(c - h["center"]) < 0.4 * h["diameter"] and p["clear"] <= 0.55 * h["rim"] for h in skip):
            continue
        if any(abs(q["fire"] @ p["n"]) > 0.97 and abs((c - q["center"]) @ p["n"]) < max(0.012, thick / 2)
               and np.linalg.norm(c - q["center"]) < 0.6 * (p["clear"] + q["clear"]) for q in out):
            continue                                        # the other face of a wall already listed
        fire, op = _fire(rays, c, p["n"], thick / 2)
        out.append({**_place(c, fire, thick), "outside": op, "clear": float(p["clear"]), "size": p["size"],
                    "kind": "panel"})
        if len(out) >= limit:
            break
    return out


def _wall_at(rays, p, n, r):
    """(offset of the wall's middle from p along n, thickness) at a flat spot: rays through p and around it, so a
    brace glued behind one of them doesn't count as wall."""
    u, v = plane_axes(n)
    pts = [p] + [p + r * (np.cos(t) * u + np.sin(t) * v) for t in np.arange(0.4, 6.28, 1.047)]
    got = rays.wall(pts, n)
    if got is not None:
        return got
    out = n if rays.free(p, n, 2e-3) >= rays.free(p, -n, 2e-3) else -n        # solid behind: into the material
    return float(-(out @ n) * DEFAULT_WALL / 2), DEFAULT_WALL


def _roomiest(tri, E, lo, hi, n=23):
    """(point, clearance) of the point inside the triangles farthest from the boundary edges, refined once. A point
    near the middle wins over one that is only a little roomier, so a long panel gets its middle."""
    mid = (lo + hi) / 2
    span = np.linalg.norm(hi - lo) or 1.0
    best = None
    for k in range(2):
        xs = np.linspace(lo[0], hi[0], n + 2)[1:-1]
        ys = np.linspace(lo[1], hi[1], n + 2)[1:-1]
        G = np.stack(np.meshgrid(xs, ys), -1).reshape(-1, 2)
        G = G[_inside(tri, G)]
        if not len(G):
            return best
        A, B = E[:, 0], E[:, 1]
        AB = B - A
        L2 = np.maximum((AB ** 2).sum(1), 1e-18)
        d = np.full(len(G), np.inf)
        for i in range(0, len(A), 400):                    # chunks: a finely meshed CAD face has many edges
            t = np.clip(((G[:, None] - A[None, i:i + 400]) * AB[None, i:i + 400]).sum(2) / L2[None, i:i + 400], 0, 1)
            q = A[None, i:i + 400] + t[..., None] * AB[None, i:i + 400]
            d = np.minimum(d, np.linalg.norm(G[:, None] - q, axis=2).min(1))
        j = int(np.argmax(d * (1 - 0.3 * np.linalg.norm(G - mid, axis=1) / span)))
        if best is None or d[j] > best[1]:
            best = (G[j], float(d[j]))
        step = (hi - lo) / (n + 1)
        lo, hi = best[0] - step, best[0] + step
    return best


def _inside(tri, G):
    ok = np.zeros(len(G), bool)
    for i in range(0, len(tri), 500):
        T = tri[i:i + 500]
        a, b, c = T[:, 0], T[:, 1], T[:, 2]

        def side(p, q):
            return (q[None, :, 0] - p[None, :, 0]) * (G[:, None, 1] - p[None, :, 1]) \
                - (q[None, :, 1] - p[None, :, 1]) * (G[:, None, 0] - p[None, :, 0])
        s1, s2, s3 = side(a, b), side(b, c), side(c, a)
        ok |= (((s1 >= 0) & (s2 >= 0) & (s3 >= 0)) | ((s1 <= 0) & (s2 <= 0) & (s3 <= 0))).any(1)
    return ok


def moved(place, across=0.0, up=0.0, flip=False) -> dict:
    """The same place shifted along its wall (m) and / or firing the other way."""
    f = -np.asarray(place["fire"], float) if flip else np.asarray(place["fire"], float)
    c = np.asarray(place["center"], float) + across * np.asarray(place["u"]) + up * np.asarray(place["v"])
    return {**place, "center": c, "fire": f, "front": c + f * place["wall"] / 2, "back": c - f * place["wall"] / 2}


def surface_place(s: DisplaySurface, point, normal) -> dict:
    """A place at any point clicked on the model: the wall under it, firing to the side that was clicked."""
    n, p = _unit(normal), np.asarray(point, float)
    mid, thick = _wall_at(_Rays(s), p, n, 0.01)
    return {**_place(p + mid * n, n, thick), "outside": True, "kind": "point"}


def click(s: DisplaySurface, origin, direction, hole_list=(), skip: int = 0) -> dict | None:
    """The place a click points at: the ray's first wall, or the one `skip` walls further in. Inside a hole's rim it
    is that hole. A wall clicked anywhere else gives a place there, firing to the side the click came from."""
    import trimesh
    o, d = np.asarray(origin, float), _unit(direction)
    m = trimesh.Trimesh(np.asarray(s.points, float), np.asarray(s.tris), process=False)
    locs, _r, idx = m.ray.intersects_location([o], [d], multiple_hits=True)
    ev = []
    for h in hole_list:
        den = d @ h["fire"]
        if abs(den) < 0.05:
            continue
        t = ((h["center"] - o) @ h["fire"]) / den
        if t > 0 and np.linalg.norm(o + t * d - h["center"]) < h["rim"] / 2:
            ev.append((t - h["wall"] / 2 / abs(den) - 1e-3, h))
    for p, i in zip(locs, idx):
        n = np.asarray(m.face_normals[i], float)
        if abs(n @ d) > 0.05:
            ev.append((float((p - o) @ d), (p, n if n @ d < 0 else -n)))
    ev.sort(key=lambda e: e[0])
    walls, inside = [], -1.0
    for t, x in ev:
        if t < inside:                                  # the far face of the wall just met
            continue
        walls.append(x)
        if isinstance(x, dict):
            inside = t + (x["wall"] + 4e-3) / max(abs(d @ x["fire"]), 0.05)
        else:
            mid, thick = _wall_at(_Rays(s), x[0], x[1], 0.01)
            inside = t + (abs(mid) + thick / 2 + 1e-3) / abs(d @ x[1])
        if len(walls) > skip:
            break
    if len(walls) <= skip:
        return None
    x = walls[skip]
    return x if isinstance(x, dict) else surface_place(s, *x)
