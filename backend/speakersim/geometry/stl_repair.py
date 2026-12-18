"""Check and rebuild triangle meshes (STL) so the 3D mesher can use them.

Modeling programs (SketchUp in particular, which can't export STEP) write flat panels as fans of long, thin
triangles, often with hair-thin strips where boards don't quite line up, faces that fold over each other,
overlapping bodies or small gaps. The volume mesher needs a closed surface of well-shaped triangles, so the surface
is rebuilt rather than patched:

1. **voxelize**: the model is sampled on a grid of cubes (`pitch`, a few mm). A cube is solid when its center is
   inside the model (winding number along vertical rays, so overlapping bodies count as one solid); a model with
   gaps is classified by flood-filling the air from outside instead. A small seal is stamped where each driver
   goes, so its opening doesn't let the air through.
2. **surface**: the boundary squares of the solid cubes form a closed surface (a few cubes are filled first so it
   is manifold everywhere).
3. **snap**: every flat, axis-aligned panel of that surface moves onto the model's matching face, so box walls,
   ports and baffles keep their exact positions; slanted surfaces stay as fine steps.
4. **drivers**: each driver goes in exactly, at any angle (`insert_drivers`, a mesh boolean with manifold3d): a
   solid disc that seals the opening, with a shallow air pocket over each cone face that reaches through wall
   material up to where the model opens into air (slots, a hole, the face of the panel). The pocket bottoms are
   the cone faces (true Sd); a cone with no air within a few cm is reported instead.
5. **remesh**: each flat panel is filled again with well-shaped triangles of about the mesh size (constrained
   Delaunay); points on the edge between two panels are shared, so the result is closed by construction.

`check()` reports what is wrong with a mesh in plain words; `driver_fit()` checks in seconds how the drivers sit;
`rebuild()` returns the new surface and a log.
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np
from . import cone as cone_mod

REPAIR_VERSION = 3         # bump when the rebuild changes its output (keys the mesh cache)
SLIVER_ASPECT = 100.0      # longest edge / height above which a triangle counts as a sliver


class RepairError(ValueError):
    """The mesh cannot be rebuilt automatically (the message says why, in plain words)."""


# ------------------------------------------------------------------ check
def _aspect(m):
    tri = m.vertices[m.faces]
    e = np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2)
    longest = e.max(axis=1)
    h = 2 * m.area_faces / np.maximum(longest, 1e-30)
    return longest / np.maximum(h, 1e-30), e


def check(m) -> dict:
    """Diagnostics for a trimesh.Trimesh (meters). Returns counts, `problems` (plain-language list) and `ok`."""
    edges = np.sort(m.edges, axis=1)
    _u, counts = np.unique(edges, axis=0, return_counts=True)
    ar, e = _aspect(m)
    bodies = m.split(only_watertight=False)
    r = {
        "triangles": int(len(m.faces)),
        "watertight": bool(m.is_watertight),
        "open_edges": int((counts == 1).sum()),
        "non_manifold_edges": int((counts > 2).sum()),
        "bodies": int(sum(1 for b in bodies if not b.is_watertight or b.volume > 0)),   # cavities don't count
        "degenerate": int((m.area_faces < 1e-12).sum()),
        "slivers": int((ar > SLIVER_ASPECT).sum()),
        "worst_aspect": float(ar.max()) if len(ar) else 0.0,
        "tiny_edges": int((e < 2e-4).any(axis=1).sum()),
        "winding_ok": bool(m.is_winding_consistent),
        "volume_l": float(abs(m.volume)) * 1e3 if m.is_watertight else None,
    }
    probs = []
    if r["open_edges"]:
        probs.append(f"{r['open_edges']} open edges: the surface has gaps, so it doesn't enclose a solid")
    if r["non_manifold_edges"]:
        probs.append(f"{r['non_manifold_edges']} edges shared by more than two faces (faces stuck together)")
    if r["bodies"] > 1:
        probs.append(f"{r['bodies']} separate parts (where they overlap they are merged into one solid)")
    if not r["winding_ok"]:
        probs.append("some faces point the wrong way (inconsistent winding)")
    if r["degenerate"]:
        probs.append(f"{r['degenerate']} zero-area triangles")
    if r["slivers"]:
        worst = r["worst_aspect"]           # near-zero-area triangles give absurd ratios: cap what is shown
        worst = "over 10,000:1" if not np.isfinite(worst) or worst > 1e4 else f"up to {worst:,.0f}:1"
        probs.append(f"{r['slivers']} long, thin triangles ({worst}); typical of CAD and "
                     "SketchUp exports, and the 3D mesher can't build cells against them")
    r["problems"] = probs
    r["ok"] = not probs
    return r


def sliver_faces(m) -> np.ndarray:
    ar, _e = _aspect(m)
    return np.where(ar > SLIVER_ASPECT)[0]


def _clean(m):
    """Merge duplicate vertices, drop zero-area and duplicate triangles, make the winding consistent and outward."""
    import trimesh
    m = m.copy()
    m.merge_vertices(digits_vertex=7)
    m.update_faces(m.area_faces > 1e-14)
    m.update_faces(m.unique_faces())
    m.remove_unreferenced_vertices()
    trimesh.repair.fix_winding(m)
    if not m.is_watertight:
        trimesh.repair.fill_holes(m)
        trimesh.repair.fix_winding(m)
    if m.is_watertight:
        _orient_shells(m)
    return m


def _orient_shells(m, max_shells=200):
    """Point every closed shell the right way: outward for solid parts, inward for cavities (a shell inside an odd
    number of others is a cavity)."""
    import trimesh
    parts = m.split(only_watertight=False)
    if len(parts) > max_shells:
        return
    if len(parts) == 1:
        if m.volume < 0:
            m.invert()
        return
    vols = [abs(p.volume) for p in parts]
    order = np.argsort(vols)[::-1]
    fixed = []
    for i in order:
        p = parts[i]
        probe = p.vertices[:1]
        depth = sum(1 for q in fixed if abs(q.volume) > abs(p.volume) and bool(q.contains(probe)[0]))
        want_positive = depth % 2 == 0
        if (p.volume > 0) != want_positive:
            p.invert()
        fixed.append(p)
    r = trimesh.util.concatenate(fixed)
    m.vertices, m.faces = r.vertices, r.faces


# ------------------------------------------------------------------ voxel surface
def voxelize(m, pitch, pad_cells=3, bounds=None):
    """Solid voxels of a closed triangle mesh, by winding number along vertical rays through the voxel centers.

    A voxel is solid if a ray from below crosses more faces entering the solid than leaving it before reaching the
    voxel's center, so overlapping bodies count as one solid and walls keep their true thickness (to half a
    voxel). Returns (solid bool array, grid origin corner)."""
    lo, hi = (m.bounds if bounds is None else bounds)
    # the grid is shifted by a tiny odd fraction of a cube so that cube centres never fall exactly on the round
    # coordinates models are drawn at (a centre on a face would be counted on either side by rounding)
    lo = np.asarray(lo, float) - pad_cells * pitch + pitch * np.array([1.37e-4, 0.97e-4, 0.61e-4])
    hi = np.asarray(hi, float) + pad_cells * pitch
    shape = tuple(int(n) for n in np.ceil((hi - lo) / pitch))
    D = np.zeros((shape[0], shape[1], shape[2] + 1), np.int32)
    tri = np.asarray(m.vertices)[np.asarray(m.faces)]
    eps = 1e-9 * pitch
    cx = lo[0] + pitch * (np.arange(shape[0]) + 0.5)
    cy = lo[1] + pitch * (np.arange(shape[1]) + 0.5)
    for t in tri:
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = t
        det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(det) < eps * eps:
            continue                                  # vertical face: rays don't cross it
        i0 = max(0, int(np.floor((min(x0, x1, x2) - lo[0]) / pitch - 0.5)))
        i1 = min(shape[0] - 1, int(np.ceil((max(x0, x1, x2) - lo[0]) / pitch - 0.5)))
        j0 = max(0, int(np.floor((min(y0, y1, y2) - lo[1]) / pitch - 0.5)))
        j1 = min(shape[1] - 1, int(np.ceil((max(y0, y1, y2) - lo[1]) / pitch - 0.5)))
        if i1 < i0 or j1 < j0:
            continue
        X, Y = np.meshgrid(cx[i0:i1 + 1], cy[j0:j1 + 1], indexing="ij")
        l0 = ((y1 - y2) * (X - x2) + (x2 - x1) * (Y - y2)) / det
        l1 = ((y2 - y0) * (X - x2) + (x0 - x2) * (Y - y2)) / det
        l2 = 1.0 - l0 - l1
        inside = (l0 >= 0) & (l1 >= 0) & (l2 >= 0)
        if not inside.any():
            continue
        z = l0 * z0 + l1 * z1 + l2 * z2
        k = np.clip(np.ceil((z - lo[2]) / pitch - 0.5).astype(int), 0, shape[2])   # first centre above z
        sign = 1 if det < 0 else -1                   # face pointing down (det < 0 for CCW-from-above) = entering
        ii, jj = np.nonzero(inside)
        np.add.at(D, (ii + i0, jj + j0, k[ii, jj]), sign)
    W = np.cumsum(D, axis=2)[:, :, :shape[2]]
    return W != 0, lo


def _crossings(tri, lo, pitch, shape, axis):
    """Ray crossings along `axis` through every voxel center: (crossings below each center, total per ray)."""
    o = [k for k in range(3) if k != axis]
    T = tri[:, :, o + [axis]]                           # (u, v, w): rays run along w
    lo3 = np.asarray(lo, float)[o + [axis]]
    sh = (shape[o[0]], shape[o[1]], shape[axis])
    D = np.zeros((sh[0], sh[1], sh[2] + 1), np.int32)
    cu = lo3[0] + pitch * (np.arange(sh[0]) + 0.5)
    cv = lo3[1] + pitch * (np.arange(sh[1]) + 0.5)
    eps = 1e-9 * pitch
    for t in T:
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = t
        det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(det) < eps * eps:
            continue
        i0 = max(0, int(np.floor((min(x0, x1, x2) - lo3[0]) / pitch - 0.5)))
        i1 = min(sh[0] - 1, int(np.ceil((max(x0, x1, x2) - lo3[0]) / pitch - 0.5)))
        j0 = max(0, int(np.floor((min(y0, y1, y2) - lo3[1]) / pitch - 0.5)))
        j1 = min(sh[1] - 1, int(np.ceil((max(y0, y1, y2) - lo3[1]) / pitch - 0.5)))
        if i1 < i0 or j1 < j0:
            continue
        X, Y = np.meshgrid(cu[i0:i1 + 1], cv[j0:j1 + 1], indexing="ij")
        l0 = ((y1 - y2) * (X - x2) + (x2 - x1) * (Y - y2)) / det
        l1 = ((y2 - y0) * (X - x2) + (x0 - x2) * (Y - y2)) / det
        inside = (l0 >= 0) & (l1 >= 0) & (1.0 - l0 - l1 >= 0)
        if not inside.any():
            continue
        z = l0 * z0 + l1 * z1 + (1.0 - l0 - l1) * z2
        k = np.clip(np.ceil((z - lo3[2]) / pitch - 0.5).astype(int), 0, sh[2])
        ii, jj = np.nonzero(inside)
        np.add.at(D, (ii + i0, jj + j0, k[ii, jj]), 1)
    below = np.cumsum(D, axis=2)[:, :, :sh[2]]
    total = D.sum(axis=2)[:, :, None]
    inv = np.argsort(o + [axis])
    return below.transpose(inv), np.broadcast_to(total, below.shape).transpose(inv)


def fill_hollow_boards(m, solid, lo, pitch, max_wall, log=None):
    """Fill board interiors that the outside-in flood reached through gaps in the model.

    For each voxel, rays along +-x, +-y and +-z vote inside when they cross the model an odd number of times
    (a gap only spoils the rays through it). Air that most rays (4 of 6) call inside is filled, but only in
    connected pieces thinner than max_wall (board interiors); chambers and channels are never filled this way."""
    from scipy import ndimage
    log = log if log is not None else []
    tri = np.asarray(m.vertices)[np.asarray(m.faces)]
    votes = np.zeros(solid.shape, np.int8)
    for ax in range(3):
        below, total = _crossings(tri, lo, pitch, solid.shape, ax)
        votes += (below % 2 == 1).astype(np.int8)
        votes += ((total - below) % 2 == 1).astype(np.int8)
    cand = ~solid & (votes >= 4)
    if cand.any():
        lab, n = ndimage.label(cand)
        dist = ndimage.distance_transform_edt(~solid) * pitch
        thick = ndimage.maximum(dist, lab, index=np.arange(1, n + 1))
        keep = np.where(thick <= 0.5 * max_wall + 0.5 * pitch)[0] + 1
        if len(keep):
            fill = np.isin(lab, keep)
            log.append(f"filled the inside of hollow boards ({fill.sum() * pitch ** 3 * 1e3:.2f} L of wood the "
                       "model's gaps had let the air into)")
            solid = solid | fill
    # surface cubes that only touch a solid board's face from outside (their centres are outside) made the board a
    # cube too thick, more than the wall snapping can pull back: drop them. Cubes of single-sheet walls (no solid
    # core beside them) stay, so those walls keep their thickness.
    core = solid & (votes >= 4)
    skin = solid & (votes <= 1) & ndimage.binary_dilation(core)
    if skin.any():
        solid = solid & ~skin
    return solid


def _bad_configs():
    """For each of the 256 fillings of a 2x2x2 block of voxels: True if the surface around its center would not be
    manifold (the solid voxels, or the empty ones, are not face-connected inside the block)."""
    nb = {i: [j for j in range(8) if bin(i ^ j).count("1") == 1] for i in range(8)}

    def comps(cells):
        cells, n = set(cells), 0
        while cells:
            stack = [cells.pop()]
            n += 1
            while stack:
                c = stack.pop()
                for d in nb[c]:
                    if d in cells:
                        cells.remove(d)
                        stack.append(d)
        return n
    out = np.zeros(256, bool)
    for cfg in range(256):
        sol = [i for i in range(8) if cfg >> i & 1]
        emp = [i for i in range(8) if not cfg >> i & 1]
        out[cfg] = bool(sol and emp) and (comps(sol) > 1 or comps(emp) > 1)
    return out


def make_manifold(solid, rounds=20):
    """Fill the few voxels needed so that the boundary of `solid` is a manifold surface (no two solid voxels
    touching only along an edge or at a corner, and likewise for the empty ones)."""
    bad = _bad_configs()
    s = np.pad(solid, 1)
    for _ in range(rounds):
        cfg = np.zeros(tuple(n - 1 for n in s.shape), np.uint8)
        for i in range(8):
            dx, dy, dz = i & 1, i >> 1 & 1, i >> 2 & 1
            cfg |= (s[dx:dx + cfg.shape[0], dy:dy + cfg.shape[1], dz:dz + cfg.shape[2]].astype(np.uint8) << i)
        hit = bad[cfg]
        if not hit.any():
            break
        for i in range(8):
            dx, dy, dz = i & 1, i >> 1 & 1, i >> 2 & 1
            s[dx:dx + cfg.shape[0], dy:dy + cfg.shape[1], dz:dz + cfg.shape[2]] |= hit
    return s[1:-1, 1:-1, 1:-1]


def voxel_surface(solid, origin, pitch):
    """Closed, manifold surface of a voxel solid: its boundary squares, two triangles each, normals pointing out
    of the solid. Returns (vertices, faces)."""
    nx, ny, nz = solid.shape
    s = np.pad(solid, 1)
    corner = lambda i, j, k: (i * (ny + 1) + j) * (nz + 1) + k    # noqa: E731
    quads = []
    for ax in range(3):
        a = np.moveaxis(s, ax, 0)
        plus = a[:-1] & ~a[1:]                    # solid below, empty above: normal +ax at plane index
        minus = ~a[:-1] & a[1:]
        for mask, sign in ((plus, 1), (minus, -1)):
            p, u, v = np.nonzero(mask)
            u, v = u - 1, v - 1                   # undo the padding (plane index p already equals grid plane)
            if ax == 0:
                c = [(p, u, v), (p, u + 1, v), (p, u + 1, v + 1), (p, u, v + 1)]           # y then z: +x
            elif ax == 1:
                c = [(u, p, v), (u, p, v + 1), (u + 1, p, v + 1), (u + 1, p, v)]           # z then x: +y
            else:
                c = [(u, v, p), (u + 1, v, p), (u + 1, v + 1, p), (u, v + 1, p)]           # x then y: +z
            ids = np.stack([corner(*cc) for cc in c], axis=1)
            if sign < 0:
                ids = ids[:, ::-1]
            quads.append(ids)
    Q = np.concatenate(quads)
    F = np.concatenate([Q[:, [0, 1, 2]], Q[:, [0, 2, 3]]])
    used, F = np.unique(F, return_inverse=True)
    F = F.reshape(-1, 3)
    i = used // ((ny + 1) * (nz + 1))
    j = used // (nz + 1) % (ny + 1)
    k = used % (nz + 1)
    V = np.asarray(origin, float) + pitch * np.stack([i, j, k], axis=1)
    return V, F


def snap_to_model(V, F, model, pitch, log=None, skip=None):
    """Move the flat, axis-aligned panels of a voxel surface onto the model's own faces.

    Voxel walls sit up to half a voxel from the real ones. Each voxel panel (all its squares on one grid plane,
    facing one way) is moved to the plane of the model face that faces the same way, lies within 0.75 voxel and
    overlaps it most. A vertex only moves along the normals of the panels it belongs to, so every panel stays flat;
    snaps that would fold a triangle or shrink an edge below a quarter voxel are undone."""
    import trimesh
    log = log if log is not None else []
    V = np.asarray(V, float)
    F = np.asarray(F)
    vm = trimesh.Trimesh(V, F, process=False)
    fn = vm.face_normals
    ax = np.argmax(np.abs(fn), axis=1)
    sg = np.sign(fn[np.arange(len(F)), ax]).astype(int)
    skip = np.zeros(len(F), bool) if skip is None else np.asarray(skip, bool)
    groups = _panels(vm, ax * 2 + (sg > 0) + 6 * skip)
    lab = np.empty(len(F), int)
    for gi, g in enumerate(groups):
        lab[g] = gi
    pax = np.array([ax[g[0]] for g in groups])
    psg = np.array([sg[g[0]] for g in groups])
    pc = np.array([V[F[g[0], 0], pax[i]] for i, g in enumerate(groups)])
    pskip = np.array([skip[g[0]] for g in groups])
    # the model's axis-aligned faces
    mn = model.face_normals
    mc = model.triangles_center
    tri = np.asarray(model.vertices)[np.asarray(model.faces)]
    target = pc.copy()
    for k in range(3):
        for s_ in (-1, 1):
            sel = np.where(mn[:, k] * s_ > 0.9999)[0]
            if not len(sel):
                continue
            o = [d for d in range(3) if d != k]
            flo = tri[sel][:, :, o].min(axis=1)
            fhi = tri[sel][:, :, o].max(axis=1)
            fcoord = mc[sel, k]
            farea = model.area_faces[sel]
            for gi in np.where((pax == k) & (psg == s_) & ~pskip)[0]:
                g = groups[gi]
                pts = V[np.unique(F[g])][:, o]
                lo, hi = pts.min(axis=0), pts.max(axis=0)
                near = np.abs(fcoord - pc[gi]) < 0.75 * pitch
                if not near.any():
                    continue
                ov = np.clip(np.minimum(hi, fhi) - np.maximum(lo, flo), 0, None).prod(axis=1)
                w = np.where(near, np.minimum(ov, farea * 2), 0.0)
                if w.max() <= 0:
                    continue
                # the plane carrying the most overlap
                cands = np.unique(np.round(fcoord[w > 0] / (1e-3 * pitch)))
                best, bw = None, 0.0
                for c in cands:
                    tot = w[np.round(fcoord / (1e-3 * pitch)) == c].sum()
                    if tot > bw:
                        best, bw = c * 1e-3 * pitch, tot
                target[gi] = best
    vpan = defaultdict(set)
    for f, l in zip(F, lab):
        for x in f:
            vpan[x].add(l)
    active = np.ones(len(groups), bool)
    n0 = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    for _ in range(10):
        W = V.copy()
        for x, ps in vpan.items():
            for k in range(3):
                ts = [target[p] for p in ps if pax[p] == k and active[p]]
                if ts:
                    W[x, k] = ts[0] if len(ts) == 1 or np.allclose(ts, ts[0]) else V[x, k]
        n1 = np.cross(W[F[:, 1]] - W[F[:, 0]], W[F[:, 2]] - W[F[:, 0]])
        e = np.linalg.norm(W[F] - np.roll(W[F], 1, axis=1), axis=2).min(axis=1)
        bad = np.where((np.einsum("ij,ij->i", n0, n1) <= 0) | (e < 0.25 * pitch))[0]
        if not len(bad):
            break
        for f in F[bad]:
            for x in f:
                for p in vpan[x]:
                    active[p] = False
    moved = int((active & (np.abs(target - pc) > 1e-9)).sum())
    if moved:
        log.append(f"moved {moved} voxel panels onto the model's faces")
    return W


# ------------------------------------------------------------------ panel remesh
def _panels(m, cls, angle_deg=0.5, dist=2e-4):
    """Group faces into flat panels: connected through edges, same normal (within angle_deg), same plane (within
    dist) and the same class. Returns a list of face-index arrays."""
    import scipy.sparse as sp
    from scipy.sparse.csgraph import connected_components
    n = m.face_normals
    adj = m.face_adjacency
    c = m.triangles_center
    same = np.einsum("ij,ij->i", n[adj[:, 0]], n[adj[:, 1]]) > np.cos(np.radians(angle_deg))
    same &= np.abs(np.einsum("ij,ij->i", c[adj[:, 1]] - c[adj[:, 0]], n[adj[:, 0]])) < dist
    same &= cls[adj[:, 0]] == cls[adj[:, 1]]
    nf = len(m.faces)
    A = sp.coo_matrix((np.ones(int(same.sum())), (adj[same, 0], adj[same, 1])), shape=(nf, nf))
    _k, lab = connected_components(A, directed=False)
    order = np.argsort(lab, kind="stable")
    cuts = np.nonzero(np.diff(lab[order]))[0] + 1
    return np.split(order, cuts)


def _loops(directed_edges):
    """Chain directed boundary edges (a, b) into closed loops (interior on the left)."""
    out_of = defaultdict(list)
    for a, b in directed_edges:
        out_of[a].append(b)
    used = set()
    loops = []
    for a, b in directed_edges:
        if (a, b) in used:
            continue
        loop = [a]
        used.add((a, b))
        cur = b
        guard = 0
        while cur != a and guard < 100000:
            loop.append(cur)
            nxt = [x for x in out_of[cur] if (cur, x) not in used]
            if not nxt:
                return None
            used.add((cur, nxt[0]))
            cur = nxt[0]
            guard += 1
        if cur != a:
            return None
        loops.append(loop)
    return loops


def _panel_boundaries(m, lab):
    """Directed boundary edges of every panel (interior on the left), as {panel: [(a, b), ...]}."""
    F = np.asarray(m.faces)
    E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    L = np.concatenate([lab, lab, lab])
    key = np.stack([L, E.min(axis=1), E.max(axis=1)], axis=1)
    _u, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    b = cnt[inv.ravel()] == 1
    out = defaultdict(list)
    for (a, c), l in zip(E[b].tolist(), L[b].tolist()):
        out[l].append((a, c))
    return out


def _straight_vertices(m, lab, V):
    """Vertices in the middle of a straight run of edges between the same two panels: the panels on both sides can
    leave them out together, so a long edge made of many short pieces becomes one."""
    F = np.asarray(m.faces)
    E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    L = np.concatenate([lab, lab, lab])
    k = E.min(axis=1).astype(np.int64) * len(V) + E.max(axis=1)
    o = np.argsort(k, kind="stable")
    k, E, L = k[o], E[o], L[o]
    first = np.r_[True, k[1:] != k[:-1]]
    idx = np.nonzero(first)[0]
    pairs = []
    for s0, s1 in zip(idx, np.r_[idx[1:], len(k)]):
        if s1 - s0 == 2 and L[s0] != L[s0 + 1]:
            pairs.append((E[s0, 0], E[s0, 1], min(L[s0], L[s0 + 1]), max(L[s0], L[s0 + 1])))
    deg = defaultdict(list)
    for a, b, p, q in pairs:
        deg[a].append((b, p, q))
        deg[b].append((a, p, q))
    keep = np.ones(len(V), bool)
    for v, lst in deg.items():
        if len(lst) == 2 and lst[0][1:] == lst[1][1:]:
            d1, d2 = V[lst[0][0]] - V[v], V[lst[1][0]] - V[v]
            c = float(d1 @ d2) / max(np.linalg.norm(d1) * np.linalg.norm(d2), 1e-300)
            if c < -1 + 1e-9:
                keep[v] = False
    return keep


def remesh_panels(m, h, cls=None, log=None, keep_facets=None):
    """Re-triangulate every flat panel with well-shaped triangles of size about h (see the module docstring).

    Every edge on a panel boundary is divided into the same points for the panels on both sides, and those points
    are kept exactly, so the panels fit together without gaps. Straight runs of short edges between the same two
    panels are treated as one edge. The result carries metadata["cls"] (each triangle's class).
    keep_facets: mask of faces on curved surfaces made of facets (real cones): their one- or two-triangle panels
    are not split up."""
    import trimesh
    log = log if log is not None else []
    cls = np.zeros(len(m.faces), int) if cls is None else np.asarray(cls)
    V = np.asarray(m.vertices, float)
    groups = _panels(m, cls)
    lab = np.empty(len(m.faces), int)
    for gi, g in enumerate(groups):
        lab[g] = gi
    bnds = _panel_boundaries(m, lab)
    keep = _straight_vertices(m, lab, V)
    area = np.bincount(lab, m.area_faces, minlength=len(groups))
    # point spacing: 0.7 h, finer beside narrow panels so their triangles stay well-shaped
    narrow = {}
    for gi, g in enumerate(groups):
        ids = np.unique(m.faces[g])
        width = area[gi] / max(np.linalg.norm(np.ptp(V[ids], axis=0)), 1e-12)
        narrow[gi] = float(np.clip(2.0 * width, 2e-3, 0.7 * h))
        if keep_facets is not None and len(g) <= 2 and keep_facets[g].all():   # a facet of a real cone / motor
            narrow[gi] = 0.7 * h
    for _attempt in range(4):
        spacing = defaultdict(lambda: 0.7 * h)
        loops_of = {}
        for gi in range(len(groups)):
            loops = _loops(bnds.get(gi, []))
            if loops:
                loops = [lp if len([x for x in lp if keep[x]]) < 3 else [x for x in lp if keep[x]] for lp in loops]
                for lp in loops:
                    for i in range(len(lp)):
                        a, b = lp[i], lp[(i + 1) % len(lp)]
                        key = (min(a, b), max(a, b))
                        spacing[key] = min(spacing[key], narrow[gi])
            loops_of[gi] = loops
        P = [v for v in V]
        cache = {}

        def edge_points(a, b):
            key = (min(a, b), max(a, b))
            if key not in cache:
                L = np.linalg.norm(V[key[1]] - V[key[0]])
                n = max(1, int(np.ceil(L / spacing[key])))
                ids = [key[0]]
                for k in range(1, n):
                    P.append(V[key[0]] + (V[key[1]] - V[key[0]]) * (k / n))
                    ids.append(len(P) - 1)
                cache[key] = ids + [key[1]]
            ids = cache[key]
            return ids if a == key[0] else ids[::-1]

        out_faces, failed, owner, refit = [], 0, [], False
        for gi, g in enumerate(groups):
            loops = loops_of[gi]
            nrm = (m.face_normals[g] * m.area_faces[g, None]).sum(axis=0)
            nn = np.linalg.norm(nrm)
            nrm = nrm / nn if nn > 0 else np.full(3, np.nan)
            res = _mesh_panel(loops, edge_points, P, nrm, h, float(area[gi])) if loops else None
            if res is None:
                verts = np.unique(m.faces[g])
                if not keep[verts].all():             # its triangles need every vertex: keep them, try again
                    keep[verts] = True
                    refit = True
                if len(g) > 1 or _aspect_one(V, m.faces[g[0]]) > 8:
                    failed += len(g)
                n0 = len(out_faces)
                for f in m.faces[g]:
                    out_faces.extend(_split_tri(f, edge_points, P))
                owner += [-1 - gi] * (len(out_faces) - n0)
                continue
            out_faces.extend(res)
            owner += [gi] * len(res)
        if not refit:
            break
    if failed:
        log.append(f"kept {failed} triangles of panels that could not be rebuilt")
    res = trimesh.Trimesh(np.array(P), np.array(out_faces, dtype=np.int64), process=False)
    owner = np.array(owner)
    u = res.unique_faces()
    res.update_faces(u)
    owner = owner[u]
    res.remove_unreferenced_vertices()
    res.metadata["panel"] = owner                    # panel index (negative: kept original triangles)
    pidx = np.where(owner >= 0, owner, -1 - owner)
    res.metadata["cls"] = np.array([cls[groups[p][0]] for p in pidx], int) if len(pidx) else np.zeros(0, int)
    log.append(f"rebuilt {len(groups)} flat panels with {len(res.faces):,} well-shaped triangles")
    return res


def _aspect_one(V, f):
    t = V[f]
    e = np.linalg.norm(t - np.roll(t, 1, axis=0), axis=1)
    area = 0.5 * np.linalg.norm(np.cross(t[1] - t[0], t[2] - t[0]))
    return e.max() / max(2 * area / e.max(), 1e-30)


def _split_tri(f, edge_points, P):
    """A triangle whose edges are subdivided: fan it from its centroid so it conforms to its neighbors."""
    ring = []
    for a, b in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
        ring += edge_points(a, b)[:-1]
    if len(ring) == 3:
        return [list(f)]
    P.append(np.mean([P[i] for i in ring], axis=0))
    c = len(P) - 1
    return [[ring[i], ring[(i + 1) % len(ring)], c] for i in range(len(ring))]


def _inside(pts, S0, S1):
    """Even-odd point-in-polygon for many points against boundary segments S0 -> S1 (2D)."""
    x0, y0, x1, y1 = S0[:, 0], S0[:, 1], S1[:, 0], S1[:, 1]
    out = np.zeros(len(pts), bool)
    step = max(1, 4_000_000 // max(len(S0), 1))
    for c in range(0, len(pts), step):
        x, y = pts[c:c + step, 0:1], pts[c:c + step, 1:2]
        cross = (y0 > y) != (y1 > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            xi = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
        out[c:c + step] = ((cross & (x < xi)).sum(axis=1) % 2) == 1
    return out


def _seg_dist(pts, S0, S1):
    """Distance from each point to the nearest segment (2D)."""
    E = S1 - S0
    L2 = np.maximum(np.einsum("ij,ij->i", E, E), 1e-300)
    out = np.full(len(pts), np.inf)
    step = max(1, 2_000_000 // max(len(S0), 1))
    for c in range(0, len(pts), step):
        q = pts[c:c + step, None, :]
        w = np.clip(np.einsum("pij,ij->pi", q - S0[None], E) / L2, 0.0, 1.0)
        d = np.linalg.norm(S0[None] + w[..., None] * E[None] - q, axis=2)
        out[c:c + step] = d.min(axis=1)
    return out


def _mesh_panel(loops, edge_points, P, nrm, h, target_area):
    """Fill one flat panel bounded by `loops` with well-shaped triangles: its boundary points stay exactly as given
    (they are shared with the neighboring panels), interior points sit on a hexagonal grid of spacing h, and the
    whole is a Delaunay triangulation in which any boundary segment it misses is restored by edge flips, clipped
    to the panel. Returns triangles as global point ids, or None."""
    from scipy.spatial import Delaunay, QhullError
    a = np.array([1.0, 0.0, 0.0]) if abs(nrm[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(nrm, a); u /= np.linalg.norm(u)
    v = np.cross(nrm, u)
    origin = P[loops[0][0]]
    gids, xy, segs = [], [], []
    for loop in loops:
        start = len(gids)
        for i in range(len(loop)):
            ids = edge_points(loop[i], loop[(i + 1) % len(loop)])
            for k in range(len(ids) - 1):
                gids.append(ids[k])
                d = P[ids[k]] - origin
                xy.append((float(d @ u), float(d @ v)))
        n = len(gids) - start
        segs += [(start + k, start + (k + 1) % n) for k in range(n)]
    # a boundary may pass through one point twice (two corners touching): use each point once
    first = {}
    loc = [first.setdefault(gid_, k) for k, gid_ in enumerate(gids)]
    B_all = np.array(xy)
    S0 = B_all[[s_[0] for s_ in segs]]
    S1 = B_all[[s_[1] for s_ in segs]]
    keep = sorted(set(loc))
    remap = {k: i for i, k in enumerate(keep)}
    segs = [(remap[loc[i]], remap[loc[j]]) for i, j in segs]
    gids = [gids[k] for k in keep]
    B = B_all[keep]
    if not np.all(np.isfinite(B)) or not np.all(np.isfinite(nrm)):
        return None
    lo, hi = B.min(axis=0), B.max(axis=0)
    dy = h * np.sqrt(3) / 2
    ys = np.arange(lo[1] + dy / 2, hi[1], dy)
    G = np.array([(x + (0.5 * h if r % 2 else 0.0), y) for r, y in enumerate(ys)
                  for x in np.arange(lo[0] + h / 2, hi[0], h)]).reshape(-1, 2)
    if len(G):
        G = G[_inside(G, S0, S1)]
    if len(G):
        G = G[_seg_dist(G, S0, S1) > 0.6 * h]
    pts = np.vstack([B, G]) if len(G) else B
    try:
        tri = Delaunay(pts).simplices
    except (QhullError, ValueError):
        return None
    tri = _recover_edges(pts, tri, segs)
    if tri is None:
        return None
    tp = pts[tri]
    d1, d2 = tp[:, 1] - tp[:, 0], tp[:, 2] - tp[:, 0]
    a2 = np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0])
    lmax = np.max(np.linalg.norm(tp - np.roll(tp, 1, axis=1), axis=2), axis=1)
    tri = tri[a2 > 1e-6 * lmax ** 2]                 # flat triangles along collinear boundary points
    tri = tri[_inside(pts[tri].mean(axis=1), S0, S1)]
    if not len(tri):
        return None
    gid = np.array(gids + [0] * len(G))
    # accept only an exact fill: every boundary segment used once, every inner edge twice, same area
    use = defaultdict(int)
    for t in tri:
        for i, j in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            use[(min(i, j), max(i, j))] += 1
    bset = {(min(i, j), max(i, j)) for i, j in segs if i != j}
    if any(use.get(e, 0) != 1 for e in bset) or any(c != (1 if e in bset else 2) for e, c in use.items()):
        return None
    tp = pts[tri]
    d1, d2 = tp[:, 1] - tp[:, 0], tp[:, 2] - tp[:, 0]
    area = 0.5 * np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]).sum()
    if abs(area - target_area) > 0.01 * target_area + 1e-10:
        return None
    for k in range(len(G)):
        P.append(origin + G[k, 0] * u + G[k, 1] * v)
        gid[len(B) + k] = len(P) - 1
    out = gid[tri]
    p0, p1, p2 = (np.array([P[i] for i in out[:, c]]) for c in range(3))
    flip = np.einsum("ij,j->i", np.cross(p1 - p0, p2 - p0), nrm) < 0
    out[flip] = out[flip][:, ::-1]
    return out.tolist()


def _orient2d(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _crosses(p, q, a, b):
    """Do segments pq and ab cross at an interior point of both?"""
    d1, d2 = _orient2d(a, b, p), _orient2d(a, b, q)
    d3, d4 = _orient2d(p, q, a), _orient2d(p, q, b)
    return d1 * d2 < 0 and d3 * d4 < 0


def _recover_edges(pts, tri, segs, max_flips=20000):
    """Make every segment (i, j) in segs an edge of the triangulation by flipping the edges that cross it
    (Sloan 1993). Returns the new triangles, or None if it does not converge."""
    T = [list(t) for t in tri]
    e2t = defaultdict(set)
    for k, t in enumerate(T):
        for i in range(3):
            e2t[frozenset((t[i], t[(i + 1) % 3]))].add(k)
    flips = 0
    for a, b in segs:
        if frozenset((a, b)) in e2t and e2t[frozenset((a, b))]:
            continue
        pa, pb = pts[a], pts[b]
        # edges crossing ab: walk all triangles around a and onwards (simple global scan is fine at panel size)
        queue = [e for e, ts in e2t.items() if ts and len(e) == 2 and a not in e and b not in e
                 and _crosses(pts[min(e)], pts[max(e)], pa, pb)]
        stall = 0
        while queue:
            e = queue.pop(0)
            ts = list(e2t.get(e, ()))
            if len(ts) != 2:
                continue
            i, j = tuple(e)
            t0, t1 = T[ts[0]], T[ts[1]]
            k0 = [x for x in t0 if x not in e][0]
            k1 = [x for x in t1 if x not in e][0]
            # the quad k0-i-k1-j must be strictly convex to flip
            if _crosses(pts[k0], pts[k1], pts[i], pts[j]):
                for t in ts:
                    tt = T[t]
                    for m_ in range(3):
                        e2t[frozenset((tt[m_], tt[(m_ + 1) % 3]))].discard(t)
                T[ts[0]] = [k0, i, k1]
                T[ts[1]] = [k0, k1, j]
                for t in ts:
                    tt = T[t]
                    for m_ in range(3):
                        e2t[frozenset((tt[m_], tt[(m_ + 1) % 3]))].add(t)
                flips += 1
                ne = frozenset((k0, k1))
                if a not in ne and b not in ne and _crosses(pts[k0], pts[k1], pa, pb):
                    queue.append(ne)
                stall = 0
            else:
                queue.append(e)
                stall += 1
                if stall > 2 * len(queue) + 10:
                    return None
            if flips > max_flips:
                return None
        if not e2t.get(frozenset((a, b))):
            return None
    return np.array(T)


# ------------------------------------------------------------------ all together
def auto_pitch(m, wall=None):
    """Voxel size: 6 mm (axis-aligned walls are snapped back to the model, so this only sets how finely slanted
    surfaces are followed), coarser for big models (at most ~20 million cubes), finer than a quarter of the
    thinnest wall when that is known."""
    ext = np.ptp(np.asarray(m.vertices), axis=0) + 0.02
    p = max(0.006, float(np.prod(ext) / 20e6) ** (1 / 3))
    if wall:
        p = min(p, max(0.0015, wall / 4))
    return float(np.ceil(p * 2e4) / 2e4)          # round up to 0.05 mm


def plug_thickness(pl, pitch):
    """Thickness of the exact driver disc (its cone faces sit at center +- half of it)."""
    return max(float(pl.thickness), 4.0 * pitch)


BEHIND_GAP = 1.25     # pitches of air between a behind-the-panel cone and the panel (the cone's own recess)
BEHIND_EMBED = 0.75   # pitches the frame of a behind-the-panel driver presses into the panel, to seal against it


def _layout(pl, pitch):
    """Where one driver's exact disc sits along its axis (distances from pl.center): the frame span, the front and
    back cone faces and, for a driver mounted behind a panel, the mounting plane and the end of the front pocket.

    In the wall (default): the disc fills its own opening in the wall, cone faces at +- half the plug thickness.
    Behind a panel (pl.behind): the frame face lies on the mounting plane, center + thickness / 2 along the axis,
    against the back of the panel; the cone sits a small gap behind it and fires through the panel's openings, and
    the panel itself is left as modeled."""
    t = plug_thickness(pl, pitch)
    dl = 0.3 * pitch
    if getattr(pl, "behind", False):
        plane = float(pl.thickness) / 2
        front = plane - BEHIND_GAP * pitch
        back = front - t
        return {"frame": (back - dl, plane + BEHIND_EMBED * pitch), "front": front, "back": back,
                "plane": plane, "pocket_end": plane + (BEHIND_EMBED + 0.1) * pitch}
    return {"frame": (-t / 2 - dl, t / 2 + dl), "front": t / 2, "back": -t / 2, "plane": None, "pocket_end": None}


def _plug_mask(lo, pitch, shape, placements):
    """Voxels that seal each driver's opening while the model is classified and surfaced: a disc a little smaller
    than the exact driver, so none of it shows once the exact driver is put in (see insert_drivers)."""
    from .stl_builder import _cylinder_mask, _grid_centers
    axes = _grid_centers(lo, pitch, shape)
    plug = np.zeros(shape, dtype=bool)
    for pl in placements:
        lay = _layout(pl, pitch)
        s0, s1 = (lay["back"] + 0.6 * pitch, lay["plane"] + 0.1 * pitch) if lay["plane"] is not None \
            else (-0.9 * pitch, 0.9 * pitch)
        plug |= _cylinder_mask(axes, pl.center, _unit(pl.axis), max(pl.seal_radius - pitch, pl.radius), s0, s1)
    return plug


def _unit(v):
    v = np.asarray(v, float)
    return v / (np.linalg.norm(v) or 1.0)


def _frame(axis):
    """Unit vectors (u, v, a), right-handed, a along the axis."""
    a = _unit(axis)
    t = np.array([1.0, 0.0, 0.0]) if abs(a[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(a, t)
    u /= np.linalg.norm(u)
    return u, np.cross(a, u), a


def _disc_points(radius, step):
    """Points (u, v) on a disc, about `step` apart."""
    n = max(3, int(np.ceil(radius / step)))
    g = np.linspace(-radius, radius, 2 * n + 1)
    U, W = np.meshgrid(g, g, indexing="ij")
    keep = U ** 2 + W ** 2 <= radius ** 2
    return np.stack([U[keep], W[keep]], axis=1)


def _march(solid, origin, pitch, base, direction, depth, want_air=True):
    """For each base point, the distance along `direction` (within `depth`) to the first air (want_air) or solid
    voxel; inf when there is none."""
    steps = np.arange(0.0, depth + 1e-12, pitch / 4)
    out = np.full(len(base), np.inf)
    shape = np.array(solid.shape)
    for d in steps[::-1]:
        p = base + d * direction
        idx = np.floor((p - origin) / pitch).astype(int)
        ok = np.all((idx >= 0) & (idx < shape), axis=1)
        hit = np.full(len(p), want_air)
        hit[ok] = ~solid[idx[ok, 0], idx[ok, 1], idx[ok, 2]] if want_air else solid[idx[ok, 0], idx[ok, 1], idx[ok, 2]]
        out[hit] = d
    return out


def clearance(solid, origin, pitch, pl, side, depth, s_face=None):
    """How far air is from each point of one cone face: distances (one per sample point, inf when no air within
    `depth`) measured outwards from just past the frame face. side = +1 front, -1 back; s_face: where that face
    starts along the axis (default: the cone face of the driver's layout)."""
    u, v, a = _frame(pl.axis)
    if s_face is None:
        lay = _layout(pl, pitch)
        s_face = lay["front"] if side > 0 else lay["back"]
    uv = _disc_points(pl.radius * 0.98, pitch / 2)
    base = pl.center + uv[:, :1] * u + uv[:, 1:] * v + (s_face + side * 0.3 * pitch) * a
    return _march(solid, origin, pitch, base, side * a, depth)


def _behind_fit(solid, origin, pitch, pl, lay):
    """For a driver mounted behind a panel: (share of the cone area that sees air through the panel, gap in m
    between the frame face and the panel, inf when there is no panel in front of the frame)."""
    u, v, a = _frame(pl.axis)
    open_ = clearance(solid, origin, pitch, pl, 1, 0.5 * pitch, s_face=lay["pocket_end"] - 0.3 * pitch)
    frac = float(np.isfinite(open_).mean())         # cone area right in front of an opening
    rr = 0.5 * (pl.radius + pl.seal_radius)
    th = np.linspace(0, 2 * np.pi, 96, endpoint=False)
    ring = pl.center + rr * (np.cos(th)[:, None] * u + np.sin(th)[:, None] * v)
    start = lay["plane"] - BEHIND_EMBED * pitch
    hit = _march(solid, origin, pitch, ring + start * a, a, 0.04, want_air=False)
    near = hit[np.isfinite(hit)]
    if len(near) < 0.2 * len(hit):
        return frac, np.inf
    return frac, max(0.0, float(np.median(near)) - BEHIND_EMBED * pitch)


def _side_fit(solid, origin, pitch, pl, side, reach):
    """How one side of one cone meets the air: dict(ok, depth (pocket depth, m), frac (share of the cone area that
    opens into air beyond the pocket), lay, msg)."""
    name = "front" if side > 0 else "back"
    lay = _layout(pl, pitch)
    if side > 0 and lay["plane"] is not None:
        frac, gap = _behind_fit(solid, origin, pitch, pl, lay)
        depth = lay["pocket_end"] - lay["front"]
        if not np.isfinite(gap):
            return {"ok": False, "lay": lay, "depth": depth, "frac": frac,
                    "msg": "it is set to mount behind a panel, but there is no panel against its frame. Click "
                           "'Seat against the panel', or set Mounting to 'In the wall'."}
        if gap > 1.5 * pitch:
            return {"ok": False, "lay": lay, "depth": depth, "frac": frac,
                    "msg": f"its frame is {gap * 1000:.0f} mm away from the panel in front of it, so air would leak "
                           "round the frame. Click 'Seat against the panel'."}
        if frac < 0.05:
            return {"ok": False, "lay": lay, "depth": depth, "frac": frac,
                    "msg": "the panel in front of the cone has no openings (slots, holes) for it to fire through. "
                           "Check the position, or set Mounting to 'In the wall'."}
        return {"ok": True, "lay": lay, "depth": depth, "frac": frac,
                "msg": f"front of the cone sits behind the panel and fires through its openings "
                       f"({frac * 100:.0f}% of the cone area faces them)"}
    d = clearance(solid, origin, pitch, pl, side, reach)
    open_ = np.isfinite(d)
    if open_.mean() < 0.05:
        where = "in front of" if side > 0 else "behind"
        return {"ok": False, "lay": lay, "depth": reach, "frac": 0.0,
                "msg": f"there is solid wall {where} the cone for more than {reach * 1000:.0f} mm, so the {name} of "
                       f"the cone has no air to push. Move the driver {'forward' if side > 0 else 'back'} (or use "
                       "'Seat on the nearest wall'), mount it behind the panel, or turn on 'Cut a mounting hole'."}
    need = float(np.quantile(d[open_], 0.05))
    depth = max(1.25 * pitch, need + 1.0 * pitch)
    frac = float((d <= depth).mean())
    if need < 0.5 * pitch and frac > 0.95:
        msg = f"{name} of the cone faces open air"
    else:
        msg = f"{name} of the cone gets a {depth * 1000:.0f} mm air gap cut in front of it"
        if frac < 0.95:
            msg += f"; {frac * 100:.0f}% of the cone area opens into air beyond it (slots, holes)"
    return {"ok": True, "lay": lay, "depth": depth, "frac": frac, "msg": msg}


def real_cone_of(pl):
    """The placement's curved cone (geometry/cone.py) when the STL route should build it: in-the-wall drivers only
    (a driver behind a panel keeps the flat disc)."""
    g = getattr(pl, "cone", None)
    return None if g is None or getattr(pl, "behind", False) else g


def _cyl_manifold(center, axis, radius, s0, s1, n):
    import manifold3d as mf
    u, v, a = _frame(axis)
    c = mf.Manifold.cylinder(float(s1 - s0), float(radius), float(radius), int(n))
    M = np.column_stack([u, v, a, np.asarray(center, float) + s0 * a])
    return c.transform(M)


def _segments(radius, h):
    return int(np.clip(np.ceil(2 * np.pi * radius / min(0.012, h)), 48, 192))


def _equal_area(radius, n):
    """Radius of the regular n-gon with the area of the circle."""
    return radius * np.sqrt(2 * np.pi / (n * np.sin(2 * np.pi / n)))


def insert_drivers(V, F, placements, solid, origin, pitch, h, log):
    """Put each driver into the surface (V, F) exactly, whatever its angle: a solid disc (the frame, radius
    seal_radius) with a shallow air pocket over each cone face so the cone always faces air (see _layout).

    In the wall: the disc seals the driver's opening, and the pockets reach through any wall material in front of
    the cone up to where the model opens into air (slots, a hole, the face of a panel); a cone buried deeper than
    that is reported. Behind a panel: the frame presses against the back of the panel and the front pocket is the
    cone's own recess, so the panel and its slots stay exactly as modeled.

    Returns (V, F, cls): cls is 0 for walls, 1 + 2i the front of driver i's cone, 2 + 2i its back."""
    import manifold3d as mf
    if not len(placements):
        return V, F, np.zeros(len(F), int)
    body = mf.Manifold(mf.Mesh64(vert_properties=np.asarray(V, np.float64), tri_verts=np.asarray(F, np.uint64)))
    if body.status() != mf.Error.NoError:
        raise RepairError(f"The rebuilt surface could not be prepared for the drivers ({body.status().name}).")
    reach = max(4 * pitch, 0.04)
    dl = 0.3 * pitch
    pockets, cones, bodies = [], [], []
    for i, pl in enumerate(placements):
        lay = _layout(pl, pitch)
        body = body + _cyl_manifold(pl.center, pl.axis, pl.seal_radius, *lay["frame"], _segments(pl.seal_radius, h))
        from .cover import front_parts
        for part, mod in front_parts(pl):              # a horn / slotted cover on the baffle: one more solid
            hf = np.asarray(pl.center, float) + lay["front"] * _unit(pl.axis)
            bodies.append(mod.manifold_body(part, hf, pl.axis, _segments(mod.outer_radius(part), h)))
        g = real_cone_of(pl)
        if g is not None:
            span = []
            for side in (1, -1):
                fit = _side_fit(solid, origin, pitch, pl, side, reach)
                if not fit["ok"]:
                    raise RepairError(f"Driver '{pl.label}': {fit['msg']}")
                span.append(fit["depth"])
                cones.append((i, side, fit["depth"], fit))
            # the opening through the frame (radius r_sur, through any wall in front up to air, and past the frame's
            # back into the box), then the frame ring the surround is glued to, the cone shell and the motor
            step = float(np.clip(0.25 * pl.radius, 0.006, 0.02))   # cone facets, as the OCC route sizes the cone faces
            nc = _segments(g.r_sur, min(h, step))
            front = np.asarray(pl.center, float) + lay["front"] * _unit(pl.axis)
            pockets.append(_cyl_manifold(pl.center, pl.axis, g.r_sur / np.cos(np.pi / nc),
                                         lay["back"] - dl - span[1], lay["front"] + dl + span[0], nc))
            hr = max(pl.thickness, 1.5 * g.thickness, 2 * pitch)
            ring = (_cyl_manifold(front, pl.axis, pl.seal_radius, g.z_edge - hr, g.z_edge, _segments(pl.seal_radius, h))
                    - _cyl_manifold(front, pl.axis, g.r_sur, g.z_edge - hr - 1e-3, g.z_edge + 1e-3, nc))
            shell, motor = cone_mod.manifold_body(g, front, pl.axis, nc, min(h / 2, step), rim_overlap=0.5 * pitch)
            bodies += [ring, shell, motor]
            if getattr(pl, "device", None) is not None:          # a phase plug: one more solid of revolution
                bodies += [cone_mod.manifold_revolve(P, front, pl.axis, nc) for P in pl.device.polygons(g)]
            continue
        nc = _segments(pl.radius, h)
        rc = _equal_area(pl.radius, nc)
        for side in (1, -1):
            if side < 0 and pl.one_sided:
                continue
            fit = _side_fit(solid, origin, pitch, pl, side, reach)
            if not fit["ok"]:
                raise RepairError(f"Driver '{pl.label}': {fit['msg']}")
            depth = fit["depth"]
            if side > 0 and lay["plane"] is not None:
                s_in, s_out = lay["front"], lay["pocket_end"]
            elif side > 0:
                s_in, s_out = lay["front"], lay["front"] + dl + depth
            else:
                s_in, s_out = lay["back"] - dl - depth, lay["back"]
            pockets.append(_cyl_manifold(pl.center, pl.axis, rc, s_in, s_out, nc))
            cones.append((i, side, depth, fit))
    for p in pockets:
        body = body - p
    for b in bodies:
        body = body + b
    if body.status() != mf.Error.NoError or body.is_empty():
        raise RepairError("Putting the drivers into the rebuilt surface failed. Try a different repair resolution.")
    mm = body.to_mesh64()
    V2 = np.asarray(mm.vert_properties, float)[:, :3]
    F2 = np.asarray(mm.tri_verts, np.int64)
    # cone faces: the bottoms of the pockets (flat, facing along the axis, inside the cone)
    cls = np.zeros(len(F2), int)
    T = V2[F2]
    cen = T.mean(axis=1)
    nrm = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-300
    for i, side, depth, fit in cones:
        pl = placements[i]
        a = _unit(pl.axis)
        g = real_cone_of(pl)
        if g is not None:
            front = np.asarray(pl.center, float) + fit["lay"]["front"] * a
            hit = cone_mod.classify_faces(g, front, a, cen, nrm) == side
            cls[hit] = (1 if side > 0 else 2) + 2 * i
            log.append(f"driver '{pl.label}': real cone shape ({'front' if side > 0 else 'back'}, "
                       f"{int(hit.sum())} triangles)")
            continue
        s_face = fit["lay"]["front"] if side > 0 else fit["lay"]["back"]
        d = cen - pl.center
        sa = d @ a
        r = np.linalg.norm(d - sa[:, None] * a, axis=1)
        sel = (np.abs(sa - s_face) < 1e-6) & (nrm @ a * side > 0.999) & (r < pl.radius * 1.02)
        cls[sel] = (1 if side > 0 else 2) + 2 * i
        if side > 0 and fit["lay"]["plane"] is not None:
            log.append(f"driver '{pl.label}': {fit['msg']}")
            continue
        what = "front" if side > 0 else "back"
        msg = f"driver '{pl.label}': {what} of the cone faces air through a {depth * 1000:.1f} mm gap"
        if fit["frac"] < 0.95:
            msg += f" ({fit['frac'] * 100:.0f}% of the cone area sees open air beyond it, e.g. through slots)"
        log.append(msg)
    return V2, F2, cls


def _driver_body_faces(V, F, placements, pitch):
    """Faces of the real cones' revolved bodies (shell, motor, the opening through the frame): faceted curved
    surfaces, kept as they are by the panel rebuild."""
    out = np.zeros(len(F), bool)
    cen = np.asarray(V)[np.asarray(F)].mean(axis=1)
    for pl in placements:
        g = real_cone_of(pl)
        if g is None:
            continue
        a = _unit(pl.axis)
        d = cen - pl.center
        s = d @ a
        r = np.linalg.norm(d - s[:, None] * a, axis=1)
        top = plug_thickness(pl, pitch) / 2 + max(4 * pitch, 0.04) + pitch
        if getattr(pl, "device", None) is not None:
            top = max(top, plug_thickness(pl, pitch) / 2 + pl.device.top(g) + pitch)
        out |= (r <= g.r_sur * 1.05 + 1e-3) & (s <= top) & (s >= plug_thickness(pl, pitch) / 2 + g.z_back - 1e-3)
    return out


def _cone_shell_check(out, placements, log):
    """A cone pocket that ended up sealed inside the wall forms its own tiny closed shell: report it."""
    import trimesh
    cls = out.metadata["cls"]
    comp = trimesh.graph.connected_component_labels(out.face_adjacency, node_count=len(out.faces))
    for i, pl in enumerate(placements):
        for c, what in ((1 + 2 * i, "front"), (2 + 2 * i, "back")):
            sel = cls == c
            if not sel.any():
                continue
            k = np.bincount(comp[sel]).argmax()
            shell = out.submesh([np.nonzero(comp == k)[0]], append=True)
            cone = float(out.area_faces[sel].sum())
            if abs(shell.volume) < 0.05 * cone ** 1.5:
                raise RepairError(f"Driver '{pl.label}': the {what} of the cone is sealed inside a wall (its air "
                                  "pocket doesn't reach open air). Move the driver so that side faces air.")


def _model_solid(m, pitch, placements, holes, max_wall, log):
    """Voxels of the (cleaned) model's walls, with mounting holes cut; the grid has room around every driver."""
    from .stl_builder import classify_solid
    lo, hi = m.bounds
    for pl in placements:
        lo = np.minimum(lo, pl.center - pl.seal_radius - 0.05)
        hi = np.maximum(hi, pl.center + pl.seal_radius + 0.05)
    if m.is_watertight:
        solid, origin = voxelize(m, pitch, bounds=(lo, hi))
        log.append(f"sampled the closed model on {pitch * 1000:.2f} mm cubes")
    else:
        r = check(m)
        solid, origin, _axes = classify_solid(m, [], pitch, max_wall, bounds=(lo, hi),
                                              plugs=lambda o, shape: _plug_mask(o, pitch, shape, placements))
        log.append(f"the model has {r['open_edges']} open edges (gaps); gaps smaller than {pitch * 1000:.1f} mm "
                   "were bridged by filling the air from outside")
        solid = fill_hollow_boards(m, solid, origin, pitch, max_wall, log)
    if holes:
        from .stl_builder import _cylinder_mask, _grid_centers
        axes = _grid_centers(origin, pitch, solid.shape)
        for c, a, r, length in holes:
            solid &= ~_cylinder_mask(axes, np.asarray(c, float), _unit(a), r, -length / 2, length / 2)
    return solid, origin


def driver_fit(m, placements, pitch=None, holes=(), max_wall=0.03):
    """Quick check (seconds, no meshing) of how each driver sits in an STL model: for each side of each cone,
    whether it faces air and through how big a gap. Returns [(label, ok, message)]."""
    m = _clean(m)
    pitch = pitch or auto_pitch(m)
    solid, origin = _model_solid(m, pitch, list(placements), holes, max_wall, [])
    out = []
    reach = max(4 * pitch, 0.04)
    for pl in placements:
        for side in (1, -1):
            if side < 0 and pl.one_sided:
                continue
            fit = _side_fit(solid, origin, pitch, pl, side, reach)
            out.append((pl.label, fit["ok"], fit["msg"]))
    return out


def rebuild(m, h=0.03, pitch=None, placements=(), holes=(), max_wall=0.03, progress=None):
    """Rebuilt, mesher-ready surface of mesh m (meters): a trimesh with outward normals and metadata["cls"] per
    triangle (0 wall, 1 + 2i front of driver i's piston, 2 + 2i its back), plus a log of what was done.

    h is the size of the new triangles, pitch the voxel size (auto_pitch when None). holes: mounting holes to cut
    through the walls before the drivers go in, as (center, axis, radius, length) like occ_builder.cut_hole.
    Drivers are put in exactly at any angle (insert_drivers). Raises RepairError when the model can't be turned
    into a solid or a driver has no air on one side."""
    import trimesh

    log = []
    step = progress or (lambda msg: None)
    placements = list(placements or [])
    if not len(m.faces):
        raise RepairError("The file contains no triangles.")
    step("checking the model")
    vol0 = float(abs(m.volume)) if m.is_watertight else None
    m = _clean(m)
    pitch = pitch or auto_pitch(m)
    step("filling the model with cubes")
    solid, origin = _model_solid(m, pitch, placements, holes, max_wall, log)
    model_solid = solid.copy()                         # the walls alone: where the cones find air
    if placements:
        solid |= _plug_mask(origin, pitch, solid.shape, placements)
    if not solid.any():
        raise RepairError("The model doesn't enclose any solid material. Check that the walls have thickness "
                          "(in SketchUp, each board should be a solid group).")
    solid = make_manifold(solid)
    step("building the surface")
    V, F = voxel_surface(solid, origin, pitch)
    step("aligning the walls with the model")
    V = snap_to_model(V, F, m, pitch, log)
    tags = np.zeros(len(F), int)
    if placements:
        step("putting the drivers in")
        V, F, tags = insert_drivers(V, F, placements, model_solid, origin, pitch, h, log)
        facets = _driver_body_faces(V, F, placements, pitch)
    surf = trimesh.Trimesh(V, F, process=False)
    step("rebuilding the panels")
    out = remesh_panels(surf, h, tags, log, keep_facets=facets if placements else None)
    if not out.is_watertight:
        raise RepairError("The rebuilt surface isn't closed (an internal check failed). Try a different repair "
                          "resolution.")
    if vol0:
        vol = float(abs(out.volume))
        log.append(f"solid volume {vol * 1e3:.2f} L (model {vol0 * 1e3:.2f} L)")
    for i, pl in enumerate(placements):
        if not (out.metadata["cls"] == 1 + 2 * i).any():
            raise RepairError(f"Driver '{pl.label}': its cone face could not be placed in the rebuilt surface. "
                              "Check that the driver sits in a wall of the box.")
    if placements:
        _cone_shell_check(out, placements, log)
    return out, log
