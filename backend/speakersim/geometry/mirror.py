"""Mirror symmetry of the air domain (improvement plan A1, exact-geometry route).

find_planes() looks for coordinate planes through the cabinet's centre about which the tagged air domain is its own
mirror image: every face must have a partner at the mirrored place with the same area, bounding box and (mirrored)
tag, so drivers, ports, braces, horns and devices all count. build_air_mesh then meshes one half (or quarter) and
reflect() copies it across, which gives a full mesh that is mirror symmetric node by node. The solver
(fem/symmetry.py) splits its system into half-size ones on such a mesh; everything else sees an ordinary mesh.
"""
from __future__ import annotations

import os
from dataclasses import replace

import numpy as np

SYM = "symmetry_plane"          # tag of the cut faces while only a part is meshed
EDGE_SEGMENTS = (0.5, 0.7)      # netgen's segmentsperedge for a part, before its default of 1 (keep_edge_sizes)


def enabled() -> bool:
    """$SIMCASTE_SYMMETRY=off meshes and solves everything in full (for comparisons)."""
    return os.environ.get("SIMCASTE_SYMMETRY", "").strip().lower() not in ("off", "0", "no", "full")


def _flip(p, axis, at):
    q = np.array(p, float, copy=True)
    q[..., axis] = 2 * at - q[..., axis]
    return q


def partners(placements, axis, at, tol=1e-6):
    """partner[i]: the placement that is driver i's mirror image (i itself when the plane cuts it in half), or None
    when some driver has none."""
    out = []
    for pl in placements:
        fc, ax = _flip(pl.front_center, axis, at), _flip(pl.axis, axis, 0.0)
        hit = None
        for j, q in enumerate(placements):
            if (np.linalg.norm(q.front_center - fc) < tol and np.linalg.norm(np.asarray(q.axis) - ax) < 1e-7
                    and abs(q.radius - pl.radius) < tol and abs(q.seal_radius - pl.seal_radius) < tol
                    and bool(q.one_sided) == bool(pl.one_sided)):
                hit = j
                break
        if hit is None:
            return None
        out.append(hit)
    if any(out[out[i]] != i for i in range(len(out))):
        return None
    return out


def map_tag(name, partner):
    """The tag of a face's mirror image: cone_front_2 -> cone_front_<partner of 2>."""
    if name.startswith("cone_"):
        head, i = name.rsplit("_", 1)
        return f"{head}_{partner[int(i)]}"
    return name


def _faces(shape):
    rows, names = [], []
    for f in shape.faces:
        c, bb = f.center, f.bounding_box
        rows.append([c.x, c.y, c.z, f.mass, bb[0].x, bb[0].y, bb[0].z, bb[1].x, bb[1].y, bb[1].z])
        names.append(f.name or "wall")
    return np.array(rows), names


def find_planes(air, placements, center, tol=2e-6):
    """[(axis, coordinate, partner list)]: the mirror planes of the tagged air domain, at most two."""
    R, names = _faces(air)
    size = float(np.ptp(R[:, 4:10]))
    out = []
    for axis in range(3):
        at = float(center[axis])
        pt = partners(placements, axis, at)
        if pt is None:
            continue
        M = R.copy()
        M[:, axis] = 2 * at - R[:, axis]
        M[:, 4 + axis], M[:, 7 + axis] = 2 * at - R[:, 7 + axis], 2 * at - R[:, 4 + axis]
        want = [map_tag(n, pt) for n in names]
        free = np.ones(len(R), bool)
        ok = True
        for i in range(len(R)):
            d = np.abs(R - M[i])
            hit = np.where(free & (d[:, :3].max(1) < tol * max(size, 1.0)) & (d[:, 3] < 1e-5 * M[i, 3] + 1e-10)
                           & (d[:, 4:].max(1) < 1e-4 * max(size, 1.0)))[0]
            hit = [j for j in hit if names[j] == want[i]]
            if not hit:
                ok = False
                break
            free[hit[0]] = False
        if ok:
            out.append((axis, at, pt))
    return out[:2]


def cut(air, planes, center):
    """The part of the air domain on the low side of every plane, its cut faces tagged SYM."""
    import netgen.occ as occ
    lo, hi = air.bounding_box
    size = max(hi.x - lo.x, hi.y - lo.y, hi.z - lo.z)
    p0 = np.array([lo.x, lo.y, lo.z]) - 0.1 * size
    p1 = np.array([hi.x, hi.y, hi.z]) + 0.1 * size
    for axis, at, _pt in planes:
        p1[axis] = at
    # one box for all planes: two half-space cuts in a row give an empty shape (the sphere's seam lies in a plane)
    box = occ.Box(occ.Pnt(*p0), occ.Pnt(*p1))
    for f in box.faces:
        c = f.center
        for axis, at, _pt in planes:
            if abs((c.x, c.y, c.z)[axis] - at) < 1e-9:
                f.name = SYM
    return air * box


def keep_edge_sizes(part, planes):
    """Netgen puts at least `segmentsperedge` (1) elements on every edge. The cut halves the edges that cross a plane,
    which would halve the cells around them (up to 40 % more elements than the whole mesh). So the part is meshed with
    half a segment per edge, and every edge that doesn't end on a plane gets its own length as its largest cell: the
    same rule the whole domain is meshed with. (Thin gaps can need finer edges: EDGE_SEGMENTS are tried in turn.)"""
    for e in part.edges:
        bb = e.bounding_box
        hi = (bb[1].x, bb[1].y, bb[1].z)
        if not any(abs(hi[axis] - at) < 1e-6 for axis, at, _pt in planes) and e.mass > 0:
            e.maxh = float(e.mass)


def reflect(mesh, planes):
    """The full mesh from the meshed part: copied across each plane in turn, nodes on the plane shared, the cut
    faces dropped, driver tags swapped to their partners."""
    for axis, at, pt in reversed(planes):
        P = mesh.points.copy()
        sym = mesh.tris_with_tag(SYM)
        on_tri = np.abs(P[sym][:, :, axis] - at).max(axis=1) < 1e-7 if len(sym) else np.zeros(0, bool)
        on = np.zeros(len(P), bool)
        on[np.unique(sym[on_tri])] = True
        if not on.any() or (P[:, axis] > at + 1e-7).any():
            raise ValueError("the meshed part does not end on its symmetry plane")
        P[on, axis] = at
        new = np.arange(len(P))
        new[~on] = len(P) + np.arange(int((~on).sum()))
        points = np.vstack([P, _flip(P[~on], axis, at)])
        tets = np.vstack([mesh.tets, new[mesh.tets][:, [1, 0, 2, 3]]])
        # boundary triangles: without this plane's cut faces; the copy with the drivers' partners
        isym = mesh.tag_names.index(SYM)
        drop = np.zeros(len(mesh.tris), bool)
        drop[np.where(mesh.tri_tag == isym)[0][on_tri]] = True
        tris, tag = mesh.tris[~drop], mesh.tri_tag[~drop]
        names = list(mesh.tag_names)
        to = []
        for n in list(names):
            m = map_tag(n, pt)
            if m not in names:
                names.append(m)
            to.append(names.index(m))
        tag2 = np.array(to, int)[tag]
        tris = np.vstack([tris, new[tris][:, [1, 0, 2]]])
        tag = np.concatenate([tag, tag2])
        en, ep = mesh.edge_nodes, mesh.edge_points
        if en is not None and len(en):
            ep = ep.copy()
            onp = on[en].all(axis=1)
            ep[onp, axis] = at
            en = np.sort(np.vstack([en, new[en[~onp]]]), axis=1)
            ep = np.vstack([ep, _flip(ep[~onp], axis, at)])
        region = np.concatenate([mesh.tet_region, mesh.tet_region])
        mesh = replace(mesh, points=points, tets=tets, tris=tris, tri_tag=tag, tag_names=names, tet_region=region,
                       edge_nodes=en, edge_points=ep)
    # forget the cut-face tag
    if SYM in mesh.tag_names:
        i = mesh.tag_names.index(SYM)
        if (mesh.tri_tag == i).any():
            raise ValueError("cut faces left in the mirrored mesh")
        mesh.tri_tag = np.where(mesh.tri_tag > i, mesh.tri_tag - 1, mesh.tri_tag)
        mesh.tag_names = [n for n in mesh.tag_names if n != SYM]
    if mesh.edge_nodes is not None:
        mesh.info["curved_edges"] = int(len(mesh.edge_nodes))
    mesh.info["mirror"] = [(int(a), float(c)) for a, c, _ in planes]
    mesh.info["mirror_pairs"] = [any(j != i for i, j in enumerate(pt)) for _a, _c, pt in planes]
    return mesh
