"""Exact-geometry route (OpenCASCADE via netgen.occ): STEP files and generated test boxes.

The enclosure is given as solid(s) (walls, braces, horn panels). The air domain
is  Sphere - solids - driver plugs. Each driver plug is a disc of radius a (the
piston) inside a sealing ring, so the piston's front/back faces become their
own tagged boundaries: cone_front_<i>, cone_back_<i>.
"""
from __future__ import annotations

import logging

import numpy as np

from ..constants import UNIT_SCALE
from ..mesh.acoustic_mesh import AcousticMesh, from_netgen
from . import ng_isolate
from .scene import Domain, DriverPlacement, MeshSettings

log = logging.getLogger("speakersim.mesh")


def _occ():
    import netgen.occ as occ
    return occ


CAD_SUFFIXES = (".step", ".stp", ".iges", ".igs")


def _read_occ(path):
    """The file's shape. OpenCASCADE converts both formats to millimeters from the units stored in the file.
    netgen recognises IGES only by the ".iges" ending, so a ".igs" file is read through a temporary copy."""
    occ = _occ()
    from pathlib import Path
    p = Path(path)
    if p.suffix.lower() == ".igs":
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            q = Path(td) / (p.stem + ".iges")
            shutil.copyfile(p, q)
            return occ.OCCGeometry(str(q)).shape
    return occ.OCCGeometry(str(p)).shape


def _sew_solids(shape):
    """Solids from loose faces (IGES files often hold surfaces, not solids): sew them into shells and close each
    shell into a solid, turned outward when the faces came in inside-out. [] when nothing closes."""
    occ = _occ()
    faces = list(shape.faces)
    if not faces:
        return []
    bb = shape.bounding_box
    size = max(bb[1].x - bb[0].x, bb[1].y - bb[0].y, bb[1].z - bb[0].z, 1e-9)
    sewn = occ.Sew(faces, tolerance=1e-5 * size)
    closed = []
    for sh in sewn.shells:
        # closed: every edge of the sewn shell borders exactly two of its faces (OCC builds a "solid" from an
        # open shell without complaint, so check first)
        if sum(len(f.edges) for f in sh.faces) != 2 * len({hash(e) for e in sh.edges}):   # .edges repeats shared
            continue
        try:
            so = occ.Solid(sh)
            if so.mass < 0:
                so = occ.Solid(sh.Reversed())
            if so.mass > 0:
                closed.append(so)
        except Exception:  # noqa: BLE001 - an open shell (a gap in the surfaces) cannot become a solid
            continue
    # a shell inside another is a hollow (the inside faces of a box's walls): take it away from the outer one.
    # A body that sits in an existing hollow (a brace inside the box) removes nothing there: it stays a body.
    closed.sort(key=lambda s: -s.mass)
    out = []
    for so in closed:
        lo, hi = shape_bounds(so)
        for i, big in enumerate(out):
            blo, bhi = shape_bounds(big)
            if np.all(lo > blo) and np.all(hi < bhi):
                cut = big - so
                if big.mass - cut.mass > 0.5 * so.mass:
                    out[i] = cut
                    break
        else:
            out.append(so)
    return out


def load_step(path: str, units: str = "mm"):
    """Load a STEP or IGES file and scale it to meters. Returns a single fused shape. IGES surfaces (no solid
    bodies) are sewn into solids."""
    occ = _occ()
    shape = _read_occ(path)
    s = UNIT_SCALE[units]
    if s != 1.0:
        shape = shape.Scale(occ.Pnt(0, 0, 0), s)
    solids = list(shape.solids) or _sew_solids(shape)
    if not solids:
        raise ValueError("The file contains no solids and its surfaces do not close into one (export solid "
                         "bodies, or close the gaps between the surfaces)")
    fused = solids[0]
    for so in solids[1:]:
        fused = fused + so
    return fused


def generate_mesh(shape, **opts):
    """OCCGeometry.GenerateMesh. After a failure netgen keeps the unfinished mesh in a global, and destroying it while
    the process exits aborts Python (a crash report on macOS, after the work is done). Holding a reference that is
    never released keeps it alive."""
    import ctypes
    from netgen.meshing import Mesh
    mesh = Mesh(3)
    try:
        return _occ().OCCGeometry(shape).GenerateMesh(mesh=mesh, **opts)
    except Exception:
        ctypes.pythonapi.Py_IncRef(ctypes.py_object(mesh))
        raise


def shape_bounds(shape):
    bb = shape.bounding_box
    return np.array([bb[0].x, bb[0].y, bb[0].z]), np.array([bb[1].x, bb[1].y, bb[1].z])


def build_air_mesh(solid, placements: list[DriverPlacement], settings: MeshSettings,
                   domain: Domain | None = None, fuse: bool = False, isolate: bool = False) -> AcousticMesh:
    """The air around (and inside) the enclosure, meshed. fuse: join the cabinet and every solid part (horns, covers,
    plugs, motors, frame rings) into one body before cutting it from the air ball, instead of cutting them one by one;
    overlapping or touching parts then leave no slivers between them (the repair step after a failed mesh).
    isolate: run netgen in a child process (geometry/ng_isolate.py), so a crash is one failed attempt."""
    occ = _occ()
    bmin, bmax = shape_bounds(solid)
    horns = []
    from .cover import front_parts, part_maxh
    for pl in placements:      # horns and slotted covers stand out of the baffle: the air ball has to hold them
        for part, mod in front_parts(pl):
            lo, hi = mod.extent(part, pl.front_center, pl.axis)
            bmin, bmax = np.minimum(bmin, lo), np.maximum(bmax, hi)
            hs = mod.occ_solid(part, pl.front_center, pl.axis)
            for f in hs.faces:
                f.maxh = part_maxh(part, settings.h_min, settings.h_max)
            horns.append(hs)
    domain = domain or Domain.around(bmin, bmax, settings.domain_margin + settings.pml_thickness)

    sph = occ.Sphere(occ.Pnt(*domain.center), domain.radius)
    sph.faces.name = "outer"
    obstacles = [solid, *horns]           # cut from the air ball: the cabinet and every solid part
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
            # the ring reaches up to the frame face (z = 0) beside the roll: stopping at the clamping height left a
            # slit between the ring and the panel when roll + recess came out deeper than the panel (B&C 18in on a
            # 19 mm baffle: a 0.2 mm gap all round, the sealed box leaked like a port)
            hz = hr - g.z_edge
            ring = occ.Cylinder(base, d, r=pl.seal_radius, h=hz) - occ.Cylinder(base, d, r=g.r_sur, h=hz)
            obstacles.append(motor)
            if getattr(pl, "device", None) is not None:          # a phase plug in front of / through the cone
                from .device import occ_solid
                plug = occ_solid(pl.device, g, pl.front_center, pl.axis)
                for f in plug.faces:
                    f.maxh = plug_maxh(pl.device, settings.h_min, getattr(pl, "mesh_slit", None))
                obstacles.append(plug)
        else:
            base = occ.Pnt(*(pl.center - 0.5 * pl.thickness * pl.axis))
            core = occ.Cylinder(base, d, r=pl.radius, h=pl.thickness)
            # name the disc's faces before any cut: a part that touches the face (horn vanes starting at the throat)
            # splits it, and the pieces keep the name
            for f in core.faces:
                c = f.center
                cc = np.array([c.x, c.y, c.z])
                if np.linalg.norm(cc - pl.front_center) < 1e-6 + 1e-3 * pl.radius:
                    f.name = f"cone_front_{i}"
                elif np.linalg.norm(cc - pl.back_center) < 1e-6 + 1e-3 * pl.radius:
                    f.name = "wall" if pl.one_sided else f"cone_back_{i}"
                else:
                    continue
                f.maxh = max(settings.h_min, settings.h_cone_factor * pl.radius)
            ring = occ.Cylinder(base, d, r=pl.seal_radius, h=pl.thickness) - core
        obstacles.append(ring)
        cores.append(core)
    if fuse:
        tool = obstacles[0]
        for o in obstacles[1:]:
            tool = tool + o
        try:
            tool = tool.UnifySameDomain()
        except Exception as err:  # noqa: BLE001 - only a tidy-up
            log.debug("UnifySameDomain failed: %s", err)
        air = sph - tool
    else:
        air = sph
        for o in obstacles:
            air = air - o
    for core in cores:
        air = air - core
    shaped = {i for i, pl in enumerate(placements) if getattr(pl, "cone", None) is not None}

    # Tag faces
    for f in air.faces:
        if f.name == "outer":
            continue
        nm = f.name or ""
        if nm.startswith("cone_"):
            continue                                   # named on the driver's own body before the cuts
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

    # a mirror-symmetric air domain: mesh one half (or quarter) and copy it across, so the solver can split its system
    from . import mirror
    planes = []
    if mirror.enabled():
        try:
            planes = mirror.find_planes(air, placements, domain.center)
        except Exception as err:  # noqa: BLE001 - never a reason not to mesh
            log.warning("symmetry check failed (%s); meshing the whole domain", err)
    full = air
    if planes:
        air = mirror.cut(full, planes, domain.center)
        if abs(air.mass * 2 ** len(planes) - full.mass) > 1e-6 * full.mass:
            log.warning("the symmetric part's volume doesn't match; meshing the whole domain")
            air, planes = full, []

    extra = {}
    if any(getattr(getattr(pl, "horn", None), "kind", "") == "rect" for pl in placements):
        # the rectangular horn's lofted spline walls: netgen's default curvature refinement (2) doubles the mesh for
        # no gain at acoustic sizes (wall area within 0.02 %, horn effect within 0.1 dB); 1 keeps a few elements
        # per bend
        extra["curvaturesafety"] = 1.0
    # netgen now and then gives up on one exact geometry ("boundary mesh is overlapping": spline walls of a horn
    # meeting the box's edges at an awkward size) and meshes it with slightly different cells
    # the last try halves the parts' own face sizes (plugs, slots, vanes): the global size never reaches them
    tries = [(settings.h_max, extra), (settings.h_max, {}), (0.85 * settings.h_max, extra),
             (0.7 * settings.h_max, {"_finer_parts": True})]

    def generate(shape, tries=tries):
        for k, (hmax, ex) in enumerate(tries):
            ex = dict(ex)
            if ex.pop("_finer_parts", False):
                for f in shape.faces:
                    if f.maxh < hmax:
                        f.maxh = max(0.5 * f.maxh, 2.5e-4)
            try:
                if isolate and ng_isolate.enabled():
                    ng = ng_isolate.generate(shape, maxh=hmax, grading=settings.grading, **ex)
                else:
                    ng = generate_mesh(shape, maxh=hmax, grading=settings.grading, **ex)
                break
            except Exception as err:            # netgen's NgException
                # a face OCC can't triangulate is the geometry itself, whatever the cell size: no use trying again
                if k == len(tries) - 1 or "could not be built" in str(err):
                    raise
                log.warning("netgen failed (%s); meshing again with other cell sizes", err)
        return from_netgen(ng, domain.center, domain.radius, info={"route": "occ", "h_max": settings.h_max},
                           curved=bool(getattr(settings, "curved", False) or shaped))
    mesh = None
    if planes:
        try:
            mirror.keep_edge_sizes(air, planes)
            coarse = [(settings.h_max, {**extra, "segmentsperedge": s}) for s in mirror.EDGE_SEGMENTS]
            mesh = mirror.reflect(generate(air, coarse + tries), planes)
            log.info("the model is symmetric (%s): meshed one %s and mirrored it",
                     ", ".join("left / right" if a == 0 else "top / bottom" if a == 1 else "front / back"
                               for a, _c, _p in planes), "half" if len(planes) == 1 else "quarter")
        except Exception as err:  # noqa: BLE001
            log.warning("couldn't mesh the symmetric part (%s); meshing the whole domain", err)
    if mesh is None:
        mesh = generate(full)
    if settings.pml_thickness:
        mesh.info["pml"] = (domain.radius - settings.pml_thickness, settings.pml_thickness)
    _check_tags(mesh, placements)
    return mesh


def plug_maxh(dev, h_min: float, slit: float | None = None) -> float:
    """Mesh size on a phase plug's faces: a quarter of its base radius, but no more than about twice its narrowest
    air passage (the gap over the cone, a slot's width): triangles much bigger than the gap reach through to the
    other side of it and netgen stops ("boundary mesh is overlapping"). Not held to h_min there (the slots and the
    gap have to be resolved)."""
    h = max(h_min, dev.base_radius / 4)
    gaps = [float(dev.gap)] if getattr(dev, "gap", 0) else []
    if getattr(dev, "slots", 0):
        gaps.append(float(dev.slot_width))
    if slit:                                      # a thin slit to its own horn / cover wall (collide.check)
        gaps.append(float(slit))
    if gaps:
        h = min(h, max(0.0005, 2.0 * min(gaps)))
    return h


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
