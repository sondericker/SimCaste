"""Parametric enclosures for the box wizard.

A wizard description is a plain dict (stored in EnclosureSpec.params), SI units.
Box coordinates: outer corner at the origin, x = width, y = height, z = depth;
the front baffle is the +z face (outer surface at z = d + 2*wall).

Common keys:  {"type", "inner": [w, h, d], "wall": 0.019}

  sealed     -
  ported     "port": {"shape": "round" | "slot", "radius" (round), "slot_height" (slot),
                      "length": m | None, "fb": Hz (used when length is None),
                      "x", "y" (round: centre on the baffle)}
             slot ports run along the bottom of the box over the full inner width.
  tl         "tl": {"folds": N (0 = straight), "panel": partition thickness}
             folded quarter-wave line: N horizontal partitions make N+1 channels
             stacked vertically, each running the full depth; the line starts at
             the top channel behind the driver and ends in a mouth cut in the
             front (or back) wall of the bottom channel.
  bandpass4  "bandpass": {"rear_fraction": 0.4, "panel": t, "port": {as ported, round}}
  paraflex   "paraflex": {"rear_depth": m, "panel": t, "mouth_height": m, "driver_y": m,
                          "vent": {"radius", "length" | None, "fb", "y"}}
             approximate para-flex: a full-height partition splits the box into a rear
             chamber and a front quarter-wave resonator (closed at the top, mouth cut in
             the bottom of the front baffle). The driver is on the partition near the
             top firing forward; the rear chamber vents through a duct in the partition
             low down, INTO the front resonator near its mouth (the bent rear path that
             distinguishes a para-flex from a planar design).
             sealed rear chamber, ported front chamber; the driver is mounted on
             the internal partition firing into the front chamber.

`mounts(p)` suggests driver positions; `default_probes(p)` the field probes the
type gets automatically; `describe(p)` the derived numbers shown in the wizard.
"""
from __future__ import annotations

import numpy as np

from . import occ_builder as ob

PORT_TUBE_WALL = 0.004  # matches occ_builder.add_port
TYPES = {"sealed": "Sealed", "ported": "Ported (bass reflex)", "tl": "Quarter-wave / transmission line",
         "bandpass4": "4th-order bandpass", "paraflex": "Para-flex style (quarter-wave bandpass)"}


def _occ():
    import netgen.occ as occ
    return occ


def _box(lo, hi):
    occ = _occ()
    return occ.Box(occ.Pnt(*lo), occ.Pnt(*hi))


def frame(p: dict) -> dict:
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    return {
        "outer": [w + 2 * t, h + 2 * t, d + 2 * t],
        "baffle_z_outer": d + 2 * t,
        "baffle_z_mid": d + 1.5 * t,
        "baffle_normal": [0.0, 0.0, 1.0],
        "inner_min": [t, t, t],
        "inner_max": [w + t, h + t, d + t],
    }


# ------------------------------------------------------------------ ports
def _port_area(port, inner_w):
    if port.get("shape", "round") == "slot":
        return inner_w * port["slot_height"]
    return np.pi * port["radius"] ** 2


def _port_end_corr(port, inner_w):
    from ..lumped.reference import port_end_correction
    r_eq = np.sqrt(_port_area(port, inner_w) / np.pi)
    return port_end_correction(r_eq)


def _port_volume(port, inner_w, L, t):
    """Volume the port structure takes out of the chamber."""
    if port.get("shape", "round") == "slot":
        return inner_w * (port["slot_height"] + t) * max(L - t, 0) - inner_w * port["slot_height"] * max(L - t, 0)
    return np.pi * (port["radius"] + PORT_TUBE_WALL) ** 2 * max(L - t, 0)


def _solve_port(port, inner_w, gross, t):
    """(length, net volume, fb) for a port in a chamber of gross volume."""
    from ..constants import C0
    A = _port_area(port, inner_w)
    ec = _port_end_corr(port, inner_w)
    L = port.get("length")
    if L is None:
        L = 0.2
        for _ in range(40):
            net = gross - _port_volume(port, inner_w, L, t)
            L = max(C0 ** 2 * A / ((2 * np.pi * port["fb"]) ** 2 * net) - ec, t + 0.005)
    net = gross - _port_volume(port, inner_w, L, t)
    fb = C0 / (2 * np.pi) * np.sqrt(A / (net * (L + ec)))
    return L, net, fb


# ------------------------------------------------------------------ TL geometry
def _tl_layout(p):
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    tl = p.get("tl", {})
    N = int(tl.get("folds", 2))
    tp = tl.get("panel", t)
    # the top channel (closed end, carries the driver) may be taller than the rest
    hc0 = tl.get("first_channel")
    hc = (h - N * tp - (hc0 or 0)) / (N if hc0 else N + 1) if N or not hc0 else h
    hc0 = hc0 or hc
    gap = hc  # turn opening at the end of each partition
    chans = []  # (y_lo, y_hi) top channel first
    y_hi = t + h
    for i in range(N + 1):
        hh = hc0 if i == 0 else hc
        chans.append((y_hi - hh, y_hi))
        y_hi -= hh + tp
    mouth_front = N % 2 == 1  # channel i flows toward the front if i is odd
    return dict(N=N, tp=tp, hc=hc, gap=gap, chans=chans, mouth_front=mouth_front, w=w, h=h, d=d, t=t)


def _tl_path(p):
    L = _tl_layout(p)
    t, d, w = L["t"], L["d"], L["w"]
    x = t + w / 2
    z_front, z_back = t + d - L["hc"] / 2, t + L["hc"] / 2
    pts = []
    for i, (lo, hi) in enumerate(L["chans"]):
        yc = (lo + hi) / 2
        a, b = (z_front, z_back) if i % 2 == 0 else (z_back, z_front)
        if i == 0:
            a = t + d - 0.02  # closed end, behind the driver
        if i == len(L["chans"]) - 1:
            b = t + d + 2 * t if L["mouth_front"] else 0.0  # through the mouth to the outside face
        pts += [[x, yc, a], [x, yc, b]]
    return np.array(pts)


# ------------------------------------------------------------------ describe / build
def describe(p: dict) -> dict:
    from ..constants import C0
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    gross = w * h * d
    kind = p["type"]
    out = {"gross_volume": gross, "net_volume": gross}
    if kind == "ported":
        L, net, fb = _solve_port(p["port"], w, gross, t)
        out.update(net_volume=net, port_length=L, fb=fb, port_area=_port_area(p["port"], w),
                   port_fits=bool(L < d - (p["port"].get("radius") or 0.01)))
    elif kind == "tl":
        lay = _tl_layout(p)
        path = _tl_path(p)
        Lline = float(np.sum(np.linalg.norm(np.diff(path, axis=0), axis=1)))
        part = lay["N"] * lay["tp"] * w * (d - lay["gap"])
        out.update(net_volume=gross - part, line_length=Lline, channel_height=lay["hc"],
                   line_area=w * lay["hc"], f_quarter=C0 / (4 * Lline), mouth="front" if lay["mouth_front"] else "back")
    elif kind == "paraflex":
        pf = p["paraflex"]
        tp = pf.get("panel", t)
        dr = pf["rear_depth"]
        vent = pf["vent"]
        rear_gross = w * h * dr
        Lv, rear_net, fv = _solve_port(vent, w, rear_gross, t)
        df = d - dr - tp
        L_res = h - pf["mouth_height"] / 2
        from ..lumped.reference import port_end_correction
        L_eff = L_res + port_end_correction(np.sqrt(w * pf["mouth_height"] / np.pi))
        out.update(net_volume=rear_net + w * h * df, rear_volume=rear_net, front_volume=w * h * df,
                   vent_length=Lv, fb=fv, port_length=Lv, resonator_length=L_res,
                   f_quarter=C0 / (4 * L_eff), resonator_area=w * df, mouth_area=w * pf["mouth_height"],
                   port_fits=bool(Lv < dr + tp - 0.01))
    elif kind == "bandpass4":
        bp = p["bandpass"]
        tp = bp.get("panel", t)
        dr = d * bp.get("rear_fraction", 0.4)
        rear = w * h * dr
        front_gross = w * h * (d - dr - tp)
        L, net, fb = _solve_port(bp["port"], w, front_gross, t)
        out.update(net_volume=rear + net, rear_volume=rear, front_volume=net, port_length=L, fb=fb,
                   port_fits=bool(L < d - dr - tp - bp["port"]["radius"]))
    return out


def build_solid(p: dict):
    """OCC solid of the enclosure walls, partitions and ports (without driver holes)."""
    kind = p["type"]
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    fr = frame(p)
    solid = ob.sealed_box((w, h, d), t)
    if kind == "sealed":
        return solid
    if kind == "ported":
        info = describe(p)
        if not info["port_fits"]:
            raise ValueError(f"port length {info['port_length'] * 1e3:.0f} mm does not fit in the box depth")
        return _add_port(solid, p["port"], info["port_length"], fr, w, t, z_face=fr["baffle_z_outer"])
    if kind == "tl":
        lay = _tl_layout(p)
        if lay["hc"] < 0.02:
            raise ValueError("line channels are too narrow; reduce the number of folds")
        for i in range(lay["N"]):
            y_hi = lay["chans"][i][0]
            y_lo = y_hi - lay["tp"]
            if i % 2 == 0:  # gap at the back
                z0, z1 = t + lay["gap"], t + d
            else:  # gap at the front
                z0, z1 = t, t + d - lay["gap"]
            solid = solid + _box((t, y_lo, z0), (t + w, y_hi, z1))
        lo, hi = lay["chans"][-1]
        m = 0.005
        if lay["mouth_front"]:
            solid = solid - _box((t + m, lo + m, d + t - 0.001), (t + w - m, hi - m, d + 2 * t + 0.001))
        else:
            solid = solid - _box((t + m, lo + m, -0.001), (t + w - m, hi - m, t + 0.001))
        return solid
    if kind == "paraflex":
        pf = p["paraflex"]
        tp = pf.get("panel", t)
        dr = pf["rear_depth"]
        solid = solid + _box((t, t, t + dr), (t + w, t + h, t + dr + tp))  # full-height partition
        m = 0.005
        solid = solid - _box((t + m, t + m, d + t - 0.001), (t + w - m, t + pf["mouth_height"], d + 2 * t + 0.001))
        info = describe(p)
        if not info["port_fits"]:
            raise ValueError("the rear-chamber vent does not fit in the rear chamber depth")
        vent = pf["vent"]
        return ob.add_port(solid, (t + w / 2, vent["y"], t + dr + tp), (0, 0, 1), vent["radius"], info["vent_length"])
    if kind == "bandpass4":
        bp = p["bandpass"]
        tp = bp.get("panel", t)
        dr = d * bp.get("rear_fraction", 0.4)
        solid = solid + _box((t, t, t + dr), (t + w, t + h, t + dr + tp))
        info = describe(p)
        if not info["port_fits"]:
            raise ValueError("bandpass port does not fit in the front chamber")
        return _add_port(solid, bp["port"], info["port_length"], fr, w, t, z_face=fr["baffle_z_outer"])
    raise ValueError(f"unknown wizard enclosure type '{kind}'")


def _add_port(solid, port, L, fr, w, t, z_face):
    if port.get("shape", "round") == "slot":
        hs = port["slot_height"]
        # opening in the baffle along the bottom + a shelf forming the slot's top wall
        solid = solid - _box((t, t, z_face - t - 0.001), (t + w, t + hs, z_face + 0.001))
        return solid + _box((t, t + hs, z_face - L), (t + w, t + hs + t, z_face - t))
    return ob.add_port(solid, (port["x"], port["y"], z_face), (0, 0, 1), port["radius"], L)


# ------------------------------------------------------------------ mounts + probes
def mounts(p: dict) -> list[dict]:
    """Suggested driver mounting positions: [{label, center, axis, max_radius}]."""
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    fr = frame(p)
    cx = t + w / 2
    if p["type"] == "tl":
        lo, hi = _tl_layout(p)["chans"][0]
        return [{"label": "Line closed end (front)", "center": [cx, (lo + hi) / 2, fr["baffle_z_mid"]],
                 "axis": [0, 0, 1], "max_radius": min(w, hi - lo) / 2}]
    if p["type"] == "paraflex":
        pf = p["paraflex"]
        tp = pf.get("panel", t)
        return [{"label": "Partition (fires into the front resonator)",
                 "center": [cx, pf["driver_y"], t + pf["rear_depth"] + tp / 2], "axis": [0, 0, 1],
                 "max_radius": min(w / 2, t + h - pf["driver_y"])}]
    if p["type"] == "bandpass4":
        bp = p["bandpass"]
        tp = bp.get("panel", t)
        dr = d * bp.get("rear_fraction", 0.4)
        return [{"label": "Internal partition", "center": [cx, t + h / 2, t + dr + tp / 2], "axis": [0, 0, 1],
                 "max_radius": min(w, h) / 2}]
    port = p.get("port", {})
    if p["type"] == "ported" and port.get("shape", "round") == "round":
        top = port["y"] - port["radius"] - PORT_TUBE_WALL
        y = (t + top) / 2
        return [{"label": "Front baffle", "center": [cx, y, fr["baffle_z_mid"]], "axis": [0, 0, 1],
                 "max_radius": min(w / 2, (top - t) / 2)}]
    y0 = t + (port.get("slot_height", 0) + t if p["type"] == "ported" else 0)
    return [{"label": "Front baffle", "center": [cx, (y0 + t + h) / 2, fr["baffle_z_mid"]], "axis": [0, 0, 1],
             "max_radius": min(w, t + h - y0) / 2}]


def default_probes(p: dict) -> list:
    """Probes every wizard box gets automatically (ProbeSpec dicts)."""
    if not p:
        return []
    fr = frame(p)
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    lo, hi = np.array(fr["inner_min"]), np.array(fr["inner_max"])
    out = []
    kind = p["type"]
    if kind in ("ported", "bandpass4"):
        # flux at mid-length INSIDE the duct, where the flow is plane and uniform;
        # at the mouth plane it spreads and a central-difference gradient under-reads (~18 %)
        port = p["port"] if kind == "ported" else p["bandpass"]["port"]
        L = describe(p)["port_length"]
        zc = fr["baffle_z_outer"] - L / 2
        if port.get("shape", "round") == "slot":
            hs = port["slot_height"]
            out.append({"name": "Port", "kind": "disc", "role": "port", "center": [t + w / 2, t + hs / 2, zc],
                        "normal": [0.0, 0.0, 1.0], "radius": 0.45 * hs, "area_eff": w * hs})
        else:
            out.append({"name": "Port", "kind": "disc", "role": "port", "center": [port["x"], port["y"], zc],
                        "normal": [0.0, 0.0, 1.0], "radius": port["radius"]})
    if kind == "tl":
        lay = _tl_layout(p)
        out.append({"name": "Line", "kind": "line", "role": "line", "path": _tl_path(p)[:-1].tolist(), "n": 120})
        lo_c, hi_c = lay["chans"][-1]
        zc = t + d / 2
        out.append({"name": "Line mouth", "kind": "disc", "role": "port", "center": [t + w / 2, (lo_c + hi_c) / 2, zc],
                    "normal": [0.0, 0.0, 1.0 if lay["mouth_front"] else -1.0], "radius": 0.45 * lay["hc"],
                    "area_eff": w * lay["hc"]})
        top_lo, top_hi = lay["chans"][0]
        out.append({"name": "Closed end", "kind": "point", "role": "box",
                    "center": [t + w * 0.25, (top_lo + top_hi) / 2, t + d - 0.03]})
        return out
    if kind == "paraflex":
        pf = p["paraflex"]
        tp = pf.get("panel", t)
        dr = pf["rear_depth"]
        info = describe(p)
        vent = pf["vent"]
        z_front = t + dr + tp
        zc_res = (z_front + t + d) / 2
        hm = pf["mouth_height"]
        out.append({"name": "Rear vent", "kind": "disc", "role": "port",
                    "center": [t + w / 2, vent["y"], z_front - info["vent_length"] / 2], "normal": [0.0, 0.0, 1.0],
                    "radius": vent["radius"]})
        out.append({"name": "Front mouth", "kind": "disc", "role": "port",
                    "center": [t + w / 2, t + hm / 2, t + d + t / 2], "normal": [0.0, 0.0, 1.0],
                    "radius": 0.45 * hm, "area_eff": w * hm})
        out.append({"name": "Front resonator", "kind": "line", "role": "line", "n": 100,
                    "path": [[t + w / 2, t + h - 0.02, zc_res], [t + w / 2, t + hm / 2, zc_res]]})
        out.append({"name": "Rear chamber", "kind": "point", "role": "box",
                    "center": [t + w * 0.25, t + h * 0.6, t + dr / 2]})
        return out
    if kind == "bandpass4":
        dr = d * p["bandpass"].get("rear_fraction", 0.4)
        out.append({"name": "Rear chamber", "kind": "point", "role": "box", "center": [t + w * 0.25, t + h * 0.25, t + dr / 2]})
        return out
    c = lo + (hi - lo) * np.array([0.25, 0.25, 0.25])
    out.append({"name": "Box interior", "kind": "point", "role": "box", "center": c.tolist()})
    return out


# ------------------------------------------------------------------ examples
def ported_sub_example() -> tuple[dict, list[dict]]:
    """The validated test case: 12" woofer, ~59 L, 100 mm port at 38 Hz."""
    t = 0.019
    inner = [0.38, 0.55, 0.29]
    cx = inner[0] / 2 + t
    params = {"type": "ported", "inner": inner, "wall": t,
              "port": {"shape": "round", "radius": 0.05, "length": None, "fb": 38.0, "x": cx, "y": t + 0.45}}
    fr = frame(params)
    drivers = [{"label": "Woofer", "driver_id": "generic-12-woofer",
                "center": [cx, t + 0.17, fr["baffle_z_mid"]], "axis": [0.0, 0.0, 1.0]}]
    return params, drivers


def tl_example() -> tuple[dict, list[dict]]:
    """Folded quarter-wave line, 2 folds, 10" woofer at the closed end."""
    t = 0.018
    params = {"type": "tl", "inner": [0.30, 0.90, 0.36], "wall": t, "tl": {"folds": 2, "panel": t}}
    m = mounts(params)[0]
    return params, [{"label": "Woofer", "driver_id": "lavoce-wan102.50-8", "center": m["center"], "axis": m["axis"]}]
