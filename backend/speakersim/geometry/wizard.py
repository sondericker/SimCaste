"""Parametric enclosures for the box wizard.

A wizard description is a plain dict (stored in EnclosureSpec.params), SI units:

    {"type": "sealed" | "ported",
     "inner": [w, h, d],          # internal dimensions (m); box spans x, y, z
     "wall": 0.019,
     "port": {"radius": 0.05, "length": 0.2 | None, "fb": 38.0 | None,
              "x": 0.2, "y": 0.47}}  # port centre on the front baffle (box coords)

Box coordinates: outer corner at the origin, front baffle is the +z face
(outer surface at z = d + 2*wall), so drivers on the baffle face +z.

TODO (Phase 1): slot ports, rear/side ports, quarter-wave/TL (straight, folded,
tapered), 4th/6th-order bandpass.
"""
from __future__ import annotations

import numpy as np

from . import occ_builder as ob

PORT_TUBE_WALL = 0.004  # matches occ_builder.add_port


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


def describe(p: dict) -> dict:
    """Derived numbers shown in the wizard: volumes, port length/tuning."""
    from ..lumped.reference import port_end_correction, port_length_for
    from ..constants import C0
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    gross = w * h * d
    out = {"gross_volume": gross, "net_volume": gross}
    if p["type"] == "ported":
        port = p["port"]
        r = port["radius"]
        L = port.get("length")
        if L is None:  # solve for the length that hits fb (net volume depends on L)
            L = 0.2
            for _ in range(30):
                net = gross - np.pi * (r + PORT_TUBE_WALL) ** 2 * max(L - t, 0)
                L = port_length_for(port["fb"], net, r)
        net = gross - np.pi * (r + PORT_TUBE_WALL) ** 2 * max(L - t, 0)
        Sp = np.pi * r**2
        fb = C0 / (2 * np.pi) * np.sqrt(Sp / (net * (L + port_end_correction(r))))
        out.update(net_volume=net, port_length=L, fb=fb, port_fits=bool(L < d - r))
    return out


def build_solid(p: dict):
    """OCC solid of the enclosure walls (and port tube), without driver holes."""
    kind = p["type"]
    w, h, d = p["inner"]
    t = p.get("wall", 0.019)
    solid = ob.sealed_box((w, h, d), t)
    if kind == "sealed":
        return solid
    if kind == "ported":
        info = describe(p)
        if not info["port_fits"]:
            raise ValueError(f"port length {info['port_length'] * 1e3:.0f} mm does not fit in the box depth")
        port = p["port"]
        fr = frame(p)
        return ob.add_port(solid, (port["x"], port["y"], fr["baffle_z_outer"]), (0, 0, 1),
                           port["radius"], info["port_length"])
    raise ValueError(f"unknown wizard enclosure type '{kind}'")


def ported_sub_example() -> tuple[dict, list[dict]]:
    """The validated test case: 12" woofer, ~59 L, 100 mm port at 38 Hz.

    Returns (wizard params, driver instance dicts)."""
    t = 0.019
    inner = [0.38, 0.55, 0.29]
    cx = inner[0] / 2 + t
    params = {"type": "ported", "inner": inner, "wall": t,
              "port": {"radius": 0.05, "length": None, "fb": 38.0, "x": cx, "y": t + 0.45}}
    fr = frame(params)
    drivers = [{"label": "Woofer", "driver_id": "generic-12-woofer",
                "center": [cx, t + 0.17, fr["baffle_z_mid"]], "axis": [0.0, 0.0, 1.0]}]
    return params, drivers


def default_probes(p: dict) -> list:
    """Probes every wizard box gets automatically (ProbeSpec dicts)."""
    if not p:
        return []
    fr = frame(p)
    lo, hi = np.array(fr["inner_min"]), np.array(fr["inner_max"])
    out = []
    if p["type"] == "ported":
        # flux is measured at mid-length INSIDE the duct, where the flow is plane and uniform;
        # at the mouth plane it spreads and a central-difference gradient under-reads (~18 %)
        port = p["port"]
        L = describe(p)["port_length"]
        out.append({"name": "Port", "kind": "disc", "role": "port",
                    "center": [port["x"], port["y"], fr["baffle_z_outer"] - L / 2], "normal": [0.0, 0.0, 1.0],
                    "radius": port["radius"]})
    # cavity pressure: a quarter of the way in from the back, off-centre (avoids port tube + driver)
    c = lo + (hi - lo) * np.array([0.25, 0.25, 0.25])
    out.append({"name": "Box interior", "kind": "point", "role": "box", "center": c.tolist()})
    return out
