"""Field probes sampled at every frequency of a sweep (drive-independent, like H).

Probe kinds (all coordinates SI, global frame):
  point  pressure at one point                       rows: p
  disc   flux through a disc (port / line mouth)      rows: p_mean, dpdn_int
         dpdn_int = integral of dp/dn over the disc; the volume velocity along
         the disc normal is  Q = -dpdn_int / (j w rho0)  (Euler equation).
  line   pressure + tangential gradient along a polyline (e.g. a QW/TL path)
         rows: p[0..n-1], dpds[0..n-1];  particle velocity u_s = -dpds/(j w rho0)

The operator R (nrows x ndofs) is built once from scikit-fem point probes; per
frequency G = R @ P is stored. Sample points that fall outside the air mesh
(inside walls) are dropped, and the disc weights renormalised to its area.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import scipy.sparse as sp


@dataclass
class ProbeSpec:
    name: str
    kind: str  # "point" | "disc" | "line"
    center: list = field(default_factory=lambda: [0.0, 0.0, 0.0])  # point / disc
    normal: list = field(default_factory=lambda: [0.0, 0.0, 1.0])  # disc
    radius: float = 0.0  # disc
    path: list = field(default_factory=list)  # line: polyline vertices
    n: int = 60  # line: samples along the path
    role: str = ""  # e.g. "port", "line_mouth", "box" (used for labelling / limits)
    area_eff: float = 0.0  # disc: true duct area when the disc only samples part of it (slots,
    #                        rectangular line mouths); Q is scaled by area_eff / disc area

    def to_dict(self):
        return asdict(self)

    @staticmethod
    def from_dict(d):
        return ProbeSpec(**{k: v for k, v in d.items() if k in ProbeSpec.__dataclass_fields__})


def _disc_samples(center, normal, radius, rings=4):
    """Polar quadrature on a disc: centre + rings of points, area weights."""
    n = np.asarray(normal, float); n /= np.linalg.norm(n)
    a = np.cross(n, [1, 0, 0] if abs(n[0]) < 0.9 else [0, 1, 0]); a /= np.linalg.norm(a)
    b = np.cross(n, a)
    pts, w = [np.asarray(center, float)], [np.pi * (radius / (2 * rings + 1)) ** 2]
    edges = np.linspace(0, radius, rings + 1)
    edges[0] = radius / (2 * rings + 1)
    for k in range(rings):
        r0, r1 = edges[k], edges[k + 1]
        rm = 0.5 * (r0 + r1)
        m = max(6, int(round(2 * np.pi * rm / (r1 - r0))))
        th = (np.arange(m) + 0.5 * (k % 2)) * 2 * np.pi / m
        ring_area = np.pi * (r1 ** 2 - r0 ** 2)
        for t in th:
            pts.append(center + rm * (np.cos(t) * a + np.sin(t) * b))
            w.append(ring_area / m)
    return np.array(pts), np.array(w), n


def _pb(model):
    """The basis to sample points with: the straight-sided twin of a curved mesh (point location on curved
    elements is fragile; the DOFs are the same)."""
    return getattr(model, "probe_basis", model.basis)


def _inside(model, pts):
    finder = getattr(model, "m_straight", model.m).element_finder()
    ok = np.zeros(len(pts), bool)
    for i, x in enumerate(pts):
        try:
            finder(np.array([x[0]]), np.array([x[1]]), np.array([x[2]]))
            ok[i] = True
        except ValueError:
            pass
    return ok


def build_probe_operator(model, probes: list[ProbeSpec]):
    """Return (R sparse (nrows, ndofs), meta list of dicts with row layout)."""
    rows, meta, r0 = [], [], 0
    h = model.mesh.info.get("h_min") or 0.004
    for spec in probes:
        spec = spec if isinstance(spec, ProbeSpec) else ProbeSpec.from_dict(spec)
        d = spec.to_dict()
        if spec.kind == "point":
            x = np.asarray(spec.center, float)[None]
            if not _inside(model, x)[0]:
                d.update(valid=False, rows=[r0, r0])
                meta.append(d)
                continue
            rows.append(_pb(model).probes(x.T))
            d.update(valid=True, rows=[r0, r0 + 1], layout=["p"])
            r0 += 1
        elif spec.kind == "disc":
            pts, w, n = _disc_samples(np.asarray(spec.center, float), spec.normal, spec.radius)
            delta = max(min(0.25 * spec.radius, 0.01), 1e-3)
            pp, pm = pts + delta * n, pts - delta * n
            ok = _inside(model, pts) & _inside(model, pp) & _inside(model, pm)
            if ok.sum() < 3:
                d.update(valid=False, rows=[r0, r0])
                meta.append(d)
                continue
            area = np.pi * spec.radius ** 2
            w = w[ok] * area / w[ok].sum()
            Pc, Pp, Pm = (_pb(model).probes(x[ok].T) for x in (pts, pp, pm))
            p_mean = sp.csr_matrix(w[None] / area) @ Pc
            dpdn = sp.csr_matrix(w[None]) @ ((Pp - Pm) / (2 * delta))
            rows += [p_mean, dpdn]
            d.update(valid=True, rows=[r0, r0 + 2], layout=["p_mean", "dpdn_int"], area=area,
                     area_eff=spec.area_eff or area, coverage=float(ok.mean()))
            r0 += 2
        elif spec.kind == "line":
            path = np.asarray(spec.path, float)
            seg = np.linalg.norm(np.diff(path, axis=0), axis=1)
            s_nodes = np.r_[0, np.cumsum(seg)]
            s = np.linspace(0, s_nodes[-1], spec.n)
            pts = np.c_[[np.interp(s, s_nodes, path[:, k]) for k in range(3)]].T
            tang = np.gradient(pts, axis=0)
            tang /= np.linalg.norm(tang, axis=1, keepdims=True) + 1e-30
            delta = max(0.5 * h, 1e-3)
            ok = _inside(model, pts) & _inside(model, pts + delta * tang) & _inside(model, pts - delta * tang)
            keep = np.where(ok)[0]
            if len(keep) < 2:
                d.update(valid=False, rows=[r0, r0])
                meta.append(d)
                continue
            P0 = _pb(model).probes(pts[keep].T)
            Pd = (_pb(model).probes((pts[keep] + delta * tang[keep]).T)
                  - _pb(model).probes((pts[keep] - delta * tang[keep]).T)) / (2 * delta)
            rows += [P0, Pd]
            k = len(keep)
            d.update(valid=True, rows=[r0, r0 + 2 * k], layout=["p"] * k + ["dpds"] * k,
                     s=s[keep].tolist(), length=float(s_nodes[-1]))
            r0 += 2 * k
        else:
            raise ValueError(f"unknown probe kind '{spec.kind}'")
        meta.append(d)
    R = sp.vstack(rows).tocsr() if rows else sp.csr_matrix((0, model.ndofs))
    return R, meta
