"""Display surfaces for the 3D viewport (not used for the FEM mesh).

Each triangle carries a face id so the UI can pick a CAD face (e.g. to place a
driver flush on a panel). OCC shapes are tessellated with netgen's surface
mesher stopped after the surface step (the direct Triangulation() binding is
broken in netgen 6.2.2608).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class DisplaySurface:
    points: np.ndarray  # (N, 3) m
    tris: np.ndarray  # (M, 3) int
    face_id: np.ndarray  # (M,) int, CAD face index (or planar-facet group for STL), -1 unknown

    def face_plane(self, fid: int):
        """(centroid, unit normal) of a picked face, area-weighted; normal points out of the solid."""
        t = self.tris[self.face_id == fid]
        p = self.points
        a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
        n = np.cross(b - a, c - a)
        area = np.linalg.norm(n, axis=1)
        if area.sum() <= 0:  # degenerate (zero-area) face in a messy STL
            return (a + b + c).mean(0) / 3, np.array([0.0, 0.0, 1.0])
        cen = ((a + b + c) / 3 * area[:, None]).sum(0) / area.sum()
        nn = n.sum(0)
        return cen, nn / (np.linalg.norm(nn) + 1e-30)


def face_openings(s: DisplaySurface, fid: int) -> list[dict]:
    """Holes in a picked planar face: boundary loops of the face's triangles that are not
    its outer boundary. Each: {center, normal, radius (equivalent), area, circular, points}.
    Used to snap drivers to existing cut-outs and port probes to port openings."""
    tris = s.tris[s.face_id == fid]
    if len(tris) == 0:
        return []
    e = np.sort(np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1)
    uniq, cnt = np.unique(e, axis=0, return_counts=True)
    bnd = uniq[cnt == 1]
    adj = {}
    for a, b in bnd:
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    seen, loops = set(), []
    for start in adj:
        if start in seen:
            continue
        loop, prev, cur = [start], None, start
        seen.add(start)
        while True:
            nxt = [v for v in adj[cur] if v != prev]
            if not nxt or nxt[0] == start or nxt[0] in seen:
                break
            prev, cur = cur, nxt[0]
            loop.append(cur)
            seen.add(cur)
        if len(loop) >= 4:
            loops.append(np.array(loop))
    _, n = s.face_plane(fid)
    out = []
    for lp in loops:
        P = s.points[lp]
        c = P.mean(axis=0)
        # polygon area projected on the face plane
        a = np.cross(n, [1, 0, 0] if abs(n[0]) < 0.9 else [0, 1, 0]); a /= np.linalg.norm(a)
        b = np.cross(n, a)
        u, v = (P - c) @ a, (P - c) @ b
        area = 0.5 * abs(np.dot(u, np.roll(v, 1)) - np.dot(v, np.roll(u, 1)))
        r = np.linalg.norm(P - c, axis=1)
        out.append({"center": c, "normal": n, "radius": float(np.sqrt(area / np.pi)), "area": float(area),
                    "circular": bool(r.std() / (r.mean() + 1e-12) < 0.05), "points": P})
    if len(out) > 1:  # the largest loop is the face's outer boundary
        out.sort(key=lambda d: -d["area"])
        out = out[1:]
    else:
        out = []
    return out


def nearest_opening(s: DisplaySurface, point, max_dist: float = 0.05):
    """The opening (on any face adjacent to the pick) whose rim is closest to `point`."""
    point = np.asarray(point, float)
    d2 = np.linalg.norm(s.points - point, axis=1)
    near_faces = np.unique(s.face_id[np.isin(s.tris, np.where(d2 < max_dist * 4)[0]).any(axis=1)])
    best = None
    for fid in near_faces:
        for op in face_openings(s, int(fid)):
            dc = np.linalg.norm(op["center"] - point)
            if dc <= op["radius"] * 1.15 + max_dist * 0.2 and (best is None or dc < best[0]):
                best = (dc, op)
    return best[1] if best else None


def _free_path(m, origin, direction, skip: float, far: float) -> float:
    """How far a ray runs from `origin` before it meets the model, ignoring hits nearer than `skip` (the wall the
    ray starts in); `far` when it leaves without a hit."""
    try:
        locs, _r, _i = m.ray.intersects_location([origin], [direction], multiple_hits=True)
    except Exception:  # noqa: BLE001
        return far
    if not len(locs):
        return far
    d = (locs - origin) @ direction
    d = d[d > skip]
    return float(d.min()) if len(d) else far


def opening_spots(s: DisplaySurface, min_radius: float = 0.012, merge: float = 0.12,
                  max_wall: float = 0.06) -> list[dict]:
    """Places on an imported model where a driver can go: the openings of each wall grouped into one spot (a
    cut-out and the slots in front of it, both faces of the wall). Largest first. Each spot:

    center    middle of the wall at the spot (m)
    fire      unit vector the driver fires along: toward the side with the longer free path (out of the model,
              or into a horn), so a driver behind a horn wall fires into the horn
    front     point on the wall face the driver fires out of; back: on the face behind it
    diameter  equivalent diameter of the larger side's openings (m)
    largest   equivalent diameter of the largest single opening (m)
    count     openings in the group; slots: True when the openings in front are not one round hole"""
    import trimesh
    ops = []
    for fid in np.unique(s.face_id):
        if fid < 0:
            continue
        ops += [o for o in face_openings(s, int(fid)) if o["radius"] >= min_radius]
    ops.sort(key=lambda o: -o["area"])
    groups = []
    for o in ops:
        c, n = np.asarray(o["center"], float), np.asarray(o["normal"], float)
        for g in groups:
            n0, c0 = g["n"], g["c0"]
            if abs(n0 @ n) < 0.97:
                continue
            dc = c - c0
            along = dc @ n0
            if abs(along) < max_wall and np.linalg.norm(dc - along * n0) < merge:
                g["ops"].append(o)
                break
        else:
            groups.append({"n": n / (np.linalg.norm(n) or 1.0), "c0": c, "ops": [o]})
    if not groups:
        return []
    m = trimesh.Trimesh(np.asarray(s.points, float), np.asarray(s.tris), process=False)
    far = float(np.linalg.norm(s.points.max(0) - s.points.min(0))) * 2 + 1.0
    out = []
    for g in groups:
        n = g["n"]
        big = g["ops"][0]
        depth = [np.asarray(o["center"], float) @ n for o in g["ops"]]
        c = np.asarray(big["center"], float)
        c = c + ((min(depth) + max(depth)) / 2 - c @ n) * n
        # the wall's two faces along n through the spot (rays from either side, nearest hits)
        try:
            locs, _r, _i = m.ray.intersects_location([c - n * max_wall * 2, c + n * max_wall * 2], [n, -n],
                                                     multiple_hits=True)
            t = (locs - c) @ n if len(locs) else np.zeros(0)
            t = t[np.abs(t) < max_wall]
        except Exception:  # noqa: BLE001
            t = np.zeros(0)
        hi = float(t.max()) if len(t) and t.max() > 1e-4 else 0.009
        lo = float(t.min()) if len(t) and t.min() < -1e-4 else -0.009
        if hi - lo > max_wall:
            hi, lo = 0.009, -0.009
        c = c + (hi + lo) / 2 * n
        half = (hi - lo) / 2
        fwd = _free_path(m, c, n, half + 1e-3, far)
        bwd = _free_path(m, c, -n, half + 1e-3, far)
        fire = n if fwd >= bwd else -n
        on_front = [bool((np.asarray(o["center"], float) - c) @ fire > 0) for o in g["ops"]]
        side = [o for o, f in zip(g["ops"], on_front) if f]
        other = [o for o, f in zip(g["ops"], on_front) if not f]
        a_front, a_back = sum(o["area"] for o in side), sum(o["area"] for o in other)
        main = side if a_front >= a_back else other     # centred on the larger side's openings (a pair of slots)
        cm = sum(np.asarray(o["center"], float) * o["area"] for o in main) / max(sum(o["area"] for o in main), 1e-12)
        c = c + (cm - c) - ((cm - c) @ n) * n
        out.append({"center": c, "fire": fire, "front": c + fire * half, "back": c - fire * half,
                    "wall": 2 * half, "diameter": float(2 * np.sqrt(max(a_front, a_back) / np.pi)),
                    "largest": float(2 * big["radius"]), "count": len(g["ops"]),
                    "slots": not (len(side) == 1 and side[0]["circular"])})
    out.sort(key=lambda sp: -sp["diameter"])
    return out


def tessellate_occ(shape, maxh: float | None = None) -> DisplaySurface:
    import netgen.occ as occ
    from netgen.meshing import MeshingStep
    if maxh is None:
        bb = shape.bounding_box
        diag = np.linalg.norm([bb[1].x - bb[0].x, bb[1].y - bb[0].y, bb[1].z - bb[0].z])
        maxh = max(diag / 40, 1e-3)
    m = occ.OCCGeometry(shape).GenerateMesh(maxh=maxh, perfstepsend=MeshingStep.MESHSURFACE)
    pts = np.array(m.Coordinates(), dtype=float, copy=True)
    e = m.Elements2D().NumPy()
    tris = e["nodes"][:, :3].astype(np.int64) - 1
    fid = e["index"].astype(np.int64) - 1
    # netgen orients surface elements with normals INTO the solid; flip to outward
    tris = tris[:, [0, 2, 1]]
    return DisplaySurface(pts, tris, fid)


def tessellate_trimesh(m) -> DisplaySurface:
    """STL: faces grouped into planar facets so flat panels are pickable as a unit."""
    fid = -np.ones(len(m.faces), dtype=np.int64)
    try:
        for k, fac in enumerate(m.facets):
            fid[fac] = k
        rest = np.where(fid < 0)[0]
        fid[rest] = len(m.facets) + np.arange(len(rest))
    except Exception:
        fid = np.arange(len(m.faces))
    return DisplaySurface(np.asarray(m.vertices, float), np.asarray(m.faces, np.int64), fid)
