"""Import a ready-made tetrahedral air mesh from another mesher (gmsh .msh, VTK / VTU, NASTRAN bulk data, I-DEAS
UNV) and map its groups to SimCaste roles: air, porous zones, driver front / back faces, port mouths, walls, lined
walls, the exterior boundary and a symmetry plane.

The mesh goes straight to the FEM: its corner nodes make the P1 tetrahedra that skfem raises to P2; quadratic
(10-node) tetrahedra keep their edge midpoints as curved geometry where they leave the straight edge. meshio (MIT)
reads every format except UNV, which `read_unv` covers (datasets 2411 nodes, 2412 elements, 2467 / 2477 groups).

Requirements on the mesh (checked, with the reason in words):
- tetrahedra of the air (and any porous zones), in one connected volume;
- the air outside the cabinet up to a sphere (role "exterior"): the exact outside-air boundary (DtN) needs it;
- each driver as a solid plug: its front (and back) face is a boundary of the air, not a sheet inside it;
- a symmetry plane is mirrored on import, so the solve sees the whole speaker (drivers off the plane get a twin).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

UNITS = {"m": 1.0, "mm": 1e-3, "cm": 1e-2, "in": 0.0254}
FORMATS = {".msh": "gmsh", ".vtk": "vtk", ".vtu": "vtu", ".bdf": "nastran", ".nas": "nastran", ".fem": "nastran",
           ".dat": "nastran", ".unv": "unv"}
FILTER = "Volume meshes (*.msh *.vtk *.vtu *.bdf *.nas *.fem *.unv)"
# role: (dimension it applies to, label)
ROLES = {
    "air": (3, "Air"),
    "porous": (3, "Porous zone (fill)"),
    "wall": (2, "Wall (rigid)"),
    "lining": (2, "Lined wall"),
    "driver_front": (2, "Driver front face"),
    "driver_back": (2, "Driver back face"),
    "port": (2, "Port mouth (measured)"),
    "exterior": (2, "Exterior boundary (sphere)"),
    "symmetry": (2, "Symmetry plane"),
    "ignore": (0, "Ignore"),
}
_TET_FACES = np.array([[1, 2, 3], [0, 2, 3], [0, 1, 3], [0, 1, 2]])     # face opposite vertex k
_TET_EDGES = np.array([(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)])


@dataclass
class Group:
    name: str
    dim: int                  # 3 volume, 2 surface
    count: int                # elements
    size: float               # m^3 or m^2
    centroid: np.ndarray
    normal: np.ndarray = None  # surfaces: area-weighted unit normal (as the triangles are wound)
    role: str = ""            # suggested role


@dataclass
class MeshFile:
    points: np.ndarray                 # (N, 3) m
    tets: np.ndarray                   # (M, 4)
    tet_group: np.ndarray              # (M,) index into groups
    tris: np.ndarray                   # (K, 3)
    tri_group: np.ndarray              # (K,)
    groups: list
    tet_mid: np.ndarray = None         # (M, 6, 3) edge midpoints of quadratic tets (any order), None = linear
    path: str = ""
    info: dict = field(default_factory=dict)

    def group(self, name: str) -> Group:
        return next(g for g in self.groups if g.name == name)

    def index(self, name: str) -> int:
        return next(i for i, g in enumerate(self.groups) if g.name == name)


# ------------------------------------------------------------------ reading
def read_unv(path):
    """(points (N, 3), {"tetra" | "tetra10" | "triangle" | "triangle6": (conn, group ids)}, {id: name}) of an
    I-DEAS universal file. Groups (2467 / 2477) name element sets; elements in no group get id 0."""
    lines = Path(path).read_text(errors="replace").splitlines()
    nodes, labels, elems, groups = [], [], [], {}
    i, n = 0, len(lines)
    while i < n:
        if lines[i].strip() != "-1":
            i += 1
            continue
        i += 1
        if i >= n:
            break
        ds = lines[i].strip()
        i += 1
        if ds == "2411":
            while i < n and lines[i].strip() != "-1":
                lab = int(lines[i].split()[0])
                xyz = [float(v.replace("D", "E").replace("d", "e")) for v in lines[i + 1].split()]
                labels.append(lab)
                nodes.append(xyz[:3])
                i += 2
        elif ds == "2412":
            while i < n and lines[i].strip() != "-1":
                h = lines[i].split()
                lab, fe, nn = int(h[0]), int(h[1]), int(h[5])
                i += 1
                if fe in (11, 21, 22, 23, 24):          # beams carry an extra orientation line
                    i += 1
                conn = []
                while len(conn) < nn:
                    conn += [int(v) for v in lines[i].split()]
                    i += 1
                elems.append((lab, fe, conn))
        elif ds in ("2467", "2477", "2435", "2452"):
            while i < n and lines[i].strip() != "-1":
                h = lines[i].split()
                gid, nitems = int(h[0]), int(h[-1])
                name = lines[i + 1].strip()
                i += 2
                items = []
                while len(items) < 4 * nitems:
                    items += [int(v) for v in lines[i].split()]
                    i += 1
                groups[gid] = (name, [items[4 * k + 1] for k in range(nitems) if items[4 * k] == 8])
        else:
            while i < n and lines[i].strip() != "-1":
                i += 1
        i += 1
    idx = {lab: k for k, lab in enumerate(labels)}
    member = {}
    for gid, (_name, els) in groups.items():
        for e in els:
            member[e] = gid
    kinds = {111: "tetra", 118: "tetra10", 91: "triangle", 41: "triangle", 92: "triangle6", 42: "triangle6"}
    out = {}
    for lab, fe, conn in elems:
        k = kinds.get(fe)
        if k is None:
            continue
        c = [idx[v] for v in conn]
        if k == "tetra10":        # UNV order: corner, mid, corner, mid, corner, mid (base), mid x3, apex
            c = [c[0], c[2], c[4], c[9], c[1], c[3], c[5], c[6], c[7], c[8]]
        if k == "triangle6":
            c = [c[0], c[2], c[4], c[1], c[3], c[5]]
        out.setdefault(k, ([], []))
        out[k][0].append(c)
        out[k][1].append(member.get(lab, 0))
    names = {gid: nm for gid, (nm, _e) in groups.items()}
    return np.asarray(nodes, float), {k: (np.asarray(c), np.asarray(g)) for k, (c, g) in out.items()}, names


def _meshio_blocks(path):
    """Like read_unv, through meshio: cell blocks with their group ids and the group names."""
    import meshio
    m = meshio.read(str(path))
    names = {}
    for nm, v in (m.field_data or {}).items():                  # gmsh physical names: name -> [tag, dim]
        v = np.ravel(v)
        names[(int(v[1]) if len(v) > 1 else None, int(v[0]))] = nm
    keys = list(m.cell_data.keys())
    pref = [k for k in ("gmsh:physical", "CellEntityIds", "nastran:ref", "medit:ref", "cell_tags", "region",
                        "gmsh:geometrical") if k in keys]
    pref += [k for k in keys if k not in pref]
    out = {}
    for b, block in enumerate(m.cells):
        t = block.type
        if t not in ("tetra", "tetra10", "triangle", "triangle6"):
            continue
        gid = np.zeros(len(block.data), int)
        for k in pref:
            arr = np.asarray(m.cell_data[k][b])
            if arr.ndim == 1 and np.issubdtype(arr.dtype, np.integer):
                gid = arr.astype(int)
                break
        if t in out:
            out[t] = (np.vstack([out[t][0], block.data]), np.r_[out[t][1], gid])
        else:
            out[t] = (np.asarray(block.data), gid)
    flat = {}
    for (dim, tag), nm in names.items():
        flat[(dim, tag)] = nm
    return np.asarray(m.points, float)[:, :3], out, flat


def read(path, units: str = "m") -> MeshFile:
    """Load a volume mesh and list its groups (volumes and surfaces) with sizes and suggested roles."""
    path = Path(path)
    fmt = FORMATS.get(path.suffix.lower())
    if fmt is None:
        raise ValueError(f"'{path.suffix}' is not a volume mesh format SimCaste reads ({FILTER}).")
    if fmt == "unv":
        pts, blocks, gnames = read_unv(path)
        named = {(None, k): v for k, v in gnames.items()}
    else:
        pts, blocks, named = _meshio_blocks(path)
    pts = pts * UNITS.get(units, 1.0)
    if "tetra" not in blocks and "tetra10" not in blocks:
        raise ValueError("The file has no tetrahedra: SimCaste needs a volume (tetrahedral) mesh of the air.")
    tet_parts, tet_g, mids = [], [], []
    for t in ("tetra", "tetra10"):
        if t in blocks:
            c, g = blocks[t]
            tet_parts.append(c[:, :4])
            tet_g.append(g)
            if t == "tetra10":
                mids.append(pts[c[:, 4:10]])
            elif "tetra10" in blocks:
                lin = c[:, :4]
                mids.append(0.5 * (pts[lin[:, _TET_EDGES[:, 0]]] + pts[lin[:, _TET_EDGES[:, 1]]]))
    tets = np.vstack(tet_parts).astype(np.int64)
    tg = np.concatenate(tet_g)
    tet_mid = np.concatenate(mids) if "tetra10" in blocks else None
    tri_parts, tri_g = [], []
    for t in ("triangle", "triangle6"):
        if t in blocks:
            tri_parts.append(blocks[t][0][:, :3])
            tri_g.append(blocks[t][1])
    tris = np.vstack(tri_parts).astype(np.int64) if tri_parts else np.zeros((0, 3), np.int64)
    trg = np.concatenate(tri_g) if tri_g else np.zeros(0, int)
    # keep only the nodes the tetrahedra use
    used = np.unique(tets)
    remap = -np.ones(len(pts), np.int64)
    remap[used] = np.arange(len(used))
    keep_tri = np.all(remap[tris] >= 0, axis=1) if len(tris) else np.zeros(0, bool)
    pts, tets, tris, trg = pts[used], remap[tets], remap[tris[keep_tri]], trg[keep_tri]

    def name_of(dim, gid):
        return named.get((dim, int(gid))) or named.get((None, int(gid))) or (
            f"{'volume' if dim == 3 else 'surface'} {int(gid)}")
    groups, tet_group, tri_group = [], np.zeros(len(tets), int), np.zeros(len(tris), int)
    vol = _tet_volumes(pts, tets)
    for gid in np.unique(tg):
        sel = tg == gid
        c = (vol[sel, None] * pts[tets[sel]].mean(axis=1)).sum(0) / max(vol[sel].sum(), 1e-30)
        groups.append(Group(name_of(3, gid), 3, int(sel.sum()), float(vol[sel].sum()), c))
        tet_group[sel] = len(groups) - 1
    an = _tri_area_normals(pts, tris)
    area = np.linalg.norm(an, axis=1)
    for gid in np.unique(trg):
        sel = trg == gid
        A = float(area[sel].sum())
        c = (area[sel, None] * pts[tris[sel]].mean(axis=1)).sum(0) / max(A, 1e-30)
        nv = an[sel].sum(0)
        nrm = nv / np.linalg.norm(nv) if np.linalg.norm(nv) > 1e-12 * max(A, 1e-30) else np.zeros(3)
        groups.append(Group(name_of(2, gid), 2, int(sel.sum()), A, c, nrm))
        tri_group[sel] = len(groups) - 1
    seen = {}
    for g in groups:                                   # unique names (a volume and a surface may share one)
        if g.name in seen:
            g.name = f"{g.name} ({'volume' if g.dim == 3 else 'surface'})"
        seen[g.name] = 1
    mf = MeshFile(pts, tets, tet_group, tris, tri_group, groups, tet_mid, str(path),
                  {"format": fmt, "units": units, "quadratic": tet_mid is not None})
    for g in groups:
        g.role = suggest_role(g, mf)
    return mf


def _tet_volumes(P, T):
    a, b, c, d = (P[T[:, k]] for k in range(4))
    return np.abs(np.einsum("ij,ij->i", np.cross(b - a, c - a), d - a)) / 6.0


def _tri_area_normals(P, T):
    if not len(T):
        return np.zeros((0, 3))
    return 0.5 * np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])


def suggest_role(g: Group, mf: MeshFile) -> str:
    """A first guess from the group's name (and shape for the exterior sphere)."""
    n = g.name.lower()
    if g.dim == 3:
        return "porous" if any(w in n for w in ("foam", "fill", "porous", "damp", "wool")) else "air"
    for words, role in ((("front", "cone_f", "diaphragm"), "driver_front"), (("back", "rear", "cone_b"), "driver_back"),
                        (("port", "mouth", "vent"), "port"), (("lining", "lined", "absorb"), "lining"),
                        (("outer", "exterior", "far", "sphere", "radiat"), "exterior"),
                        (("sym",), "symmetry"), (("wall", "box", "cabinet", "rigid"), "wall")):
        if any(w in n for w in words):
            if role == "driver_back" and ("cone" not in n and "driver" not in n and "woofer" not in n
                                         and "spk" not in n):
                continue
            return role
    if g.dim == 2 and _sphere_fit(mf.points[np.unique(mf.tris[mf.tri_group == mf.index(g.name)])])[2] < 0.01:
        return "exterior"
    return "wall"


def _sphere_fit(X):
    """(center, radius, max relative deviation) of the least-squares sphere through points X."""
    if len(X) < 4:
        return np.zeros(3), 0.0, np.inf
    A = np.c_[2 * X, np.ones(len(X))]
    b = (X ** 2).sum(1)
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    c = sol[:3]
    R = float(np.sqrt(max(sol[3] + c @ c, 0.0)))
    if R <= 0:
        return c, R, np.inf
    dev = float(np.abs(np.linalg.norm(X - c, axis=1) - R).max() / R)
    return c, R, dev


# ------------------------------------------------------------------ boundary + checks
def boundary_faces(tets):
    """(faces (F, 3) as in the tets, owning tet (F,), opposite vertex (F,)) of the faces used by one tet only."""
    f = tets[:, _TET_FACES].reshape(-1, 3)
    owner = np.repeat(np.arange(len(tets)), 4)
    opp = tets[:, [0, 1, 2, 3]].reshape(-1)
    key = np.sort(f, axis=1)
    _u, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    one = cnt[inv.ravel()] == 1
    return f[one], owner[one], opp[one]


def outward_normals(P, faces, opp):
    """Unit normals of boundary faces pointing out of the volume (away from the tet's opposite vertex)."""
    n = np.cross(P[faces[:, 1]] - P[faces[:, 0]], P[faces[:, 2]] - P[faces[:, 0]])
    s = np.sign(np.einsum("ij,ij->i", n, P[faces[:, 0]] - P[opp]))
    n = n * s[:, None]
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)


def face_lookup(tris):
    return {tuple(sorted(t)): k for k, t in enumerate(tris)}


def mirror_symmetry(mf: MeshFile, roles: dict) -> tuple[MeshFile, dict]:
    """Mirror the mesh across its symmetry-plane group(s). Returns (whole mesh, {group: mirror group or same}):
    surface groups touching the plane continue across it (same name); others get a "(mirror)" twin."""
    sym = [i for i, g in enumerate(mf.groups) if roles.get(g.name) == "symmetry"]
    if not sym:
        return mf, {}
    sel = np.isin(mf.tri_group, sym)
    X = mf.points[np.unique(mf.tris[sel])]
    c = X.mean(0)
    _u, _s, vt = np.linalg.svd(X - c)
    n = vt[2]
    size = float(np.ptp(mf.points, axis=0).max())
    if np.abs((X - c) @ n).max() > 1e-4 * size:
        raise ValueError("The symmetry group is not flat: SimCaste mirrors the mesh across one plane.")
    P = mf.points
    d = (P - c) @ n
    on = np.abs(d) < 1e-6 * size
    if (d[~on] > 0).any() and (d[~on] < 0).any():
        raise ValueError("The mesh lies on both sides of the symmetry plane: give only one half.")
    N = len(P)
    new_idx = np.where(on, np.arange(N), N + np.cumsum(~on) - 1)
    Pm = P[~on] - 2 * d[~on, None] * n[None, :]
    pts = np.vstack([P, Pm])
    tm = new_idx[mf.tets][:, [0, 2, 1, 3]]          # mirrored and re-oriented
    tets = np.vstack([mf.tets, tm])
    tet_group = np.r_[mf.tet_group, mf.tet_group]
    tet_mid = None
    if mf.tet_mid is not None:
        mm = mf.tet_mid - 2 * (((mf.tet_mid - c) @ n)[..., None]) * n
        tet_mid = np.concatenate([mf.tet_mid, mm])
    groups = list(mf.groups)
    twin = {}
    keep = ~sel
    tris, tg = [mf.tris[keep]], [mf.tri_group[keep]]
    for gi in np.unique(mf.tri_group[keep]):
        g = mf.groups[gi]
        gs = mf.tris[mf.tri_group == gi]
        touches = bool(on[np.unique(gs)].any()) and roles.get(g.name) not in ("exterior", "wall", "lining")
        mt = new_idx[gs][:, [0, 2, 1]]
        if g.dim == 2 and roles.get(g.name) in ("driver_front", "driver_back", "port") and not touches:
            ng = Group(f"{g.name} (mirror)", 2, g.count, g.size, g.centroid - 2 * ((g.centroid - c) @ n) * n,
                       None if g.normal is None else g.normal - 2 * (g.normal @ n) * n, g.role)
            groups.append(ng)
            twin[g.name] = ng.name
            tris.append(mt)
            tg.append(np.full(len(mt), len(groups) - 1))
        else:
            twin[g.name] = g.name
            tris.append(mt)
            tg.append(np.full(len(mt), gi))
    out = MeshFile(pts, tets, tet_group, np.vstack(tris), np.concatenate(tg), groups, tet_mid, mf.path,
                   {**mf.info, "mirrored": True, "symmetry_normal": n.tolist(), "symmetry_point": c.tolist()})
    return out, twin


def driver_faces(mf: MeshFile, name: str):
    """(area m^2, centroid, unit normal pointing INTO the air) of a surface group on the air's boundary."""
    gi = mf.index(name)
    faces, _own, opp = boundary_faces(mf.tets)
    lut = face_lookup(faces)
    tri = mf.tris[mf.tri_group == gi]
    ks = [lut.get(tuple(sorted(t))) for t in tri]
    ks = [k for k in ks if k is not None]
    if not ks:
        return 0.0, mf.group(name).centroid, np.zeros(3)
    F = faces[ks]
    nout = outward_normals(mf.points, F, opp[ks])
    a = np.linalg.norm(_tri_area_normals(mf.points, F), axis=1)
    c = (a[:, None] * mf.points[F].mean(1)).sum(0) / a.sum()
    nin = -(a[:, None] * nout).sum(0)
    return float(a.sum()), c, nin / max(np.linalg.norm(nin), 1e-30)


def check(mf: MeshFile, roles: dict, drivers: dict) -> tuple[list, list]:
    """(errors, warnings) in words for a role mapping. drivers: {front/back group: driver index}."""
    err, warn = [], []
    vols = [g for g in mf.groups if g.dim == 3 and roles.get(g.name) in ("air", "porous")]
    if not vols:
        err.append("No volume is marked as air.")
    ext = [g for g in mf.groups if roles.get(g.name) == "exterior"]
    if not ext:
        err.append("No surface is marked as the exterior boundary. The mesh must include the air outside the "
                   "cabinet up to a sphere, which SimCaste turns into open space.")
    else:
        sel = np.isin(mf.tri_group, [mf.index(g.name) for g in ext])
        _c, R, dev = _sphere_fit(mf.points[np.unique(mf.tris[sel])])
        sym = any(roles.get(g.name) == "symmetry" for g in mf.groups)
        if dev > 0.01 and not sym:
            err.append(f"The exterior boundary is not a sphere (points up to {dev * 100:.1f} % off the best-fit "
                       "sphere); the exact outside-air boundary needs a sphere around the whole speaker.")
    fronts = [g for g in mf.groups if roles.get(g.name) == "driver_front"]
    if not fronts:
        err.append("No surface is marked as a driver front face.")
    for g in mf.groups:
        r = roles.get(g.name)
        if r in ("driver_front", "driver_back"):
            if g.name not in drivers:
                err.append(f"'{g.name}' has no driver chosen.")
            A, _c, _n = driver_faces(mf, g.name)
            if A <= 0:
                err.append(f"'{g.name}' is not on the boundary of the air: model each driver as a solid plug "
                           "whose faces touch the air.")
            elif A < 0.98 * g.size:
                warn.append(f"Part of '{g.name}' lies inside the air ({(1 - A / g.size) * 100:.0f} %); only the "
                            "part on the boundary moves air.")
        if r == "port":
            pass
    faces, _own, _opp = boundary_faces(mf.tets[np.isin(mf.tet_group, [mf.index(g.name) for g in vols])]
                                       if vols else mf.tets)
    tagged = {tuple(sorted(t)) for t, gi in zip(mf.tris, mf.tri_group)
              if roles.get(mf.groups[gi].name) not in (None, "ignore", "port")}
    untagged = sum(tuple(sorted(f)) not in tagged for f in faces)
    if untagged:
        warn.append(f"{untagged} boundary triangles belong to no mapped surface: they are treated as rigid walls.")
    return err, warn


# ------------------------------------------------------------------ to the solver
def to_acoustic_mesh(mf: MeshFile, roles: dict, drivers: dict, porous: dict | None = None,
                     one_sided: set | None = None):
    """AcousticMesh with SimCaste's tags. drivers: {front/back group: driver index}; porous: {volume group:
    PorousMaterial}; one_sided: driver indices whose back face is a sealed body (their back faces stay walls).
    The mesh must already be whole (mirror_symmetry first)."""
    from ..mesh.acoustic_mesh import AcousticMesh
    porous = porous or {}
    one_sided = one_sided or set()
    vol_groups = [i for i, g in enumerate(mf.groups) if g.dim == 3 and roles.get(g.name) in ("air", "porous")]
    keep = np.isin(mf.tet_group, vol_groups)
    tets = mf.tets[keep]
    region = np.zeros(len(tets), int)
    mats = []
    for i in vol_groups:
        g = mf.groups[i]
        if roles.get(g.name) == "porous":
            if g.name not in porous:
                raise ValueError(f"Porous zone '{g.name}' has no material.")
            mats.append(porous[g.name])
            region[mf.tet_group[keep] == i] = len(mats)
    faces, _own, _opp = boundary_faces(tets)
    lut = {tuple(sorted(t)): mf.groups[gi].name for t, gi in zip(mf.tris, mf.tri_group)}
    names, tag = [], np.zeros(len(faces), int)

    def tag_of(group):
        r = roles.get(group) if group else None
        if r == "exterior":
            return "outer"
        if r == "lining":
            return "lining"
        if r in ("driver_front", "driver_back") and group in drivers:
            i = int(drivers[group])
            if r == "driver_back" and i in one_sided:
                return "wall"
            return f"cone_{'front' if r == 'driver_front' else 'back'}_{i}"
        return "wall"
    for k, f in enumerate(faces):
        nm = tag_of(lut.get(tuple(sorted(f))))
        if nm not in names:
            names.append(nm)
        tag[k] = names.index(nm)
    ext = faces[tag == names.index("outer")] if "outer" in names else np.zeros((0, 3), int)
    c, R, _dev = _sphere_fit(mf.points[np.unique(ext)]) if len(ext) else (mf.points.mean(0), 0.0, 0)
    # compact nodes (volumes not used, e.g. an ignored solid)
    used = np.unique(tets)
    remap = -np.ones(len(mf.points), np.int64)
    remap[used] = np.arange(len(used))
    edge_nodes = edge_points = None
    if mf.tet_mid is not None:
        P = mf.points
        T = tets
        mids = mf.tet_mid[keep]
        straight = 0.5 * (P[T[:, _TET_EDGES[:, 0]]] + P[T[:, _TET_EDGES[:, 1]]])     # (M, 6, 3)
        d = np.linalg.norm(mids[:, :, None, :] - straight[:, None, :, :], axis=-1)
        which = d.argmin(axis=2)                                                     # mid -> edge
        rows = np.arange(len(T))[:, None]
        sm = straight[rows, which]
        moved = np.linalg.norm(mids - sm, axis=-1) > 1e-9 * max(1.0, float(np.ptp(P, axis=0).max()))
        if moved.any():
            ea = T[rows, _TET_EDGES[which, 0]][moved]
            eb = T[rows, _TET_EDGES[which, 1]][moved]
            e = np.sort(np.stack([remap[ea], remap[eb]], 1), axis=1)
            e, idx = np.unique(e, axis=0, return_index=True)
            edge_nodes, edge_points = e, mids[moved][idx]
        else:
            edge_nodes, edge_points = np.zeros((0, 2), np.int64), np.zeros((0, 3))
    h = np.linalg.norm(mf.points[tets[:, _TET_EDGES[:, 0]]] - mf.points[tets[:, _TET_EDGES[:, 1]]], axis=-1)
    info = {"route": "mesh import", "format": mf.info.get("format"), "h_max": float(h.max()),
            "h_mean": float(h.mean()), "mirrored": bool(mf.info.get("mirrored"))}
    if mf.info.get("mirrored"):       # an imported half: the solver can split the system (fem/symmetry.py)
        n_ = np.asarray(mf.info["symmetry_normal"], float)
        ax = int(np.argmax(np.abs(n_)))
        if abs(n_[ax]) > 1 - 1e-12:
            info["mirror"] = [(ax, float(mf.info["symmetry_point"][ax]))]
    m = AcousticMesh(mf.points[used], remap[tets], remap[faces], tag, names, np.asarray(c, float), float(R),
                     tet_region=region, foam_materials=mats, info=info, edge_nodes=edge_nodes,
                     edge_points=edge_points)
    if edge_nodes is not None:
        m.info["curved_edges"] = int(len(edge_nodes))
    return m


def mesh_top_frequency(mesh, c0: float = 343.2, per_wavelength: float = 5.0) -> float:
    """Highest frequency the mesh resolves with P2 elements at `per_wavelength` elements per wavelength (mean edge)."""
    return float(c0 / (per_wavelength * mesh.info.get("h_mean", 1.0)))


def port_probes(mf: MeshFile, roles: dict) -> list[dict]:
    """ProbeSpec dicts (disc, role "port") for the port-mouth groups: center, normal and the radius of a disc of
    the same area."""
    out = []
    for g in mf.groups:
        if roles.get(g.name) == "port" and g.dim == 2 and g.size > 0 and g.normal is not None:
            out.append({"name": g.name, "kind": "disc", "center": g.centroid.tolist(), "normal": g.normal.tolist(),
                        "radius": float(np.sqrt(g.size / np.pi)), "role": "port"})
    return out


# ------------------------------------------------------------------ project
def setup_project(doc, path, units: str, roles: dict, driver_of: dict, lib=None, porous_of: dict | None = None):
    """Make the document's enclosure the imported mesh: copies the file into the project, stores the mapping
    (enclosure kind "mesh") and creates one driver per mapped driver (from the front faces' position and
    direction). driver_of: {front/back group: (label, driver id)}. Returns the warnings in words."""
    from ..drivers import DriverLibrary
    from ..project.model import DriverInstance, EnclosureSpec
    lib = lib or DriverLibrary()
    mf = read(path, units)
    whole, twin = mirror_symmetry(mf, roles)
    labels = []
    for grp, (label, _did) in driver_of.items():
        if label not in labels:
            labels.append(label)
    idx = {lab: k for k, lab in enumerate(labels)}
    drivers = {g: idx[lab] for g, (lab, _d) in driver_of.items()}
    did = {lab: d for _g, (lab, d) in driver_of.items()}
    for g, t in twin.items():                       # drivers off the symmetry plane get a twin
        if t != g and g in driver_of:
            lab = driver_of[g][0] + " (mirror)"
            if lab not in idx:
                idx[lab] = len(labels)
                labels.append(lab)
                did[lab] = driver_of[g][1]
            drivers[t] = idx[lab]
    err, warn = check(whole, roles, drivers)
    if err:
        raise ValueError(" ".join(err))
    insts = []
    for k, lab in enumerate(labels):
        front = [g for g, i in drivers.items() if i == k and roles.get(g) == "driver_front"]
        back = [g for g, i in drivers.items() if i == k and roles.get(g) == "driver_back"]
        if not front:
            raise ValueError(f"Driver '{lab}' has no front face.")
        A, cf, axis = driver_faces(whole, front[0])
        drv = lib.get(did[lab])
        if abs(A - drv.Sd) > 0.1 * drv.Sd:
            warn.append(f"{lab}: its front face is {A * 1e4:.0f} cm² but the driver's Sd is {drv.Sd * 1e4:.0f} cm²; "
                        "the mesh face is what moves air.")
        t = 0.01
        if back:
            _Ab, cb, _nb = driver_faces(whole, back[0])
            t = max(abs(float((cf - cb) @ axis)), 1e-4)
        center = cf - 0.5 * t * axis
        insts.append(DriverInstance(label=lab, driver_id=did[lab], center=center.tolist(), axis=axis.tolist(),
                                    seal_radius=float(np.sqrt(A / np.pi)) + 0.005, thickness=t, cut_hole=False))
    asset = doc.add_asset(path)
    p = doc.project
    p.enclosure = EnclosureSpec(kind="mesh", asset=asset, units=units, recenter=False,
                                params={"roles": dict(roles), "drivers": {g: labels[i] for g, i in drivers.items()},
                                        "porous": dict(porous_of or {}), "format": mf.info["format"]})
    p.drivers = insts
    p.sweep.probes = [q for q in (p.sweep.probes or []) if q.get("role") != "port"] + port_probes(whole, roles)
    return warn


def porous_material(key: str):
    """A porous zone's material: a built-in foam id or "fill-<kg/m3>" (polyester fiber fill)."""
    from ..materials.damping import _material, polyester_fill
    if key.startswith("fill-"):
        return polyester_fill(float(key.split("-", 1)[1]))
    return _material(key)


def porous_choices() -> list[tuple[str, str]]:
    from ..materials.porous import BUILTIN_FOAMS
    return [(m.id, m.name) for m in BUILTIN_FOAMS] + [(f"fill-{d:g}", f"Polyester fiber fill, {d:g} kg/m³")
                                                     for d in (8, 16, 24)]


def project_mesh(doc, placements=None) -> "object":
    """The AcousticMesh of a project whose enclosure is an imported mesh (enclosure kind "mesh")."""
    p = doc.project
    enc = p.enclosure
    prm = enc.params or {}
    roles = prm.get("roles", {})
    mf = read(doc.asset_path(enc.asset), enc.units)
    whole, _twin = mirror_symmetry(mf, roles)
    labels = [d.label for d in p.drivers]
    drivers = {g: labels.index(lab) for g, lab in (prm.get("drivers") or {}).items() if lab in labels}
    one = set()
    if placements is not None:
        one = {i for i, pl in enumerate(placements) if getattr(pl, "one_sided", False)}
    porous = {g: porous_material(k) for g, k in (prm.get("porous") or {}).items()}
    from ..materials.damping import lining_spec
    if lining_spec(p) is None:                 # no lining material chosen (Damping): lined walls are bare walls
        roles = {g: ("wall" if r == "lining" else r) for g, r in roles.items()}
    return to_acoustic_mesh(whole, roles, drivers, porous, one)


def wall_surface(doc):
    """(vertices, faces) of the imported mesh's cabinet surfaces (walls, lining, drivers) for the 3D view."""
    p = doc.project
    enc = p.enclosure
    mf = read(doc.asset_path(enc.asset), enc.units)
    roles = (enc.params or {}).get("roles", {})
    whole, _twin = mirror_symmetry(mf, roles)
    show = [i for i, g in enumerate(whole.groups) if roles.get(g.name, g.role) in
            ("wall", "lining", "driver_front", "driver_back")]
    tri = whole.tris[np.isin(whole.tri_group, show)]
    used = np.unique(tri)
    remap = -np.ones(len(whole.points), np.int64)
    remap[used] = np.arange(len(used))
    return whole.points[used], remap[tri]
