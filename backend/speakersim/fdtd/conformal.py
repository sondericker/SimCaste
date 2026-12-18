"""Conformal (cut-cell) walls for the transient solver.

A staircase grid puts every wall on a cube face, so a curved or tilted wall (a horn throat, a round hole, a cone
recess) is off by up to half a cube, which moves radiation masses and resonances by percent. Here the cubes a wall
cuts keep their real air volume and open face areas, in the finite-volume form of the staggered scheme:

    rho dv_f / dt = -(p_c - p_d) / h                        (unchanged: velocity per unit area)
    phi_c dp_c / dt = -rho c^2 / h sum_f +- alpha_f v_f      (air volume fraction phi, open face fraction alpha)

The main kernels keep the whole-cube update (phi = alpha = 1); a sparse pass over the cut cells only (engine
_Stepper._cut_p, the same in NumPy, numba, CUDA and Metal) turns it into the one above. Each cut cell has one row,
p_c += kappa sum_q coef_q v_q: it undoes the main kernel's divergence of the cube and puts in the finite-volume flux
(table()). The bandwidth-bound kernels are untouched, the cut cells are a thin shell (a few % of the cubes), and grids
without cut cells step exactly as before.

Small cubes. A cube with less than PHI_MIN of air is linked to the air neighbour across its most open face (cell
linking): the two share one pressure and one air volume, and the group's outer faces carry its flux (the linked
cube's row computes the same new pressure as its master's, which is then copied over it so that rounding can't part
them). Making small cubes solid
instead (plain merging) closes their faces, and along a tilted narrow duct that blocks so much of the flow that the
modes drop by 6 %; linked, they are within 0.3 %.

Stability. With E = sum_g Phi_g p_g^2 / (2 rho c^2) + sum_f alpha_f rho v_f^2 / 2 (g the cubes or linked groups,
f the faces between them) the scheme is the usual leapfrog of a symmetric operator, whose largest eigenvalue is at
most 2 max_g S_g (c / h)^2 with S_g = sum_f alpha_f / Phi_g over the group's outer faces to other air; a whole cube
has S = 6. So the time step of the uniform grid stays stable when every group has S <= 6; a group above that gets
its volume raised to sum alpha / 6 (a small, logged volume error).

Fractions come from the same geometry tests that make the staircase (the cabinet's winding number, the drivers'
discs and pockets, horns, covers and plugs), super-sampled N_SUB^3 times in every cube near a wall. A face's open
fraction is where the sub-samples on both sides of it are air, so a wall can never leak through a face. A cube
whose air falls apart into pieces (a wall thinner than a cube inside it) keeps its largest piece only.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

log = logging.getLogger("speakersim.fdtd")

N_SUB = 4          # sub-samples per cube edge
PHI_MIN = 0.3      # cubes with less air than this are linked to a neighbour
S_MAX = 6.0        # sum of open face fractions / air volume of a whole cube (the uniform grid's time step)
CHUNK = 40_000     # cubes per oracle call
SAMPLE_WORKERS = max(1, min(8, (__import__('os').cpu_count() or 2) - 1))   # threads for the sampling
FACE_RULE = "and"  # a face's open fraction: "and" = where both sides' sub-samples are air; "mean" = their mean


@dataclass
class Cut:
    """Result of fractions(): the new solid mask and the cut cells."""
    solid: np.ndarray        # bool grid: cubes that are solid after merging
    idx: np.ndarray          # flat indices of the cut cells (air, sorted)
    alpha: np.ndarray        # (m, 6) open fractions of each cut cell's faces: lo x, hi x, lo y, hi y, lo z, hi z
    phi: np.ndarray          # (m,) air volume of the cell's group (a master and the small cubes linked to it)
    owner: dict              # {tag: bool grid} solid cubes holding sub-samples the oracle tagged (a moving cone)
    stats: dict
    master: np.ndarray = None   # (m,) row of each cut cell's group master (itself unless linked)
    same: np.ndarray = None     # (m, 6) faces inside the cell's linked group


def candidates(solid: np.ndarray, margin: int = 1) -> np.ndarray:
    """Cubes whose 3 x 3 x 3 neighbourhood has both solid and air (where a wall can cut), away from the grid's
    outer `margin` layers. Returns flat indices (sorted)."""
    from scipy import ndimage
    mx = ndimage.maximum_filter(solid, size=3, mode="nearest")
    mn = ndimage.minimum_filter(solid, size=3, mode="nearest")
    c = mx != mn
    if margin:
        c[:margin] = c[-margin:] = False
        c[:, :margin] = c[:, -margin:] = False
        c[:, :, :margin] = c[:, :, -margin:] = False
    return np.flatnonzero(c)


def _points(ijk, origin, h, n):
    off = (np.arange(n) + 0.5) / n
    O = np.stack(np.meshgrid(off, off, off, indexing="ij"), -1)            # (n, n, n, 3)
    return origin + (ijk[:, None, None, None, :] + O[None]) * h            # (m, n, n, n, 3)


def sample(oracle, idx, shape, origin, h, n=N_SUB, tags=(), progress=None):
    """Air sub-samples (m, n, n, n) of the cubes idx, and {tag: (m,) bool} for cubes with a sub-sample the oracle
    tagged. oracle(P (N, 3)) -> solid (N,) bool, or (solid, tag (N,) int, -1 = none)."""
    m = len(idx)
    air = np.zeros((m, n, n, n), bool)
    own = {t: np.zeros(m, bool) for t in tags}
    ijk = np.array(np.unravel_index(idx, shape)).T

    def one(a):
        b = min(m, a + CHUNK)
        P = _points(ijk[a:b], origin, h, n).reshape(-1, 3)
        r = oracle(P)
        if isinstance(r, tuple):
            s, tg = r
            tg = np.asarray(tg).reshape(b - a, -1)
            for t in tags:
                own[t][a:b] = (tg == t).any(axis=1)
        else:
            s = r
        air[a:b] = ~np.asarray(s, bool).reshape(b - a, n, n, n)
        return b - a

    starts = range(0, m, CHUNK)
    workers = min(SAMPLE_WORKERS, len(starts))
    done = 0
    if workers <= 1:
        for a in starts:
            done += one(a)
            if progress is not None:
                progress(done / max(m, 1))
    else:       # the oracle is NumPy work on disjoint chunks (most of it releases the GIL); results are identical
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(workers) as ex:
            for fut in as_completed([ex.submit(one, a) for a in starts]):
                done += fut.result()
                if progress is not None:
                    progress(done / max(m, 1))
    return air, own


def _largest_piece(air):
    """Keep each cube's largest connected (6-neighbour) piece of air sub-samples; only cubes where a line along an
    axis meets air, solid, air (a wall thinner than the cube) are labelled."""
    sus = np.zeros(len(air), bool)
    for k in (1, 2, 3):
        fwd = np.maximum.accumulate(air, axis=k)
        bwd = np.flip(np.maximum.accumulate(np.flip(air, k), axis=k), k)
        sus |= (fwd & ~air & bwd).any(axis=(1, 2, 3))
    s = np.flatnonzero(sus)
    if not len(s):
        return air, 0
    A = air[s]
    n = A.shape[1]
    big = n ** 3
    lab = np.where(A, np.arange(big).reshape(1, n, n, n), big)
    while True:
        new = lab.copy()
        for k in (1, 2, 3):
            for sh in (1, -1):
                nb = np.roll(lab, sh, axis=k)
                edge = [slice(None)] * 4
                edge[k] = 0 if sh == 1 else n - 1
                nb[tuple(edge)] = big
                new = np.minimum(new, nb)
        new = np.where(A, new, big)
        if np.array_equal(new, lab):
            break
        lab = new
    out = air.copy()
    split = 0
    for r in range(len(s)):
        L = lab[r][A[r]]
        u, c = np.unique(L, return_counts=True)
        if len(u) > 1:
            split += 1
            out[s[r]] = lab[r] == u[np.argmax(c)]
    return out, split


def fractions(oracle, solid0: np.ndarray, origin, h: float, n: int = N_SUB, tags=(), margin: int = 1,
              progress=None) -> Cut:
    """Cut cells of the geometry `oracle` near the staircase solid0 (whose walls the oracle's are within a cube of).
    Cubes away from solid0's walls keep solid0's value."""
    shape = solid0.shape
    st = np.array([shape[1] * shape[2], shape[2], 1], np.int64)
    cand = candidates(solid0, margin)
    air, own_c = sample(oracle, cand, shape, origin, h, n, tags, progress=progress)
    air, split = _largest_piece(air)
    flat0 = solid0.ravel()

    # the set E: candidates and their six neighbours (whose shared faces may be cut)
    nb = [cand + s * st[k] for k in range(3) for s in (-1, 1)]
    E = np.unique(np.concatenate([cand] + nb))
    pc = np.searchsorted(cand, E)
    pc[pc >= len(cand)] = 0
    is_c = cand[pc] == E
    phi = np.where(flat0[E], 0.0, 1.0)
    phi[is_c] = air[pc[is_c]].mean(axis=(1, 2, 3))

    def layer(cells, k, top):
        """(N, n, n) air sub-samples of `cells` on their face at the low (top=False) or high side along k."""
        p = np.searchsorted(cand, cells)
        p[p >= len(cand)] = 0
        c = cand[p] == cells
        out = np.repeat(~flat0[cells][:, None, None], n * n, axis=1).reshape(-1, n, n)
        if c.any():
            sl = [slice(None)] * 4
            sl[k + 1] = n - 1 if top else 0
            out[c] = air[p[c]][tuple(sl)]
        return out

    alpha = np.ones((len(E), 6))
    for k in range(3):
        lo_nb, hi_nb = E - st[k], E + st[k]
        for j, a_, b_ in ((2 * k, layer(E, k, False), layer(lo_nb, k, True)),
                          (2 * k + 1, layer(E, k, True), layer(hi_nb, k, False))):
            both = (a_ & b_).mean(axis=(1, 2))
            if FACE_RULE == "and":
                alpha[:, j] = both
            else:   # the mean of the two sides where they overlap (no opening where either side is solid all over)
                alpha[:, j] = np.where(both > 0, 0.5 * (a_.mean(axis=(1, 2)) + b_.mean(axis=(1, 2))), 0.0)

    # which cubes are air: E cubes by their volume (candidates) or solid0 (the rest); small cut cubes are linked to the
    # air neighbour across their most open face (one pressure for both, the group's outer faces carrying the flux)
    big = ~flat0[E]
    big[is_c] = phi[is_c] >= PHI_MIN
    nbi = np.stack([E + s * st[k] for k in range(3) for s in (-1, 1)], 1)           # (|E|, 6) neighbour cubes
    pE = np.searchsorted(E, nbi)
    pE[pE >= len(E)] = 0
    inE = E[pE] == nbi
    nb_big = np.where(inE, big[pE], ~flat0[nbi])
    master = np.arange(len(E))
    small = np.flatnonzero(is_c & ~big & (phi > 0))
    a = np.where(nb_big[small] & inE[small], alpha[small], -1.0)
    f = np.argmax(a, axis=1)
    ok = a[np.arange(len(small)), f] > 0
    master[small[ok]] = pE[small[ok], f[ok]]
    lost = float(phi[small[~ok]].sum())
    air_e = big.copy()
    air_e[small[ok]] = True
    nb_air = np.where(inE, air_e[pE], ~flat0[nbi])
    same = inE & nb_air & (master[pE] == master[:, None])            # faces inside a linked group
    vol = np.zeros(len(E))
    np.add.at(vol, master[air_e], phi[air_e])
    # faces to solid cubes carry no flux (v = 0 there, or a source's prescribed v at full weight): alpha_eff = 1
    a_eff = np.where(nb_air, alpha, 1.0)
    S = np.zeros(len(E))
    np.add.at(S, master[air_e], np.where(nb_air & ~same, alpha, 0.0)[air_e].sum(axis=1))
    raise_ = big & (S > S_MAX * vol + 1e-12)
    added = float((S[raise_] / S_MAX - vol[raise_]).sum())
    vol = np.where(raise_, S / S_MAX, vol)
    gcut = big & (np.abs(vol - 1) > 1e-6)                             # groups (by master) that differ from a cube
    rowcut = air_e & ((np.abs(a_eff - 1) > 1e-6) & ~same).any(axis=1)
    np.logical_or.at(gcut, master[rowcut], True)
    np.logical_or.at(gcut, master[small[ok]], True)
    rows = air_e & gcut[master]
    rows &= ~((nbi < 0) | (nbi >= flat0.size)).any(axis=1)
    r = np.flatnonzero(rows)
    pos = -np.ones(len(E), np.int64)
    pos[r] = np.arange(len(r))
    mrow = pos[master[r]]
    keep = mrow >= 0
    r, mrow = r[keep], mrow[keep]
    pos[:] = -1
    pos[r] = np.arange(len(r))
    mrow = pos[master[r]]

    solid = solid0.copy()
    sf = solid.reshape(-1)
    sf[E] = ~air_e
    owner = {}
    for t in tags:
        o = np.zeros(flat0.size, bool)
        o[cand[own_c[t]]] = True
        owner[t] = o.reshape(shape) & solid
    stats = {"candidates": int(len(cand)), "cut": int(len(r)), "linked": int(ok.sum()), "split": split,
             "lost_volume_cubes": lost, "added_volume_cubes": added, "raised": int(raise_.sum()),
             "air_volume_change_cubes": float(vol[big].sum() - np.where(flat0[E], 0.0, 1.0).sum()), "n_sub": n}
    return Cut(solid, E[r], a_eff[r].astype(np.float32), vol[master[r]].astype(np.float32), owner, stats,
               mrow, same[r])


def table(g, cut: Cut) -> dict:
    """The stepper's cut-cell rows for grid g (after its materials are known): p[idx[t]] += kappa sum_q coef[q] *
    v[face[q]] over q in indptr[t]..indptr[t+1], face = component * ncells + cell (the face at the low side of that
    cell). Each row undoes the main kernel's divergence of its cube and puts in its group's finite-volume flux (a
    linked small cube's row gives it its master's new pressure). Groups with a porous cube or a cube near the PML
    are left to the main update; faces to such cubes count whole."""
    import scipy.sparse as sp
    shape = g.shape
    N = int(np.prod(shape))
    st = np.array([shape[1] * shape[2], shape[2], 1], np.int64)
    idx, alpha, phi, mrow, same = cut.idx, cut.alpha.astype(np.float64), cut.phi.astype(np.float64), cut.master, \
        cut.same
    mat = g.mat.reshape(-1)
    ijk = np.array(np.unravel_index(idx, shape)).T
    P = g.pml
    bad = (mat[idx] != 0) | ~np.all((ijk >= P + 2) & (ijk < np.array(shape) - P - 2), axis=1)
    gbad = np.zeros(len(idx), bool)
    np.logical_or.at(gbad, mrow, bad)
    keep = ~gbad[mrow]
    old = np.flatnonzero(keep)
    newpos = -np.ones(len(idx), np.int64)
    newpos[old] = np.arange(len(old))
    idx, alpha, phi, same, mrow = idx[old], alpha[old], phi[old], same[old], newpos[mrow[old]]
    m = len(idx)
    # a neighbour left to the main update (porous, or its group was dropped above) sees a whole face, so this side
    # counts it whole too; that adds open area, so the groups' volumes are raised again where the time step needs it
    S = np.zeros(m)
    for k in range(3):
        for j, sg in ((2 * k, -1), (2 * k + 1, 1)):
            nb = idx + sg * st[k]
            q = np.minimum(np.searchsorted(idx, nb), max(m - 1, 0))
            alpha[:, j] = np.where((mat[nb] != 1) & (idx[q] != nb), 1.0, alpha[:, j])
            np.add.at(S, mrow, np.where((mat[nb] != 1) & ~same[:, j], alpha[:, j], 0.0))
    phi = np.maximum(phi, S[mrow] / S_MAX)
    # faces: (k, lo) = k N + c, (k, hi) = k N + c + e_k; flux sign: + for lo, - for hi (p -= kappa div)
    face = np.stack([k * N + idx + (st[k] if hi else 0) for k in range(3) for hi in (0, 1)], 1)    # (m, 6)
    sgn = np.tile([1.0, -1.0], 3)
    R, F, V = [], [], []
    # undo the main kernel: p += kappa (v_hi - v_lo) per cube
    R.append(np.repeat(np.arange(m), 6))
    F.append(face.reshape(-1))
    V.append(np.tile(-sgn, m))
    # the group flux, - kappa / Phi sum alpha (+ v_lo, - v_hi) over its outer faces, into every member's row
    flux = np.where(same, 0.0, alpha * sgn[None] / phi[:, None])                       # (m, 6)
    members = {}
    for t in range(m):
        members.setdefault(int(mrow[t]), []).append(t)
    single = np.array([len(members[int(mrow[t])]) == 1 for t in range(m)], bool)
    s1 = np.flatnonzero(single)
    R.append(np.repeat(s1, 6))
    F.append(face[s1].reshape(-1))
    V.append(flux[s1].reshape(-1))
    nlinked = 0
    for grp in members.values():
        if len(grp) == 1:
            continue
        nlinked += len(grp) - 1
        fg = face[grp].reshape(-1)
        vg = flux[grp].reshape(-1)
        for t in grp:
            R.append(np.full(len(fg), t))
            F.append(fg)
            V.append(vg)
    A = sp.coo_matrix((np.concatenate(V), (np.concatenate(R), np.concatenate(F))), shape=(m, 3 * N)).tocsr()
    A.sum_duplicates()
    A.eliminate_zeros()
    slaves = np.array([t for t in range(m) if mrow[t] != t], np.int64)
    return {"idx": idx.astype(np.int64), "indptr": A.indptr.astype(np.int64), "face": A.indices.astype(np.int64),
            "coef": A.data.astype(np.float32), "phi": phi.astype(np.float32), "group": idx[mrow].astype(np.int64),
            "slave": idx[slaves].astype(np.int64), "slave_of": idx[mrow[slaves]].astype(np.int64),
            "alpha": alpha.astype(np.float32), "same": same, "linked": nlinked}


def source_layers(g):
    """The air layer each moving face leaves out (ConeSide.layer): the scheme's pressure node of the air cube next to a
    moving face sits above the moving surface, and the air between them has no velocity node of its own, so the
    surface's force misses its inertia rho d dv/dt. With the cube's air volume phi (the moving surface (1 - phi) h
    above the face when phi < 1, and a merged sliver below it when phi > 1) and the first-order link to the next node
    counted, d = (phi - 1/2) h; a whole cube has d = h / 2. engine.run adds the missing mass (mass_layer)."""
    from .engine import cut_phi
    phi = cut_phi(g)
    for c in g.cones:
        for side in (c["front"], c["back"]):
            if side is not None:
                ph = np.array([phi.get(int(a), 1.0) for a in side.air])
                side.layer = (ph - 0.5) * g.h


def mass_layer(side) -> float:
    """sum over a cone side's faces of layer * wf^2 / h^2 (m^3): the force the missing layers add per unit cone
    velocity is j w rho times this (wf = the face's area times its normal's share along the axis)."""
    if side is None or side.layer is None:
        return 0.0
    return float(np.sum(side.layer * side.wf * side.wv))      # wf wv = wf^2 / h^2 (wv = wf / (h^2 n_k))


class MeshOracle:
    """Point-in-solid of a closed triangle mesh by the same rule as stl_repair.voxelize (winding number along
    vertical rays from below), for points on the columns of a fine lattice: x = x0 + (I + 0.5) dx, likewise y."""

    def __init__(self, tri, x0, y0, dx):
        self.tri = np.asarray(tri, float)
        self.x0, self.y0, self.dx = float(x0), float(y0), float(dx)
        self.cols = None

    def _build(self, I, J):
        """Crossings of the columns (I, J) (unique pairs) with every triangle: sorted keys and cumulative windings."""
        tri = self.tri
        I0, J0 = int(I.min()), int(J.min())
        cm = -np.ones((int(I.max()) - I0 + 1, int(J.max()) - J0 + 1), np.int64)
        cm[I - I0, J - J0] = np.arange(len(I))
        eps = 1e-9 * self.dx
        cols, zs, sg = [], [], []
        x0, y0, dx = self.x0, self.y0, self.dx
        for t in tri:
            (xa, ya, za), (xb, yb, zb), (xc, yc, zc) = t
            det = (yb - yc) * (xa - xc) + (xc - xb) * (ya - yc)
            if abs(det) < eps * eps:
                continue
            i0 = max(I0, int(np.floor((min(xa, xb, xc) - x0) / dx - 0.5)))
            i1 = min(I0 + cm.shape[0] - 1, int(np.ceil((max(xa, xb, xc) - x0) / dx - 0.5)))
            j0 = max(J0, int(np.floor((min(ya, yb, yc) - y0) / dx - 0.5)))
            j1 = min(J0 + cm.shape[1] - 1, int(np.ceil((max(ya, yb, yc) - y0) / dx - 0.5)))
            if i1 < i0 or j1 < j0:
                continue
            sub = cm[i0 - I0:i1 - I0 + 1, j0 - J0:j1 - J0 + 1]
            ii, jj = np.nonzero(sub >= 0)
            if not len(ii):
                continue
            X = x0 + (ii + i0 + 0.5) * dx
            Y = y0 + (jj + j0 + 0.5) * dx
            l0 = ((yb - yc) * (X - xc) + (xc - xb) * (Y - yc)) / det
            l1 = ((yc - ya) * (X - xc) + (xa - xc) * (Y - yc)) / det
            l2 = 1.0 - l0 - l1
            ins = (l0 >= 0) & (l1 >= 0) & (l2 >= 0)
            if not ins.any():
                continue
            cols.append(sub[ii[ins], jj[ins]])
            zs.append(l0[ins] * za + l1[ins] * zb + l2[ins] * zc)
            sg.append(np.full(int(ins.sum()), 1 if det < 0 else -1, np.int64))
        cols = np.concatenate(cols) if cols else np.zeros(0, np.int64)
        zs = np.concatenate(zs) if zs else np.zeros(0)
        sg = np.concatenate(sg) if sg else np.zeros(0, np.int64)
        self.zmin = float(zs.min()) - 1.0 if len(zs) else 0.0
        self.span = (float(zs.max()) - self.zmin + 2.0) if len(zs) else 2.0
        key = cols * self.span + (zs - self.zmin)
        o = np.argsort(key, kind="stable")
        self.key = key[o]
        self.cum = np.cumsum(sg[o])
        self.cm, self.I0, self.J0 = cm, I0, J0

    def prepare(self, P):
        """Build the crossings for the columns of the points P (call once with every point that will be asked)."""
        I = np.round((P[:, 0] - self.x0) / self.dx - 0.5).astype(np.int64)
        J = np.round((P[:, 1] - self.y0) / self.dx - 0.5).astype(np.int64)
        u = np.unique(np.c_[I, J], axis=0)
        self._build(u[:, 0], u[:, 1])

    def __call__(self, P):
        P = np.asarray(P, float).reshape(-1, 3)
        I = np.round((P[:, 0] - self.x0) / self.dx - 0.5).astype(np.int64) - self.I0
        J = np.round((P[:, 1] - self.y0) / self.dx - 0.5).astype(np.int64) - self.J0
        ok = (I >= 0) & (I < self.cm.shape[0]) & (J >= 0) & (J < self.cm.shape[1])
        col = np.full(len(P), -1, np.int64)
        col[ok] = self.cm[I[ok], J[ok]]
        out = np.zeros(len(P), bool)
        q = col >= 0
        if not q.any() or not len(self.key):
            return out
        kq = col[q] * self.span + (P[q, 2] - self.zmin)
        lo = np.searchsorted(self.key, col[q] * self.span)      # first crossing of this column
        pos = np.searchsorted(self.key, kq)                     # crossings below the point
        w = np.where(pos > lo, self.cum[np.maximum(pos - 1, 0)], 0) - np.where(lo > 0, self.cum[np.maximum(lo - 1, 0)], 0)
        out[q] = w != 0
        return out


def mesh_oracle(m, origin, h, n, cells, shape):
    """A MeshOracle for the triangle mesh m on the sub-sample columns of the cubes `cells` (flat indices)."""
    ijk = np.array(np.unravel_index(cells, shape)).T
    ij = np.unique(ijk[:, :2], axis=0)
    II = np.repeat(ij[:, 0] * n, n * n) + np.tile(np.repeat(np.arange(n), n), len(ij))
    JJ = np.repeat(ij[:, 1] * n, n * n) + np.tile(np.tile(np.arange(n), n), len(ij))
    mo = MeshOracle(np.asarray(m.vertices)[np.asarray(m.faces)], origin[0], origin[1], h / n)
    mo._build(II, JJ)
    return mo


def grid_from_oracle(oracle, lo, hi, h: float, pml: int = 4, conformal: bool = True, n: int = N_SUB):
    """A bare FDTD grid (no drivers) of the solid oracle(P) -> bool over the box [lo, hi], for checks of the walls
    alone (cavity modes): the staircase is the oracle at the cube centres; conformal=True adds the cut cells."""
    from .grid import Grid
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    shape = tuple(int(x) for x in np.ceil((hi - lo) / h).astype(int) + 2 * (pml + 3))
    origin = lo - (pml + 3) * h
    ijk = np.stack(np.meshgrid(*[np.arange(s) for s in shape], indexing="ij"), -1).reshape(-1, 3)
    solid = np.asarray(oracle(origin + (ijk + 0.5) * h), bool).reshape(shape)
    cut = fractions(oracle, solid, origin, h, n, margin=pml + 2) if conformal else None
    g = Grid(cut.solid if cut is not None else solid, origin, h, pml, [], log=[])
    if cut is not None:
        g.cut = table(g, cut)
        g.log.append(str(cut.stats))
    return g


def ring_down(g, p0, probes, nsteps: int, compiled=None, use_gpu=False):
    """Free ringing of grid g from the pressure field p0 (no sources): pressure at the probe cells (flat indices)
    every step, (nsteps, nprobe), and dt."""
    from ..constants import C0
    from .engine import COURANT, stepper
    dt = COURANT * g.h / C0
    st = stepper(g, dt, use_gpu, compiled)
    st.set_p(p0)
    out = np.zeros((nsteps, len(probes)), np.float32)
    probes = np.asarray(probes)
    for i in range(nsteps):
        st.step(0.0)
        if use_gpu and hasattr(st, "finish"):
            st.finish()
        out[i] = st.p[probes] if not hasattr(st.p, "get") else st.p[probes].get()
    return out, dt


def peak_near(x, dt, f0, rel=0.06, nfine=4001):
    """The frequency of the largest spectral peak of x (n, ...) within f0 (1 +- rel): Hann-windowed DFT evaluated on
    a fine frequency grid (summed power over the channels), refined by a parabola."""
    x = np.asarray(x, float).reshape(len(x), -1)
    n = len(x)
    w = np.hanning(n)[:, None]
    f = np.linspace(f0 * (1 - rel), f0 * (1 + rel), nfine)
    t = np.arange(n) * dt
    E = np.exp(-2j * np.pi * np.outer(f, t))
    P = (np.abs(E @ (x * w)) ** 2).sum(axis=1)
    i = int(np.argmax(P))
    if 0 < i < nfine - 1:
        a, b, c = np.log(P[i - 1:i + 2])
        d = 0.5 * (a - c) / (a - 2 * b + c)
        return float(f[i] + d * (f[1] - f[0]))
    return float(f[i])
