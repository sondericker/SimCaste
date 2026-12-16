"""A phase plug in front of a flat-disc driver (a dome tweeter): a front part like a horn or a slotted cover
(cover.front_parts), so every solver places it the same way.

The driver keeps its own model (a one-sided piston at the frame plane); `geom` is an estimated dome
(cone.estimate_dome) used only to keep the plug clear of where the dome really is: a plug held in front of it sits
above the dome's top plus Xmax, a conformal plug follows the dome at its gap. The air between the flat piston and the
dome surface it stands for is a few mm thick and is left as air (approximate; noted in the preflight)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class FrontPlug:
    plug: object                 # geometry.device.PhasePlug
    geom: object                 # geometry.cone.ConeGeometry of the estimated dome
    kind: str = "plug"
    rotation: float = 0.0

    @property
    def throat_radius(self) -> float:          # for cover.part_maxh: mesh by the plug's size
        return 0.5 * max(self.plug.base_radius, 1e-3)


def _unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def outer_radius(fp: FrontPlug) -> float:
    return max(r for P in fp.plug.polygons(fp.geom) for r, _ in P)


def extent(fp: FrontPlug, front_center, axis):
    c, a = np.asarray(front_center, float), _unit(axis)
    R, top = outer_radius(fp), fp.plug.top(fp.geom)
    pts = [c + t * a for t in (min(0.0, fp.plug.base_z(fp.geom)), top)]
    lo = np.min(pts, axis=0) - R
    hi = np.max(pts, axis=0) + R
    return lo, hi


def contains_world(fp: FrontPlug, P, front_center, axis, cell: float = 0.0) -> np.ndarray:
    a = _unit(axis)
    d = np.asarray(P, float) - np.asarray(front_center, float)
    z = d @ a
    r = np.linalg.norm(d - z[..., None] * a, axis=-1)
    return fp.plug.contains(fp.geom, r, z) & (z >= 0.0)


def manifold_body(fp: FrontPlug, front_center, axis, segments: int = 96):
    from . import cone as cone_mod
    nc = max(48, int(segments))
    parts = [cone_mod.manifold_revolve(P, np.asarray(front_center, float), axis, nc) for P in fp.plug.polygons(fp.geom)]
    body = parts[0]
    for q in parts[1:]:
        body = body + q
    return body


def occ_solid(fp: FrontPlug, front_center, axis):
    from .device import occ_solid as dev_solid
    return dev_solid(fp.plug, fp.geom, np.asarray(front_center, float), np.asarray(axis, float))


def for_driver(drv, plug, seal_radius: float | None = None) -> FrontPlug | None:
    """The front part for a phase plug on a dome tweeter (None for other drivers)."""
    if drv.kind != "tweeter" or not drv.Sd:
        return None
    from . import cone
    g = cone.resolve(cone.estimate_dome(drv.Sd), drv.Sd,
                     max_outer=(seal_radius - 0.003) if seal_radius else None)
    return FrontPlug(plug=plug, geom=g)
