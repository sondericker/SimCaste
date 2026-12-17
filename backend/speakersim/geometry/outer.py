"""The outside of an imported cabinet as a closed surface for the BEM (fem/bem.py), with its openings closed over.

Most cabinets are convex on the outside: boxes, wedges, trapezoids, chamfered or bevelled edges. Their outside is
then the convex hull of the model, and the hull closes ports, driver cut-outs and any gap in the model by itself.
outer_hull() checks that the model really is like that: most of every sizeable hull panel must be cabinet wall (what is
missing are openings), otherwise the cabinet has a step, a horn or feet that a hull would hide, and OuterError says so.
"""
from __future__ import annotations

import numpy as np

TOL = 0.002             # m: a model face this close to a hull panel, and parallel to it, is that panel's wall
MIN_COVER = 0.35        # share of a hull panel that must be wall (a baffle can be mostly drivers and ports)
SMALL = 0.01            # panels below this share of the hull's area aren't checked (facets of rounded edges)
RECESS = 0.04           # m: a driver this far behind or in front of its panel still counts as mounted in it


class OuterError(ValueError):
    """The outside can't be taken as a convex surface; the message says why."""


def _hull_panels(hull):
    """[(unit normal, offset, area)] of the hull's flat panels."""
    out = []
    n, a, c = hull.face_normals, hull.area_faces, hull.triangles_center
    left = np.ones(len(n), bool)
    for i in np.argsort(-a):
        if not left[i]:
            continue
        same = left & (n @ n[i] > 0.99999) & (np.abs((c - c[i]) @ n[i]) < 1e-5)
        left[same] = False
        out.append((n[i], float(c[i] @ n[i]), float(a[same].sum())))
    return out


def outer_hull(model):
    """The model's convex hull (trimesh), after checking that it is the cabinet's outside."""
    hull = model.convex_hull
    n, a, c = model.face_normals, model.area_faces, model.triangles_center
    for nrm, off, area in _hull_panels(hull):
        if area < SMALL * hull.area:
            continue
        near = (np.abs(n @ nrm) > 0.999) & (np.abs(c @ nrm - off) < TOL)
        cover = float(a[near].sum()) / area
        if cover < MIN_COVER:
            raise OuterError("the cabinet's outside isn't a simple convex shape (a step, a horn, feet or a handle "
                             f"stands out: only {100 * cover:.0f}% of one side of its outline is wall)")
    return hull


def driver_patch(hull, center, axis, radius):
    """The disc where a driver sits on the hull: {"center", "normal", "kind", "radius", "area"}."""
    center, axis = np.asarray(center, float), np.asarray(axis, float)
    axis = axis / np.linalg.norm(axis)
    best = None
    for nrm, off, _area in _hull_panels(hull):
        gap = off - float(center @ nrm)                   # how far behind the panel the cone's front is
        if nrm @ axis > 0.98 and abs(gap) < RECESS and (best is None or abs(gap) < abs(best[1])):
            best = (nrm, gap)
    if best is None:
        raise OuterError("a driver isn't mounted in one of the cabinet's outside panels")
    nrm, gap = best
    return {"kind": "disc", "center": center + gap * nrm, "normal": nrm, "radius": float(radius),
            "area": float(np.pi * radius ** 2)}


def bem_surface(hull, h, patches):
    """The hull as a BEM surface with triangles of about size h and the given velocity patches."""
    from ..fem import bem as B
    from .stl_repair import remesh_panels
    m = remesh_panels(hull, h)
    if not m.is_watertight:
        raise OuterError("the cabinet's outline couldn't be meshed without gaps")
    V, F = np.asarray(m.vertices), np.asarray(m.faces)
    if m.volume < 0:
        F = F[:, ::-1]
    return B.assign_patches(B.Surface(V, F, -np.ones(len(F), int)), h, patches)


PER_CELL = 2.3          # triangles per h x h that remesh_panels makes


def describe(model, placements) -> dict:
    """What the BEM needs to know of an imported cabinet: {"V", "F", "area"} of its outside with every driver in one
    of its panels, or {"reason"} why it can't be used. Plain lists, so it can cross a process boundary."""
    try:
        hull = outer_hull(model)
        for pl in placements:
            driver_patch(hull, pl.front_center, pl.axis, pl.radius)
    except OuterError as e:
        return {"reason": str(e)}
    except Exception as e:  # noqa: BLE001 - a model too broken to have an outline
        return {"reason": f"the cabinet's outline couldn't be found ({type(e).__name__})"}
    return {"V": np.asarray(hull.vertices).tolist(), "F": np.asarray(hull.faces).tolist(), "area": float(hull.area)}


def hull_of(desc):
    import trimesh
    return trimesh.Trimesh(np.array(desc["V"], float), np.array(desc["F"], int), process=False)
