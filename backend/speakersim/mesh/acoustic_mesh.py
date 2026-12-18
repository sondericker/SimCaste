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
    # curved (second-order) geometry: edges whose midpoint lies off the straight line (on a curved CAD face), as
    # vertex pairs (E, 2) and the true midpoint positions (E, 3); None = straight-sided elements
    edge_nodes: np.ndarray = None
    edge_points: np.ndarray = None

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

    def air_regions(self) -> np.ndarray:
        """(M,) label of the connected air region of each tetrahedron (tets that share a face)."""
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        T = np.asarray(self.tets)[:, :4]
        keys = _face_keys(np.vstack([T[:, [0, 1, 2]], T[:, [0, 1, 3]], T[:, [0, 2, 3]], T[:, [1, 2, 3]]]),
                          len(self.points))
        owner = np.tile(np.arange(len(T)), 4)
        o = np.argsort(keys, kind="stable")
        k, ow = keys[o], owner[o]
        same = k[1:] == k[:-1]
        g = coo_matrix((np.ones(int(same.sum())), (ow[:-1][same], ow[1:][same])), shape=(len(T), len(T)))
        return connected_components(g, directed=False)[1]

    def sealed_in(self, n_sources: int) -> list[int]:
        """Sources (0..n_sources-1) with no air path from either side of the cone to the outer boundary: whatever
        they do stays inside the box (a chamber, a part or a blocked port closes them in). [] when the mesh has no
        'outer' boundary to reach (nothing to check against)."""
        if "outer" not in self.tag_names or not len(self.tets):
            return []
        lab = self.air_regions()
        T = np.asarray(self.tets)[:, :4]
        npts = len(self.points)
        fk = _face_keys(np.vstack([T[:, [0, 1, 2]], T[:, [0, 1, 3]], T[:, [0, 2, 3]], T[:, [1, 2, 3]]]), npts)
        flab = np.tile(lab, 4)
        o = np.argsort(fk, kind="stable")
        fk, flab = fk[o], flab[o]

        def regions(tag):
            t = self.tris_with_tag(tag)
            if not len(t):
                return set()
            q = _face_keys(t, npts)
            i = np.clip(np.searchsorted(fk, q), 0, len(fk) - 1)
            return set(flab[i[fk[i] == q]].tolist())
        out = regions("outer")
        if not out:
            return []
        bad = []
        for s in range(n_sources):
            mine = regions(f"cone_front_{s}") | regions(f"cone_back_{s}")
            if mine and not (mine & out):
                bad.append(s)
        return bad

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


def _face_keys(tri, n_points: int) -> np.ndarray:
    """One int64 key per triangle (its sorted vertex ids), equal for the same face seen from either side."""
    t = np.sort(np.asarray(tri, dtype=np.int64), axis=1)
    if n_points < 2 ** 21:
        return (t[:, 0] << 42) | (t[:, 1] << 21) | t[:, 2]
    _u, inv = np.unique(t, axis=0, return_inverse=True)
    return inv.ravel().astype(np.int64)


def from_netgen(ngmesh, domain_center, domain_radius, info=None, curved: bool = False) -> AcousticMesh:
    """curved: also take netgen's second-order nodes (edge midpoints moved onto the CAD faces), for isoparametric
    P2 elements (fem/solver.py). Only meaningful for meshes with geometry (the OCC route)."""
    # copy: Coordinates() is a view into netgen memory freed with the mesh object
    pts = np.array(ngmesh.Coordinates(), dtype=float, copy=True)
    e3 = ngmesh.Elements3D().NumPy()
    tets = e3["nodes"][:, :4].astype(np.int64) - 1
    edge_nodes = edge_points = None
    if curved:
        edge_nodes, edge_points = _curved_edges(ngmesh, pts, tets)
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
    out = AcousticMesh(pts, tets, tris, tag, names, np.asarray(domain_center, float), float(domain_radius),
                       info=info or {}, edge_nodes=edge_nodes, edge_points=edge_points)
    if edge_nodes is not None:
        out.info["curved_edges"] = int(len(edge_nodes))
    return out


_TET_EDGES = np.array([(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)])


def _curved_edges(ngmesh, pts, tets):
    """Run netgen's SecondOrder (midpoints projected onto the geometry) and return the edges that moved: (vertex
    pairs (E, 2), midpoints (E, 3)). The vertices keep their numbers. Each tet's mid-nodes are matched to its edges
    by position (independent of netgen's node order)."""
    nv = len(pts)
    try:
        ngmesh.SecondOrder()
    except Exception:  # noqa: BLE001 - no geometry: stay straight-sided
        return None, None
    P = np.array(ngmesh.Coordinates(), dtype=float, copy=True)
    T = ngmesh.Elements3D().NumPy()["nodes"].astype(np.int64) - 1
    if T.shape[1] < 10 or (T[:, 4:10] < 0).any() or not np.allclose(P[:nv], pts):
        return None, None
    V = T[:, :4]
    if not (V == tets).all():
        return None, None
    a, b = V[:, _TET_EDGES[:, 0]], V[:, _TET_EDGES[:, 1]]            # (M, 6) edge ends
    straight = 0.5 * (P[a] + P[b])                                     # (M, 6, 3)
    mids = P[T[:, 4:10]]                                               # (M, 6, 3) in netgen's order
    d = np.linalg.norm(mids[:, :, None, :] - straight[:, None, :, :], axis=-1)   # (M, mid, edge)
    which = d.argmin(axis=2)
    rows = np.arange(len(T))[:, None]
    ea, eb = a[rows, which], b[rows, which]
    q = mids
    moved = np.linalg.norm(q - straight[rows, which], axis=-1) > 1e-9 * max(1.0, float(np.ptp(pts, axis=0).max()))
    if not moved.any():
        return np.zeros((0, 2), np.int64), np.zeros((0, 3))
    e = np.sort(np.stack([ea[moved], eb[moved]], 1), axis=1)
    e, idx = np.unique(e, axis=0, return_index=True)
    return e, q[moved][idx]


def _boundary_only(tets, tris, tag):
    faces = np.sort(np.vstack([tets[:, [0, 1, 2]], tets[:, [0, 1, 3]], tets[:, [0, 2, 3]], tets[:, [1, 2, 3]]]), axis=1)
    uniq, counts = np.unique(faces, axis=0, return_counts=True)
    bset = {tuple(f) for f in uniq[counts == 1]}
    st = np.sort(tris, axis=1)
    keep = np.array([tuple(f) in bset for f in st], dtype=bool)
    return tris[keep], tag[keep]
