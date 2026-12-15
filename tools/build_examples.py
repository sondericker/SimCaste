"""Build the example projects: CAD (STEP + STL), 3D thumbnail, simulation, .ssim.

    python tools/build_examples.py [example_id ...] [--thumbs-only]

Output: app/speakersim_app/examples/<id>/{<id>.ssim, <id>.step, <id>.stl, thumb.png}
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "app" / "speakersim_app" / "examples"


def export_cad(params, drivers_insts, folder: Path, ex_id: str):
    """STEP (exact, with driver cut-outs) and STL (display tessellation) of the enclosure."""
    import trimesh
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry import occ_builder as ob, wizard
    from speakersim.geometry.tessellate import tessellate_occ
    lib = DriverLibrary()
    solid = wizard.build_solid(params)
    for inst in drivers_insts:
        r = lib.get(inst.driver_id).piston_radius + 0.015 - 0.005
        solid = ob.cut_hole(solid, inst.center, inst.axis, r, inst.hole_depth)
    step = folder / f"{ex_id}.step"
    solid.WriteStep(str(step))
    s = tessellate_occ(solid, maxh=0.03)
    trimesh.Trimesh(s.points * 1000.0, s.tris, process=True).export(folder / f"{ex_id}.stl")  # STL in mm
    return step, solid


def thumbnail(solid, project, path: Path):
    import pyvista as pv
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry.tessellate import tessellate_occ
    s = tessellate_occ(solid)
    faces = np.hstack([np.full((len(s.tris), 1), 3), s.tris]).ravel()
    pd = pv.PolyData(s.points, faces).compute_normals(split_vertices=True, feature_angle=30)
    pl = pv.Plotter(off_screen=True, window_size=(720, 540))
    pl.set_background("#050506", top="#26262a")
    from speakersim_app import theme
    from speakersim_app.viewport.lighting import CABINET, studio_lighting
    studio_lighting(pl)
    pl.add_mesh(pd, color=theme.DARK.enclosure, opacity=0.62,
                smooth_shading=True, **CABINET)
    pl.add_mesh(pd.extract_feature_edges(35, boundary_edges=True, manifold_edges=False, non_manifold_edges=False),
                color="#c4c4cc", line_width=1.4)
    lib = DriverLibrary()
    for inst in project.drivers:
        a = lib.get(inst.driver_id).piston_radius
        ax = np.asarray(inst.axis, float)
        c = np.asarray(inst.center, float) + ax * 0.006
        pl.add_mesh(pv.Disc(center=c, inner=a * 0.86, outer=a, normal=ax, c_res=72), color="#f2449a")
        pl.add_mesh(pv.Cone(center=c - ax * a * 0.1, direction=-ax, height=a * 0.2, radius=a * 0.86, resolution=72,
                            capping=False), color="#151517")
        if getattr(inst, "horn", None):      # waveguide: its mouth block on the baffle (front-facing drivers)
            from speakersim.geometry import horn as hm
            h = hm.from_record(inst.horn)
            hx, hy = (h.outer[0], h.outer[1]) if hm.is_rect(h) else (hm.outer_radius(h),) * 2
            plate = pv.Box(bounds=(c[0] - hx, c[0] + hx, c[1] - hy, c[1] + hy, c[2] - 0.004, c[2] + 0.002))
            pl.add_mesh(plate, color="#151517")
            pl.add_mesh(plate.extract_feature_edges(60), color="#f2449a", line_width=2.0)
    b = pd.bounds
    ctr = np.array([(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2])
    pl.camera_position = [tuple(ctr + np.array([0.75, 0.5, 1.25])), tuple(ctr), (0, 1, 0)]
    pl.reset_camera()
    # gallery cards show a wide centre strip of the image: tall cabinets need to zoom out to keep their top
    tall = (b[3] - b[2]) / max(b[1] - b[0], b[5] - b[4])
    pl.camera.zoom(1.15 if tall <= 1.5 else max(0.62, 1.15 * 1.5 / tall))
    pl.screenshot(str(path))
    pl.close()


def build(ex, thumbs_only=False):
    from speakersim.project import ProjectDocument
    from speakersim.project.pipeline import run
    folder = OUT / ex.id
    folder.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    if ex.import_route:
        step, solid = export_cad(ex.params, [], folder, ex.id)  # CAD without driver hole: the import route cuts it
        doc = ProjectDocument()
        asset = doc.add_asset(step)
        doc.project = ex.build(step_asset=asset)
        step_h, solid_h = export_cad(ex.params, doc.project.drivers, folder, ex.id)  # publish CAD with the cut-out
    else:
        doc = ProjectDocument(ex.build())
        step_h, solid_h = export_cad(doc.project.enclosure.params, doc.project.drivers, folder, ex.id)
    thumbnail(solid_h, doc.project, folder / "thumb.png")
    if thumbs_only:
        print(f"{ex.id}: thumbnail + CAD refreshed")
        return
    rec = run(doc, name="Example run")
    doc.save(folder / f"{ex.id}.ssim")
    print(f"{ex.id}: {rec.timings.get('ndofs')} dofs, {time.time() - t0:.0f} s -> {folder}")


def main(ids):
    """ids: example ids (default all); --thumbs-only refreshes CAD + thumbnails without simulating."""
    from speakersim.project.examples import EXAMPLES
    thumbs_only = "--thumbs-only" in ids
    ids = [i for i in ids if not i.startswith("--")]
    for ex in EXAMPLES:
        if not ids or ex.id in ids:
            build(ex, thumbs_only)


if __name__ == "__main__":
    main(sys.argv[1:])
