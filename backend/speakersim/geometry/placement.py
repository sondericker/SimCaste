"""Driver placement helpers (no Qt): seat a driver in the wall it points through."""
from __future__ import annotations

import numpy as np


def seat_on_wall(points, tris, center, axis, reach=1.0, default_wall=0.018):
    """New center for a driver so its cone plane sits in the middle of the wall it fires through.

    The enclosure surface (points, triangles) is crossed along the driver's axis through `center`; of the faces
    that face the same way as the driver (its outer side), the one nearest the current center is taken, and the
    center moves to halfway between it and the wall's inner face behind it. Returns None if no wall is found."""
    import trimesh
    m = trimesh.Trimesh(np.asarray(points, float), np.asarray(tris), process=False)
    c = np.asarray(center, float)
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    origin = c - a * reach
    locs, _ray, idx = m.ray.intersects_location([origin], [a], multiple_hits=True)
    if not len(locs):
        return None
    t = (locs - origin) @ a
    n = m.face_normals[idx]
    facing = n @ a
    order = np.argsort(t)
    t, facing = t[order], facing[order]
    outer = np.where(facing > 0.7)[0]
    if not len(outer):
        return None
    k = outer[np.argmin(np.abs(t[outer] - reach))]       # nearest outer face to the current centre
    behind = [j for j in range(k) if facing[j] < -0.7 and t[k] - t[j] < 0.15]
    depth = t[k] - t[behind[-1]] if behind else default_wall
    return (origin + a * (t[k] - depth / 2)).tolist()


def seat_from_outside(points, tris, outside, axis, max_wall=0.06, default_wall=0.018):
    """(center, depth) for a driver coming in from `outside` against its axis (it fires along `axis`): the first
    surface met is the panel's outer face, the next one within `max_wall` its inner face, and the driver's centre
    sits halfway (a thin or one-sided panel: `default_wall`). Face directions are not used, so a mesh with faces
    wound either way (common in STL exports) seats the same. depth: how far the outer face is from `outside`.
    None if the ray meets nothing."""
    import trimesh
    m = trimesh.Trimesh(np.asarray(points, float), np.asarray(tris), process=False)
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    o = np.asarray(outside, float)
    locs, _ray, _idx = m.ray.intersects_location([o], [-a], multiple_hits=True)
    if not len(locs):
        return None
    t = np.unique(np.round((locs - o) @ -a, 6))
    t = t[t > 0]
    if not len(t):
        return None
    t0 = t[0]
    inner = [x for x in t[1:] if 1e-4 < x - t0 <= max_wall]
    wall = (inner[0] - t0) if inner else default_wall
    return (o - a * (t0 + wall / 2)).tolist(), float(t0)


def mount_on_surface(point, normal, how, plug_thickness, points=None, tris=None, default_wall=0.018):
    """(center, axis) for a driver put on a clicked surface (normal pointing out of the material, into the air the
    user sees).

    how = "front": the driver fires away from the surface, seated in the middle of that wall (like a baffle).
    how = "behind": the driver sits against the surface and fires into the wall, through whatever openings it has
    (slots, a hole): the cone face lies on the surface and the frame seals against it."""
    p = np.asarray(point, float)
    n = np.asarray(normal, float)
    n = n / (np.linalg.norm(n) or 1.0)
    if how == "behind":                          # frame face (centre + thickness / 2 along the axis) on the surface
        return (p + n * plug_thickness / 2).tolist(), (-n).tolist()
    c = None
    if points is not None and tris is not None:
        c = seat_on_wall(points, tris, p - n * 1e-4, n, reach=0.05, default_wall=default_wall)
    if c is None:
        c = (p - n * default_wall / 2).tolist()
    return list(map(float, c)), n.tolist()


def seat_behind_panel(points, tris, center, axis, radius, thickness, window=0.06):
    """New center for a driver mounted behind a panel, so that its frame face (center + thickness / 2 along the
    axis) lies on the back of the panel it fires through.

    Rays are cast along the axis across the cone; the back of the panel is where they meet faces that look back at
    the driver (the side the driver is on). Of those within `window` of the current frame face, the nearest face
    wins on each ray and the median over the rays is used. Returns None if no panel is found."""
    import trimesh
    m = trimesh.Trimesh(np.asarray(points, float), np.asarray(tris), process=False)
    c = np.asarray(center, float)
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    t0 = np.array([1.0, 0.0, 0.0]) if abs(a[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(a, t0)
    u /= np.linalg.norm(u)
    v = np.cross(a, u)
    g = np.linspace(-0.9, 0.9, 9) * radius
    U, W = np.meshgrid(g, g)
    keep = U ** 2 + W ** 2 <= (0.9 * radius) ** 2
    plane = c + a * thickness / 2
    origins = plane + U[keep][:, None] * u + W[keep][:, None] * v - a * window
    locs, ray, idx = m.ray.intersects_location(origins, np.tile(a, (len(origins), 1)), multiple_hits=True)
    if not len(locs):
        return None
    s = (locs - origins[ray]) @ a - window              # signed distance from the current frame face
    back = (m.face_normals[idx] @ a < -0.5) & (np.abs(s) <= window)
    best = {}
    for r, d in zip(ray[back], s[back]):
        if r not in best or abs(d) < abs(best[r]):
            best[r] = d
    if len(best) < max(3, 0.1 * len(origins)):
        return None
    return (c + a * float(np.median(list(best.values())))).tolist()
