"""Exact-geometry route (OpenCASCADE via netgen.occ): STEP files and generated test boxes.

The enclosure is given as solid(s) (walls, braces, horn panels). The air domain
is  Sphere - solids - driver plugs. Each driver plug is a disc of radius a (the
piston) inside a sealing ring, so the piston's front/back faces become their
own tagged boundaries: cone_front_<i>, cone_back_<i>.
"""
from __future__ import annotations

import numpy as np

from ..constants import UNIT_SCALE
from ..mesh.acoustic_mesh import AcousticMesh, from_netgen
from .scene import Domain, DriverPlacement, MeshSettings


def _occ():
    import netgen.occ as occ
    return occ


def load_step(path: str, units: str = "mm"):
    """Load a STEP file and scale it to metres. Returns a single fused shape."""
    occ = _occ()
    shape = occ.OCCGeometry(str(path)).shape
    s = UNIT_SCALE[units]
    if s != 1.0:
        shape = shape.Scale(occ.Pnt(0, 0, 0), s)
    solids = list(shape.solids)
    if not solids:
        raise ValueError("STEP file contains no solids (export solid bodies, not surfaces)")
    fused = solids[0]
    for so in solids[1:]:
        fused = fused + so
    return fused


def shape_bounds(shape):
    bb = shape.bounding_box
    return np.array([bb[0].x, bb[0].y, bb[0].z]), np.array([bb[1].x, bb[1].y, bb[1].z])


def build_air_mesh(solid, placements: list[DriverPlacement], settings: MeshSettings,
                   domain: Domain | None = None) -> AcousticMesh:
    occ = _occ()
    bmin, bmax = shape_bounds(solid)
    horns = []
    for pl in placements:                     # horns stand out of the baffle: the air ball has to hold them
        if getattr(pl, "horn", None) is not None:
            from .horn import extent, occ_solid as horn_solid
            lo, hi = extent(pl.horn, pl.front_center, pl.axis)
            bmin, bmax = np.minimum(bmin, lo), np.maximum(bmax, hi)
            hs = horn_solid(pl.horn, pl.front_center, pl.axis)
            for f in hs.faces:
                f.maxh = max(settings.h_min, min(settings.h_max, 2 * pl.horn.throat_radius))
            horns.append(hs)
    domain = domain or Domain.around(bmin, bmax, settings.domain_margin + settings.pml_thickness)

    sph = occ.Sphere(occ.Pnt(*domain.center), domain.radius)
    sph.faces.name = "outer"
    air = sph - solid
    for hs in horns:
        air = air - hs
    cores = []
    for i, pl in enumerate(placements):
        d = occ.Vec(*pl.axis)
        if getattr(pl, "cone", None) is not None:
            # real cone: a thin cone shell (air on both sides, as through an open basket) and a fixed motor, inside a
            # frame flange that seals the hole around the surround; the flange's face is at the surround's clamping
            # height (z_edge) and the roll stands above it into the hole
            from .cone import occ_body
            g = pl.cone
            maxh = max(settings.h_min, settings.h_cone_factor * pl.radius)
            core, motor = occ_body(g, pl.front_center, pl.axis, i, maxh, settings.h_min)
            hr = max(pl.thickness, 1.5 * g.thickness)
            base = occ.Pnt(*(pl.front_center + (g.z_edge - hr) * pl.axis))
            ring = occ.Cylinder(base, d, r=pl.seal_radius, h=hr) - occ.Cylinder(base, d, r=g.r_sur, h=hr)
            air = air - motor
            if getattr(pl, "device", None) is not None:          # a phase plug in front of / through the cone
                from .device import occ_solid
                plug = occ_solid(pl.device, g, pl.front_center, pl.axis)
                for f in plug.faces:
                    f.maxh = max(settings.h_min, pl.device.base_radius / 4)
                air = air - plug
        else:
            base = occ.Pnt(*(pl.center - 0.5 * pl.thickness * pl.axis))
            core = occ.Cylinder(base, d, r=pl.radius, h=pl.thickness)
            ring = occ.Cylinder(base, d, r=pl.seal_radius, h=pl.thickness) - core
        air = air - ring
        air = air - core
        cores.append(core)
    shaped = {i for i, pl in enumerate(placements) if getattr(pl, "cone", None) is not None}

    # Tag faces
    for f in air.faces:
        if f.name == "outer":
            continue
        nm = f.name or ""
        if nm.startswith("cone_") and int(nm.rsplit("_", 1)[1]) in shaped:
            continue                                   # named on the real-cone body (geometry/cone.py)
        f.name = "wall"
        c = f.center
        cc = np.array([c.x, c.y, c.z])
        for i, pl in enumerate(placements):
            if i in shaped:
                continue
            if abs(f.mass - np.pi * pl.radius**2) > 0.02 * np.pi * pl.radius**2:
                continue
            if np.linalg.norm(cc - pl.front_center) < 1e-6 + 1e-3 * pl.radius:
                f.name = f"cone_front_{i}"
                f.maxh = max(settings.h_min, settings.h_cone_factor * pl.radius)
            elif np.linalg.norm(cc - pl.back_center) < 1e-6 + 1e-3 * pl.radius:
                f.name = "wall" if pl.one_sided else f"cone_back_{i}"
                f.maxh = max(settings.h_min, settings.h_cone_factor * pl.radius)

    geo = occ.OCCGeometry(air)
    extra = {}
    if any(getattr(getattr(pl, "horn", None), "kind", "") == "rect" for pl in placements):
        # the rectangular horn's lofted spline walls: netgen's default curvature refinement (2) doubles the mesh for
        # no gain at acoustic sizes (wall area within 0.02 %, horn effect within 0.1 dB); 1 keeps a few elements
        # per bend
        extra["curvaturesafety"] = 1.0
    ngmesh = geo.GenerateMesh(maxh=settings.h_max, grading=settings.grading, **extra)
    mesh = from_netgen(ngmesh, domain.center, domain.radius,
                       info={"route": "occ", "h_max": settings.h_max},
                       curved=bool(getattr(settings, "curved", False) or shaped))
    if settings.pml_thickness:
        mesh.info["pml"] = (domain.radius - settings.pml_thickness, settings.pml_thickness)
    _check_tags(mesh, placements)
    return mesh


def _check_tags(mesh: AcousticMesh, placements):
    for i, pl in enumerate(placements):
        sides = ["front"] if pl.one_sided else ["front", "back"]
        for s in sides:
            name = f"cone_{s}_{i}"
            if mesh.tag_area(name) == 0:
                raise ValueError(f"Driver '{pl.label}': no air contact on its {s} face. "
                                 "Check the driver position/axis against the enclosure geometry.")


# ---------------------------------------------------------------- test boxes
def sealed_box(inner: tuple, wall: float = 0.019):
    """Rectangular sealed box, inner dims (w, h, d) m, front baffle at z = d + 2*wall.

    Returns (solid, baffle_z_outer, baffle_center_xy). The driver hole is cut
    through the front baffle by the caller via `with_hole`.
    """
    occ = _occ()
    w, h, d = inner
    outer = occ.Box(occ.Pnt(0, 0, 0), occ.Pnt(w + 2 * wall, h + 2 * wall, d + 2 * wall))
    cav = occ.Box(occ.Pnt(wall, wall, wall), occ.Pnt(w + wall, h + wall, d + wall))
    return outer - cav


def cut_hole(solid, center, axis, radius, length):
    occ = _occ()
    center, axis = np.asarray(center, float), np.asarray(axis, float)
    base = occ.Pnt(*(center - 0.5 * length * axis))
    return solid - occ.Cylinder(base, occ.Vec(*axis), r=radius, h=length)


def add_port(solid, center, axis, radius, length):
    """Round port tube from the baffle outer face inward (axis points outward)."""
    occ = _occ()
    center, axis = np.asarray(center, float), np.asarray(axis, float)
    base = occ.Pnt(*(center - length * axis))
    tube_outer = occ.Cylinder(base, occ.Vec(*axis), r=radius + 0.004, h=length)
    bore = occ.Cylinder(occ.Pnt(*(center - (length + 0.001) * axis)), occ.Vec(*axis), r=radius, h=length + 0.002)
    # The tube wall is only 4 mm thick. With coarse cells the polygons approximating its inner and outer surfaces cut
    # deeper than 4 mm and the two surface meshes cross ("boundary mesh is overlapping"). Cells of 0.4 x radius keep
    # the polygon error near 1.5 mm. (Face sizes carry through the later boolean operations.)
    hp = max(0.004, min(0.4 * radius, 0.02))
    tube_outer.faces.maxh = hp
    bore.faces.maxh = hp
    return (solid + tube_outer) - bore


def quarter_wave_line(inner_w: float, inner_h: float, length: float, wall: float = 0.019):
    """Straight closed-open rectangular line along +z; closed at z=0, open at z=length+wall."""
    occ = _occ()
    outer = occ.Box(occ.Pnt(0, 0, 0), occ.Pnt(inner_w + 2 * wall, inner_h + 2 * wall, length + wall))
    cav = occ.Box(occ.Pnt(wall, wall, wall), occ.Pnt(inner_w + wall, inner_h + wall, length + wall + 0.01))
    return outer - cav
