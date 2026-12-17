"""Box damping the way speakers are built: wall lining and fiber fill.

Two treatments, both off by default (SweepSettings.damping):

* **Lining**: a porous layer glued to the inside walls. The layer is not meshed; each lined wall becomes a
  locally reacting surface impedance (porous layer of thickness d on a rigid wall, e^{+jwt}):

      Zs = -j Zc cot(kc d),   Zc = sqrt(rho_e K_e),   kc = w sqrt(rho_e / K_e)

  which adds  (j w Y) <p, q>  on those walls to the weak form (fem/solver.FEMModel), Y = 1 / Zs minus the
  admittance of the air layer the lining displaces (wall_admittance). Same mesh, same run time.

* **Fill**: polyester fiber fill packed into a chamber (or the first part of a line). The tetrahedra inside the
  filled zone become a porous equivalent fluid (rigid-frame Johnson-Champoux-Allard model, materials/porous.jca).

Fill parameters (polyester fiber, packed loose / medium / tight = 8 / 16 / 24 kg/m^3, i.e. 0.5 / 1.0 / 1.5 lb/ft^3,
the range commonly used in speaker building):
  flow resistivity  sigma = 25.989 * rho^1.404  Pa.s/m^2  (Garai & Pompoli, "A simple empirical model of polyester
                    fiber materials for acoustical applications", Applied Acoustics 66 (2005) 1383-1398)
  porosity          1 - rho / 1380 (polyester density 1380 kg/m^3)
  fiber             6 denier (~25 um diameter); characteristic lengths for fibers in cross-flow (Allard &
                    Atalla, Propagation of Sound in Porous Media, 2nd ed., sec. 5.3): Lambda = r / (2 (1 - phi)),
                    Lambda' = 2 Lambda; tortuosity 1.
Real fill varies with the fiber and how it is packed, so treat the results as the right trend, not exact values.

* **Cabinet walls** (on by default, "typical"): real panels are not rigid. They flex a little, leak a little through
  joints and absorb a little sound, which damps the box's resonances far more than the air's own boundary layers do
  (an empty 16 L box at 700 Hz: Q about 600 with ideal rigid walls, typically 30-100 in measurements). Modeled as a
  small constant normalized admittance beta on the unlined inside walls, j w beta / (rho0 c0) <p, q> in the weak form;
  beta = alpha / 8 for a statistical absorption coefficient alpha of 1.5 / 3 / 6 % (solid / typical / light), the
  usual range for wooden cabinet panels in the midrange. The transient solver gets the same damping as a decay rate
  in its resonance continuation (cabinet_rate), the 1D box model as a shunt conductance along its ducts. At low
  frequency the same loss acts like box leakage (typical: Q about 7 at 40 Hz, the usual box-calculator assumption).
"""
from __future__ import annotations

import numpy as np

from .porous import BUILTIN_FOAMS, PorousMaterial

LININGS = {
    # key: (label, material id, thickness m)
    "none": ("None", None, 0.0),
    "foam1": ("Acoustic foam, 1 in", "pu-foam-light", 0.0254),
    "foam2": ("Acoustic foam, 2 in", "pu-foam-light", 0.0508),
    "fibre1": ("Fiberglass / mineral wool, 1 in", "mineral-wool", 0.0254),
}
FILLS = {
    # key: (label, packing density kg/m^3)
    "none": ("None", 0.0),
    "loose": ("Packed loose", 8.0),
    "medium": ("Packed medium", 16.0),
    "tight": ("Packed tight", 24.0),
}
EXTENTS = {1 / 3: "First third of the line", 0.5: "First half of the line", 1.0: "The whole line"}
POLYESTER_DENSITY = 1380.0  # kg/m^3
FIBRE_RADIUS = 12.5e-6      # m (6 denier polyester)

WALLS = {
    # key: (label, normalised admittance beta = alpha / 8). alpha: the share of the sound hitting a wall that the
    # cabinet loses (panel flex, leaks at joints and gaskets, the board's own damping). The panel materials assume
    # 3/4 in (18-19 mm) boards with ordinary bracing; their values are estimates scaled from MDF by each board's
    # weight, stiffness and internal damping (heavier, stiffer boards flex less; voids and loose plies leak more),
    # not measurements.
    "rigid": ("Rigid (ideal, no losses)", 0.0),
    "solid": ("Thick, well braced (any board)", 0.015 / 8),
    "typical": ("MDF (typical)", 0.03 / 8),
    "poplar_ply": ("Poplar plywood (poplar core)", 0.035 / 8),
    "hardwood": ("Solid hardwood (oak, maple, walnut)", 0.025 / 8),
    "particle": ("Particleboard / chipboard", 0.035 / 8),
    "light": ("Thin or unbraced panels", 0.06 / 8),
}

DEFAULT = {"lining": "none", "fill": "none", "fill_extent": 0.5, "walls": "typical"}


def settings(project) -> dict:
    d = dict(DEFAULT)
    d.update(getattr(project.sweep, "damping", None) or {})
    if d["lining"] not in LININGS:
        d["lining"] = "none"
    if d["fill"] not in FILLS:
        d["fill"] = "none"
    if d["walls"] not in WALLS:
        d["walls"] = "typical"
    return d


def cabinet_beta(project) -> float:
    """Normalized admittance of the cabinet walls (0 = rigid)."""
    return WALLS[settings(project)["walls"]][1]


# a resonance loses energy at the walls at the rate  sigma = (c0 beta / 2) <|p|^2>_walls S / (<|p|^2>_volume V); for the
# lowest box resonances (axial standing waves) the walls see about 1.1x the mean square pressure of the volume (2x in
# a diffuse field). Checked on an empty 16 L box: 3D eigenmode Q 92.6 at 693 Hz with "typical" walls, this rate 94.
CAB_MODE_FACTOR = 0.55


def cabinet_rate(project, volume: float, area: float) -> float:
    """Decay rate (1/s) the cabinet walls add to the box resonances (CAB_MODE_FACTOR c0 beta S / V, S inside wall
    area, V inside volume). The transient solver's continuation stops this far off the axis."""
    from ..constants import C0
    if volume <= 0 or area <= 0:
        return 0.0
    return CAB_MODE_FACTOR * C0 * cabinet_beta(project) * area / volume


def cabinet_walls(project, mesh):
    """(beta, tris (n, 3)) for fem/solver.FEMModel(cabinet=...): the unlined inside walls, or None when rigid.
    Call after apply() (lined walls are retagged 'lining' and get the lining's impedance instead)."""
    beta = cabinet_beta(project)
    if beta <= 0 or "wall" not in mesh.tag_names:
        return None
    mask = lined_walls(project, mesh)
    return (beta, mesh.tris[mask]) if mask.any() else None


def is_active(project) -> bool:
    s = settings(project)
    return s["lining"] != "none" or (s["fill"] != "none" and can_fill(project))


def can_fill(project) -> bool:
    """Fill needs to know where the chambers are: wizard designs only."""
    enc = project.enclosure
    return enc.kind == "wizard" and bool(enc.params)


def summary(project) -> str:
    s = settings(project)
    parts = []
    if s["lining"] != "none":
        parts.append({"foam1": "1 in foam", "foam2": "2 in foam", "fibre1": "1 in fiberglass"}[s["lining"]])
    if s["fill"] != "none" and can_fill(project):
        parts.append(s["fill"] + " fill")
    return ", ".join(parts) if parts else "none"


WALL_SHORT = {"rigid": "rigid walls", "solid": "braced walls", "typical": "MDF walls", "poplar_ply": "poplar ply walls",
              "hardwood": "hardwood walls", "particle": "particleboard walls", "light": "thin walls"}


def full_summary(project) -> str:
    """Walls, lining and fill in a few words: 'MDF walls, no lining' or 'MDF walls, 2 in foam, medium fill'."""
    w = WALL_SHORT.get(settings(project)["walls"], "walls")
    s = summary(project)
    return f"{w}, {'no lining or fill' if s == 'none' else s}"


def _material(mid: str) -> PorousMaterial:
    return next(m for m in BUILTIN_FOAMS if m.id == mid)


def polyester_fill(density: float) -> PorousMaterial:
    sigma = 25.989 * density ** 1.404           # Garai & Pompoli (2005)
    solid = density / POLYESTER_DENSITY
    lam = FIBRE_RADIUS / (2 * solid)
    return PorousMaterial(f"polyester-{density:g}", f"Polyester fiber fill {density:g} kg/m3", "jca", sigma,
                          1 - solid, 1.0, lam, 2 * lam, "Garai & Pompoli (2005) flow resistivity; JCA fiber model")


def lining_spec(project):
    """(PorousMaterial, thickness m) for the chosen lining, or None."""
    _label, mid, d = LININGS[settings(project)["lining"]]
    return None if mid is None else (_material(mid), d)


def fill_material(project):
    s = settings(project)
    if s["fill"] == "none" or not can_fill(project):
        return None
    return polyester_fill(FILLS[s["fill"]][1])


def surface_impedance(mat: PorousMaterial, thickness: float, f):
    """Normal surface impedance of a porous layer on a rigid wall (e^{+jwt}), Pa.s/m."""
    w = 2 * np.pi * np.asarray(f, float)
    rho, K = mat.rho_k(f)
    zc = np.sqrt(rho * K)
    kc = w * np.sqrt(rho / K)
    return -1j * zc / np.tan(kc * thickness)


def wall_admittance(mat: PorousMaterial, thickness: float, f):
    """Admittance the 3D model puts on a lined wall: the lining's 1 / Zs minus the admittance of the air layer it
    displaces (j tan(k d) / (rho0 c0), a rigid-backed air layer of the same thickness).

    The lining is not meshed, so the air mesh still fills the layer's volume; without the correction the box gets
    the layer's compliance twice (once as air, once as foam), which for a 1 in lining in a small box is tens of
    percent of its volume (found against the transient solver, which puts the porous cubes where the lining really
    is). The correction leaves the absorption unchanged (the air layer is lossless) and is exact at low frequency."""
    from ..constants import C0, RHO0
    k = 2 * np.pi * np.asarray(f, float) / C0
    return 1.0 / surface_impedance(mat, thickness, f) - 1j * np.tan(k * thickness) / (RHO0 * C0)


def absorption(mat: PorousMaterial, thickness: float, f):
    """Normal-incidence absorption coefficient of the lining (for the help text and tests)."""
    from ..constants import C0, RHO0
    z = surface_impedance(mat, thickness, f) / (RHO0 * C0)
    return 1 - np.abs((z - 1) / (z + 1)) ** 2


# ------------------------------------------------------------------ where: wizard zones
def _port_zones(p: dict):
    """Regions to keep clear (port tubes and slots), as functions points (n, 3) -> bool."""
    from ..geometry import wizard
    kind = p["type"]
    zones = []
    if p.get("ports"):          # general ports: a box around each tube
        L = wizard.describe(p)["port_lengths"]
        for pt, ln in zip(p["ports"], L):
            if not np.isfinite(ln):
                continue
            a, u, v = wizard._gp_axes(pt)
            hu, hv = wizard._gp_halves(pt)
            c = np.array(pt["center"], float)
            sgn = 1.0 if pt["axis"][a] > 0 else -1.0
            z0, z1 = sorted([c[a], c[a] - sgn * ln])
            m_ = 0.012 + wizard.PORT_TUBE_WALL
            lo = c.copy(); hi = c.copy()
            lo[a], hi[a] = z0 - m_, z1 + m_
            lo[u], hi[u] = c[u] - hu - m_, c[u] + hu + m_
            lo[v], hi[v] = c[v] - hv - m_, c[v] + hv + m_
            zones.append(lambda X, lo=lo, hi=hi: np.all((X >= lo) & (X <= hi), axis=1))
    if kind not in ("ported", "bandpass4"):
        return zones
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    fr = wizard.frame(p)
    port = p["port"] if kind == "ported" else p["bandpass"]["port"]
    L = wizard.describe(p)["port_length"]
    m = 0.012
    if port.get("shape", "round") == "slot":
        hs = port["slot_height"]
        z1 = fr["baffle_z_outer"]
        return zones + [lambda X, z1=z1, hs=hs, L=L: (X[:, 1] < t + hs + t + m) & (X[:, 2] > z1 - L - m)]
    rear = kind == "ported" and port.get("face") == "back"
    z0, z1 = (0.0, L) if rear else (fr["baffle_z_outer"] - L, fr["baffle_z_outer"])
    r = port["radius"] + wizard.PORT_TUBE_WALL + m

    def tube(X, x=port["x"], y=port["y"], z0=z0, z1=z1, r=r):
        return ((X[:, 0] - x) ** 2 + (X[:, 1] - y) ** 2 < r * r) & (X[:, 2] > z0 - m) & (X[:, 2] < z1 + m)
    return zones + [tube]


def _inside(p: dict, X, eps: float):
    from ..geometry import wizard
    fr = wizard.frame(p)
    lo, hi = np.array(fr["inner_min"]) - eps, np.array(fr["inner_max"]) + eps
    return np.all((X >= lo) & (X <= hi), axis=1)


def _along_line(path: np.ndarray, X: np.ndarray):
    """Arc-length position (0..1) of the nearest point on a polyline for each point."""
    seg_a, seg_b = path[:-1], path[1:]
    seg = seg_b - seg_a
    seg_len = np.linalg.norm(seg, axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg_len)])
    best_d = np.full(len(X), np.inf)
    best_s = np.zeros(len(X))
    for i in range(len(seg)):
        if seg_len[i] < 1e-9:
            continue
        u = np.clip(((X - seg_a[i]) @ seg[i]) / seg_len[i] ** 2, 0, 1)
        q = seg_a[i] + u[:, None] * seg[i]
        dd = np.linalg.norm(X - q, axis=1)
        better = dd < best_d
        best_d[better] = dd[better]
        best_s[better] = cum[i] + u[better] * seg_len[i]
    return best_s / cum[-1]


def fill_zone(p: dict, X: np.ndarray, extent: float = 0.5) -> np.ndarray:
    """Which points (n, 3) of a wizard design are filled. Sealed / ported: the whole box (ports kept clear);
    bandpass: the sealed rear chamber; transmission line / para-flex: the first `extent` of the line from its
    closed end (the usual way lines are stuffed)."""
    from ..geometry import wizard
    kind = p["type"]
    t = p.get("wall", 0.019)
    inside = _inside(p, X, -1e-4)
    if kind in ("sealed", "ported"):
        mask = inside
    elif kind == "bandpass4":
        dr = p["inner"][2] * p["bandpass"].get("rear_fraction", 0.4)
        mask = inside & (X[:, 2] < t + dr)
    elif kind == "tl":
        mask = inside & (_along_line(wizard._tl_path(p), X) <= extent + 1e-9)
    elif kind == "paraflex":
        G = wizard._pf_geom(p)
        ltr = G["ltr"][:-1]   # stop at the mouth plane
        s_ltr = _along_line(ltr, X)
        # only the LTR (the line behind the driver): points nearer the HTR than the LTR are left open
        d_ltr = _dist(ltr, X)
        d_htr = _dist(G["htr"][:-1], X)
        mask = inside & (d_ltr < d_htr) & (s_ltr <= extent + 1e-9)
    else:
        return np.zeros(len(X), bool)
    for zone in _port_zones(p):
        mask &= ~zone(X)
    return mask


def _dist(path, X):
    seg_a, seg = path[:-1], np.diff(path, axis=0)
    best = np.full(len(X), np.inf)
    for a, s in zip(seg_a, seg):
        L2 = float(s @ s)
        if L2 < 1e-12:
            continue
        u = np.clip(((X - a) @ s) / L2, 0, 1)
        best = np.minimum(best, np.linalg.norm(X - (a + u[:, None] * s), axis=1))
    return best


def lined_walls(project, mesh) -> np.ndarray:
    """Boolean mask over mesh.tris: inside walls of the cabinet that get the lining (not ports, not the outside)."""
    wall = mesh.tri_tag == mesh.tag_names.index("wall") if "wall" in mesh.tag_names else np.zeros(len(mesh.tris), bool)
    c = mesh.points[mesh.tris].mean(axis=1)
    wall &= ~_driver_bodies(project, c)
    enc = project.enclosure
    if enc.kind == "wizard" and enc.params:
        p = enc.params
        mask = wall & _inside(p, c, 0.25 * p.get("wall", 0.019))
        for zone in _port_zones(p):
            mask &= ~zone(c)
        return mask
    return wall & _enclosed(mesh, wall, c)


def _driver_bodies(project, c) -> np.ndarray:
    """Points on a real-shaped driver's own body (motor, cone shell): no lining or wall loss model there."""
    out = np.zeros(len(c), bool)
    try:
        from ..project.pipeline import resolve_drivers
        placements, _ = resolve_drivers(project)
    except (KeyError, ValueError):
        return out
    for pl in placements:
        g = getattr(pl, "cone", None)
        if g is None:
            continue
        ax = np.asarray(pl.axis, float) / np.linalg.norm(pl.axis)
        d = c - pl.front_center
        t = d @ ax
        rad = np.linalg.norm(d - t[:, None] * ax, axis=1)
        out |= (t > g.z_back - 1e-3) & (t < 1e-3) & (rad < g.r_sur + 1e-3)
    return out


def _enclosed(mesh, wall, c):
    """Imported CAD: a wall faces the inside of the cabinet if rays from just off it, on the air side, hit the
    cabinet in all six axis directions (outside walls see open space in at least one direction)."""
    import trimesh
    # the cabinet only: walls and driver faces (never the outer boundary sphere of the air domain)
    keep = np.array([not n.startswith("outer") for n in mesh.tag_names])[mesh.tri_tag]
    surf = trimesh.Trimesh(mesh.points, mesh.tris[keep], process=False)
    P = mesh.points
    n = np.cross(P[mesh.tris[:, 1]] - P[mesh.tris[:, 0]], P[mesh.tris[:, 2]] - P[mesh.tris[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
    idx = np.where(wall)[0]
    # air side: the side away from the adjacent tetrahedron's centroid
    side = _air_side(mesh, idx, c, n)
    start = c[idx] + side[:, None] * n[idx] * 2e-3
    hits = np.ones(len(idx), bool)
    for ax in range(3):
        for sgn in (1.0, -1.0):
            dvec = np.zeros(3)
            dvec[ax] = sgn
            hit = surf.ray.intersects_any(start, np.tile(dvec, (len(idx), 1)))
            hits &= hit
    out = np.zeros(len(mesh.tris), bool)
    out[idx[hits]] = True
    return out


def _air_side(mesh, idx, c, n):
    tets = mesh.tets
    faces = np.sort(np.vstack([tets[:, [0, 1, 2]], tets[:, [0, 1, 3]], tets[:, [0, 2, 3]], tets[:, [1, 2, 3]]]), axis=1)
    owner = np.tile(np.arange(len(tets)), 4)
    key = {tuple(f): o for f, o in zip(map(tuple, faces), owner)}
    sign = np.ones(len(idx))
    tc = mesh.points[tets].mean(axis=1)
    for k, i in enumerate(idx):
        o = key.get(tuple(np.sort(mesh.tris[i])))
        if o is not None:
            sign[k] = 1.0 if np.dot(tc[o] - c[i], n[i]) > 0 else -1.0
    return sign


def apply(project, mesh) -> dict:
    """Mark the lining (tag 'lining') and the fill (tet region) on a freshly built mesh. Returns a summary."""
    out = {"lining_area": 0.0, "fill_volume": 0.0}
    if project.enclosure.kind == "mesh":         # an imported mesh marks its lined walls itself
        if "lining" in mesh.tag_names:
            if lining_spec(project) is None:     # no lining material chosen: those walls are bare
                mesh.tri_tag = mesh.tri_tag.copy()
                if "wall" not in mesh.tag_names:
                    mesh.tag_names.append("wall")
                mesh.tri_tag[mesh.tri_tag == mesh.tag_names.index("lining")] = mesh.tag_names.index("wall")
            out["lining_area"] = mesh.tag_area("lining")
        return out
    if lining_spec(project) is not None and "wall" in mesh.tag_names:
        mask = lined_walls(project, mesh)
        if mask.any():
            if "lining" not in mesh.tag_names:
                mesh.tag_names.append("lining")
            mesh.tri_tag = mesh.tri_tag.copy()
            mesh.tri_tag[mask] = mesh.tag_names.index("lining")
            out["lining_area"] = mesh.tag_area("lining")
    mat = fill_material(project)
    if mat is not None:
        s = settings(project)
        X = mesh.points[mesh.tets].mean(axis=1)
        mask = fill_zone(project.enclosure.params, X, float(s["fill_extent"]))
        if mask.any():
            mesh.foam_materials = list(mesh.foam_materials) + [mat]
            region = mesh.tet_region.copy()
            region[mask] = len(mesh.foam_materials)
            mesh.tet_region = region
            P = mesh.points[mesh.tets[mask]]
            out["fill_volume"] = float(np.abs(np.einsum("ij,ij->i", P[:, 1] - P[:, 0],
                                                        np.cross(P[:, 2] - P[:, 0], P[:, 3] - P[:, 0]))).sum() / 6)
    return out
