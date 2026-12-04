"""Orientation of imported CAD: rotate into SimCaste's frame (+Y up, +Z front) and
optionally move the bounding-box corner to the origin.

`rotations` is a list of [axis, degrees] steps applied in order about the global
axes ("x", "y", "z"), e.g. [["x", -90]] turns a Z-up export into Y-up.
"""
from __future__ import annotations

import numpy as np

AX = {"x": np.array([1.0, 0, 0]), "y": np.array([0, 1.0, 0]), "z": np.array([0, 0, 1.0])}


def rotation_matrix(rotations) -> np.ndarray:
    R = np.eye(3)
    for axis, deg in rotations or []:
        a = np.radians(deg)
        k = AX[axis]
        K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
        Ri = np.eye(3) + np.sin(a) * K + (1 - np.cos(a)) * K @ K
        R = Ri @ R
    return R


def orient_points(pts, rotations, recenter=True):
    P = np.asarray(pts, float) @ rotation_matrix(rotations).T
    if recenter:
        P = P - P.min(axis=0)
    return P


def orient_trimesh(m, rotations, recenter=True):
    if not rotations and not recenter:
        return m
    T = np.eye(4)
    T[:3, :3] = rotation_matrix(rotations)
    m.apply_transform(T)
    if recenter:
        m.apply_translation(-m.bounds[0])
    return m


def orient_occ(shape, rotations, recenter=True):
    import netgen.occ as occ
    axes = {"x": occ.X, "y": occ.Y, "z": occ.Z}
    for axis, deg in rotations or []:
        shape = shape.Rotate(occ.Axis(occ.Pnt(0, 0, 0), axes[axis]), float(deg))
    if recenter:
        bb = shape.bounding_box
        shape = shape.Move(occ.Vec(-bb[0].x, -bb[0].y, -bb[0].z))
    return shape


def rotate_about(v, axis: str, deg: float):
    """Vector v turned by deg degrees about the global X, Y or Z axis (right-hand rule)."""
    k = "xyz".index(axis.lower())
    t = np.radians(deg)
    c, s = np.cos(t), np.sin(t)
    i, j = [(1, 2), (2, 0), (0, 1)][k]
    v = np.asarray(v, float).copy()
    vi, vj = v[i], v[j]
    v[i], v[j] = c * vi - s * vj, s * vi + c * vj
    v[np.abs(v) < 1e-12] = 0.0
    return v / (np.linalg.norm(v) or 1.0)


def direction_text(v) -> str:
    """Plain-words description of a firing direction in SimCaste's frame (+Z front, +Y up, +X right)."""
    v = np.asarray(v, float)
    v = v / (np.linalg.norm(v) or 1.0)
    names = {(0, 1): "right", (0, -1): "left", (1, 1): "up", (1, -1): "down", (2, 1): "front", (2, -1): "back"}
    k = int(np.argmax(np.abs(v)))
    main = names[(k, 1 if v[k] > 0 else -1)]
    if abs(v[k]) > 1 - 1e-9:
        return f"straight {main}" if main not in ("front", "back") else f"straight to the {main}"
    tilt = float(np.degrees(np.arcsin(np.clip(v[1], -1, 1))))
    yaw = float(np.degrees(np.arctan2(v[0], v[2])))
    return f"turned {yaw:+.0f}° (right +), tilted {tilt:+.0f}° (up +)"
