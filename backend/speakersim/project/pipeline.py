"""Project -> geometry -> mesh -> FEM sweep -> stored run -> evaluated curves.

Headless and Qt-free: used by the CLI, the worker process and the tests.

progress(stage, fraction, message) is called with stage in
{"geometry", "mesh", "assemble", "solve", "save"}; fraction is 0..1 within the stage.
"""
from __future__ import annotations

import logging
import time
from dataclasses import replace

import numpy as np

from ..drivers import DriverLibrary
from ..geometry.scene import DriverPlacement
from .io import ProjectDocument
from .model import Project, RunRecord

log = logging.getLogger("speakersim.pipeline")


def _noop(*_a, **_k):
    pass


# ------------------------------------------------------------------ drivers
def eval_driver(lib: DriverLibrary, snap_inst, current=None):
    """The driver of a stored run's instance for evaluation: the run's driver with the CURRENT add-on mass of a
    passive radiator (its tuning is a live setting: the solved air load does not depend on the cone's mass)."""
    d = lib.get(snap_inst.driver_id)
    if d.kind != "passive":
        return d
    src = current if current is not None and current.driver_id == snap_inst.driver_id else snap_inst
    return d.with_added_mass(float(getattr(src, "added_mass", 0.0) or 0.0))


def resolve_drivers(project: Project, lib: DriverLibrary | None = None):
    """Return (placements, drivers) for enabled driver instances, in source order."""
    lib = lib or DriverLibrary()
    placements, drivers = [], []
    for inst in project.drivers:
        drv = lib.for_instance(inst)
        a = drv.piston_radius
        placements.append(DriverPlacement(
            label=inst.label, driver_id=inst.driver_id, center=np.array(inst.center, float),
            axis=np.array(inst.axis, float), radius=a,
            seal_radius=inst.seal_radius or a + 0.015, thickness=inst.thickness,
            one_sided=drv.kind in ("compression", "tweeter"),
            behind=getattr(inst, "mount", "wall") == "behind" and project.enclosure.kind == "stl"))
        dev = None
        if getattr(inst, "device", None):
            from ..geometry import device as devmod
            try:
                dev = devmod.from_record(inst.device)
            except (ValueError, TypeError, KeyError) as err:
                from .preflight import _units
                raise ValueError(f"{inst.label}'s phase plug can't be built: {_units(str(err), project.units)}. "
                                 "Edit or remove it (Loading device).") from err
        cov = getattr(inst, "cover", None)
        placements[-1].cone = (None if project.enclosure.kind == "mesh"      # an imported mesh: its own faces
                               else real_cone(project, drv, placements[-1], force=dev is not None or bool(cov)))
        placements[-1].device = dev if placements[-1].cone is not None else None
        if dev is not None and placements[-1].cone is None and drv.kind == "tweeter" \
                and project.enclosure.kind != "mesh" and not placements[-1].behind:
            from ..geometry import front_plug as fpm     # a plug in front of a dome: a front part, like a horn
            placements[-1].front_plug = fpm.for_driver(drv, dev, placements[-1].seal_radius)
        elif dev is not None and placements[-1].cone is None:
            log.warning("%s: the loading device needs a cone driver in the wall; it is left out", inst.label)
        if getattr(inst, "horn", None):
            from ..geometry import horn as hornmod
            if placements[-1].behind:
                log.warning("%s: a horn needs the driver in the wall (not behind a panel); it is left out",
                            inst.label)
            else:
                placements[-1].horn = hornmod.from_record(inst.horn)
        if cov:
            from ..geometry import cover as covmod
            if placements[-1].behind:
                log.warning("%s: a slotted cover needs the driver in the wall (not behind a panel); it is left out",
                            inst.label)
            elif placements[-1].horn is not None:
                log.warning("%s: a driver takes a horn or a slotted cover, not both; the cover is left out",
                            inst.label)
            else:
                placements[-1].cover = covmod.from_record(cov)
        drivers.append(drv)
    if not placements:
        raise ValueError("the project has no drivers; place at least one driver before running")
    labels = [p.label for p in placements]
    if len(set(labels)) != len(labels):
        raise ValueError("driver labels must be unique")
    return placements, drivers


CONE_KA = 0.6          # the real shape changes the response by 0.5 dB from ka ~0.6 (axisymmetric study, any size)
CONE_VOLUME = 0.02     # ... and the box resonance by up to ~1 % once the driver takes 2 % of the box air


def shape_matters_from(a: float) -> float:
    """Frequency (Hz) above which a cone of radius a responds differently from a flat disc (ka = CONE_KA)."""
    from ..constants import C0
    return CONE_KA * C0 / (2 * np.pi * a)


def cone_choice(project: Project, drv, pl, device: bool = False):
    """(geometry or None, reason): whether this placed driver is simulated with its real cone shape
    (geometry.cone.ConeGeometry) or as a flat disc (None), and why, in plain words. Cone drivers in the wall only
    (tweeters and compression drivers keep their own models; an STL driver behind a panel keeps the flat disc)."""
    if getattr(project.enclosure, "kind", "") == "mesh":
        return None, "imported mesh: the mesh's own driver faces"
    if drv.kind != "woofer":
        return None, "not a cone driver"
    if getattr(pl, "behind", False):
        return None, "mounted behind a panel: flat disc"
    mode = getattr(project.mesh, "cone_model", "auto") or "auto"
    if mode == "flat" and not device:
        return None, "flat disc (set by you)"
    from ..geometry import cone
    shape = drv.cone_shape()
    if shape is None:
        return None, "no cone"
    geom = cone.resolve(shape, drv.Sd, max_outer=pl.seal_radius - 0.006, min_depth=pl.thickness,
                        mounting_depth=getattr(drv, "mounting_depth", None))
    if geom.shape.surround_width < shape.surround_width - 1e-6:
        log.info("%s: surround narrowed to %.1f mm to fit inside the frame", pl.label, geom.shape.surround_width * 1e3)
    if device:
        return geom, "real shape: a phase plug is fitted"
    if mode == "real":
        return geom, "real shape (set by you)"
    from . import engines
    top = engines.geometry_top(project)
    f_shape = shape_matters_from(drv.piston_radius)
    if top >= f_shape:
        return geom, (f"real shape: the 3D FEM range reaches {top:.0f} Hz and this cone's shape matters from about "
                      f"{f_shape:.0f} Hz")
    vol = _box_volume(project)
    if vol:
        share = geom.displaced_volume() / vol
        if share >= CONE_VOLUME:
            return geom, f"real shape: the driver takes up {100 * share:.1f} % of the box air"
    return None, (f"flat disc: the 3D FEM range stops at {top:.0f} Hz, below where this cone's shape matters "
                  f"(about {f_shape:.0f} Hz)")


def _box_volume(project: Project):
    """Net box volume (m^3) when it is known before meshing (design-wizard boxes), else None."""
    enc = project.enclosure
    if enc.kind != "wizard" or not enc.params:
        return None
    try:
        from ..geometry import wizard
        return float(wizard.describe(enc.params)["net_volume"]) or None
    except Exception:  # noqa: BLE001 - an unusual wizard design: no volume test
        return None


def real_cone(project: Project, drv, pl, force: bool = False):
    """The placement's curved cone (geometry.cone.ConeGeometry) or None (flat disc): see cone_choice."""
    return cone_choice(project, drv, pl, device=force)[0]


# ------------------------------------------------------------------ geometry + mesh
def enclosure_geometry(doc: ProjectDocument, placements=None, cut_holes: bool = True):
    """The enclosure as ("occ", solid) or ("stl", trimesh), with driver holes cut
    (OCC route only). Shared by the mesher and the 3D viewport."""
    from ..geometry import occ_builder as ob
    from ..geometry import stl_builder as sb
    from ..geometry import wizard

    p = doc.project
    enc = p.enclosure
    if enc.kind == "mesh":                  # an imported volume mesh: its cabinet surfaces, for the 3D view
        import trimesh

        from ..geometry import mesh_import
        v, f = mesh_import.wall_surface(doc)
        return "stl", trimesh.Trimesh(v, f, process=False)
    if enc.kind == "stl":
        from ..geometry.orient import orient_trimesh
        m = sb.load_stl(str(doc.asset_path(enc.asset)), enc.units)
        return "stl", orient_trimesh(m, enc.rotations, enc.recenter)
    if enc.kind == "wizard":
        if not enc.params:
            return "none", None
        solid = wizard.build_solid(enc.params)
    elif enc.kind == "step":
        from ..geometry.orient import orient_occ
        solid = orient_occ(ob.load_step(str(doc.asset_path(enc.asset)), enc.units), enc.rotations, enc.recenter)
    else:
        raise ValueError(f"unknown enclosure kind '{enc.kind}'")
    if cut_holes and placements:
        for inst, pl in zip(p.drivers, placements):
            if inst.cut_hole:
                solid = _cut_hole_clean(ob, solid, pl, inst, p.units)
    return "occ", solid


SLIVER = 0.0003     # m: a face narrower than this (2 x area / perimeter) after a cut is a sliver netgen can't mesh


def _narrowest(shape) -> float:
    w = np.inf
    for f in shape.faces:
        per = sum(e.mass for e in f.edges)
        if per > 0:
            w = min(w, 2 * f.mass / per)
    return float(w)


def _cut_hole_clean(ob, solid, pl, inst, units: str = "mm"):
    """Cut a driver's mounting hole. When the hole's wall grazes another face (an inner panel of a line a fraction of
    a mm from the hole) the cut leaves a sliver face that netgen can't mesh (it can even crash); the hole is then
    made 1 mm smaller or larger, whichever leaves none."""
    r0 = hole_radius(pl)
    before = _narrowest(solid)
    out = ob.cut_hole(solid, pl.center, pl.axis, r0, inst.hole_depth)
    try:
        if _narrowest(out) >= min(SLIVER, before):
            return out
        for r in (r0 - 0.001, r0 + 0.001, r0 - 0.002):
            if r <= pl.radius or r >= float(pl.seal_radius) - 0.0005:
                continue
            alt = ob.cut_hole(solid, pl.center, pl.axis, r, inst.hole_depth)
            if _narrowest(alt) >= min(SLIVER, before):
                from .preflight import _units
                log.warning("%s", _units(f"{pl.label}: the mounting hole grazed another face (a sliver); cut it "
                                         f"{abs(r - r0) * 1000:.1f} mm {'smaller' if r < r0 else 'larger'} instead",
                                         units))
                return alt
    except Exception as err:  # noqa: BLE001 - the check only helps
        log.debug("hole sliver check failed: %s", err)
    return out


def hole_radius(pl) -> float:
    """Radius of the mounting hole cut for a placement: 5 mm inside the frame's seal ring, but kept 0.75 mm clear of
    the inner wall of a part standing over it (a slotted cover's chamber or a round horn's throat often lands within a
    fraction of a mm of the hole, and two coaxial walls that close leave a sliver netgen can't mesh)."""
    r = float(pl.seal_radius) - 0.005
    inner = []
    if getattr(pl, "cover", None) is not None:
        inner.append(float(pl.cover.chamber_radius))
    h = getattr(pl, "horn", None)
    if h is not None and hasattr(h, "throat_radius") and not hasattr(h, "cells_w"):
        inner.append(float(h.throat_radius))
    for ri in inner:
        if abs(r - ri) < 0.00075:
            r = ri + 0.00075 if ri + 0.00075 < float(pl.seal_radius) - 0.001 else ri - 0.00075
    return r


def fem_top(project: Project) -> float:
    """Highest frequency the 3D FEM solver has to cover (the hybrid cut-over plus its blend band, or the sweep top)."""
    s = project.sweep
    if no_fem(project):            # Instant: one coarse 3D frequency only anchors the arrays
        return min(s.f_max, s.f_min * HYBRID_BLEND)
    cut = float(getattr(s, "fem_fmax", 0) or 0)
    return min(s.f_max, cut * HYBRID_BLEND) if cut > 0 else s.f_max


def no_fem(project: Project) -> bool:
    """No 3D FEM range at all: the Instant configuration (1D network + baffled piston over the whole sweep), or the
    Transient one with its 3D FEM limit at Start (the transient solver over the whole sweep)."""
    if (getattr(project.sweep, "engines", None) or {}).get("preset") == "instant":
        return True
    from .engines import transient_only
    return transient_only(project)


HYBRID_BLEND = 1.12   # FEM and analytic overlap from cut/1.12 to cut*1.12 and are blended there


def build_mesh(doc: ProjectDocument, placements, progress=_noop):
    from ..geometry import occ_builder as ob
    from ..geometry import stl_builder as sb

    p = doc.project
    enc = p.enclosure
    settings = replace(p.mesh)
    # the mesh resolves exactly the frequencies the 3D FEM solver is asked for (fineness = elements per wavelength)
    settings.f_max = fem_top(p)
    from ..fem.exterior import margins
    from .engines import exterior
    settings.domain_margin, settings.pml_thickness = margins(exterior(p), settings.h_max)
    if float(getattr(p.sweep, "air_clearance", 0.0) or 0.0) > 0:      # the user's own air-ball size
        settings.domain_margin = float(p.sweep.air_clearance)
    if enc.kind == "mesh":                  # an imported volume mesh goes straight to the solver
        from ..geometry import mesh_import
        progress("mesh", 0.0, f"reading the imported mesh {enc.asset}")
        mesh = mesh_import.project_mesh(doc, placements)
        progress("mesh", 1.0, f"mesh: {len(mesh.points)} nodes, {len(mesh.tets)} tets (imported)")
        return mesh
    progress("geometry", 0.0, f"building {enc.kind} geometry")
    kind, geo = enclosure_geometry(doc, placements)
    if kind == "none":
        raise ValueError("the project has no enclosure yet")
    if kind == "occ":
        solid = geo
        mesh = _mesh_occ(ob, solid, placements, settings, progress, getattr(p, "units", "mm"))
    else:
        m = geo
        settings.voxel_pitch = enc.voxel_pitch
        settings.max_wall_thickness = enc.max_wall_thickness
        holes = [(pl.center, pl.axis, pl.seal_radius - 0.005, inst.hole_depth)
                 for inst, pl in zip(p.drivers, placements) if inst.cut_hole]
        key = _stl_mesh_key(doc, placements, settings, holes)
        mesh = _mesh_cache_load(key)
        if mesh is not None:
            progress("mesh", 0.9, "reusing the mesh from the last run (model, drivers and mesh settings unchanged)")
        else:
            progress("mesh", 0.0, "rebuilding the STL surface and meshing the air")
            mesh = sb.build_air_mesh(m, placements, settings, holes=holes,
                                     progress=lambda f, t: progress("mesh", f, t))
            _mesh_cache_save(key, mesh)
    progress("mesh", 1.0, f"mesh: {len(mesh.points)} nodes, {len(mesh.tets)} tets")
    return mesh


def _mesh_occ(ob, solid, placements, settings, progress, units: str = "mm"):
    """Mesh the air around an exact (OCC) cabinet and its parts. First the parts are checked against each other
    (geometry/collide.py, a fraction of a second): a driver whose exit is covered stops here with a plain message
    instead of minutes later; tiny slivers are cleared by moving a driver a millimeter or two. If netgen still fails,
    the mesh is tried once more with every solid part joined into one body, and a failure after that says which parts
    are the likely cause."""
    import copy

    from ..geometry import collide
    issues = collide.check(placements, solid, settings.h_min, units)
    for it in issues:
        if it.level in ("error", "warn"):
            log.warning("design check: %s", it.message)
    errors = [it for it in issues if it.level == "error"]
    if errors:
        raise ValueError(collide.summary(errors))
    pls = [copy.copy(pl) for pl in placements]
    moved = collide.apply_nudges(pls, issues)
    for it in issues:                              # a plug close to its own horn/cover: fine faces across the slit
        for i, w in (it.slit or {}).items():
            pls[i].mesh_slit = min(w, getattr(pls[i], "mesh_slit", None) or w)
    if moved:
        progress("mesh", 0.0, "clearing thin slivers for the mesh: " + "; ".join(moved))
    progress("mesh", 0.0, "meshing air domain")
    try:
        return ob.build_air_mesh(solid, pls, settings, isolate=True)
    except Exception as err:  # noqa: BLE001 - netgen's NgException, or a driver face lost in the cuts
        first = err
    progress("mesh", 0.0, f"the mesh failed ({first}); joining the solid parts into one body and meshing again")
    try:
        return ob.build_air_mesh(solid, pls, settings, fuse=True, isolate=True)
    except Exception as err:  # noqa: BLE001
        why = collide.summary(issues, mesh_only=True)
        fine = collide.fine_features(pls, units)
        if why:
            hint = f" Likely cause: {why}"
        elif fine:
            hint = (" No parts clash; the finest parts are the likely cause: " + "; ".join(fine[:3]) +
                    ". Make them a little thicker, wider or fewer, or change the 3D FEM mesh setting.")
        else:
            hint = (" No parts clash; a part's shape itself may be too fine or thin for the mesher. Make it a little "
                    "thicker or simpler, or change the 3D FEM mesh setting.")
        raise ValueError(f"The air around the cabinet couldn't be meshed ({err}).{hint}") from first


def stl_plug_thickness(doc: ProjectDocument, inst) -> float:
    """Thickness of the exact driver disc the STL route uses for this driver (cone faces at center +- half)."""
    from ..geometry.stl_repair import auto_pitch
    enc = doc.project.enclosure
    pitch = enc.voxel_pitch
    if not pitch:
        _kind, m = enclosure_geometry(doc, None, cut_holes=False)
        pitch = auto_pitch(m)
    return max(float(inst.thickness), 4.0 * pitch)


def seat_behind_panel(doc: ProjectDocument, inst):
    """New center for a driver mounted behind a panel (imported STL models): moved along its axis so its frame face
    lies on the back of the panel nearest it, the cone firing through the panel's openings. None if no panel is
    found within 6 cm of the frame face."""
    from ..geometry import stl_repair as sr
    from ..geometry.placement import seat_behind_panel as seat
    _kind, m = enclosure_geometry(doc, None, cut_holes=False)
    m = sr._clean(m)
    lib = DriverLibrary()
    radius = lib.get(inst.driver_id).piston_radius
    return seat(m.vertices, m.faces, inst.center, inst.axis, radius, inst.thickness)


def driver_fit(doc: ProjectDocument):
    """How every driver sits in the model, without meshing: [(label, ok, message)]. Imported STL models only (the
    exact CAD routes check this while meshing)."""
    from ..geometry import stl_repair as sr
    p = doc.project
    if p.enclosure.kind != "stl":
        return []
    placements, _drv = resolve_drivers(p)
    _kind, m = enclosure_geometry(doc, None, cut_holes=False)
    holes = [(pl.center, pl.axis, pl.seal_radius - 0.005, inst.hole_depth)
             for inst, pl in zip(p.drivers, placements) if inst.cut_hole]
    return sr.driver_fit(m, placements, p.enclosure.voxel_pitch, holes, p.enclosure.max_wall_thickness)


# ------------------------------------------------------------------ STL mesh cache
MESH_CACHE_KEEP = 6        # most recent STL meshes kept on disk


def _mesh_cache_dir():
    from ..drivers.library import user_data_dir
    d = user_data_dir() / "meshcache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _stl_mesh_key(doc: ProjectDocument, placements, settings, holes) -> str:
    """Everything the STL air mesh depends on: the model file's bytes, its orientation, the repair settings, the
    drivers and the mesh settings."""
    import hashlib
    import json

    from ..geometry.stl_repair import REPAIR_VERSION
    enc = doc.project.enclosure
    h = hashlib.sha1()
    h.update(doc.asset_path(enc.asset).read_bytes())
    r = lambda v: [round(float(x), 7) for x in np.ravel(v)]   # noqa: E731
    h.update(json.dumps({
        "v": REPAIR_VERSION, "units": enc.units, "rot": enc.rotations, "recenter": enc.recenter,
        "pitch": settings.voxel_pitch, "wall": settings.max_wall_thickness,
        "mesh": [settings.h_max, settings.h_min, settings.h_cone_factor, settings.grading,
                 settings.domain_margin, settings.pml_thickness],
        "drivers": [[r(pl.center), r(pl.axis), r(pl.radius), r(pl.seal_radius), r(pl.thickness), pl.one_sided,
                     bool(getattr(pl, "behind", False)), _cone_key(pl),
                     pl.device.to_record() if getattr(pl, "device", None) is not None else None,
                     pl.horn.to_record() if getattr(pl, "horn", None) is not None else None,
                     pl.cover.to_record() if getattr(pl, "cover", None) is not None else None]
                    for pl in placements],
        "holes": [[r(c), r(a), r(rr), r(L)] for c, a, rr, L in holes],
    }, sort_keys=True, default=str).encode())
    return h.hexdigest()


def _cone_key(pl):
    g = getattr(pl, "cone", None)
    if g is None:
        return None
    return [g.shape.to_record(), [round(float(getattr(g, k)), 7) for k in
            ("Sd", "r_hole", "r_cap", "r_cone", "r_sur", "z_edge", "z_inner", "thickness", "r_pole", "z_pole_top",
             "r_mag", "z_mag_top", "z_back")]]


def _mesh_cache_load(key):
    import json

    from ..mesh.acoustic_mesh import AcousticMesh
    try:
        f = _mesh_cache_dir() / f"{key}.npz"
        if not f.exists():
            return None
        z = np.load(f, allow_pickle=False)
        f.touch()
        return AcousticMesh(z["points"], z["tets"], z["tris"], z["tri_tag"], [str(x) for x in z["tag_names"]],
                            z["domain_center"], float(z["domain_radius"]), tet_region=z["tet_region"],
                            info=json.loads(str(z["info"])))
    except Exception as e:  # noqa: BLE001  (a damaged cache file is simply rebuilt)
        log.warning("mesh cache unreadable (%s); rebuilding", e)
        return None


def _mesh_cache_save(key, mesh):
    import json
    try:
        d = _mesh_cache_dir()
        np.savez_compressed(d / f"{key}.npz", points=mesh.points, tets=mesh.tets, tris=mesh.tris,
                            tri_tag=mesh.tri_tag, tag_names=np.array(mesh.tag_names),
                            domain_center=mesh.domain_center, domain_radius=mesh.domain_radius,
                            tet_region=mesh.tet_region, info=json.dumps(mesh.info, default=str))
        old = sorted(d.glob("*.npz"), key=lambda q: q.stat().st_mtime, reverse=True)[MESH_CACHE_KEEP:]
        for q in old:
            q.unlink(missing_ok=True)
    except Exception as e:  # noqa: BLE001
        log.warning("mesh cache not written: %s", e)


def observation_for(project: Project, placements, mesh):
    from ..fem.simulation import Observation
    s = project.sweep
    fronts = np.array([pl.front_center for pl in placements])
    ref = np.array(s.ref, float) if s.ref else fronts.mean(axis=0)
    fwd = np.array(s.forward, float) if s.forward else np.mean([pl.axis for pl in placements], axis=0)
    if np.linalg.norm(fwd) < 1e-9:
        fwd = placements[0].axis
    fwd = fwd / np.linalg.norm(fwd)
    up = np.array(s.up, float) if s.up else np.array([0.0, 1.0, 0.0])
    if abs(np.dot(up, fwd)) > 0.95:
        up = np.array([0.0, 0.0, 1.0]) if abs(fwd[2]) < 0.95 else np.array([1.0, 0.0, 0.0])
    planes = placement_planes(project, mesh)
    reach = max([0.0] + [abs(c - mesh.domain_center[a]) for a, c in planes])
    # evaluation sphere must enclose the FEM domain (and keep every image point outside it)
    r_eval = max(3.0, 2.0 * (mesh.domain_radius + np.linalg.norm(ref - mesh.domain_center)) + 4 * reach)
    if planes:  # images must be in the true far field too: evaluate far away (results are scaled to 1 m)
        r_eval = max(r_eval, 30.0)
    return Observation(ref, fwd, up, r_eval, sphere_n=int(s.sphere_points or 0), planes=planes)


PLACEMENTS = {"free": [], "floor": ["floor"], "floor_back": ["floor", "back"], "corner": ["floor", "back", "side"]}


def placement_planes(project: Project, mesh) -> list:
    """Rigid mirror planes [(axis, coordinate)] from the placement preset, relative to the enclosure's
    bounding box (enclosure coordinates: +Y up, +Z front, X width)."""
    pl = project.sweep.placement or {}
    kinds = PLACEMENTS.get(pl.get("preset", "free"), [])
    if not kinds:
        return []
    wall = mesh.tris_with_tag("wall")
    P = mesh.points[np.unique(wall)] if len(wall) else mesh.points
    lo, hi = P.min(axis=0), P.max(axis=0)
    out = []
    if "floor" in kinds:
        out.append((1, float(lo[1] - pl.get("floor", 0.0))))
    if "back" in kinds:
        out.append((2, float(lo[2] - pl.get("back", 0.0))))
    if "side" in kinds:
        out.append((0, float(lo[0] - pl.get("side", 0.0)) if pl.get("side_dir", "left") == "left"
                    else float(hi[0] + pl.get("side", 0.0))))
    return out


SNAP_BUDGET_BYTES = 40e6  # stored 3D fields per run (complex64)


def default_snap_freqs(freqs, n=8, nverts=None, nsrc=1):
    """3D-field snapshot frequencies taken from the sweep grid (no extra solves).
    With the mesh size known: EVERY sweep frequency while the stored fields stay under
    SNAP_BUDGET_BYTES (so the field viewer's frequency slider is smooth), else evenly thinned."""
    if nverts:
        n = int(max(8, min(len(freqs), SNAP_BUDGET_BYTES // (8 * nverts * max(nsrc, 1)))))
    n = min(n, len(freqs))
    idx = np.unique(np.round(np.linspace(0, len(freqs) - 1, n)).astype(int))
    return [float(freqs[i]) for i in idx]


FEM_EXTRA_MAX = 24      # extra 3D solves per run around sharp resonances


def probes_for(project: Project) -> list:
    from ..fem.probes import ProbeSpec
    from ..geometry import wizard
    specs = []
    if project.enclosure.kind == "wizard":
        specs += wizard.default_probes(project.enclosure.params)
    specs += list(project.sweep.probes)
    return [ProbeSpec.from_dict(d) for d in specs]


# ------------------------------------------------------------------ run
def run(doc: ProjectDocument, name: str | None = None, progress=_noop, workers: int | None = None,
        lib: DriverLibrary | None = None, solver: str = "cpu") -> RunRecord:
    """Build, mesh, solve and store a run inside the document (not saved to disk).
    solver: "cpu", or "gpu" to factorise on an NVIDIA GPU when the optional add-on works (else CPU)."""
    import logging
    log = logging.getLogger("speakersim.run")
    from ..fem.simulation import log_frequencies, run_sweep
    from ..fem.solver import FEMModel, Source

    t0 = time.time()
    p = doc.project
    placements, drivers = resolve_drivers(p, lib)
    log.info("simulating '%s': %d driver(s), %s enclosure", p.name, len(placements),
             p.enclosure.params.get("type", p.enclosure.kind) if p.enclosure.kind == "wizard" else p.enclosure.kind)
    log.info("meshing the air inside and around the enclosure (up to %.0f Hz)...", p.mesh.f_max)
    tm = time.time()
    mesh = build_mesh(doc, placements, progress)
    log.info("mesh ready in %.1f s: %s tetrahedra, %s vertices", time.time() - tm, f"{len(mesh.tets):,}",
             f"{len(mesh.points):,}")
    shut = mesh.sealed_in(len(placements))
    if shut:
        names = [p.drivers[i].label for i in shut]
        raise ValueError(f"{', '.join(names)} can't be heard: no air path leads from either side of "
                         f"{'its' if len(names) == 1 else 'their'} cone to the outside, so "
                         f"{'its' if len(names) == 1 else 'their'} sound would stay inside the box. A chamber, a "
                         "part or a blocked port closes it in: check Edit design (Fix these before applying).")
    from ..materials import damping
    if damping.is_active(p):
        dm = damping.apply(p, mesh)
        log.info("damping: %s (%.2f m2 of lined wall, %.1f L filled)", damping.summary(p), dm["lining_area"],
                 dm["fill_volume"] * 1e3)
    progress("assemble", 0.0, "assembling FEM matrices")
    ta = time.time()
    from . import engines
    ext = engines.exterior(p)
    model = FEMModel(mesh, [Source(pl, d, i) for i, (pl, d) in enumerate(zip(placements, drivers))],
                     order=p.sweep.order, boundary_losses=p.sweep.boundary_losses,
                     lining=damping.lining_spec(p), exterior=ext, f_top=fem_top(p),
                     cabinet=damping.cabinet_walls(p, mesh))
    from ..fem.exterior import EXTERIORS
    log.info("assembled the FEM system in %.1f s: %s unknowns%s; outside air: %s", time.time() - ta,
             f"{model.ndofs:,}", ", with boundary-layer losses" if p.sweep.boundary_losses else "",
             EXTERIORS[ext][0].lower() + EXTERIORS[ext][1:]
             + (f", spherical harmonics to order {model.dtn_L}" if ext == "dtn" else ""))
    if model.cabinet_beta:
        log.info("cabinet walls: %s (%.1f %% absorption on the bare inside walls)",
                 damping.WALLS[damping.settings(p)["walls"]][0].lower(), 800 * model.cabinet_beta)
    if solver == "gpu":
        from ..fem import gpu
        st = gpu.status()
        if st["available"]:
            model.backend = "gpu"
            log.info("solver: NVIDIA GPU (%s, %.0f GB)", st["device"], st["memory_gb"])
        else:
            log.info("solver: CPU (GPU requested, but %s)", st["reason"] or "not available")
    else:
        log.info("solver: CPU (SuperLU, threaded)")
    progress("assemble", 1.0, f"{model.ndofs} degrees of freedom")
    freqs = log_frequencies(p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave)
    obs = observation_for(p, placements, mesh)
    cut = float(p.sweep.f_min) if no_fem(p) else float(getattr(p.sweep, "fem_fmax", 0) or 0)
    hybrid = no_fem(p) or (cut > 0 and freqs[-1] > cut * HYBRID_BLEND)
    f_fem = freqs[freqs <= cut * HYBRID_BLEND] if hybrid else freqs
    if not len(f_fem):              # the whole sweep lies above the cut-over: one 3D frequency anchors the blend
        f_fem = freqs[:1]

    def on_freq(n, total, f):
        progress("solve", n / total, f"{n}/{total} frequencies ({f:.1f} Hz)")

    progress("solve", 0.0, f"solving {len(f_fem)} frequencies in 3D"
             + (f" (other solvers above {cut:.0f} Hz)" if hybrid else ""))
    snaps = [x for x in (p.sweep.snap_freqs or default_snap_freqs(f_fem, nverts=len(mesh.points),
                                                                    nsrc=len(placements))) if x <= f_fem[-1]]
    sweep = run_sweep(model, f_fem, obs, snap_freqs=snaps, progress=on_freq, workers=workers,
                      probes=probes_for(p))
    # extra 3D solves around resonances the grid is too coarse for (post/refine.py), where the 3D answer stands
    from ..post import refine as RF
    f_lim = min(engines.fem_only_top(p) if hybrid else np.inf, float(f_fem[-1]))
    n_extra = 0
    for _ in range(2):
        fe = RF.extra_points(sweep.freqs, RF.sharp_features(sweep.freqs, sweep.Za, sweep.H, limit=FEM_EXTRA_MAX // 6), lo=float(f_fem[0]),
                             hi=f_lim)[:max(0, FEM_EXTRA_MAX - n_extra)]
        if not len(fe):
            break
        progress("solve", 1.0, f"{len(fe)} extra frequencies around sharp resonances")
        sweep = RF.merge(sweep, run_sweep(model, fe, obs, workers=workers, probes=probes_for(p)))
        freqs = np.union1d(freqs, fe)
        n_extra += len(fe)
    from ..fem.simulation import release_reduced
    release_reduced(model)          # the reduced groups kept for the extra points: their factorisations
    if n_extra:
        log.info("3D: %d extra frequencies around sharp resonances", n_extra)
        sweep.timings["refined_fem"] = n_extra
    eng = engines.plan(p, lib)
    if hybrid:
        # the solvers above the 3D FEM range report as their own stage ("extend"; fraction -1 = text only), so the
        # progress bar can give them their share of the run instead of sitting at the end of the 3D sweep
        def on_bem(n, total, f):
            progress("extend", n / max(total, 1), f"BEM radiation {n}/{total} ({f:.0f} Hz)")
        sweep = engines.extend(sweep, freqs, p, placements, obs, mesh, progress=on_bem, doc=doc,
                               status=lambda text, frac=-1.0: progress("extend", frac, text))
    modes = None
    if eng["modes"]["on"]:
        from ..fem.modes import find_modes
        f_lo = max(float(p.sweep.f_min), 10.0)
        f_hi = min(float(eng["modes"]["fmax"]), fem_top(p))
        progress("extend", -1.0, "finding the box resonances")
        log.info("finding box resonances (eigenmodes) from %.0f to %.0f Hz...", f_lo, f_hi)
        try:
            modes = find_modes(model, f_lo, f_hi, engines.inside_mask(p, mesh), count=eng["modes"]["count"],
                               describe=lambda sh: engines.describe_mode(p, mesh, sh))
            for k, (fm, qm, wm) in enumerate(zip(modes.freqs, modes.q, modes.where)):
                log.info("  resonance %d: %.1f Hz, Q %.1f, %s", k + 1, fm, qm, wm)
        except Exception as e:  # noqa: BLE001 - a failed mode search never loses the run
            log.warning("the box resonance search failed (%s: %s); the run is kept without it", type(e).__name__, e)
    if any(getattr(pl, "cone", None) is not None for pl in placements):
        from ..fem.airload import mass_correction
        progress("extend", -1.0, "air load of the real cone shapes")
        dm = [float(mass_correction(pl.cone)) if getattr(pl, "cone", None) is not None else 0.0
              for pl in placements]
        sweep.mass_correction = dm
        log.info("real cones: extra air mass over a flat disc %s g", ", ".join(f"{x * 1e3:.3f}" for x in dm))
        top = engines.geometry_top(p)
        sweep.flex = [({**pl.cone.flex_record(), "top": top} if getattr(pl, "cone", None) is not None else None)
                      for pl in placements]
        for pl, fx in zip(placements, sweep.flex):
            if fx:
                log.info("%s: cone breakup from %.0f Hz (%s cone)", pl.label, fx["onset"], pl.cone.shape.material)
    log.info("storing results")
    rec = p.new_run(name)
    progress("save", 0.0, "storing results")
    sweep.save(doc.results_dir(rec.id))
    save_fdtd_pictures(sweep, doc.results_dir(rec.id))
    if modes is not None:
        modes.save(doc.results_dir(rec.id) / "modes.npz")
    mesh.save(doc.results_dir(rec.id) / "mesh.npz")
    rec.mesh_summary = _jsonable(mesh.summary())
    rec.timings = _jsonable({"fem_freqs": len(f_fem), "analytic_freqs": 0,   # (hybrid runs overwrite these)
                             **sweep.timings, "exterior": ext, "modes": int(len(modes.freqs)) if modes else 0,
                             "wall_s": time.time() - t0})
    snap = p.to_dict()
    snap.pop("runs", None)
    snap.setdefault("sweep", {})["damping"] = damping.settings(p)     # with the defaults it ran with (cabinet walls)
    rec.snapshot = snap
    p.runs.append(rec)
    progress("save", 1.0, f"done in {time.time() - t0:.0f} s")
    return rec


def save_fdtd_pictures(sweep, folder) -> None:
    """The transient solver's 3D pressure fields (fdtd_field.npz) and time movie (fdtd_movie.npz), when it made
    them. Half precision keeps them to a few tens of MB."""
    vol = getattr(sweep, "fdtd_volume", None)
    if vol is not None:
        F = vol["fields"]
        np.savez_compressed(folder / "fdtd_field.npz", freqs=vol["freqs"], re=F.real.astype(np.float16),
                            im=F.imag.astype(np.float16), origin=vol["origin"], spacing=vol["spacing"],
                            solid=vol["solid"], porous=vol["porous"])
    mov = getattr(sweep, "fdtd_movie", None)
    if mov is not None:
        np.savez_compressed(folder / "fdtd_movie.npz", frames=mov["frames"], dt=mov["dt"], times=mov.get("times", []), origin=mov["origin"],
                            spacing=mov["spacing"], solid=mov["solid"], t0=mov["t0"], tau=mov["tau"], f_show=mov.get("f_show", 0.0))


def crossover_setup(project: Project, insts):
    """(drives, channels) for drivers `insts` (in source order) from the project's crossover, or (None, None) when
    the crossover is off. A driver in a channel takes the channel's filters, level, delay and polarity at the
    crossover's amplifier voltage (its own Enabled switch still applies); drivers in no channel keep their own drive."""
    from .model import DriveSpec
    xo = project.crossover or {}
    if not xo.get("enabled") or not xo.get("channels"):
        return None, None
    current = {d.id: d for d in project.drivers}
    by_label = {d.label: d for d in project.drivers}
    drives, chans = [], []
    member_of = {}
    for c, ch in enumerate(xo["channels"]):
        for did in ch.get("drivers", []):
            member_of[did] = c
    for j, inst in enumerate(insts):
        live = current.get(inst.id) or by_label.get(inst.label) or inst
        c = member_of.get(inst.id, member_of.get(live.id))
        if c is None:
            drives.append(live.drive)
            continue
        ch = xo["channels"][c]
        passive = xo.get("type") == "passive"     # a passive network replaces the ideal filters and the gain stage
        drives.append(DriveSpec(voltage=float(xo.get("voltage", 2.83)), polarity=int(ch.get("polarity", 1)),
                                gain_db=0.0 if passive else float(ch.get("gain_db", 0.0)),
                                delay_s=float(ch.get("delay_s", 0.0)),
                                hp=None if passive else ch.get("hp"), lp=None if passive else ch.get("lp"),
                                enabled=live.drive.enabled, dsp=None if passive else (ch.get("dsp") or None)))
    for c, ch in enumerate(xo["channels"]):
        mem = [j for j, inst in enumerate(insts) if member_of.get(inst.id) == c or
               member_of.get((current.get(inst.id) or by_label.get(inst.label) or inst).id) == c]
        if mem:
            e = {"name": ch.get("name", f"Channel {c + 1}"), "members": mem, "wiring": ch.get("wiring", "parallel")}
            if xo.get("type") == "passive":
                e["network"] = list(ch.get("network") or [])
            chans.append(e)
    return drives, chans


def apply_networks(sweep, drv, drives, channels, evaluate):
    """Evaluate with passive crossover networks. Each network is loaded by its channel's real impedance (the
    channel driven alone, the others shorted: what an impedance meter sees, independent of the drive), which a
    first pass provides; the network's transfer then multiplies the members' drive. The amplifier sees the
    network's input impedance, and all passive channels share one amplifier."""
    import copy
    from ..crossover import network
    f = sweep.freqs
    first = evaluate(sweep, drv, drives, channels)
    drives = [copy.copy(d) for d in drives]
    Yamp = np.zeros(len(f), complex)
    sols = {}
    for ch in channels:
        Zl = first["channels"].get(ch["name"], {}).get("impedance")
        if Zl is None:
            continue
        Zl = np.where(np.isfinite(Zl), Zl, 1e6)
        sol = network.solve(ch["network"], f, Zl)
        sols[ch["name"]] = (sol, Zl)
        for j in ch["members"]:
            drives[j].tf = sol["H"]
        Yamp = Yamp + sol["I_in"]
    out = evaluate(sweep, drv, drives, channels)
    for ch in channels:
        if ch["name"] not in sols or ch["name"] not in out["channels"]:
            continue
        sol, Zl = sols[ch["name"]]
        c = out["channels"][ch["name"]]
        d = copy.copy(drives[ch["members"][0]])
        d.tf = None
        Vamp = d.complex_voltage(f)              # the amplifier's output for this channel (before the network)
        c["impedance_load"] = Zl                 # the drivers alone
        c["impedance"] = sol["Zin"]              # what the amplifier sees
        c["current"] = Vamp * sol["I_in"]
        c["voltage"] = Vamp
    out["amp_impedance"] = 1.0 / Yamp if sols else None
    out["passive_network"] = True             # (not "passive": that key holds the passive radiators)
    return out


def evaluate_run(doc: ProjectDocument, run_id: str, lib: DriverLibrary | None = None, drives=None) -> dict:
    """Curves for a stored run with the project's CURRENT drive settings
    (or `drives`: list of DriveSpec in source order). Instant: no FEM solve."""
    return evaluate_inputs(*run_inputs(doc, run_id, lib, drives))


def run_inputs(doc: ProjectDocument, run_id: str, lib: DriverLibrary | None = None, drives=None):
    """(sweep, drivers, drives, channels, instances) that evaluate_run evaluates: the stored solve, the drivers
    as they were at run time (labels/order match the sweep; a radiator's add-on mass is the current one), the
    current drive and crossover. The tolerance study varies the drivers and crossover parts of these."""
    lib = lib or DriverLibrary()
    sweep = doc.load_run(run_id)
    rec = next(r for r in doc.project.runs if r.id == run_id)
    snap = Project.from_dict({**rec.snapshot, "runs": []}) if rec.snapshot else doc.project
    current = {d.label: d for d in doc.project.drivers}
    insts = snap.drivers
    drv = [eval_driver(lib, i, current.get(i.label)) for i in insts]
    channels = None
    if drives is None:
        drives, channels = crossover_setup(doc.project, insts)
        if drives is None:
            drives = [(current.get(i.label) or i).drive for i in insts]
    dr = [d.to_drive() for d in drives]
    return sweep, drv, dr, channels, insts


def evaluate_inputs(sweep, drv, dr, channels, _insts=None) -> dict:
    """evaluate() of run_inputs(...) (passive networks solved with the drivers' impedances)."""
    from ..post.response import evaluate
    if channels and any("network" in ch for ch in channels):
        return apply_networks(sweep, drv, dr, channels, evaluate)
    return evaluate(sweep, drv, dr, channels)


def _add_analytic(sweep, freqs, cut, placements, obs, mesh):
    """Extend a FEM sweep above the cut-over with the analytic driver-on-baffle model (fem/analytic.py), blending
    the two smoothly (in log frequency) over cut/HYBRID_BLEND ... cut*HYBRID_BLEND."""
    from ..fem.analytic import hf_transfer, throat_pt
    from ..fem.simulation import SweepResult, image_points
    lo, hi = cut / HYBRID_BLEND, cut * HYBRID_BLEND
    f_an = freqs[freqs >= lo]
    wall = mesh.tris_with_tag("wall")
    P = mesh.points[np.unique(wall)] if len(wall) else mesh.points
    Za_a, D_a, H_a = hf_transfer(placements, sweep.source_kinds, obs, f_an, P.min(axis=0), P.max(axis=0),
                                 image_points=image_points)
    Pt_a = throat_pt(placements, sweep.source_kinds, f_an)
    nf = len(freqs)
    Za = np.zeros((nf,) + sweep.Za.shape[1:], complex)
    D = np.zeros((nf,) + sweep.D.shape[1:], complex)
    H = np.zeros((nf,) + sweep.H.shape[1:], complex)
    G = np.zeros((nf,) + sweep.G.shape[1:], complex) if sweep.G is not None else None
    Pt = np.zeros((nf, Pt_a.shape[1]), complex) if sweep.Pt is not None else None
    ffem = list(np.asarray(sweep.freqs))
    fan = list(f_an)
    for i, f in enumerate(freqs):
        a = ffem.index(f) if f in ffem else None
        b = fan.index(f) if f in fan else None
        if a is not None and b is not None:          # blend band
            t = float(np.clip((np.log(f) - np.log(lo)) / (np.log(hi) - np.log(lo)), 0, 1))
            Za[i] = (1 - t) * sweep.Za[a] + t * Za_a[b]
            D[i] = (1 - t) * sweep.D[a] + t * D_a[b]
            H[i] = (1 - t) * sweep.H[a] + t * H_a[b]
            if G is not None:
                G[i] = (1 - t) * sweep.G[a]          # probes fade out: they exist only in the 3D model
            if Pt is not None:
                Pt[i] = (1 - t) * sweep.Pt[a] + t * Pt_a[b]
        elif a is not None:
            Za[i], D[i], H[i] = sweep.Za[a], sweep.D[a], sweep.H[a]
            if G is not None:
                G[i] = sweep.G[a]
            if Pt is not None:
                Pt[i] = sweep.Pt[a]
        else:
            Za[i], D[i], H[i] = Za_a[b], D_a[b], H_a[b]
            if Pt is not None:
                Pt[i] = Pt_a[b]
    timings = {**sweep.timings, "fem_fmax": float(cut), "hybrid": True, "fem_freqs": len(ffem),
               "analytic_freqs": len(fan)}
    return SweepResult(np.asarray(freqs), sweep.source_labels, sweep.source_kinds, Za, D, H, sweep.obs,
                       sweep.snap_freqs, sweep.snap_fields, timings, sweep.mesh_summary, sweep.probes, G, Pt=Pt)


def _jsonable(x):
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, np.generic):
        return x.item()
    return x


def role_options(project: Project, opts=None, lib: DriverLibrary | None = None):
    """Analysis options with the project's role and passband filled in (the caller's other choices kept)."""
    import dataclasses
    from ..post.analysis import AnalysisOptions
    from .role import effective_role, passband
    opts = opts or AnalysisOptions()
    return dataclasses.replace(opts, role=opts.role or effective_role(project, lib),
                               passband=tuple(passband(project)) if opts.passband == (None, None) else opts.passband)


def analyze_run(doc: ProjectDocument, run_id: str, opts=None, lib: DriverLibrary | None = None, drives=None):
    """(evaluated response, full analysis) for a stored run with the current drive settings."""
    from ..post.analysis import analyze
    lib = lib or DriverLibrary()
    res = evaluate_run(doc, run_id, lib, drives)
    rec = next(r for r in doc.project.runs if r.id == run_id)
    snap = Project.from_dict({**rec.snapshot, "runs": []}) if rec.snapshot else doc.project
    labels = [i.label for i in snap.drivers]
    cur = {d.label: d for d in doc.project.drivers}
    drivers = [eval_driver(lib, i, cur.get(i.label)) for i in snap.drivers]
    A = analyze(res, drivers, labels, role_options(doc.project, opts, lib))
    mp = doc.results_dir(run_id) / "modes.npz"
    if mp.exists():                 # box resonances found by the eigenmode engine (shapes are loaded by the 3D view)
        from ..fem.modes import ModeSet
        try:
            ms = ModeSet.load(mp)
            A["modes"] = {"freqs": ms.freqs, "q": ms.q, "where": ms.where, "path": str(mp)}
        except Exception:  # noqa: BLE001
            pass
    return res, A
