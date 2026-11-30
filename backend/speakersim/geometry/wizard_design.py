"""Turn high-level wizard choices into exact wizard params (dimensions, port, driver
position) plus plain-language checks. Qt-free so it can be unit-tested."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..constants import C0
from ..drivers.model import Driver
from ..lumped import preview as pv
from . import wizard

PROPORTIONS = {  # (width, height, depth) ratios
    "Golden ratio (0.62 : 1 : 0.62²)": (0.618, 1.0, 0.382 * 1.618),
    "Classic bookshelf (0.65 : 1 : 0.8)": (0.65, 1.0, 0.8),
    "Cube": (1.0, 1.0, 1.0),
    "Tall tower (0.5 : 1.6 : 0.6)": (0.5, 1.6, 0.6),
    "Wide & shallow (1.4 : 1 : 0.7)": (1.4, 1.0, 0.7),
}
PORT_NOISE = 17.0  # m/s peak


@dataclass
class Choice:
    kind: str = "ported"
    driver_id: str = "generic-12-woofer"
    volume: float = 0.05  # net internal volume (m^3); TL: ignored (from line)
    fb: float = 40.0
    port_shape: str = "round"
    port_diameter: float = 0.075
    slot_height: float = 0.03
    line_length: float = 1.5
    line_area_ratio: float = 1.1  # x Sd
    folds: int | None = None  # None = automatic
    line_loss: float = 0.03
    rear_volume: float = 0.02
    front_volume: float = 0.02
    proportions: str = "Golden ratio (0.62 : 1 : 0.62²)"
    wall: float = 0.019
    power_w: float = 100.0
    checks: list = field(default_factory=list)


def seal_radius(drv: Driver) -> float:
    return drv.piston_radius + 0.015


def recommended(kind: str, drv: Driver) -> Choice:
    s = pv.suggest(kind, drv)
    c = Choice(kind=kind, driver_id=drv.id)
    if "volume" in s:
        c.volume = float(s["volume"])
    if "fb" in s:
        c.fb = float(s["fb"])
    if kind == "tl":
        c.line_length = float(s["line_length"])
        c.line_area_ratio = 1.1
    if kind == "bandpass4":
        c.rear_volume, c.front_volume = float(s["rear_volume"]), float(s["front_volume"])
    c.power_w = float(drv.power_aes or 50.0)
    c.port_diameter = min_port_diameter(c, drv)
    return c


def fit_port(c: Choice, drv: Driver) -> Choice:
    """Largest round port (<= current) whose length fits the box: smaller ports are shorter."""
    if c.kind not in ("ported", "bandpass4") or c.port_shape != "round":
        return c
    lo, hi = 0.015, c.port_diameter
    best = None
    for _ in range(18):
        mid = 0.5 * (lo + hi)
        trial = Choice(**{**c.__dict__, "port_diameter": mid})
        _, _, info = build(trial, drv)
        if info.get("port_fits"):
            best, lo = mid, mid
        else:
            hi = mid
    if best:
        c.port_diameter = best
    return c


def _port_area(c: Choice, inner_w: float | None = None) -> float:
    if c.port_shape == "slot" and inner_w:
        return inner_w * c.slot_height
    return np.pi * (c.port_diameter / 2) ** 2


def preview_params(c: Choice, drv: Driver, inner_w: float | None = None) -> dict:
    p = {"volume": c.volume, "fb": c.fb, "line_length": c.line_length, "line_area": c.line_area_ratio * drv.Sd,
         "line_loss": c.line_loss, "rear_volume": c.rear_volume, "front_volume": c.front_volume, "Ql": 10.0}
    if c.kind in ("ported", "bandpass4"):
        A = _port_area(c, inner_w if c.kind == "ported" else None)
        V = c.volume if c.kind == "ported" else c.front_volume
        from ..lumped.reference import port_end_correction
        p["port_area"] = A
        p["port_length"] = max(C0 ** 2 * A / ((2 * np.pi * c.fb) ** 2 * V) - port_end_correction(np.sqrt(A / np.pi)), 0.005)
    return p


def min_port_diameter(c: Choice, drv: Driver) -> float:
    """Smallest round port keeping the peak air speed below ~17 m/s at the chosen power."""
    if c.kind not in ("ported", "bandpass4"):
        return c.port_diameter
    V = pv.voltage_for_power(drv, c.power_w)
    d = 0.05
    for _ in range(4):
        c2 = Choice(**{**c.__dict__, "port_diameter": d, "port_shape": "round"})
        r = pv.predict(c.kind, drv, preview_params(c2, drv), V=V)
        vmax = float(np.nanmax(r["port_v_peak"]))
        d = d * np.sqrt(max(vmax / (0.85 * PORT_NOISE), 0.3))  # 15 % margin below the noise onset
    return float(np.clip(d, 0.025, 0.3))


def predict(c: Choice, drv: Driver, inner_w=None) -> dict:
    """Preview curves at 2.83 V (SPL) and at the chosen power (excursion, port speed)."""
    p = preview_params(c, drv, inner_w)
    r = pv.predict(c.kind, drv, p, V=2.83)
    Vp = pv.voltage_for_power(drv, c.power_w)
    rp = pv.predict(c.kind, drv, p, V=Vp)
    f3, ref = pv.f3(r["f"], r["spl"], drv.Fs)
    return {"f": r["f"], "spl": r["spl"], "Z": r["Z"], "x_mm": rp["x_peak_mm"], "port_v": rp["port_v_peak"],
            "spl_power": rp["spl"], "f3": f3, "ref": ref, "voltage": Vp, "params": p}


def checks(c: Choice, drv: Driver, pred: dict, info: dict | None = None) -> list[tuple[str, str]]:
    """[(level, message)] with level in ok | warn | error."""
    out = []
    f = pred["f"]
    if pred["f3"]:
        out.append(("ok", f"Bass extends to about {pred['f3']:.0f} Hz (−3 dB)."))
    if drv.Xmax:
        over = f[pred["x_mm"] > drv.Xmax * 1e3]
        if len(over):
            out.append(("warn", f"At {c.power_w:.0f} W the cone exceeds Xmax ({drv.Xmax * 1e3:.1f} mm) below "
                                f"{over.max():.0f} Hz. Use a high-pass filter or less power."))
        else:
            out.append(("ok", f"Cone stays within Xmax at {c.power_w:.0f} W."))
    if pred["port_v"] is not None:
        v = float(np.nanmax(pred["port_v"]))
        name = "Line mouth" if c.kind == "tl" else "Port"
        if v > PORT_NOISE:
            fix = "make the port larger (and longer to keep the tuning)" if c.kind != "tl" else "use a larger line area"
            out.append(("warn", f"{name} air speed reaches {v:.0f} m/s at {c.power_w:.0f} W: audible chuffing likely; {fix}."))
        else:
            out.append(("ok", f"{name} air speed peaks at {v:.1f} m/s (quiet below ~17 m/s)."))
    eb = drv.Fs / drv.Qes if drv.Qes else None
    if eb:
        if c.kind == "sealed" and eb > 100:
            out.append(("warn", f"EBP {eb:.0f}: this driver prefers a vented box."))
        if c.kind in ("ported", "bandpass4") and eb < 50:
            out.append(("warn", f"EBP {eb:.0f}: this driver prefers a sealed box."))
    if info:
        if info.get("port_fits") is False:
            out.append(("error", f"The port ({info['port_length'] * 1e3:.0f} mm) is longer than the box is deep. "
                                 "Use a smaller port, a deeper box or a slot port."))
        if info.get("driver_fits") is False:
            out.append(("error", "The driver does not fit on the baffle. Choose wider proportions or a larger box."))
    return out


def build(c: Choice, drv: Driver) -> tuple[dict, dict, dict]:
    """(wizard params, driver instance dict, info) for a choice; dimensions solved exactly."""
    t = c.wall
    ratios = np.array(PROPORTIONS.get(c.proportions, (0.618, 1.0, 0.618)), float)
    sr = seal_radius(drv)
    if c.kind == "tl":
        S = c.line_area_ratio * drv.Sd
        tp = t
        N = c.folds if c.folds is not None else max(0, int(np.ceil(c.line_length / 0.45)) - 1)
        w = max(2 * sr + 0.03, np.sqrt(S))
        hc = S / w  # line channels
        hc0 = max(hc, 2 * sr + 0.02)  # closed-end channel must hold the driver
        d = c.line_length / (N + 1)
        p = {"type": "tl", "inner": [w, hc0 + N * (hc + tp), d], "wall": t,
             "tl": {"folds": N, "panel": tp, "first_channel": hc0 if N else None}}
        for _ in range(6):  # match the acoustic path length
            L = wizard.describe(p)["line_length"]
            d *= c.line_length / L
            p["inner"][2] = d
    elif c.kind == "bandpass4":
        total = c.rear_volume + c.front_volume
        s = (total * 1.08 / ratios.prod()) ** (1 / 3)
        w, h, d = ratios * s
        w, h = max(w, 2 * sr + 0.04), max(h, 2 * sr + 0.04)
        A = _port_area(c)
        p = {"type": "bandpass4", "inner": [w, h, d], "wall": t,
             "bandpass": {"rear_fraction": 0.4, "panel": t,
                          "port": {"shape": "round", "radius": c.port_diameter / 2, "length": None, "fb": c.fb,
                                   "x": t + w / 2, "y": t + h - c.port_diameter / 2 - 0.03}}}
        for _ in range(8):  # rear volume exact, front net volume via depth
            dr = c.rear_volume / (w * h)
            info = wizard.describe(p)
            d *= (c.front_volume / max(info["front_volume"], 1e-6)) ** 0.5 if info["front_volume"] > 0 else 1.2
            d = max(d, dr + t + 0.05)
            p["inner"][2] = d
            p["bandpass"]["rear_fraction"] = dr / d
        # driver on the partition, below the port so they don't collide
        p["bandpass"]["port"]["y"] = t + h - max(c.port_diameter / 2 + 0.02, h * 0.18)
    else:
        s = (c.volume * 1.05 / ratios.prod()) ** (1 / 3)
        w, h, d = ratios * s
        w = max(w, 2 * sr + 0.03)
        p = {"type": c.kind, "inner": [w, h, d], "wall": t}
        if c.kind == "ported":
            if c.port_shape == "slot":
                p["port"] = {"shape": "slot", "slot_height": c.slot_height, "length": None, "fb": c.fb}
            else:
                r = c.port_diameter / 2
                p["port"] = {"shape": "round", "radius": r, "length": None, "fb": c.fb, "x": t + w / 2, "y": 0.0}
        for _ in range(12):  # scale until the NET volume matches
            if c.kind == "ported" and c.port_shape == "round":
                h_ = p["inner"][1]
                # driver low on the baffle, port above it
                p["port"]["y"] = t + h_ - max(r + 0.025, 0.0)
            net = wizard.describe(p)["net_volume"]
            k = (c.volume / net) ** (1 / 3)
            p["inner"] = [p["inner"][0] * k, p["inner"][1] * k, p["inner"][2] * k]
            p["inner"][0] = max(p["inner"][0], 2 * sr + 0.03)
    m = wizard.mounts(p)[0]
    info = dict(wizard.describe(p))
    info["driver_fits"] = bool(m["max_radius"] >= sr - 1e-4)
    inst = {"label": "Woofer" if drv.kind != "compression" else "Driver", "driver_id": drv.id,
            "center": [float(v) for v in m["center"]], "axis": [float(v) for v in m["axis"]]}
    p["inner"] = [float(v) for v in p["inner"]]
    return p, inst, {k: (float(v) if isinstance(v, (np.floating, float)) else v) for k, v in info.items()}
