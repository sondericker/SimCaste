"""Parameter sweeps: run the same design several times while stepping one value.

A parameter is addressed by a dotted path into the project dict, e.g.
"enclosure.params.paraflex.htr_length", "enclosure.params.inner.2" (inside depth) or
"sweep.placement.floor". `sweepable()` lists what a project offers; `variant()` makes the
project for one value and keeps the drivers and the listening axis attached to the geometry
when the box changes size.
"""
from __future__ import annotations

import copy

import numpy as np

from .model import Project

LABELS = {
    "inner.0": "Inside width", "inner.1": "Inside height", "inner.2": "Inside depth", "wall": "Wall thickness",
    "port.radius": "Port radius", "port.length": "Port length", "port.fb": "Port tuning",
    "port.slot_height": "Slot height", "port.x": "Port position x", "port.y": "Port position y",
    "tl.folds": "Line folds", "tl.panel": "Line partition thickness",
    "bandpass.rear_fraction": "Rear chamber share", "bandpass.panel": "Partition thickness",
    "bandpass.port.radius": "Port radius", "bandpass.port.fb": "Port tuning", "bandpass.port.length": "Port length",
    "paraflex.front_depth": "Front column depth (HTR)", "paraflex.junction_height": "Junction / mouth height",
    "paraflex.htr_length": "Driver panel height (HTR length)", "paraflex.folds": "Long-line folds",
    "paraflex.panel": "Partition thickness", "ports_fb": "Port tuning", "tl.first_channel": "First channel width",
}
SKIP = {"type", "port.x", "port.y", "bandpass.port.x", "bandpass.port.y"}
# positions, directions and inner layout boxes: placed by the wizard, not values to step
SKIP_PARTS = {"axis", "u_axis", "center", "lo", "hi", "open", "chambers"}
PORT_WORDS = {"radius": "radius", "length": "length", "width": "width", "height": "height", "fb": "tuning"}


def _label(key: str, n_ports: int) -> str:
    if key in LABELS:
        return LABELS[key]
    parts = key.split(".")
    if len(parts) == 3 and parts[0] == "ports" and parts[1].isdigit():
        word = PORT_WORDS.get(parts[2], parts[2].replace("_", " "))
        return f"Port {word}" if n_ports <= 1 else f"Port {int(parts[1]) + 1} {word}"
    return key.replace(".", " ").replace("_", " ")


def _kind(key: str) -> str:
    if key.endswith("fb"):
        return "freq"
    if key.endswith("folds"):
        return "count"
    if key.endswith("fraction"):
        return "ratio"
    return "length"


def _walk(prefix, obj, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            _walk(f"{prefix}.{k}" if prefix else k, v, out)
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            _walk(f"{prefix}.{i}", v, out)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        out.append((prefix, float(obj)))


def sweepable(project: Project) -> list[dict]:
    """[{path, label, value, kind}] for the numeric values worth sweeping."""
    out = []
    enc = project.enclosure
    if enc.kind == "wizard" and enc.params:
        found = []
        _walk("", enc.params, found)
        n_ports = len(enc.params.get("ports") or []) if isinstance(enc.params.get("ports"), list) else 0
        for key, v in found:
            if key in SKIP or key.split(".")[-1] in ("type",) or SKIP_PARTS & set(key.split(".")):
                continue
            if key.endswith(("length", "radius", "width", "height")) and v <= 0:
                continue
            out.append({"path": f"enclosure.params.{key}", "label": _label(key, n_ports),
                        "value": v, "kind": _kind(key)})
    pl = project.sweep.placement or {}
    need = {"floor": ("floor",), "floor_back": ("floor", "back"), "corner": ("floor", "back", "side")}
    for k in need.get(pl.get("preset", "free"), ()):
        out.append({"path": f"sweep.placement.{k}", "label": f"Gap to {'floor' if k == 'floor' else k + ' wall'}",
                    "value": float(pl.get(k, 0.0)), "kind": "length"})
    return out


def get_value(d: dict, path: str):
    cur = d
    for part in path.split("."):
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    return cur


def set_value(d: dict, path: str, value) -> None:
    parts = path.split(".")
    cur = d
    for part in parts[:-1]:
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    last = parts[-1]
    if isinstance(cur, list):
        cur[int(last)] = value
    else:
        cur[last] = value


def values(lo: float, hi: float, n: int, kind: str = "length") -> list[float]:
    v = np.linspace(lo, hi, max(2, int(n)))
    if kind == "count":
        out = []
        for x in np.round(v).astype(int):
            if int(x) not in out:
                out.append(int(x))
        return [float(x) for x in out]
    return [float(x) for x in v]


def variant(project: Project, path: str, value: float) -> Project:
    """A copy of the project with one value changed (runs dropped). For wizard boxes the drivers
    keep their place relative to the mounting panel and the listening axis keeps its relative
    position on the front, so a bigger box does not leave the driver floating in the air."""
    from ..geometry import wizard
    d = project.to_dict()
    d["runs"] = []
    old = copy.deepcopy(d)
    if path.endswith("folds"):
        value = int(round(value))
    set_value(d, path, value)
    new = Project.from_dict(d)
    if project.enclosure.kind == "wizard" and project.enclosure.params and path.startswith("enclosure.params"):
        p0, p1 = old["enclosure"]["params"], new.enclosure.params
        m0, m1 = wizard.mounts(p0)[0], wizard.mounts(p1)[0]
        c0, c1 = np.asarray(m0["center"], float), np.asarray(m1["center"], float)
        for drv in new.drivers:
            drv.center = (c1 + (np.asarray(drv.center, float) - c0)).tolist()
            if np.allclose(drv.axis, m0["axis"]):
                drv.axis = [float(a) for a in m1["axis"]]
        if new.sweep.ref is not None:
            o0, o1 = np.asarray(wizard.frame(p0)["outer"], float), np.asarray(wizard.frame(p1)["outer"], float)
            new.sweep.ref = (np.asarray(new.sweep.ref, float) / o0 * o1).tolist()
    return new


def format_value(v: float, kind: str, units: str = "in") -> str:
    if kind == "freq":
        return f"{v:.1f} Hz"
    if kind == "count":
        return f"{int(round(v))}"
    if kind == "ratio":
        return f"{v:.2f}"
    scale, lab, dec = {"in": (0.0254, "in", 2), "mm": (0.001, "mm", 1), "cm": (0.01, "cm", 1),
                       "m": (1.0, "m", 3)}.get(units, (0.0254, "in", 2))
    return f"{v / scale:.{dec}f} {lab}"
