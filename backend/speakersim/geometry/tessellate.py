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


def _elongation(u, v) -> float:
    """Length over width of a closed outline (1 = as long as wide), from its smallest-width direction."""
    t = np.radians(np.arange(0, 180, 7.5))
    w = np.ptp(np.outer(np.cos(t), u) + np.outer(np.sin(t), v), axis=1)
    return w.max() / max(w.min(), 1e-9)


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
        cr = u * np.roll(v, -1) - np.roll(u, -1) * v
        area = 0.5 * abs(cr.sum())
        if area > 1e-12:             # the middle of the area, not of the points (they crowd where a rim is finely cut)
            cu = ((u + np.roll(u, -1)) * cr).sum() / (3 * cr.sum())
            cv = ((v + np.roll(v, -1)) * cr).sum() / (3 * cr.sum())
            c, u, v = c + cu * a + cv * b, u - cu, v - cv
        per = np.hypot(u - np.roll(u, 1), v - np.roll(v, 1)).sum()
        r = np.hypot(u, v)
        # round: as much area as its outline allows (a rectangle's corners are all equally far from its middle)
        out.append({"center": c, "normal": n, "radius": float(np.sqrt(area / np.pi)), "area": float(area),
                    "circular": bool(4 * np.pi * area / (per ** 2 + 1e-18) > 0.93 and r.std() / (r.mean() + 1e-12) < 0.05),
                    "elongation": float(_elongation(u, v)), "points": P})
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
