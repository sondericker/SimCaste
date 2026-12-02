"""Engine-neutral tetrahedral mesh of the air domain with tagged boundaries."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class AcousticMesh:
    points: np.ndarray  # (N, 3) metres
    tets: np.ndarray  # (M, 4) int
    tris: np.ndarray  # (K, 3) int, boundary triangles
    tri_tag: np.ndarray  # (K,) int index into tag_names
    tag_names: list
    domain_center: np.ndarray
    domain_radius: float
    tet_region: np.ndarray = None  # (M,) int: 0 air, i>0 -> foam_materials[i-1]
    foam_materials: list = field(default_factory=list)
    info: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.tet_region is None:
            self.tet_region = np.zeros(len(self.tets), dtype=int)

    def tris_with_tag(self, name: str) -> np.ndarray:
        if name not in self.tag_names:
            return np.zeros((0, 3), dtype=int)
        return self.tris[self.tri_tag == self.tag_names.index(name)]

    def walls(self) -> np.ndarray:
        """All cabinet wall triangles, lined (tag 'lining', materials/damping) or bare."""
        return np.vstack([self.tris_with_tag("wall"), self.tris_with_tag("lining")])

    def tag_area(self, name: str) -> float:
        t = self.tris_with_tag(name)
        if len(t) == 0:
            return 0.0
        p = self.points
        return 0.5 * np.linalg.norm(np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]), axis=1).sum()

    def summary(self) -> dict:
        return {
            "nodes": int(len(self.points)),
            "tets": int(len(self.tets)),
            "boundary_tris": int(len(self.tris)),
            "tags": {n: round(self.tag_area(n), 6) for n in self.tag_names},
            "foam_tets": int((self.tet_region > 0).sum()),
            **self.info,
        }

    def save(self, path):
        np.savez_compressed(path, points=self.points, tets=self.tets, tris=self.tris, tri_tag=self.tri_tag,
                            tag_names=np.array(self.tag_names), domain_center=self.domain_center,
                            domain_radius=self.domain_radius, tet_region=self.tet_region)


def from_netgen(ngmesh, domain_center, domain_radius, info=None) -> AcousticMesh:
    # copy: Coordinates() is a view into netgen memory freed with the mesh object
    pts = np.array(ngmesh.Coordinates(), dtype=float, copy=True)
    e3 = ngmesh.Elements3D().NumPy()
    tets = e3["nodes"][:, :4].astype(np.int64) - 1
    e2 = ngmesh.Elements2D().NumPy()
    tris = e2["nodes"][:, :3].astype(np.int64) - 1
    fd_index = e2["index"].astype(int)
    names = []
    tag = np.empty(len(tris), dtype=int)
    for fd in np.unique(fd_index):
        name = ngmesh.GetBCName(int(fd) - 1) or "wall"
        if name in ("default", ""):
            name = "wall"
        if name not in names:
            names.append(name)
        tag[fd_index == fd] = names.index(name)
    # Drop interior faces between air sub-solids (both sides air): netgen reports
    # them as surface elements too. They carry no BC; keep only true boundary.
    tris, tag = _boundary_only(tets, tris, tag)
    return AcousticMesh(pts, tets, tris, tag, names, np.asarray(domain_center, float), float(domain_radius),
                        info=info or {})


def _boundary_only(tets, tris, tag):
    faces = np.sort(np.vstack([tets[:, [0, 1, 2]], tets[:, [0, 1, 3]], tets[:, [0, 2, 3]], tets[:, [1, 2, 3]]]), axis=1)
    uniq, counts = np.unique(faces, axis=0, return_counts=True)
    bset = {tuple(f) for f in uniq[counts == 1]}
    st = np.sort(tris, axis=1)
    keep = np.array([tuple(f) in bset for f in st], dtype=bool)
    return tris[keep], tag[keep]
