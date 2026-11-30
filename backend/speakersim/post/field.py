"""Acoustic field snapshots for 3D visualisation (drive-dependent, no FEM solve).

The sweep stores, at a few snapshot frequencies, the vertex pressure field per
unit excitation of each source. Combined with the driver velocities from
evaluate() this gives the actual complex pressure (Pa rms) at every mesh vertex.
"""
from __future__ import annotations

import numpy as np

from ..mesh.acoustic_mesh import AcousticMesh


def load_mesh(path) -> AcousticMesh:
    z = np.load(path, allow_pickle=False)
    return AcousticMesh(z["points"], z["tets"], z["tris"], z["tri_tag"], [str(s) for s in z["tag_names"]],
                        z["domain_center"], float(z["domain_radius"]), z["tet_region"])


def snapshot_pressures(sweep, res) -> list[tuple[float, np.ndarray]]:
    """[(f, p_vertices complex (nverts,))] for each snapshot frequency."""
    kinds = sweep.source_kinds
    widx = [j for j, k in enumerate(kinds) if k != "compression"]
    f = np.asarray(res["freqs"])
    out = []
    labels = sweep.source_labels
    for n, fs in enumerate(sweep.snap_freqs):
        excit = np.zeros(len(kinds), complex)
        for j in widx:
            u = res["drivers"][labels[j]]["velocity"]
            lf = np.log(f)
            excit[j] = np.interp(np.log(fs), lf, u.real) + 1j * np.interp(np.log(fs), lf, u.imag)
        out.append((float(fs), sweep.snap_fields[n] @ excit))
    return out


def balloon_triangles(dirs: np.ndarray) -> np.ndarray:
    """Triangulate quasi-uniform unit directions (convex hull)."""
    from scipy.spatial import ConvexHull
    return ConvexHull(dirs).simplices
