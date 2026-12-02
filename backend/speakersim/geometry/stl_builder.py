"""Robust STL route for real-world CAD exports (open, non-manifold, overlapping parts).

Pipeline:
  1. Load the triangle soup, scale to metres, optionally crop to a region.
  2. Voxelise the surfaces at `pitch` and stamp driver plugs (solid).
  3. Flood-fill air from outside (6-connectivity). Enclosed pockets are air if
     they are thicker than `max_wall_thickness` (sealed chambers), otherwise
     they are the inside of a panel (solid).
  4. Marching cubes on the solid field -> watertight surface, decimated.
  5. Tag piston faces (cone_front_i / cone_back_i) geometrically.
  6. Add a spherical outer boundary and let netgen fill the volume.

Feature resolution is ~pitch, which must be < wall thickness/2.
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage

from ..constants import UNIT_SCALE
from ..mesh.acoustic_mesh import AcousticMesh, from_netgen
from .scene import Domain, DriverPlacement, MeshSettings


def load_stl(path: str, units: str = "mm", crop_min=None, crop_max=None):
    import trimesh
    m = trimesh.load(str(path), force="mesh", process=False)
    m.merge_vertices(digits_vertex=6)
    m.apply_scale(UNIT_SCALE[units])
    if crop_min is not None or crop_max is not None:
        lo = np.asarray(crop_min if crop_min is not None else [-np.inf] * 3, float) * UNIT_SCALE[units]
        hi = np.asarray(crop_max if crop_max is not None else [np.inf] * 3, float) * UNIT_SCALE[units]
        tri = m.vertices[m.faces]
        keep = np.all((tri.min(axis=1) >= lo - 1e-9) & (tri.max(axis=1) <= hi + 1e-9), axis=1)
        m = m.submesh([np.where(keep)[0]], append=True)
    return m


def stl_report(m) -> dict:
    """Diagnostics shown to the user on import."""
    import trimesh  # noqa: F401
    edges = np.sort(m.edges, axis=1)
    _, counts = np.unique(edges, axis=0, return_counts=True)
    return {
        "triangles": int(len(m.faces)),
        "bounds_min": m.bounds[0].tolist(),
        "bounds_max": m.bounds[1].tolist(),
        "watertight": bool(m.is_watertight),
        "open_edges": int((counts == 1).sum()),
        "non_manifold_edges": int((counts > 2).sum()),
        "bodies": int(len(m.split(only_watertight=False))),
    }


def _surface_voxels(m, origin, pitch, shape):
    """Mark every voxel touched by a triangle (dense surface sampling)."""
    occ = np.zeros(shape, dtype=bool)
    tri = m.vertices[m.faces]
    # sample each triangle on a barycentric grid fine enough for the pitch
    edge = np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2).max(axis=1)
    nsub = np.clip(np.ceil(edge / (0.5 * pitch)).astype(int), 1, 400)
    for n in np.unique(nsub):
        sel = tri[nsub == n]
        i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
        mask = (i + j) <= n
        u, v = i[mask] / n, j[mask] / n
        w = 1 - u - v
        pts = (sel[:, None, 0] * w[None, :, None] + sel[:, None, 1] * u[None, :, None]
               + sel[:, None, 2] * v[None, :, None]).reshape(-1, 3)
        idx = np.floor((pts - origin) / pitch).astype(int)
        ok = np.all((idx >= 0) & (idx < shape), axis=1)
        idx = idx[ok]
        occ[idx[:, 0], idx[:, 1], idx[:, 2]] = True
    return occ


def _grid_centers(origin, pitch, shape):
    ax = [origin[k] + pitch * (np.arange(shape[k]) + 0.5) for k in range(3)]
    return ax


def _cylinder_mask(axes, center, axis, radius, z0, z1):
    X, Y, Z = np.meshgrid(*axes, indexing="ij")
    d = np.stack([X - center[0], Y - center[1], Z - center[2]], axis=-1)
    s = d @ axis
    r = np.linalg.norm(d - s[..., None] * axis, axis=-1)
    return (r <= radius) & (s >= z0) & (s <= z1)


def classify_solid(m, placements: list[DriverPlacement], pitch: float, max_wall: float, pad_cells: int = 3):
    lo = m.bounds[0] - pad_cells * pitch
    hi = m.bounds[1] + pad_cells * pitch
    for pl in placements:  # make sure plugs fit inside the grid
        lo = np.minimum(lo, pl.center - pl.seal_radius - pad_cells * pitch)
        hi = np.maximum(hi, pl.center + pl.seal_radius + pad_cells * pitch)
    shape = tuple(np.ceil((hi - lo) / pitch).astype(int))
    surf = _surface_voxels(m, lo, pitch, shape)
    axes = _grid_centers(lo, pitch, shape)

    plug = np.zeros(shape, dtype=bool)
    for pl in placements:
        t = max(pl.thickness, 3 * pitch)
        # sealing ring is 2 pitches thicker than the piston so the piston face
        # sits in a recess: gives a sharp edge that survives decimation
        plug |= _cylinder_mask(axes, pl.center, pl.axis, pl.seal_radius, -t / 2 - pitch, t / 2 + pitch) & \
            ~_cylinder_mask(axes, pl.center, pl.axis, pl.radius, -t / 2 - 2 * pitch, -t / 2 - 0.01 * pitch) & \
            ~_cylinder_mask(axes, pl.center, pl.axis, pl.radius, t / 2 + 0.01 * pitch, t / 2 + 2 * pitch)
    solid = surf | plug

    empty = ~solid
    lab, n = ndimage.label(empty)  # 6-connectivity
    border = np.unique(np.concatenate([lab[0].ravel(), lab[-1].ravel(), lab[:, 0].ravel(), lab[:, -1].ravel(),
                                       lab[:, :, 0].ravel(), lab[:, :, -1].ravel()]))
    border = border[border > 0]
    air = np.isin(lab, border)
    # enclosed pockets: air if thick (sealed chamber), solid if thin (panel interior)
    if n > len(border):
        dist = ndimage.distance_transform_edt(empty) * pitch
        maxd = ndimage.maximum(dist, lab, index=np.arange(1, n + 1))
        thick = np.where(maxd > 0.5 * max_wall)[0] + 1
        air |= np.isin(lab, np.setdiff1d(thick, border))
    return ~air, lo, axes


def build_air_mesh(m, placements: list[DriverPlacement], settings: MeshSettings,
                   domain: Domain | None = None, target_tris: int = 60000) -> AcousticMesh:
    from skimage.measure import marching_cubes
    import fast_simplification

    pitch = settings.voxel_pitch or 0.004
    solid, origin, axes = classify_solid(m, placements, pitch, settings.max_wall_thickness)
    # keep only the solid component(s) that matter: drop isolated specks
    lab, n = ndimage.label(solid)
    if n > 1:
        sizes = ndimage.sum(solid, lab, index=np.arange(1, n + 1))
        solid = np.isin(lab, np.where(sizes >= 27)[0] + 1)
    field = np.pad(solid.astype(np.float32), 1)
    verts, faces, _, _ = marching_cubes(field, level=0.5)
    verts = (verts - 1 + 0.5) * pitch + origin
    # marching_cubes orients normals toward increasing field (into solid) -> that
    # is OUT of the air domain, which is what netgen wants for the air side.
    if len(faces) > target_tris:
        verts, faces = fast_simplification.simplify(verts.astype(np.float64), faces.astype(np.int64),
                                                    target_reduction=1 - target_tris / len(faces), agg=5)

    bmin, bmax = verts.min(axis=0), verts.max(axis=0)
    domain = domain or Domain.around(bmin, bmax, settings.domain_margin + settings.pml_thickness)
    tags = _tag_piston_tris(verts, faces, placements, pitch)
    return _netgen_volume(verts, faces, tags, placements, domain, settings,
                          info={"route": "stl-voxel", "pitch": pitch, "surface_tris": int(len(faces)),
                                "h_max": settings.h_max})


def _tag_piston_tris(verts, faces, placements, pitch):
    tags = np.zeros(len(faces), dtype=int)  # 0 wall
    cen = verts[faces].mean(axis=1)
    nrm = np.cross(verts[faces[:, 1]] - verts[faces[:, 0]], verts[faces[:, 2]] - verts[faces[:, 0]])
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-30
    for i, pl in enumerate(placements):
        t = max(pl.thickness, 3 * pitch)
        d = cen - pl.center
        s = d @ pl.axis
        r = np.linalg.norm(d - s[:, None] * pl.axis, axis=1)
        inside = r < pl.radius * 0.999
        flat = np.abs(nrm @ pl.axis) > 0.9
        front = inside & flat & (np.abs(s - t / 2) < 0.75 * pitch)
        back = inside & flat & (np.abs(s + t / 2) < 0.75 * pitch)
        tags[front] = 1 + 2 * i
        if not pl.one_sided:
            tags[back] = 2 + 2 * i
    return tags


def _netgen_volume(verts, faces, tags, placements, domain, settings, info):
    import trimesh
    from netgen.meshing import Element2D, FaceDescriptor, Mesh, MeshPoint
    from netgen.meshing import Pnt as NPnt

    names = ["wall"]
    for i, pl in enumerate(placements):
        names += [f"cone_front_{i}", f"cone_back_{i}"]
    names.append("outer")

    # outer sphere surface, sized to the coarse mesh size
    h = settings.h_max
    sub = int(np.clip(np.ceil(np.log2(2 * np.pi * domain.radius / h / 5)), 2, 6))
    sph = trimesh.creation.icosphere(subdivisions=sub, radius=domain.radius)
    sph.apply_translation(domain.center)

    ng = Mesh(dim=3)
    pids = [ng.Add(MeshPoint(NPnt(*p))) for p in verts]
    sids = [ng.Add(MeshPoint(NPnt(*p))) for p in sph.vertices]
    fds = {}
    for k, nm in enumerate(names):
        fds[nm] = ng.Add(FaceDescriptor(bc=k + 1, domin=1, domout=0, surfnr=k + 1))
        ng.SetBCName(k, nm)
    for f, tg in zip(faces, tags):
        nm = names[tg]
        # inner surface: normals point into solid (out of air); netgen wants the
        # domain 'domin' on the side opposite the normal -> reverse winding
        ng.Add(Element2D(fds[nm], [pids[f[0]], pids[f[2]], pids[f[1]]]))
    for f in sph.faces:
        ng.Add(Element2D(fds["outer"], [sids[f[0]], sids[f[1]], sids[f[2]]]))
    ng.SetMaxHDomain([h])
    ng.GenerateVolumeMesh(maxh=h)
    mesh = from_netgen(ng, domain.center, domain.radius, info=info)
    if settings.pml_thickness:
        mesh.info["pml"] = (domain.radius - settings.pml_thickness, settings.pml_thickness)
    for i, pl in enumerate(placements):
        if mesh.tag_area(f"cone_front_{i}") == 0:
            raise ValueError(f"Driver '{pl.label}': piston front face not found in repaired surface")
    return mesh
