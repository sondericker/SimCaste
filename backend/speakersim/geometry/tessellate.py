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
