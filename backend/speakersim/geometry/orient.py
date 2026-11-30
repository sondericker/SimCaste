"""Orientation of imported CAD: rotate into SpeakerSim's frame (+Y up, +Z front) and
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
