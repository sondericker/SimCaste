"""Write the test meshes for the mesh import (backend/tests/data/mesh_import/): a sealed box with one woofer, made
and meshed OUTSIDE SimCaste (netgen's own OCC geometry and mesher, no SimCaste code) and written by the gmsh 2.2
ASCII writer below, as another program's mesher would hand it over.

    sealed_box.msh       the whole speaker: air inside and outside up to a sphere
    sealed_box_half.msh  the half at x <= centre, with the cut as a "symmetry" group

The box is the one of backend/tests/validate_sealed_box.py: inner 0.25 x 0.35 x 0.30 m, 19 mm walls, a hole of
115 mm radius in the front baffle and a 10 mm driver plug of Sd = 350 cm^2 (LaVoce WAN102.50, datasheet) in a
125 mm frame ring. Mesh sized for 400 Hz (5 P2 elements per wavelength), cone faces at 1/4 of the piston radius.

Run:  python tools/make_mesh_import_sample.py [out_dir]
"""
import math
import sys
from pathlib import Path

import numpy as np
from netgen import occ

C0 = 343.2
W, H, D, T = 0.25, 0.35, 0.30, 0.019
SD = 350e-4
A = math.sqrt(SD / math.pi)
F_MAX = 400.0
H_MAX = C0 / F_MAX / 5.0


def geometry(half: bool):
    cx, cy, zb = W / 2 + T, H / 2 + T, D + T + T / 2
    outer = occ.Box(occ.Pnt(0, 0, 0), occ.Pnt(W + 2 * T, H + 2 * T, D + 2 * T))
    cav = occ.Box(occ.Pnt(T, T, T), occ.Pnt(W + T, H + T, D + T))
    solid = outer - cav
    solid = solid - occ.Cylinder(occ.Pnt(cx, cy, zb - 0.05), occ.Vec(0, 0, 1), r=0.115, h=0.1)
    bmax = np.array([W + 2 * T, H + 2 * T, D + 2 * T])
    centre = 0.5 * bmax
    R = 0.5 * float(np.linalg.norm(bmax)) + 0.3
    sph = occ.Sphere(occ.Pnt(*centre), R)
    sph.faces.name = "outer sphere"
    air = sph - solid
    base = occ.Pnt(cx, cy, zb - 0.005)
    core = occ.Cylinder(base, occ.Vec(0, 0, 1), r=A, h=0.01)
    ring = occ.Cylinder(base, occ.Vec(0, 0, 1), r=0.125, h=0.01) - core
    air = air - ring - core
    if half:
        air = air * occ.Box(occ.Pnt(cx - 2 * R, cy - 2 * R, -2 * R), occ.Pnt(cx, cy + 2 * R, 2 * R))
    for f in air.faces:
        if f.name == "outer sphere":
            continue
        c = f.center
        p = np.array([c.x, c.y, c.z])
        if half and abs(p[0] - cx) < 1e-7 and abs(f.mass - np.pi * A * A / 2) > 1e-6:
            f.name = "symmetry"
        elif abs(p[2] - (zb + 0.005)) < 1e-7 and abs(p[1] - cy) < 1e-4 * (1 if not half else 100) and \
                abs(f.mass - np.pi * A * A / (2 if half else 1)) < 0.02 * np.pi * A * A:
            f.name = "woofer front"
            f.maxh = 0.25 * A
        elif abs(p[2] - (zb - 0.005)) < 1e-7 and abs(p[1] - cy) < 1e-4 * (1 if not half else 100) and \
                abs(f.mass - np.pi * A * A / (2 if half else 1)) < 0.02 * np.pi * A * A:
            f.name = "woofer back"
            f.maxh = 0.25 * A
        else:
            f.name = "cabinet walls"
    if half:   # the symmetry cut: every face on the plane x = cx that is not a driver face
        for f in air.faces:
            c = f.center
            if abs(c.x - cx) < 1e-7 and f.name not in ("woofer front", "woofer back"):
                f.name = "symmetry"
    air.name = "air"
    return air


def write_msh(path, ngmesh):
    """gmsh 2.2 ASCII: nodes, triangles (physical = boundary name) and tetrahedra (physical "air")."""
    P = np.array(ngmesh.Coordinates(), float)
    e3 = ngmesh.Elements3D().NumPy()["nodes"][:, :4].astype(int)
    e2 = ngmesh.Elements2D().NumPy()
    tri = e2["nodes"][:, :3].astype(int)
    fd = e2["index"].astype(int)
    names = {}
    for k in np.unique(fd):
        nm = ngmesh.GetBCName(int(k) - 1) or "cabinet walls"
        names.setdefault(nm, len(names) + 1)
    air_tag = len(names) + 1
    out = ["$MeshFormat", "2.2 0 8", "$EndMeshFormat", "$PhysicalNames", str(len(names) + 1)]
    out += [f'2 {t} "{nm}"' for nm, t in names.items()] + [f'3 {air_tag} "air"', "$EndPhysicalNames", "$Nodes",
                                                           str(len(P))]
    out += [f"{i + 1} {x:.10g} {y:.10g} {z:.10g}" for i, (x, y, z) in enumerate(P)]
    out += ["$EndNodes", "$Elements", str(len(tri) + len(e3))]
    k = 1
    for t, f in zip(tri, fd):
        tag = names[ngmesh.GetBCName(int(f) - 1) or "cabinet walls"]
        out.append(f"{k} 2 2 {tag} {int(f)} {t[0]} {t[1]} {t[2]}")
        k += 1
    for t in e3:
        out.append(f"{k} 4 2 {air_tag} 1 {t[0]} {t[1]} {t[2]} {t[3]}")
        k += 1
    out.append("$EndElements")
    Path(path).write_text("\n".join(out) + "\n")


def main(out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for half, name in ((False, "sealed_box.msh"), (True, "sealed_box_half.msh")):
        geo = occ.OCCGeometry(geometry(half))
        ng = geo.GenerateMesh(maxh=H_MAX, grading=0.3)
        write_msh(out / name, ng)
        print(name, len(ng.Coordinates()), "nodes")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "backend/tests/data/mesh_import")
