"""Helmholtz band-stop cavities for line enclosures (improvement plan Phase 2, C4).

A quarter-wave line (TL, para-flex) passes its fundamental but also its odd pipe harmonics (3 f, 5 f, ...), which
show up as peaks in the output above the bass band. A side-branch Helmholtz resonator (a neck into a closed
volume) tuned to one of them notches it: at its resonance the branch's impedance falls to the neck's small loss,
so it pins the line's pressure near zero where it joins, and the wave beyond carries almost nothing at that
frequency. It works best at a pressure maximum of the mode (for the m-th odd harmonic of a line closed at s = 0,
the pressure goes as cos(m pi s / 2L): maxima at s = 0, 2L/m, 4L/m, ...).

Construction here: a closed box ("pod") on the outside of a side wall of the cabinet, joined to the line by a
round neck through that wall at the chosen point of the line (a tube that may stand into the pod). The line
itself is not changed. Resonance (lumped):

    f = c / (2 pi) sqrt(A / (V L_eff)),     L_eff = L + 0.85 a (flanged, line side) + 0.61 a (tube end in the pod)
                                                     (0.85 a again if the neck is only the hole through the wall)

Cavity dicts in the wizard parameters, p["cavities"] = [{
    "line": "main" (tl) | "ltr" | "htr" (para-flex),   "s": metres along the line from its closed end,
    "volume": m^3 (air inside the pod),  "neck_radius": m,  "neck_length": m (>= wall thickness),
    "depth": m (the pod's inside depth away from the wall, default 0.08),  "side": "left" | "right",
    "label": optional name}]
"""
from __future__ import annotations

import numpy as np

from ..constants import C0

DEPTH = 0.08                 # default inside depth of a pod (m)
KINDS = ("tl", "paraflex")


def lines(p: dict) -> dict:
    """The centrelines a cavity can join: {name: (n, 3) path from the closed end}."""
    from . import wizard
    kind = p["type"]
    if kind == "tl":
        path = wizard._tl_path(p).copy()
        t = p.get("wall", 0.019)
        path[0, 2] = t + p["inner"][2]
        return {"main": path}
    if kind == "paraflex":
        G = wizard._pf_geom(p)
        return {"ltr": np.asarray(G["ltr"], float), "htr": np.asarray(G["htr"], float)}
    return {}


def line_length(path) -> float:
    return float(np.sum(np.linalg.norm(np.diff(path, axis=0), axis=1)))


def point_at(path, s: float) -> np.ndarray:
    seg = np.linalg.norm(np.diff(path, axis=0), axis=1)
    acc = np.r_[0, np.cumsum(seg)]
    s = float(np.clip(s, 0, acc[-1]))
    return np.array([np.interp(s, acc, path[:, k]) for k in range(3)])


def _ingard(a: float, R: float | None) -> float:
    """Ingard (1953): a flanged orifice of radius a facing a tube (or chamber face) of equivalent radius R has its
    end correction cut to 1 - 1.25 a / R of the free value (a / R up to ~0.4)."""
    return 1.0 if not R else max(0.5, 1.0 - 1.25 * a / R)


def pod_radius(volume: float, depth: float = DEPTH) -> float:
    """Equivalent radius of the pod's square face (side sqrt(V / depth)) that the neck opens into."""
    return float(np.sqrt(volume / depth / np.pi))


def line_radius(p: dict) -> float | None:
    """Equivalent radius of the line's channel cross-section (inner width x channel height) at the neck."""
    from . import wizard
    try:
        ch = wizard.describe({**p, "cavities": []}).get("channel_height")     # describe() lays the cavities out
    except Exception:  # noqa: BLE001 - no channel figure: the free-field correction
        ch = None
    return float(np.sqrt(p["inner"][0] * ch / np.pi)) if ch else None


def end_correction(a: float, neck_length: float, wall: float, r_line: float | None = None,
                   r_pod: float | None = None) -> float:
    """Both end corrections of the neck: flanged at the line (0.85 a); in the pod 0.61 a for a tube standing in,
    0.85 a when the neck is just the hole through the wall. A flanged end facing a channel or pod not much larger
    than the neck gets Ingard's reduction (_ingard): a 2 L pod on tl_10 (neck 20 mm radius through the wall)
    notched at 199 Hz in the 3D model; 187 Hz predicted with the free values, 201.6 Hz with the reduced ones."""
    if neck_length > wall + 0.002:
        inner = 0.61
    else:
        inner = 0.85 * _ingard(a, r_pod)
    return (0.85 * _ingard(a, r_line) + inner) * a


def frequency(volume: float, neck_radius: float, neck_length: float, wall: float = 0.019,
              r_line: float | None = None, r_pod: float | None = None) -> float:
    """Lumped Helmholtz resonance (Hz). r_pod defaults to the pod of this volume (pod_radius)."""
    A = np.pi * neck_radius ** 2
    rp = r_pod if r_pod is not None else pod_radius(volume)
    Le = neck_length + end_correction(neck_radius, neck_length, wall, r_line, rp)
    return float(C0 / (2 * np.pi) * np.sqrt(A / (volume * Le)))


def neck_for(f: float, volume: float, neck_radius: float, wall: float = 0.019, r_line: float | None = None) -> float:
    """Neck length that tunes the given volume and neck radius to f (at least the wall thickness)."""
    A = np.pi * neck_radius ** 2
    Le = A * C0 ** 2 / ((2 * np.pi * f) ** 2 * volume)
    L = Le - end_correction(neck_radius, 1.0, 0.0, r_line)
    if L <= wall + 0.002:
        L = Le - end_correction(neck_radius, wall, wall, r_line, pod_radius(volume))
    return float(max(L, wall))


def tune(f: float, neck_radius: float, volume: float | None = None, wall: float = 0.019,
         r_line: float | None = None) -> dict:
    """A cavity tuned to f: the neck length for the given volume, or (no volume, or a neck that would be shorter
    than the wall) the volume for a neck that is just the hole through the wall. {volume, neck_radius,
    neck_length, f}."""
    if volume:
        A = np.pi * neck_radius ** 2
        Le = A * C0 ** 2 / ((2 * np.pi * f) ** 2 * volume)
        L = Le - end_correction(neck_radius, 1.0, 0.0, r_line)
        if L > wall + 0.002:
            return {"volume": float(volume), "neck_radius": neck_radius, "neck_length": float(L),
                    "f": frequency(volume, neck_radius, L, wall, r_line)}
    V = volume_for(f, neck_radius, wall, wall, r_line)
    return {"volume": V, "neck_radius": neck_radius, "neck_length": float(wall),
            "f": frequency(V, neck_radius, wall, wall, r_line)}


def volume_for(f: float, neck_radius: float, neck_length: float, wall: float = 0.019,
               r_line: float | None = None) -> float:
    """Volume that tunes the neck to f (the pod's own end correction depends on its size: a few fixed-point
    steps)."""
    A = np.pi * neck_radius ** 2
    V = None
    for _ in range(30):
        rp = None if V is None else pod_radius(V)
        Le = neck_length + end_correction(neck_radius, neck_length, wall, r_line, rp)
        Vn = float(A * C0 ** 2 / ((2 * np.pi * f) ** 2 * Le))
        if V is not None and abs(Vn - V) < 1e-9 * V:
            return Vn
        V = Vn
    return V


def suggest(p: dict, harmonic: int = 3, line: str | None = None) -> dict:
    """Where and at what frequency to put a cavity against the line's m-th odd harmonic (m = 3, 5, ...): the
    harmonic's frequency from the line's quarter-wave fundamental (with the mouth's end correction) and the
    position s = 2L/m (the first pressure maximum away from the closed end)."""
    from ..lumped.reference import port_end_correction
    from . import wizard
    ls = lines(p)
    if not ls:
        raise ValueError("band-stop cavities are for transmission lines and para-flex designs")
    name = line or ("main" if "main" in ls else "ltr")
    L = line_length(ls[name])
    if p["type"] == "tl":
        info = wizard.describe(p)
        ec = port_end_correction(np.sqrt(info["line_area"] / np.pi))
    else:
        ec = port_end_correction(np.sqrt(wizard.describe(p)["mouth_area"] / np.pi))
    m = int(harmonic)
    if m < 3 or m % 2 == 0:
        raise ValueError("harmonic must be odd and at least 3")
    return {"line": name, "f": float(m * C0 / (4 * (L + ec))), "s": 2 * L / m, "line_length": L, "harmonic": m}


def auto(p: dict, harmonics, neck_radius: float | None = None) -> list:
    """Cavity dicts against the given odd harmonics (3, 5, ...) of the line (the LTR of a para-flex): each at its
    suggested position and frequency, a neck through the wall (radius a quarter of the line's channel, 12-35 mm) and
    the volume that tunes it; alternate sides so the pods never overlap."""
    out = []
    t = p.get("wall", 0.019)
    for k, m in enumerate(harmonics or []):
        sg = suggest(p, int(m))
        if neck_radius:
            r = float(neck_radius)
        else:
            from . import wizard
            info = wizard.describe(p)
            ch = info.get("channel_height") or 0.08
            r = float(np.clip(0.25 * ch, 0.012, 0.035))
        tu = tune(sg["f"], r, None, t, line_radius(p))
        out.append({"line": sg["line"], "s": sg["s"], "volume": tu["volume"], "neck_radius": r,
                    "neck_length": tu["neck_length"], "side": "left" if k % 2 == 0 else "right",
                    "label": f"Cavity ({m}rd harmonic)" if m == 3 else f"Cavity ({m}th harmonic)", "harmonic": int(m)})
    return out


def _channel_ok(p, P, axis_side, r):
    """The neck's circle on the side wall lies in free air of the line (no panel within r of the centre)."""
    from . import wizard
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    lo = np.array([t, t, t]); hi = np.array([t + w, t + h, t + d])
    for k in (1, 2):
        if P[k] - r < lo[k] - 1e-6 or P[k] + r > hi[k] + 1e-6:
            return False
    for blo, bhi in wizard.internal_boxes(p):
        # any panel touching the strip of the side wall where the neck is
        if (blo[1] < P[1] + r and bhi[1] > P[1] - r and blo[2] < P[2] + r and bhi[2] > P[2] - r):
            return False
    return True


def layout(p: dict, cav: dict) -> dict:
    """World geometry of one cavity: neck centre on the inner face of the side wall, axis (pointing into the line),
    the pod's outer and inner boxes, its inside dimensions."""
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    ls = lines(p)
    name = cav.get("line") or ("main" if "main" in ls else "ltr")
    if name not in ls:
        raise ValueError(f"cavity line '{name}' does not exist in a {p['type']} design")
    P = point_at(ls[name], float(cav["s"]))
    r = float(cav["neck_radius"])
    Ln = float(cav["neck_length"])
    V = float(cav["volume"])
    side = cav.get("side", "left")
    W = w + 2 * t
    if side == "left":
        x_in, axis, x_wall_out = t, np.array([1.0, 0, 0]), 0.0
    else:
        x_in, axis, x_wall_out = t + w, np.array([-1.0, 0, 0]), W
    neck = np.array([x_in, P[1], P[2]])
    depth = float(cav.get("depth") or DEPTH)
    depth = max(depth, Ln - t + 0.02)
    H, D = h + 2 * t, d + 2 * t
    face = np.sqrt(V / depth)
    lim = min(H, D) - 2 * t
    if face > lim:                       # too big for a square face on the side: deeper pod
        face = lim
        depth = V / face ** 2
    fy = fz = face
    cy = float(np.clip(P[1], fy / 2 + t, H - fy / 2 - t))
    cz = float(np.clip(P[2], fz / 2 + t, D - fz / 2 - t))
    if side == "left":
        inner = ((x_wall_out - depth, cy - fy / 2, cz - fz / 2), (x_wall_out, cy + fy / 2, cz + fz / 2))
        outer = ((x_wall_out - depth - t, cy - fy / 2 - t, cz - fz / 2 - t), (x_wall_out, cy + fy / 2 + t,
                                                                               cz + fz / 2 + t))
    else:
        inner = ((x_wall_out, cy - fy / 2, cz - fz / 2), (x_wall_out + depth, cy + fy / 2, cz + fz / 2))
        outer = ((x_wall_out, cy - fy / 2 - t, cz - fz / 2 - t), (x_wall_out + depth + t, cy + fy / 2 + t,
                                                                   cz + fz / 2 + t))
    return {"line": name, "point": P, "neck": neck, "axis": axis, "radius": r, "neck_length": Ln, "volume": V,
            "inner": inner, "outer": outer, "size": (depth, fy, fz), "side": side,
            "f": frequency(V, r, Ln, t, line_radius(p), fy / np.sqrt(np.pi)), "label": cav.get("label") or f"Cavity {cav.get('index', '')}".strip()}


def check(p: dict) -> list:
    """Problems with the design's cavities (empty when every one can be built)."""
    out = []
    cavs = p.get("cavities") or []
    if cavs and p["type"] not in KINDS:
        return ["band-stop cavities are only for transmission lines and para-flex designs"]
    t = p.get("wall", 0.019)
    for i, c in enumerate(cavs):
        lab = c.get("label") or f"Cavity {i + 1}"
        try:
            L = layout(p, c)
        except (ValueError, KeyError) as e:
            out.append(f"{lab}: {e}")
            continue
        if float(c["neck_length"]) < t - 1e-9:
            out.append(f"{lab}: the neck is shorter than the wall it goes through")
        if not _channel_ok(p, L["point"], L["axis"], L["radius"] + 0.004):
            out.append(f"{lab}: the neck does not fit in the line's channel there (move it or make it smaller)")
        if float(c["volume"]) <= 0 or float(c["neck_radius"]) <= 0:
            out.append(f"{lab}: volume and neck radius must be positive")
    return out


def add_to_solid(solid, p: dict):
    """The cabinet solid with every cavity's pod and neck added."""
    from . import occ_builder as ob
    from .wizard import _box
    cavs = p.get("cavities") or []
    if not cavs:
        return solid
    errs = check(p)
    if errs:
        raise ValueError("; ".join(errs))
    for i, c in enumerate(cavs):
        L = layout(p, {**c, "index": i + 1})
        pod = _box(*L["outer"]) - _box(*L["inner"])
        solid = solid + pod
        # neck: a tube from the line side of the wall into the pod (add_port's axis points toward the line)
        solid = ob.add_port(solid, L["neck"], L["axis"], L["radius"], L["neck_length"])
    return solid


def network_branches(p: dict) -> list:
    """For the 1D box & line model: [{point (on the line), radius, length (with end corrections), volume}]."""
    t = p.get("wall", 0.019)
    out = []
    for i, c in enumerate(p.get("cavities") or []):
        L = layout(p, {**c, "index": i + 1})
        out.append({"point": L["point"], "radius": L["radius"], "volume": L["volume"], "label": L["label"],
                    "length": L["neck_length"] + end_correction(L["radius"], L["neck_length"], t, line_radius(p),
                                                                 L["size"][1] / np.sqrt(np.pi))})
    return out
