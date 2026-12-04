"""STL route for real-world mesh exports (SketchUp, Fusion meshes, scans): open, non-manifold or overlapping
models included.

Pipeline:
  1. Load the triangle soup, scale to metres, optionally crop to a region.
  2. Rebuild a clean, closed surface from it (`stl_repair.rebuild`: voxelize, stamp driver plugs, snap the walls
     back onto the model's faces, remesh the flat panels with well-shaped triangles, tag the piston faces).
  3. Add a spherical outer boundary and let netgen fill the air volume.

Feature resolution is ~pitch on slanted surfaces; axis-aligned walls keep their exact positions.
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


def classify_solid(m, placements: list[DriverPlacement], pitch: float, max_wall: float, pad_cells: int = 3,
                   bounds=None, plugs=None):
    """Solid voxels of a model with gaps: the air is flood-filled from outside. plugs(origin, shape), when given,
    replaces the default driver plugs (stamped before the flood so a driver opening doesn't let air through)."""
    b0, b1 = (m.bounds if bounds is None else bounds)
    lo = np.asarray(b0, float) - pad_cells * pitch
    hi = np.asarray(b1, float) + pad_cells * pitch
    for pl in placements:  # make sure plugs fit inside the grid
        lo = np.minimum(lo, pl.center - pl.seal_radius - pad_cells * pitch)
        hi = np.maximum(hi, pl.center + pl.seal_radius + pad_cells * pitch)
    shape = tuple(np.ceil((hi - lo) / pitch).astype(int))
    surf = _surface_voxels(m, lo, pitch, shape)
    axes = _grid_centers(lo, pitch, shape)

    plug = plugs(lo, shape) if plugs is not None else np.zeros(shape, dtype=bool)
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
                   domain: Domain | None = None, log: list | None = None, holes=(), progress=None) -> AcousticMesh:
    """Air mesh of an STL model: rebuild the surface (stl_repair.rebuild), then netgen. progress(fraction, text)
    is told what is happening (the rebuild steps take 0..0.4, the volume mesh the rest)."""
    import time

    from .stl_repair import auto_pitch, rebuild

    pitch = settings.voxel_pitch or auto_pitch(m)
    h = float(min(settings.h_max, 0.04))
    say = progress or (lambda f, t: None)
    steps_seen = []
    t0 = time.time()

    def step(msg):
        steps_seen.append(msg)
        say(min(0.4, 0.05 * len(steps_seen)), f"rebuilding the STL surface: {msg} ({time.time() - t0:.0f} s)")
    surf, steps = rebuild(m, h=h, pitch=pitch, placements=placements, holes=holes,
                          max_wall=settings.max_wall_thickness, progress=step)
    say(0.4, f"meshing the air: {len(surf.faces):,} surface triangles at {pitch * 1000:.1f} mm repair resolution "
             f"(the slow part on detailed models; a coarser repair resolution is much faster)")
    if log is not None:
        log.extend(steps)
    verts, faces = np.asarray(surf.vertices), np.asarray(surf.faces)
    tags = np.asarray(surf.metadata["cls"])
    bmin, bmax = verts.min(axis=0), verts.max(axis=0)
    domain = domain or Domain.around(bmin, bmax, settings.domain_margin + settings.pml_thickness)
    return _netgen_volume(verts, faces, tags, placements, domain, settings,
                          info={"route": "stl-rebuild", "pitch": pitch, "surface_tris": int(len(faces)),
                                "h_max": settings.h_max, "repair": steps})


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
        # faces come with outward normals (out of the solid, into the air); netgen wants the
        # air ('domin') on the side opposite the element normal -> reverse winding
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
