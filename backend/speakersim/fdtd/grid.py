"""The FDTD grid: the enclosure as solid cubes, each cone's moving faces, the far-field surface and probe samplers.

Cells (nx, ny, nz) of size h; cell (i, j, k) spans origin + h * [i, i+1] x ... . Pressure lives at cell centers,
velocity component k on the face at the LOWER side of a cell along k (array index = that cell), so face (k, c)
separates cell c - e_k from cell c.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp

log = logging.getLogger("speakersim.fdtd")

# cut-cell walls by default (fdtd/conformal.py); SIMCASTE_CONFORMAL=off keeps the plain staircase, for comparisons
CONFORMAL = os.environ.get("SIMCASTE_CONFORMAL", "").strip().lower() not in ("off", "0", "no")


@dataclass
class ConeSide:
    """One side of one cone: the faces it moves, the velocity factor per face (v_k = u * wv) and the force weights
    on the air cells in front of them (F = sum p[air] * wf, so F = integral of p over the cone side, sign as the
    FEM: + for the front, - for the back)."""
    axis: np.ndarray       # face direction 0/1/2
    face: np.ndarray       # flat index of the face's upper cell (= index into the velocity array)
    wv: np.ndarray
    air: np.ndarray        # flat index of the air cell next to each face
    wf: np.ndarray
    area_vox: float        # projected area of the voxel faces (before scaling to Sd)
    rad: np.ndarray = None  # distance of each face from the driver axis (cone flex rings)
    layer: np.ndarray = None  # conformal grids: air between the moving surface and its cell's pressure node (m)


@dataclass
class Grid:
    solid: np.ndarray                  # bool (nx, ny, nz)
    origin: np.ndarray
    h: float
    pml: int
    cones: list                        # per placement: {"front": ConeSide, "back": ConeSide | None}
    kh: dict = field(default_factory=dict)   # far-field surface: Sp, Svx, Svy, Svz (sparse), xq, nq, aq
    cab_lo: np.ndarray = None
    cab_hi: np.ndarray = None
    log: list = field(default_factory=list)
    mat: np.ndarray = None             # uint8 material code per cell: 0 air, 1 solid, 2.. porous (media.py)
    media: list = field(default_factory=list)   # fitted porous media, code 2 + i
    cut: dict = None                   # conformal walls: cut cells {idx, coef, phi, alpha} (conformal.table)

    def __post_init__(self):
        if self.mat is None:
            self.mat = self.solid.astype(np.uint8)

    @property
    def shape(self):
        return self.solid.shape

    @property
    def ncells(self):
        return int(np.prod(self.solid.shape))

    def volume(self, target: int):
        """Sampled cells of the field volume (inside the far-field surface) for 3D pictures: about `target` points
        every d-th cube. Returns {"idx": flat cell indices, "shape", "origin" (first sample center), "spacing",
        "solid"}."""
        lo, hi = np.asarray(self.kh["lo"]), np.asarray(self.kh["hi"])
        n = np.prod(hi - lo)
        d = max(1, int(np.ceil((n / max(target, 1)) ** (1 / 3))))
        ax = [np.arange(lo[k] + d // 2, hi[k], d) for k in range(3)]
        I, J, K = np.meshgrid(*ax, indexing="ij")
        idx = np.ravel_multi_index((I.ravel(), J.ravel(), K.ravel()), self.shape)
        return {"idx": idx, "shape": tuple(len(a) for a in ax),
                "origin": self.origin + (np.array([a[0] for a in ax]) + 0.5) * self.h, "spacing": d * self.h,
                "solid": self.solid.ravel()[idx].reshape([len(a) for a in ax]),
                "porous": (self.mat.ravel()[idx] >= 2).reshape([len(a) for a in ax])}

    def centers(self, idx):
        return self.origin + (np.asarray(idx, float) + 0.5) * self.h

    def sampler(self, points):
        """Trilinear interpolation of cell-center pressure at points, ignoring solid cells: (csr npts x ncells,
        ok mask). A point is valid when its own cell is air."""
        P = np.atleast_2d(np.asarray(points, float))
        n = len(P)
        shape = np.array(self.shape)
        x = (P - self.origin) / self.h - 0.5
        i0 = np.floor(x).astype(int)
        fr = x - i0
        rows, cols, vals = [], [], []
        own = np.floor((P - self.origin) / self.h).astype(int)
        ok = np.all((own >= 0) & (own < shape), axis=1)
        ok[ok] &= ~self.solid[own[ok, 0], own[ok, 1], own[ok, 2]]
        W = np.zeros((n, 8))
        C = np.zeros((n, 8), np.int64)
        for c, (dx, dy, dz) in enumerate(np.ndindex(2, 2, 2)):
            idx = i0 + [dx, dy, dz]
            w = np.prod(np.where([dx, dy, dz], fr, 1 - fr), axis=1)
            inb = np.all((idx >= 0) & (idx < shape), axis=1)
            air = np.zeros(n, bool)
            air[inb] = ~self.solid[idx[inb, 0], idx[inb, 1], idx[inb, 2]]
            W[:, c] = np.where(air, w, 0.0)
            C[:, c] = np.where(inb, np.ravel_multi_index(np.clip(idx, 0, shape - 1).T, self.shape), 0)
        tot = W.sum(axis=1)
        ok &= tot > 0.2
        for r in np.nonzero(ok)[0]:
            keep = W[r] > 0
            rows += [r] * int(keep.sum())
            cols += list(C[r, keep])
            vals += list(W[r, keep] / tot[r])
        S = sp.csr_matrix((vals, (rows, cols)), shape=(n, self.ncells))
        return S, ok


def interior(g) -> tuple:
    """(volume m^3, wall area m^2) of the air inside the cabinet: air or porous cubes with a solid cube somewhere
    on both sides along all three axes (port tubes open at the end are left out, which is fine for the wall-loss
    estimate this feeds). The area counts the faces between those cubes and the walls."""
    solid = g.solid
    inside = ~solid
    for ax in range(3):
        fwd = np.maximum.accumulate(solid, axis=ax)
        bwd = np.flip(np.maximum.accumulate(np.flip(solid, ax), axis=ax), ax)
        inside &= fwd & bwd
    n = int(inside.sum())
    faces = 0
    for ax in range(3):
        a = [slice(None)] * 3
        b = [slice(None)] * 3
        a[ax], b[ax] = slice(None, -1), slice(1, None)
        faces += int((inside[tuple(a)] & solid[tuple(b)]).sum() + (solid[tuple(a)] & inside[tuple(b)]).sum())
    return n * g.h ** 3, faces * g.h ** 2


def _pad_to(solid, origin, h, lo, hi):
    """Embed a voxel block into the grid covering [lo, hi] (whole cells, aligned with the block)."""
    n_lo = np.maximum(0, np.ceil((origin - lo) / h).astype(int))
    top = origin + np.array(solid.shape) * h
    n_hi = np.maximum(0, np.ceil((hi - top) / h).astype(int))
    out = np.pad(solid, [(a, b) for a, b in zip(n_lo, n_hi)])
    return out, origin - n_lo * h


def _cabinet_voxels(doc, placements, h, log_):
    """(solid, origin, mesh) of the enclosure walls at cube size h, with the drivers' mounting holes cut (wizard /
    STEP boxes: mesh = their tessellation, for the conformal walls) or the STL repair's walls (imported STL models:
    mesh = None, the walls stay a staircase)."""
    from ..geometry import stl_repair as sr
    from ..project.pipeline import enclosure_geometry
    p = doc.project
    kind, geo = enclosure_geometry(doc, placements)
    if kind == "none":
        raise ValueError("the project has no enclosure yet")
    if kind == "occ":
        import trimesh
        from ..geometry.tessellate import tessellate_occ
        s = tessellate_occ(geo, maxh=max(4 * h, 0.006))
        m = trimesh.Trimesh(s.points, s.tris, process=True)
        lo, hi = m.bounds
        for pl in placements:
            lo = np.minimum(lo, pl.center - pl.seal_radius - 4 * h)
            hi = np.maximum(hi, pl.center + pl.seal_radius + 4 * h)
        solid, origin = sr.voxelize(m, h, pad_cells=2, bounds=(lo, hi))
        log_.append(f"wizard / CAD enclosure on {h * 1000:.1f} mm cubes")
        return solid, origin, m
    m = sr._clean(geo)
    holes = [(pl.center, pl.axis, pl.seal_radius - 0.005, inst.hole_depth)
             for inst, pl in zip(p.drivers, placements) if inst.cut_hole]
    solid, origin = sr._model_solid(m, h, placements, holes, p.enclosure.max_wall_thickness, log_)
    return solid, origin, None


def _cell_axes(origin, h, shape):
    return [origin[k] + (np.arange(shape[k]) + 0.5) * h for k in range(3)]


def _driver(solid, origin, h, pl, log_):
    """Put one driver into the voxels (frame disc + air pockets over the cone, as the STL repair does) and return
    (solid, plug mask, layout)."""
    from ..geometry import stl_repair as sr
    reach = max(4 * h, 0.04)
    depths = {}
    if getattr(pl, "behind", False):
        lay = sr._layout(pl, h)
        for side in (1, -1):
            if side < 0 and pl.one_sided:
                continue
            fit = sr._side_fit(solid, origin, h, pl, side, reach)
            if not fit["ok"]:
                raise ValueError(f"Driver '{pl.label}': {fit['msg']}")
            depths[side] = fit["depth"]
    else:
        # in the wall: the driver disc as thick as the FEM's (its thickness, at least two cubes)
        t = max(float(pl.thickness), 2 * h)
        lay = {"frame": (-t / 2 - 0.3 * h, t / 2 + 0.3 * h), "front": t / 2, "back": -t / 2, "plane": None,
               "pocket_end": None}
        for side in (1, -1):
            if side < 0 and pl.one_sided:
                continue
            d = sr.clearance(solid, origin, h, pl, side, reach, s_face=lay["front"] if side > 0 else lay["back"])
            open_ = np.isfinite(d)
            if open_.mean() < 0.05:
                raise ValueError(f"Driver '{pl.label}': there is solid wall {'in front of' if side > 0 else 'behind'} "
                                 f"the cone for more than {reach * 1000:.0f} mm, so it has no air to push (is another driver's horn or flange covering it, or the driver seated too deep in the wall?)")
            need = float(np.quantile(d[open_], 0.05))
            depths[side] = max(1.25 * h, need + h) if need > 0.5 * h else 0.0
    ax = _cell_axes(origin, h, solid.shape)
    g = sr.real_cone_of(pl)
    # cells near the driver only
    rr = pl.seal_radius + 2 * h
    span = max(abs(lay["frame"][0]), abs(lay["frame"][1])) + max(depths.values()) + 2 * h
    if g is not None:
        span = max(span, lay["front"] + g.depth_total + 2 * h)
        if getattr(pl, "device", None) is not None:
            span = max(span, lay["front"] + pl.device.top(g) + 2 * h)
    ext = rr + span
    sl = []
    for k in range(3):
        a = np.searchsorted(ax[k], pl.center[k] - ext)
        b = np.searchsorted(ax[k], pl.center[k] + ext)
        sl.append(slice(max(0, a), min(len(ax[k]), b)))
    X, Y, Z = np.meshgrid(ax[0][sl[0]], ax[1][sl[1]], ax[2][sl[2]], indexing="ij")
    shape_fn = _driver_shape(pl, lay, depths, h, g, exact=False)
    plug, pocket, body, parts = shape_fn(np.stack([X, Y, Z], -1))
    exact = _driver_shape(pl, lay, depths, h, g, exact=True)
    lay = {**lay, "_shape": exact, "_box": (pl.center - ext, pl.center + ext), "_sealed": None}
    if g is not None:
        shell = parts["shell"]
        if parts["plug_cells"] is not None:
            log_.append(f"driver '{pl.label}': phase plug as {int(parts['plug_cells'].sum())} cubes")
        block = solid[sl[0], sl[1], sl[2]]
        block |= plug
        block &= ~pocket
        block |= body
        # air the cubes cut off from the rest (under the dust cap, when the gap to the pole is under a cube): a
        # sealed pocket of a few cubes would be a stiff spring on the cone, so it is filled (the real gap leaks)
        from scipy import ndimage
        lab, n = ndimage.label(~block)
        if n > 1:
            edge = np.unique(np.concatenate([lab[0].ravel(), lab[-1].ravel(), lab[:, 0].ravel(), lab[:, -1].ravel(),
                                             lab[:, :, 0].ravel(), lab[:, :, -1].ravel()]))
            size = np.bincount(lab.ravel())
            small = np.nonzero(size * h ** 3 < 0.2 * g.cavity_volume())[0]   # pockets, never a box's air
            sealed = np.isin(lab, small) & ~np.isin(lab, edge) & (lab > 0)
            if sealed.any():
                block |= sealed
                body |= sealed
                shell &= ~sealed
                full_s = np.zeros(solid.shape, bool)
                full_s[sl[0], sl[1], sl[2]] = sealed
                lay["_sealed"] = full_s
                log_.append(f"driver '{pl.label}': {int(sealed.sum())} cubes of air sealed in by the cone were "
                            "filled (gap under the dust cap narrower than a cube)")
        solid[sl[0], sl[1], sl[2]] = block
        full = np.zeros(solid.shape, bool)
        full[sl[0], sl[1], sl[2]] = (plug & ~pocket) | body
        sh = np.zeros(solid.shape, bool)
        sh[sl[0], sl[1], sl[2]] = shell
        lay = {**lay, "shell": sh}
        log_.append(f"driver '{pl.label}': real cone shape on {h * 1000:.1f} mm cubes")
        return solid, full, lay
    block = solid[sl[0], sl[1], sl[2]]
    block |= plug & ~pocket
    block &= ~pocket
    solid[sl[0], sl[1], sl[2]] = block
    full = np.zeros(solid.shape, bool)
    full[sl[0], sl[1], sl[2]] = plug & ~pocket
    return solid, full, lay


def _driver_shape(pl, lay, depths, h, g, exact=False):
    """The driver's solid pieces as a function of points P (..., 3): (plug, pocket, body, parts), the grid
    composing them as ((solid | plug) & ~pocket) | body. parts: {"moving": the faces' solid (the flat disc, or the
    real cone's shell), "shell", "plug_cells"}. exact=False is the staircase's (the frame and pocket stretched by
    0.3 cube so that cube centres land on the right side); exact=True is the real shape (conformal walls), a real
    cone's shell left out of body."""
    from ..geometry import stl_repair as sr
    dl = 0.0 if exact else 0.3 * h
    fr = lay["frame"]
    if exact and fr is not None:
        fr = (fr[0] + 0.3 * h, fr[1] - (0.0 if lay["plane"] is not None else 0.3 * h))
    a = sr._unit(pl.axis)
    if g is not None:
        pts = [q for n_, seg in g.segments(n_roll=9) if n_ != "pole" for q in seg]
        prof = ([q[0] for q in pts], [q[1] for q in pts])
        th = max(g.thickness, 1.01 * h)
        r0 = pts[0][0]
        hr = max(pl.thickness, 1.5 * g.thickness, 2 * h)

    def shape(P):
        d = np.asarray(P, float) - pl.center
        s = d @ a
        r = np.linalg.norm(d - s[..., None] * a, axis=-1)
        plug = (r <= pl.seal_radius) & (s >= fr[0]) & (s <= fr[1])
        if g is None:
            pocket = np.zeros_like(plug)
            for side, depth in depths.items():
                if side > 0 and lay["plane"] is not None:
                    s0, s1 = lay["front"], lay["pocket_end"]
                elif side > 0:
                    s0, s1 = lay["front"], lay["front"] + dl + depth
                else:
                    s0, s1 = lay["back"] - dl - depth, lay["back"]
                if s1 > s0:
                    pocket |= (r <= pl.radius) & (s > s0) & (s <= s1)
            return plug, pocket, np.zeros_like(plug), {"moving": plug & ~pocket, "shell": None, "plug_cells": None}
        # the real cone as cubes: the opening through the frame (radius r_sur) is cleared, then the frame ring, the
        # cone shell (at least one cube thick) and the motor go in (geometry/cone.py, as on the 3D routes)
        z = s - lay["front"]
        zf = np.interp(r, *prof)
        lo_s = lay["back"] - dl - depths.get(-1, 0.0)
        hi_s = lay["front"] + dl + depths.get(1, 0.0)
        pocket = (r <= g.r_sur) & (s > lo_s) & (s <= hi_s)
        ring = (r > g.r_sur) & (r <= pl.seal_radius) & (z <= g.z_edge) & (z > g.z_edge - hr)
        shell = (r <= g.r_sur + 0.5 * h) & (r >= r0) & (z <= zf) & (z > zf - th)
        motor = (((r <= g.r_mag) & (z >= g.z_back) & (z <= g.z_mag_top))
                 | ((r <= g.r_seal) & (z > g.z_mag_top) & (z <= g.z_pole_top)))
        # the moving shell is about one cube thick, so hardly any cube lies wholly inside it: the conformal walls
        # keep its staircase cubes (_conformal) and take only the fixed parts from here
        body = (ring | motor) if exact else (ring | shell | motor)
        dev = getattr(pl, "device", None)
        plug_cells = None
        if dev is not None:                                   # a phase plug as cubes
            if dev.mount == "conformal":
                plug_cells = dev.contains(g, r, z)
            else:
                zb = dev.base_z(g)
                sz = z - zb
                plug_cells = (sz >= 0) & (sz <= dev.length) & (r <= dev.radius_at(sz))
            body = body | plug_cells
        return plug, pocket, body, {"moving": shell, "shell": shell, "plug_cells": plug_cells}

    return shape


def _horn_cells(solid, origin, h, pl, lay, part=None, mod=None) -> int:
    """Put a horn (geometry/horn.py) or a slotted cover (geometry/cover.py) into the grid as solid cubes, its base
    on the driver's frame plane."""
    from ..geometry import stl_repair as sr
    if part is None:
        from ..geometry import horn as mod
        part = pl.horn
    contains_world, extent = mod.contains_world, mod.extent
    front = pl.center + lay["front"] * sr._unit(pl.axis)
    lo, hi = extent(part, front, pl.axis)
    ax = _cell_axes(origin, h, solid.shape)
    sl = [slice(max(0, np.searchsorted(ax[k], lo[k] - h)), min(len(ax[k]), np.searchsorted(ax[k], hi[k] + h)))
          for k in range(3)]
    X, Y, Z = np.meshgrid(ax[0][sl[0]], ax[1][sl[1]], ax[2][sl[2]], indexing="ij")
    cells = contains_world(part, np.stack([X, Y, Z], -1), front, pl.axis, cell=h)
    solid[sl[0], sl[1], sl[2]] |= cells
    return int(cells.sum())


def _cone_faces(solid, plug, origin, h, pl, lay, n_sub=0):
    """The faces between this driver's plug and air within the cone radius, split into front and back.
    n_sub > 0 (conformal walls, flat discs): each face moves with the fraction of its area inside the cone radius
    (n_sub x n_sub samples), so the moving area is the disc's, not a staircase of whole faces."""
    from ..geometry import stl_repair as sr
    a = sr._unit(pl.axis)
    s_mid = 0.5 * (lay["front"] + lay["back"])
    air = ~solid
    g = sr.real_cone_of(pl) if "shell" in lay else None
    if g is not None:            # the moving cubes are the cone shell's; front/back by the profile, surround taper
        plug = lay["shell"]
        pts = [q for n_, seg in g.segments(n_roll=9) if n_ != "pole" for q in seg]
        prof = ([q[0] for q in pts], [q[1] for q in pts])
        th = max(g.thickness, 1.01 * h)
        r_lim = g.r_sur
    else:
        r_lim = pl.radius
    shape = np.array(solid.shape)
    sides = {1: [], -1: []}
    for k in range(3):
        lo = [slice(None)] * 3
        up = [slice(None)] * 3
        lo[k] = slice(0, shape[k] - 1)
        up[k] = slice(1, shape[k])
        A = (plug[tuple(lo)] & air[tuple(up)])      # plug below, air above: face normal +e_k into the air
        B = (plug[tuple(up)] & air[tuple(lo)])      # plug above, air below: normal -e_k
        for M, nsign in ((A, 1), (B, -1)):
            idx = np.argwhere(M)
            if not len(idx):
                continue
            upper = idx.copy()
            upper[:, k] += 1                                    # the face sits at the lower side of this cell
            fc = origin + (upper + 0.5) * h
            fc[:, k] -= 0.5 * h                                 # face centre
            dd = fc - pl.center
            ss = dd @ a
            rad = np.linalg.norm(dd - ss[:, None] * a, axis=1)
            if n_sub and g is None:
                o = [kk for kk in range(3) if kk != k]
                off = ((np.arange(n_sub) + 0.5) / n_sub - 0.5) * h
                U, V = np.meshgrid(off, off, indexing="ij")
                Q = np.repeat(fc[:, None, :], n_sub * n_sub, axis=1)
                Q[:, :, o[0]] += U.ravel()
                Q[:, :, o[1]] += V.ravel()
                dq = Q - pl.center
                sq = dq @ a
                rq = np.linalg.norm(dq - sq[..., None] * a, axis=-1)
                frac = (rq < r_lim).mean(axis=1)
            else:
                frac = (rad < r_lim).astype(float)
            inside = frac > 0
            if not inside.any():
                continue
            idx, upper, ss, rad, frac = idx[inside], upper[inside], ss[inside], rad[inside], frac[inside]
            aircell = upper if nsign > 0 else idx
            if g is not None:
                mid = lay["front"] + np.interp(rad, *prof) - 0.5 * th
                wt = g.taper(rad)
            else:
                mid = np.full(len(ss), s_mid)
                wt = frac
            for side in (1, -1):
                sel = (ss > mid) if side > 0 else (ss <= mid)
                sel &= wt > 0
                if sel.any():
                    sides[side].append((k, nsign, np.ravel_multi_index(upper[sel].T, solid.shape),
                                        np.ravel_multi_index(aircell[sel].T, solid.shape), wt[sel], rad[sel]))
    out = {}
    sd = np.pi * pl.radius ** 2
    for side in (1, -1):
        if side < 0 and pl.one_sided:
            out[side] = None
            continue
        if not sides[side]:
            raise ValueError(f"Driver '{pl.label}': the {'front' if side > 0 else 'back'} of the cone has no air "
                             "next to it on the FDTD grid (is another driver's horn or flange covering it, or the driver seated too deep in the wall?)")
        ax_, face, air_, an, wt, rr = [], [], [], [], [], []
        for k, nsign, f_, a_, w_, r_ in sides[side]:
            ax_.append(np.full(len(f_), k))
            face.append(f_)
            air_.append(a_)
            an.append(np.full(len(f_), a[k] * nsign))
            wt.append(w_)
            rr.append(r_)
        ax_, face, air_, an, wt, rr = map(np.concatenate, (ax_, face, air_, an, wt, rr))
        A_proj = float((an * wt).sum() * h * h)                # + Sd for the front, - Sd for the back
        if side * A_proj < 0.5 * sd:
            raise ValueError(f"Driver '{pl.label}': only {abs(A_proj) / sd * 100:.0f}% of the cone's "
                             f"{'front' if side > 0 else 'back'} faces air on the FDTD grid")
        scale = sd / abs(A_proj)
        out[side] = ConeSide(ax_, face, np.array([a[k] for k in ax_]) * wt * scale, air_,
                             an * wt * h * h * scale, abs(A_proj), rr)
    return out


def _conformal(solid, cab_solid, cab_mesh, origin, h, pml, placements, cones, log_, progress=None):
    """Cut cells of the built grid (fdtd/conformal.py): the same geometry tests as the staircase above (the cabinet's
    winding number, the drivers' exact discs, pockets and cones, horns, covers, plugs), super-sampled in every cube
    near a wall. Returns (Cut, new solid, cones with their moving cubes on the new solid)."""
    from . import conformal as cf
    from ..geometry.cover import front_parts
    from ..geometry import stl_repair as sr
    n = cf.N_SUB
    shape = solid.shape
    cand = cf.candidates(solid, pml + 2)
    if cab_mesh is not None:
        cab = cf.mesh_oracle(cab_mesh, origin, h, n, cand, shape)
    else:
        cabf = cab_solid.reshape(-1)

        def cab(P):                     # imported STL models: the repaired voxels' staircase
            ijk = np.clip(np.floor((P - origin) / h).astype(np.int64), 0, np.array(shape) - 1)
            return cabf[np.ravel_multi_index(ijk.T, shape)]
    parts = []
    for pl, (plug, lay) in zip(placements, cones):
        fronts = []
        for part, mod in front_parts(pl):
            front = pl.center + lay["front"] * sr._unit(pl.axis)
            lo, hi = mod.extent(part, front, pl.axis)
            fronts.append((part, mod, front, np.asarray(lo) - h, np.asarray(hi) + h))
        parts.append((pl, lay, fronts))

    def in_box(P, lo, hi):
        return np.all((P >= lo) & (P <= hi), axis=1)

    def oracle(P):
        s = cab(P)
        tag = np.full(len(P), -1, np.int8)
        for j, (pl, lay, _) in enumerate(parts):
            q = in_box(P, *lay["_box"])
            if not q.any():
                continue
            plug, pocket, body, pp = lay["_shape"](P[q])
            sj = ((s[q] | plug) & ~pocket) | body
            moving = pp["moving"]
            if "shell" in lay:                  # a real cone moves as whole cubes
                ijk = np.clip(np.floor((P[q] - origin) / h).astype(np.int64), 0, np.array(shape) - 1)
                cell = np.ravel_multi_index(ijk.T, shape)
                moving = lay["shell"].reshape(-1)[cell]
                sj |= moving
                if lay["_sealed"] is not None:
                    sj |= lay["_sealed"].reshape(-1)[cell]
            s[q] = sj
            t = tag[q]
            t[moving & sj] = j
            tag[q] = t
        for pl, lay, fronts in parts:
            for part, mod, front, lo, hi in fronts:
                q = in_box(P, lo, hi)
                if q.any():
                    s[q] |= mod.contains_world(part, P[q], front, pl.axis, cell=h)
        return s, tag

    cut = cf.fractions(oracle, solid, origin, h, n, tags=range(len(placements)), margin=pml + 2, progress=progress)
    candm = np.zeros(solid.size, bool)
    candm[cand] = True
    candm = candm.reshape(shape)
    new = []
    for j, (plug, lay) in enumerate(cones):
        mv = cut.owner[j] & cut.solid
        if "shell" in lay:
            lay = {**lay, "shell": (lay["shell"] & ~candm) | mv}
        plug = (plug & ~candm) | mv
        new.append((plug, lay))
    st = cut.stats
    log_.append(f"conformal walls: {st['cut']} cut cubes ({st['candidates']} checked, {n}^3 samples each), "
                f"{st['linked']} small ones linked, {st['split']} split by thin walls, {st['raised']} volumes raised "
                f"(+{st['added_volume_cubes']:.1f} cubes) for the time step")
    return cut, cut.solid, new


def _kh_surface(shape, origin, h, lo_c, hi_c):
    """Closed box of cell faces between cells lo_c..hi_c (index bounds, faces at lo_c and hi_c), in 2x2-face patches:
    operators from the grid fields to patch-mean face pressure and outward normal velocity."""
    nx, ny, nz = shape
    ncell = nx * ny * nz
    rows_p, cols_p, vals_p = [], [], []
    rows_v = {0: [], 1: []}
    rows_v = {k: ([], [], []) for k in range(3)}
    xq, nq, aq = [], [], []
    q0 = 0
    for k in range(3):
        o = [kk for kk in range(3) if kk != k]
        r0 = np.arange(lo_c[o[0]], hi_c[o[0]])
        r1 = np.arange(lo_c[o[1]], hi_c[o[1]])
        U, V = np.meshgrid(r0, r1, indexing="ij")
        U, V = U.ravel(), V.ravel()
        n1 = int(np.ceil(len(r1) / 2))
        pid = ((U - lo_c[o[0]]) // 2) * n1 + (V - lo_c[o[1]]) // 2
        npatch = int(pid.max()) + 1
        cnt = np.bincount(pid, minlength=npatch).astype(float)
        for plane, sgn in ((lo_c[k], -1.0), (hi_c[k], 1.0)):
            up = np.zeros((len(U), 3), int)
            up[:, k] = plane
            up[:, o[0]] = U
            up[:, o[1]] = V
            dn = up.copy()
            dn[:, k] -= 1
            fu = np.ravel_multi_index(up.T, shape)
            fd = np.ravel_multi_index(dn.T, shape)
            q = q0 + pid
            w = 1.0 / cnt[pid]
            rows_p += [q, q]
            cols_p += [fu, fd]
            vals_p += [0.5 * w, 0.5 * w]
            rows_v[k][0].append(q)
            rows_v[k][1].append(fu)
            rows_v[k][2].append(sgn * w)
            fc = origin + (up + 0.5) * h
            fc[:, k] -= 0.5 * h
            cen = np.zeros((npatch, 3))
            for c in range(3):
                cen[:, c] = np.bincount(pid, weights=fc[:, c], minlength=npatch) / cnt
            nrm = np.zeros((npatch, 3))
            nrm[:, k] = sgn
            xq.append(cen)
            nq.append(nrm)
            aq.append(cnt * h * h)
            q0 += npatch
    Sp = sp.csr_matrix((np.concatenate(vals_p), (np.concatenate(rows_p), np.concatenate(cols_p))), shape=(q0, ncell))
    Sv = []
    for k in range(3):
        r, c, v = rows_v[k]
        Sv.append(sp.csr_matrix((np.concatenate(v), (np.concatenate(r), np.concatenate(c))), shape=(q0, ncell)))
    return {"Sp": Sp, "Sv": Sv, "xq": np.vstack(xq), "nq": np.vstack(nq), "aq": np.concatenate(aq)}


def build_grid(doc, placements, h: float, margin: float | None = None, pml: int = 16, damping_band=None,
               conformal: bool | None = None, progress=None) -> Grid:
    """The project's enclosure and drivers on an FDTD grid of cube size h (m).
    damping_band: (f_lo, f_hi) to include the box damping (lining, fill) fitted over that band; None = none.
    conformal: cut-cell walls (fdtd/conformal.py); None = CONFORMAL. False gives the plain staircase.
    progress(fraction, message): optional, for the slow steps (the cut-cell walls of a big grid take a minute)."""
    log_ = []
    conformal = CONFORMAL if conformal is None else bool(conformal)
    solid0, o0, cab_mesh = _cabinet_voxels(doc, placements, h, log_)
    # the cabinet's extent (walls + drivers)
    idx = np.argwhere(solid0)
    cab_lo = o0 + idx.min(axis=0) * h
    cab_hi = o0 + (idx.max(axis=0) + 1) * h
    for pl in placements:
        cab_lo = np.minimum(cab_lo, pl.center - pl.seal_radius)
        cab_hi = np.maximum(cab_hi, pl.center + pl.seal_radius)
        from ..geometry.cover import front_parts
        for part, mod in front_parts(pl):               # a horn / slotted cover stands out of the baffle
            lo_h, hi_h = mod.extent(part, pl.front_center, pl.axis)
            cab_lo, cab_hi = np.minimum(cab_lo, lo_h), np.maximum(cab_hi, hi_h)
    margin = margin if margin is not None else max(0.03, 8 * h)
    lo = cab_lo - margin - (pml + 1) * h
    hi = cab_hi + margin + (pml + 1) * h
    solid, origin = _pad_to(solid0, o0, h, lo, hi)
    cab_solid = solid.copy() if conformal else None
    cones = []
    for pl in placements:      # a compression driver is one-sided: its front faces are the throat (engine.run)
        solid, plug, lay = _driver(solid, origin, h, pl, log_)
        cones.append((plug, lay))
    for pl, (plug, lay) in zip(placements, cones):
        from ..geometry.cover import front_parts
        for part, mod in front_parts(pl):
            n = _horn_cells(solid, origin, h, pl, lay, part, mod)
            log_.append(f"driver '{pl.label}': {dict(cover='slotted cover', plug='phase plug').get(getattr(part, 'kind', ''), 'horn')} as {n} cubes")
    cut = None
    if conformal:
        wall = None if progress is None else (
            lambda f: progress(0.9 * f, f"shaping the walls to the geometry ({100 * f:.0f} %)"))
        cut, solid, cones = _conformal(solid, cab_solid, cab_mesh, origin, h, pml, placements, cones, log_, wall)
    out = []
    for pl, (plug, lay) in zip(placements, cones):
        f = _cone_faces(solid, plug, origin, h, pl, lay, cut.stats["n_sub"] if cut is not None else 0)
        out.append({"front": f[1], "back": f[-1]})
        log_.append(f"driver '{pl.label}': {len(f[1].face)} front faces"
                    + (f", {len(f[-1].face)} back faces" if f[-1] is not None else ""))
    g = Grid(solid, origin, h, pml, out, cab_lo=cab_lo, cab_hi=cab_hi, log=log_)
    if damping_band is not None:
        from .media import add_damping
        log_ += add_damping(g, doc, [c[0] for c in cones], float(damping_band[0]), float(damping_band[1]))
    if cut is not None:
        from .conformal import source_layers, table
        if progress is not None:
            progress(0.9, "cut-cell tables")
        g.cut = table(g, cut)
        source_layers(g)
    # far-field surface halfway between the cabinet and the PML
    lo_c = np.floor((cab_lo - 0.5 * margin - origin) / h).astype(int)
    hi_c = np.ceil((cab_hi + 0.5 * margin - origin) / h).astype(int)
    lo_c = np.maximum(lo_c, pml + 1)
    hi_c = np.minimum(hi_c, np.array(solid.shape) - pml - 1)
    g.kh = _kh_surface(solid.shape, origin, h, lo_c, hi_c)
    g.kh["lo"], g.kh["hi"] = lo_c, hi_c           # the field volume (inside the far-field surface)
    log_.append(f"grid {solid.shape[0]} x {solid.shape[1]} x {solid.shape[2]} = {g.ncells / 1e6:.1f} M cells of "
                f"{h * 1000:.1f} mm; far-field surface {len(g.kh['aq'])} patches")
    return g
