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
  tl, paraflex may add "cavities": [...]: Helmholtz band-stop cavities on the line (geometry/cavity.py)
  paraflex   "paraflex": {"front_depth", "panel", "folds" (odd), "junction_height",
                          "htr_length" (driver panel to junction)}
             para-flex after Hovorka (TU Graz 2023): two quarter-wave resonators sharing one
             mouth. A vertical partition separates a FRONT COLUMN from a REAR REGION. The
             driver lies on a horizontal panel in the front column and fires DOWN: its front
             drives the short High Tuned Resonator (the column below, down to the mouth), its
             back drives the long Low Tuned Resonator (the space above the panel, over the
             partition top, folded down through the rear region, back under the partition).
             The LTR joins the column just above the mouth; that last stretch is shared.
             Rules: L_LTR > L_HTR > L_shared, line areas >= Sd.
             Variants:  "fold": "horizontal" (shelves, channels stacked vertically: default) or
                        "vertical" (serpentine of vertical channels front-to-back in the rear region);
                        "orientation": "down" (driver fires down, mouth at the bottom: default) or
                        "up" (everything mirrored: driver fires up, mouth at the top of the front).

`mounts(p)` suggests driver positions; `default_probes(p)` the field probes the
type gets automatically; `describe(p)` the derived numbers shown in the wizard.
"""
from __future__ import annotations

import numpy as np

from . import cavity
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
            if net <= 0:     # the port tube alone fills the box: no length works (port_fits -> False)
                return float("inf"), net, float("nan")
            L = max(C0 ** 2 * A / ((2 * np.pi * port["fb"]) ** 2 * net) - ec, t + 0.005)
    net = gross - _port_volume(port, inner_w, L, t)
    if net <= 0:
        return float("inf") if port.get("length") is None else L, net, float("nan")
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


# ------------------------------------------------------------------ para-flex geometry
def _pf_layout(p):
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    pf = p["paraflex"]
    tp = pf.get("panel", t)
    N = int(pf.get("folds", 3))
    N = max(1, N if N % 2 == 1 else N + 1)  # odd: the LTR's last channel flows toward the front
    af = pf["front_depth"]
    hj = pf["junction_height"]
    zp1 = t + d - af
    zp0 = zp1 - tp
    dr = zp0 - t
    hc = (h - hj - N * tp) / N  # rear channels 0..N-1, channel N = junction channel (height hj)
    y_panel = t + hj + pf["htr_length"]  # top face of the driver panel... bottom face = HTR top
    gap = min(hc * 0.9, 0.4 * dr)
    chans, y_hi = [], t + h
    for i in range(N + 1):
        hh = hj if i == N else hc
        chans.append((y_hi - hh, y_hi))
        y_hi -= hh + tp
    shelves = []
    for i in range(N):
        y_top = chans[i][0]
        if i % 2 == 0:  # channel i flows toward the back: turn at the back
            shelves.append((y_top - tp, y_top, t + gap, zp0))
        else:
            shelves.append((y_top - tp, y_top, t, zp0 - gap))
    part_top = chans[0][0]  # partition ends at the bottom of rear channel 0: the LTR crosses over above it
    return dict(N=N, tp=tp, af=af, hj=hj, hc=hc, gap=gap, zp0=zp0, zp1=zp1, dr=dr, chans=chans, shelves=shelves,
                y_panel=y_panel, part_top=part_top, w=w, h=h, d=d, t=t)


def _pf_paths(p):
    """(LTR centreline, HTR centreline), both ending outside the mouth."""
    L = _pf_layout(p)
    x, t = L["t"] + L["w"] / 2, L["t"]
    zc = L["zp1"] + L["af"] / 2
    y_m = t + L["hj"] / 2
    yd_top = L["y_panel"] + L["tp"]
    y0 = (L["chans"][0][0] + L["chans"][0][1]) / 2
    ltr = [[x, yd_top + 0.01, zc], [x, y0, zc]]  # up from the back of the driver into the top
    for i, (lo, hi) in enumerate(L["chans"]):
        yc = (lo + hi) / 2
        back, front = t + L["gap"] / 2, L["zp0"] - L["gap"] / 2
        a, b = (front, back) if i % 2 == 0 else (back, front)
        if i == 0:
            a = zc
        if i == len(L["chans"]) - 1:
            b = zc
        ltr += [[x, yc, a], [x, yc, b]]
    ltr += [[x, y_m, t + L["d"] + t]]
    htr = [[x, L["y_panel"] - 0.01, zc], [x, y_m, zc], [x, y_m, t + L["d"] + t]]
    return np.array(ltr), np.array(htr)


def _pf_vertical(p):
    """Vertical-serpentine layout ("down" orientation): the rear region is split front-to-back into N
    vertical channels; the LTR crosses over the partition at the top, snakes down/up/down and runs
    forward along the bottom junction channel to the mouth."""
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    pf = p["paraflex"]
    tp = pf.get("panel", t)
    N = int(pf.get("folds", 3))
    N = max(1, N if N % 2 == 1 else N + 1)
    af, hj = pf["front_depth"], pf["junction_height"]
    zp1 = t + d - af
    zp0 = zp1 - tp
    dr = zp0 - t
    cw = (dr - (N - 1) * tp) / N  # channel width (along z)
    hx = min(max(cw, hj), 0.35 * h)  # crossover height above the partition
    g = min(cw, 0.3 * h)  # turn-around gaps
    yb, ytop = t + hj, t + h  # bottom of the channels (top of the junction), ceiling
    yf = yb + (tp if N > 1 else 0.0)
    chans = []
    for i in range(N):
        zh = zp0 - i * (cw + tp)
        chans.append((zh - cw, zh))
    y_panel = t + hj + pf["htr_length"]
    boxes = [((t, yb, zp0), (t + w, ytop - hx, zp1)),  # partition
             ((t, y_panel, zp1), (t + w, y_panel + tp, t + d))]  # driver panel
    for i in range(N - 1):
        zl = chans[i][0]
        if i % 2 == 0:  # turn at the bottom
            boxes.append(((t, yf + g, zl - tp), (t + w, ytop, zl)))
        else:  # turn at the top
            boxes.append(((t, yb, zl - tp), (t + w, ytop - g, zl)))
    if N > 1:
        boxes.append(((t, yb, chans[N - 2][0] - tp), (t + w, yb + tp, zp0)))  # floor under channels 0..N-2
    x, zc = t + w / 2, zp1 + af / 2
    ltr = [[x, y_panel + tp + 0.01, zc], [x, ytop - hx / 2, zc]]
    for i, (zl, zh) in enumerate(chans):
        zm = (zl + zh) / 2
        down = i % 2 == 0
        y_end = (t + hj / 2) if i == N - 1 else ((yf + g / 2) if down else (ytop - g / 2))
        y_start = (ytop - hx / 2) if i == 0 else ltr[-1][1]
        ltr += [[x, y_start, zm], [x, y_end, zm]]
    ltr += [[x, t + hj / 2, zc], [x, t + hj / 2, t + d + t]]
    htr = [[x, y_panel - 0.01, zc], [x, t + hj / 2, zc], [x, t + hj / 2, t + d + t]]
    ok = cw >= 0.02 and y_panel + tp < ytop - hx and yf + g < ytop - g
    return dict(boxes=boxes, ltr=np.array(ltr), htr=np.array(htr), N=N, tp=tp, af=af, hj=hj, lw=cw, zp0=zp0,
                zp1=zp1, y_panel=y_panel, ok=ok)


def _pf_horizontal(p):
    L = _pf_layout(p)
    t, w, d = L["t"], L["w"], L["d"]
    boxes = [((t, t + L["hj"], L["zp0"]), (t + w, L["part_top"], L["zp1"])),
             ((t, L["y_panel"], L["zp1"]), (t + w, L["y_panel"] + L["tp"], t + d))]
    boxes += [((t, a, z0), (t + w, b, z1)) for (a, b, z0, z1) in L["shelves"]]
    ltr, htr = _pf_paths(p)
    ok = L["hc"] >= 0.02 and L["dr"] >= 0.05 and L["y_panel"] + L["tp"] <= t + L["h"] - 0.05
    return dict(boxes=boxes, ltr=ltr, htr=htr, N=L["N"], tp=L["tp"], af=L["af"], hj=L["hj"], lw=L["hc"],
                zp0=L["zp0"], zp1=L["zp1"], y_panel=L["y_panel"], ok=ok)


def _pf_geom(p):
    """Everything about a para-flex in world coordinates: internal panels (boxes), mouth cut, driver
    mount, LTR/HTR centrelines and probe positions. Handles fold style and orientation."""
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    pf = p["paraflex"]
    G = _pf_vertical(p) if pf.get("fold", "horizontal") == "vertical" else _pf_horizontal(p)
    hj, af, tp = G["hj"], G["af"], G["tp"]
    m = 0.004
    G["mouth"] = ((t + m, t + m, d + t - 0.001), (t + w - m, t + hj - m, d + 2 * t + 0.001))
    zc = G["zp1"] + af / 2
    G["mount"] = {"label": "Driver panel (fires down into the HTR)",
                  "center": [t + w / 2, G["y_panel"] + tp / 2, zc], "axis": [0, -1, 0],
                  "max_radius": min(w / 2, af / 2)}
    G["probe_ltr"] = ([t + w / 2, t + hj / 2, (t + G["zp0"]) / 2], 0.45 * hj, w * hj)
    G["probe_mouth"] = ([t + w / 2, t + hj / 2, t + d - min(0.04, af / 3)], 0.45 * hj, w * hj)
    if pf.get("orientation", "down") == "up":
        H = h + 2 * t

        def fy(q):
            return [q[0], H - q[1], q[2]]

        def fb(b):
            return ((b[0][0], H - b[1][1], b[0][2]), (b[1][0], H - b[0][1], b[1][2]))

        G["boxes"] = [fb(b) for b in G["boxes"]]
        G["mouth"] = fb(G["mouth"])
        G["ltr"] = np.array([fy(q) for q in G["ltr"]])
        G["htr"] = np.array([fy(q) for q in G["htr"]])
        G["mount"].update(center=fy(G["mount"]["center"]), axis=[0, 1, 0],
                          label="Driver panel (fires up into the HTR)")
        G["probe_ltr"] = (fy(G["probe_ltr"][0]),) + G["probe_ltr"][1:]
        G["probe_mouth"] = (fy(G["probe_mouth"][0]),) + G["probe_mouth"][1:]
    return G


def _pf_describe(p):
    from ..constants import C0
    from ..lumped.reference import port_end_correction
    G = _pf_geom(p)
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    length = lambda P: float(np.sum(np.linalg.norm(np.diff(P, axis=0), axis=1)))  # noqa: E731
    L_ltr, L_htr = length(G["ltr"]), length(G["htr"])
    A_mouth = w * G["hj"]
    ec = port_end_correction(np.sqrt(A_mouth / np.pi))
    panels = sum(float(np.prod(np.subtract(b[1], b[0]))) for b in G["boxes"])
    return {"net_volume": w * h * d - panels,
            "ltr_length": L_ltr, "htr_length": L_htr, "shared_length": G["hj"] / 2 + G["af"] / 2 + t,
            "line_length": L_ltr, "fb": C0 / (4 * (L_ltr + ec)), "f_quarter": C0 / (4 * (L_htr + ec)),
            "htr_area": w * G["af"], "ltr_area": w * G["lw"], "mouth_area": A_mouth, "folds": G["N"],
            "channel_height": G["lw"], "port_fits": True,
            "fold": p["paraflex"].get("fold", "horizontal"), "orientation": p["paraflex"].get("orientation", "down")}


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
        out.update(_pf_describe(p))
    if kind in cavity.KINDS and p.get("cavities"):
        cv = []
        for i, c in enumerate(p["cavities"]):
            try:
                L = cavity.layout(p, {**c, "index": i + 1})
                cv.append({"label": L["label"], "f": L["f"], "volume": L["volume"], "s": float(c["s"]),
                           "line": L["line"], "size": L["size"]})
            except (ValueError, KeyError):
                pass
        out.update(cavities=cv, cavity_problems=cavity.check(p))
    if kind == "bandpass4":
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
        if p["port"].get("face") == "back" and p["port"].get("shape", "round") == "round":
            return ob.add_port(solid, (p["port"]["x"], p["port"]["y"], 0.0), (0, 0, -1), p["port"]["radius"],
                               info["port_length"])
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
        return cavity.add_to_solid(solid, p)
    if kind == "paraflex":
        G = _pf_geom(p)
        if not G["ok"]:
            raise ValueError("para-flex does not fit: enlarge the box or shorten the lines")
        for lo, hi in G["boxes"]:
            solid = solid + _box(lo, hi)
        return cavity.add_to_solid(solid - _box(*G["mouth"]), p)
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


# ------------------------------------------------------------------ geometry for the 1D model and the BEM
def internal_boxes(p: dict) -> list:
    """Axis-aligned internal panels (partitions, shelves, driver panels) as [(lo, hi)], world coordinates."""
    kind = p["type"]
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    out = []
    if kind == "tl":
        lay = _tl_layout(p)
        for i in range(lay["N"]):
            y_hi = lay["chans"][i][0]
            y_lo = y_hi - lay["tp"]
            z0, z1 = (t + lay["gap"], t + d) if i % 2 == 0 else (t, t + d - lay["gap"])
            out.append(((t, y_lo, z0), (t + w, y_hi, z1)))
    elif kind == "paraflex":
        out += [tuple(map(tuple, b)) for b in _pf_geom(p)["boxes"]]
    elif kind == "bandpass4":
        bp = p["bandpass"]
        tp = bp.get("panel", t)
        dr = d * bp.get("rear_fraction", 0.4)
        out.append(((t, t, t + dr), (t + w, t + h, t + dr + tp)))
    elif kind == "ported" and p["port"].get("shape", "round") == "slot":
        hs = p["port"]["slot_height"]
        L = describe(p)["port_length"]
        z1 = frame(p)["baffle_z_outer"]
        out.append(((t, t + hs, z1 - L), (t + w, t + hs + t, z1 - t)))
    return [(np.array(a, float), np.array(b, float)) for a, b in out]


def openings(p: dict) -> list:
    """Where sound leaves the cabinet other than the cones: ports and line mouths.

    [{name, kind: "disc" | "rect", center (on the outside face), normal (outward), radius | (half-sizes u, v and
    their axes), area, inner (point inside the cabinet where the opening's duct starts), length (duct length or
    None for a line mouth)}]."""
    kind = p["type"]
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    fr = frame(p)
    zf = fr["baffle_z_outer"]
    out = []

    def port_entry(port, L, name):
        if port.get("shape", "round") == "slot":
            hs = port["slot_height"]
            c = np.array([t + w / 2, t + hs / 2, zf])
            return {"name": name, "kind": "rect", "center": c, "normal": np.array([0.0, 0.0, 1.0]),
                    "half": (w / 2, hs / 2), "axes": (0, 1), "area": w * hs, "inner": c - [0, 0, L], "length": L,
                    "perimeter": 2 * (w + hs)}
        rear = kind == "ported" and port.get("face") == "back"
        r = port["radius"]
        if rear:
            c = np.array([port["x"], port["y"], 0.0])
            return {"name": name, "kind": "disc", "center": c, "normal": np.array([0.0, 0.0, -1.0]), "radius": r,
                    "area": np.pi * r * r, "inner": c + [0, 0, L], "length": L, "perimeter": 2 * np.pi * r}
        c = np.array([port["x"], port["y"], zf])
        return {"name": name, "kind": "disc", "center": c, "normal": np.array([0.0, 0.0, 1.0]), "radius": r,
                "area": np.pi * r * r, "inner": c - [0, 0, L], "length": L, "perimeter": 2 * np.pi * r}

    if kind == "ported":
        out.append(port_entry(p["port"], describe(p)["port_length"], "Port"))
    elif kind == "bandpass4":
        out.append(port_entry(p["bandpass"]["port"], describe(p)["port_length"], "Port"))
    elif kind == "tl":
        lay = _tl_layout(p)
        lo, hi = lay["chans"][-1]
        m = 0.005
        front = lay["mouth_front"]
        c = np.array([t + w / 2, (lo + hi) / 2, zf if front else 0.0])
        out.append({"name": "Line mouth", "kind": "rect", "center": c,
                    "normal": np.array([0.0, 0.0, 1.0 if front else -1.0]), "half": (w / 2 - m, (hi - lo) / 2 - m),
                    "axes": (0, 1), "area": (w - 2 * m) * (hi - lo - 2 * m), "inner": None, "length": None,
                    "perimeter": 2 * (w + hi - lo)})
    elif kind == "paraflex":
        G = _pf_geom(p)
        (x0, y0, _z0), (x1, y1, _z1) = G["mouth"]
        c = np.array([(x0 + x1) / 2, (y0 + y1) / 2, zf])
        out.append({"name": "Mouth", "kind": "rect", "center": c, "normal": np.array([0.0, 0.0, 1.0]),
                    "half": ((x1 - x0) / 2, (y1 - y0) / 2), "axes": (0, 1), "area": (x1 - x0) * (y1 - y0),
                    "inner": None, "length": None, "perimeter": 2 * ((x1 - x0) + (y1 - y0))})
    return out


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
        return [dict(_pf_geom(p)["mount"])]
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
        rear = port.get("face") == "back" and port.get("shape", "round") == "round"
        zc = L / 2 if rear else fr["baffle_z_outer"] - L / 2
        if port.get("shape", "round") == "slot":
            hs = port["slot_height"]
            out.append({"name": "Port", "kind": "disc", "role": "port", "center": [t + w / 2, t + hs / 2, zc],
                        "normal": [0.0, 0.0, 1.0], "radius": 0.45 * hs, "area_eff": w * hs})
        else:
            out.append({"name": "Port", "kind": "disc", "role": "port", "center": [port["x"], port["y"], zc],
                        "normal": [0.0, 0.0, -1.0 if rear else 1.0], "radius": port["radius"]})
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
        G = _pf_geom(p)
        for name, (c, r, a) in (("LTR before the junction", G["probe_ltr"]), ("Mouth (shared)", G["probe_mouth"])):
            out.append({"name": name, "kind": "disc", "role": "port", "center": [float(v) for v in c],
                        "normal": [0.0, 0.0, 1.0], "radius": r, "area_eff": a})
        out.append({"name": "LTR line", "kind": "line", "role": "line", "n": 160, "path": G["ltr"][:-1].tolist()})
        out.append({"name": "HTR line", "kind": "line", "role": "line", "n": 60, "path": G["htr"][:-1].tolist()})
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
