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
    f_htr: float = 90.0  # para-flex: short (high tuned) line
    pf_fold: str = "horizontal"  # para-flex: "horizontal" shelves | "vertical" serpentine
    pf_orientation: str = "down"  # para-flex: driver fires "down" (mouth at the bottom) | "up" (mouth at the top)
    # para-flex locks: what the wizard keeps when something else changes ("w", "h", "d" outside sides, "fb" low and
    # "f_htr" high tuning). With a side held (fixed_dims + inner [w, h, d] in proportions) the sides in
    # pf_free_dims scale together to keep the tunings; none free: the inside alone is rearranged (_pf_fixed).
    pf_locks: list = field(default_factory=lambda: ["fb", "f_htr"])
    pf_free_dims: list = field(default_factory=list)
    proportions: str | list = "Golden ratio (0.62 : 1 : 0.62²)"   # a preset name, or [w, h, d] inner ratios
    fixed_dims: bool = False       # the user set width / height / depth: never reshape the box automatically
    prop_preset: str | None = None  # named proportions kept while the user sizes the box by one side (None: custom)
    wall: float = 0.019
    power_w: float = 100.0
    checks: list = field(default_factory=list)
    # multi-driver / 2-way (sealed and ported boxes)
    n_woofers: int = 1                 # 1 to MAX_WOOFERS identical woofers sharing the box
    tweeter_id: str | None = None      # a tweeter on the baffle makes it a 2-way
    n_tweeters: int = 1                # 1 to MAX_TWEETERS identical tweeters (when tweeter_id is set)
    faces: dict = field(default_factory=dict)    # {"W1"|"T2"|"R1"|...: "front"|"back"|"left"|"right"|"top"|"bottom"}
                                                 # panel each driver sits on (missing: front; radiators: pr_face)
    woofer_wiring: str = "parallel"    # "parallel" | "series" | "series_parallel" (4 woofers: 2 strings of 2)
    xo_freq: float = 2500.0            # crossover frequency (Hz)
    xo_type: str = "lr4"               # bw1..bw4 | lr2 | lr4 | lr8
    tweeter_level_db: float = 0.0      # tweeter channel trim (usually negative: tweeters are more sensitive)
    tweeter_polarity: int = 1
    arrangement: str = "tweeter_top"   # "tweeter_top" (T, W, W, port) | "mtm" (W, T, W, port)
    layout: dict = field(default_factory=dict)   # custom positions {"W1"|"W2"|"T1"|"P": [x, y]} in metres from the
                                                 # OUTER left and bottom edges of the baffle (or back, for "P" on back)
    port_face: str = "front"           # "front" | "back" (round ports)
    tweeter_horn: dict | None = None   # waveguide on the tweeter (geometry/horn.py record, mm); None = flush
    tweeter_cover: dict | None = None  # slotted horn on the tweeter (geometry/cover.py record); no horn with it
    tweeter_plug: dict | None = None   # phase plug in front of the dome (geometry/device.py record)
    # in front of every woofer (sealed / ported / passive): a horn or waveguide, or a slotted horn; a phase plug
    # (geometry/device.py record) with a horn, a waveguide or nothing, never with a slotted horn
    woofer_horn: dict | None = None
    woofer_plug: dict | None = None
    woofer_cover: dict | None = None
    # sealed box + passive radiator(s) (kind "passive"): which radiator, how many, on which face; fb sets the add-on
    # mass (pr_mass_for), placed on each radiator instance
    pr_id: str | None = None
    n_pr: int = 1
    pr_face: str = "front"             # "front" (in the baffle layout) | "back" (centred on the back panel)
    cavities: list = field(default_factory=list)   # TL / para-flex: odd pipe harmonics to notch with band-stop
                                                   # cavities (geometry/cavity.py), e.g. [3] or [3, 5]
    # the element list (geometry/wizard_elements.py): every driver, radiator and port with its role and panel.
    # Empty for designs made before it (they build from the fields above).
    elements: list = field(default_factory=list)
    template: str | None = None        # the type picked on the Type step (sealed / ported / passive are one family)
    xo_freq2: float = 3000.0           # 3-way: midrange -> tweeter crossover (Hz); xo_freq is the lower one
    top_hp: float = 1500.0             # no woofer: the high-pass on the lowest way (Hz)
    mid_level_db: float = 0.0
    mid_polarity: int = 1


def seal_radius(drv: Driver) -> float:
    """Radius of the hole region a driver occupies on the baffle (its cut-out / frame ring)."""
    if drv.cutout_diameter:
        return max(drv.cutout_diameter / 2, drv.piston_radius + 0.004)
    return drv.piston_radius + (0.008 if drv.kind == "tweeter" else 0.015)


MULTI_KINDS = ("sealed", "ported", "passive")
MAX_RADIATORS = 4
MAX_WOOFERS = 8
MAX_TWEETERS = 4
FACES = ("front", "back", "left", "right", "top", "bottom")
FACE_NAMES = {"front": "Front", "back": "Back", "left": "Left side", "right": "Right side", "top": "Top",
              "bottom": "Bottom"}
# inner dimension index (0 width, 1 height, 2 depth) along a panel's (u, v) directions
FACE_AXES = {"front": (0, 1), "back": (0, 1), "left": (2, 1), "right": (2, 1), "top": (0, 2), "bottom": (0, 2)}
WIRING_NAMES = {"parallel": "parallel", "series": "series", "series_parallel": "series-parallel"}


def wiring_factor(nw: int, wiring: str) -> tuple[float, float]:
    """(voltage per woofer / amplifier voltage, combined impedance / one woofer's) for nw identical woofers."""
    if nw <= 1:
        return 1.0, 1.0
    if wiring == "series":
        return 1.0 / nw, float(nw)
    if wiring == "series_parallel" and nw >= 4 and nw % 2 == 0:
        return 2.0 / nw, (nw / 2) / 2      # two strings of nw/2 in parallel
    return 1.0, 1.0 / nw
XO_TYPES = {"bw1": ("bw", 1), "bw2": ("bw", 2), "bw3": ("bw", 3), "bw4": ("bw", 4), "lr2": ("lr", 2),
            "lr4": ("lr", 4), "lr8": ("lr", 8)}
XO_NAMES = {"bw1": "BW1 · 6 dB/oct", "bw2": "BW2 · 12 dB/oct", "bw3": "BW3 · 18 dB/oct", "bw4": "BW4 · 24 dB/oct",
            "lr2": "LR2 · 12 dB/oct", "lr4": "LR4 · 24 dB/oct", "lr8": "LR8 · 48 dB/oct"}   # as crossover/design
GAP = 0.015       # minimum wood between two holes on the baffle (m)
EDGE = 0.012      # minimum wood between a hole and the inside of the side walls


def supports_multi(kind: str) -> bool:
    return kind in MULTI_KINDS


def is_two_way(c: Choice) -> bool:
    return supports_multi(c.kind) and bool(c.tweeter_id)


def hf_only(c: Choice) -> bool:
    """No woofer: a high-frequency top (tweeters / a compression driver on its horn) in a small sealed box."""
    return is_two_way(c) and int(c.n_woofers) == 0


def n_woofers(c: Choice) -> int:
    return max(0 if hf_only(c) else 1, min(MAX_WOOFERS, int(c.n_woofers))) if supports_multi(c.kind) else 1


def xo_spec(c: Choice, high: bool):
    t, order = XO_TYPES.get(c.xo_type, ("lr", 4))
    return [t, order, float(c.xo_freq)]



def _cd_preview(tw: Driver, f):
    """A compression driver for the wizard's quick prediction (no T/S data): its datasheet on-horn sensitivity
    (1 W / 1 m; else the plane-wave-tube figure less 5 dB), band-limited by its rated range (2nd-order slopes),
    at 2.83 V into its nominal impedance. The full simulation uses the proper source model."""
    import math
    f = np.asarray(f, float)
    Zn = float(tw.nominal_impedance or 8.0)
    sens = getattr(tw, "sensitivity_db", None) or (float(tw.pwt_sensitivity_db or 118.0) - 5.0)
    s = 1j * f
    fl, fh = float(tw.f_low or 500.0), float(tw.f_high or 18000.0)
    hp = (s / fl) ** 2 / ((s / fl) ** 2 + math.sqrt(2) * s / fl + 1)
    lp = 1.0 / ((s / fh) ** 2 + math.sqrt(2) * s / fh + 1)
    from ..constants import C0
    # at 1 m, with the flight time the cone and dome previews carry (lumped/preview: exp(-jk r), r = 1 m); without
    # it a CD summed 2.9 ms ahead of the mid or woofer and every crossover with it showed a deep false dip
    pt = 2e-5 * 10 ** (sens / 20) * math.sqrt(2.83 ** 2 / Zn) * hp * lp * np.exp(-2j * math.pi * f / C0)
    return {"Z": np.full(len(f), float(Zn))}, pt   # |Z|, like the dome preview

def recommended_xo(woofer: Driver, tweeter: Driver) -> float:
    """A sensible starting crossover: at least ~2.2x the tweeter's Fs, and below where the woofer starts to beam
    (wavelength ~ cone diameter), rounded to 100 Hz."""
    if tweeter.Fs:
        lo = 2.2 * tweeter.Fs
    else:   # a compression driver: no Fs; about twice its rated lower limit (BMS 4550: 500 Hz -> 1 kHz)
        lo = 2.0 * (getattr(tweeter, "f_low", None) or 500.0)
    if woofer.kind == "compression":   # a compression mid on its horn doesn't beam like a cone: give it an octave
        # above the woofer-to-mid point (recommended_xo_low: twice its rated lower limit), at least
        return round(max(lo, 4.0 * (getattr(woofer, "f_low", None) or 500.0)) / 100.0) * 100.0
    hi = 343.0 / (2 * woofer.piston_radius)          # wavelength = cone diameter: the usual upper limit
    f = float(np.clip(max(lo, 0.75 * hi), lo, max(hi, lo)))
    return round(f / 100.0) * 100.0


def recommended_xo_low(woofer: Driver, mid: Driver) -> float:
    """A 3-way's woofer-to-mid crossover: low, below where the woofer beams (about half that), above twice the
    mid's resonance, rounded to 10 Hz."""
    fmid = 2.2 * mid.Fs if mid.Fs else 2.0 * (getattr(mid, "f_low", None) or 300.0)
    beam = 343.0 / (2 * woofer.piston_radius)
    return float(round(np.clip(max(fmid, 0.5 * beam), fmid, max(fmid, beam)) / 10) * 10)


def recommended_hp(tweeter: Driver) -> float:
    """A top on its own: the high-pass that keeps the driver safe (about 2.2x Fs, or twice a compression driver's
    rated lower limit), rounded to 100 Hz."""
    lo = 2.2 * tweeter.Fs if tweeter.Fs else 2.0 * (getattr(tweeter, "f_low", None) or 500.0)
    return round(lo / 100.0) * 100.0


def scale_for_woofers(c: Choice, n_new: int) -> None:
    """Keep the alignment when the woofer count changes: box volume and port area scale with the count."""
    n_old = max(1, int(c.n_woofers))
    if int(n_new) <= 0:                  # no woofer: a top, its box only as big as the drivers need
        c.n_woofers = 0
        c.volume = 0.002
        return
    n_new = max(1, min(MAX_WOOFERS, int(n_new)))
    if n_new == n_old:
        c.n_woofers = n_new
        return
    k = n_new / n_old
    c.volume *= k
    c.port_diameter *= np.sqrt(k)
    c.slot_height *= k
    c.n_woofers = n_new


def _lib():
    from ..drivers import DriverLibrary
    return DriverLibrary()


def radiator(c: Choice, lib=None) -> Driver | None:
    """The passive radiator of a 'passive' choice (None for other kinds or when it is not in the library)."""
    if c.kind != "passive" or not c.pr_id:
        return None
    try:
        return (lib or _lib()).get(c.pr_id)
    except KeyError:
        return None


def recommended_radiator(drv: Driver, lib=None, volume: float | None = None,
                         fb: float | None = None) -> tuple[str | None, int]:
    """(radiator id, count) for a woofer: the library radiator closest in size, two of them when one has less than
    1.5x the woofer's cone area (a radiator moves more than the cone; the area keeps its excursion in check). Given
    the box (net volume, tuning), radiators that can reach the tuning by adding mass come first: one that already
    tunes the box too low with no mass at all would start the design with an error."""
    lib = lib or _lib()
    prs = []
    for r in lib.records():
        if r.get("kind") == "passive":
            try:
                prs.append(lib.get(r["id"]))
            except Exception:   # noqa: BLE001
                pass
    if not prs:
        return None, 1
    def count(p):
        return 2 if p.Sd < 1.5 * drv.Sd else 1
    if volume and fb:
        from ..lumped.reference import pr_added_mass_for
        opts = []
        for p in prs:
            for n in sorted({count(p), 2}):
                try:
                    ok = pr_added_mass_for(fb, volume, p, n) >= 0
                except Exception:   # noqa: BLE001 - incomplete T/S data
                    ok = False
                # tunable first, then the usual count, then size, then real before generic
                opts.append(((not ok, n != count(p), abs(np.log(p.Sd / drv.Sd)), p.generic), p.id, n))
        _k, pid, n = min(opts)
        return pid, n
    best = min(prs, key=lambda p: (abs(np.log(p.Sd / drv.Sd)), p.generic))
    return best.id, count(best)


def pr_mass_for(c: Choice, pr: Driver, volume: float | None = None) -> float:
    """Add-on mass per radiator (kg) for the choice's tuning fb in its net volume (negative: too heavy already)."""
    from ..lumped.reference import pr_added_mass_for
    return pr_added_mass_for(c.fb, volume or c.volume, pr, max(1, int(c.n_pr)))


def recommended(kind: str, drv: Driver) -> Choice:
    s = pv.suggest(kind, drv)
    c = Choice(kind=kind, driver_id=drv.id)
    if "volume" in s:
        c.volume = float(s["volume"])
    if "fb" in s:
        c.fb = float(s["fb"])
    if kind == "passive":
        c.pr_id, c.n_pr = recommended_radiator(drv, volume=c.volume, fb=c.fb)
    if kind == "tl":
        c.line_length = float(s["line_length"])
        c.line_area_ratio = 1.1
    if kind == "bandpass4":
        c.rear_volume, c.front_volume = float(s["rear_volume"]), float(s["front_volume"])
    if kind == "paraflex":
        c.f_htr = float(s["f_htr"])
        c.line_length = float(s["line_length"])
        c.line_area_ratio = 1.5
        c.line_loss = 0.02
    c.power_w = float(drv.power_aes or 50.0)
    c.port_diameter = min_port_diameter(c, drv)
    return c


DIMS_KINDS = ("sealed", "ported", "passive")


def outer_dims(c: Choice, drv: Driver, tw: Driver | None = None) -> tuple[float, float, float]:
    """Outside width, height and depth (m) of the box this choice builds."""
    p, _, _ = build(c, drv, tw)
    return tuple(float(x) for x in wizard.frame(p)["outer"])


def set_outer_dims(c: Choice, drv: Driver, tw: Driver | None, outer) -> None:
    """Make the box exactly `outer` = (W, H, D) outside (sealed / ported): the proportions become these dimensions and
    the volume the net air volume they enclose (port and driver displacement included), so the port is re-sized for
    the chosen tuning. The box is then never reshaped automatically (fixed_dims)."""
    t = c.wall
    inner = [max(float(x) - 2 * t, 0.02) for x in outer]
    c.proportions = list(inner)
    c.fixed_dims = True
    p, _, _ = build(c, drv, tw)                  # params with this choice's port / layout ...
    p["inner"] = list(inner)                     # ... at exactly the requested size
    net = wizard.describe(p)["net_volume"]
    c.volume = float(max(net, 0.001))


def fit_port(c: Choice, drv: Driver, tw: Driver | None = None) -> Choice:
    """Largest port (<= current) whose length fits the box: smaller ports are shorter. Round ports shrink their
    diameter; slot ports (ported only) their height. A 2-way is fitted in its own box (the tweeter makes the
    baffle taller, so the box is shallower); tw defaults to the choice's tweeter."""
    if c.kind not in ("ported", "bandpass4"):
        return c
    if tw is None and is_two_way(c):
        tw = _lib().get(c.tweeter_id)
    if c.port_shape == "slot":
        if c.kind != "ported":
            return c
        lo, hi, best = 0.005, c.slot_height, None
        for _ in range(18):
            mid = 0.5 * (lo + hi)
            _, _, info = build(Choice(**{**c.__dict__, "slot_height": mid}), drv, tw)
            if info.get("port_fits"):
                best, lo = mid, mid
            else:
                hi = mid
        if best:
            c.slot_height = best
        return c
    lo, hi = 0.015, c.port_diameter
    best = None
    for _ in range(18):
        mid = 0.5 * (lo + hi)
        trial = Choice(**{**c.__dict__, "port_diameter": mid})
        _, _, info = build(trial, drv, tw)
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
    if c.kind == "paraflex":
        p.update(_pf_targets(c, drv))
    if c.kind == "passive":
        prd = radiator(c)
        if prd is not None:
            p.update(pr=prd, n_pr=max(1, int(c.n_pr)), pr_mass=max(pr_mass_for(c, prd), 0.0))
    return p


def _pf_targets(c: Choice, drv: Driver, info: dict | None = None) -> dict:
    """1-D line lengths/areas for the para-flex preview: from the built geometry when known,
    otherwise from the tuning targets."""
    from ..lumped.reference import port_end_correction
    if info:
        return {"line_length": info["ltr_length"], "htr_length": info["htr_length"],
                "shared_length": info["shared_length"], "line_area": info["ltr_area"],
                "htr_area": info["htr_area"], "mouth_area": info["mouth_area"]}
    S = c.line_area_ratio * drv.Sd
    ec = port_end_correction(np.sqrt(S / np.pi))
    L_l = C0 / (4 * c.fb) - ec
    L_h = C0 / (4 * c.f_htr) - ec
    return {"line_length": L_l, "htr_length": L_h, "shared_length": 0.3 * L_h, "line_area": S,
            "htr_area": max(S, (2 * seal_radius(drv) + 0.03) ** 2), "mouth_area": S}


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


def _baffle_step(f, baffle_w):
    """Simple baffle-step factor: 1 (4 pi) in the bass rising to 2 (+6 dB, 2 pi) above ~115 / width Hz."""
    fbs = 115.0 / max(baffle_w, 0.1)
    return (1 + 1j * f / fbs) / (1 + 1j * f / (2 * fbs))


def _complex_p(r):
    from ..constants import P_REF
    return 10 ** (r["spl"] / 20) * P_REF * np.exp(1j * np.radians(r["phase"]))


def predict(c: Choice, drv: Driver, inner_w=None, info: dict | None = None, tw: Driver | None = None) -> dict:
    """Preview curves at 2.83 V (SPL) and at the chosen power (excursion, port speed).
    info (para-flex): the built geometry's describe(), so the preview uses the real line lengths.
    Multi-driver: n identical woofers = one woofer per 1/n of the box, outputs added; wiring sets the voltage per
    woofer. 2-way (tw): woofers and tweeter through the crossover filters, with a baffle-step correction."""
    from ..post.response import _filter
    if hf_only(c) and tw is not None:
        return _predict_top(c, tw, _filter, inner_w, info)
    p = preview_params(c, drv, inner_w)
    if c.kind == "paraflex" and info and "ltr_length" in info:
        p.update(_pf_targets(c, drv, info))
    nw = max(1, min(MAX_WOOFERS, int(c.n_woofers))) if supports_multi(c.kind) else 1
    two = is_two_way(c) and tw is not None
    f = np.geomspace(10, 20000, 720) if two else pv.FREQS
    p1 = dict(p)
    if nw > 1:
        p1["volume"] = p["volume"] / nw
        if "port_area" in p1:
            p1["port_area"] = p["port_area"] / nw
    kv, kz = wiring_factor(nw, c.woofer_wiring)
    r = pv.predict(c.kind, drv, p1, V=2.83 * kv, f=f)
    pw = _complex_p(r) * nw
    Znom_w = drv.nominal_impedance or drv.Re * 1.25
    Zcomb = Znom_w * kz
    Vp = float(np.sqrt(c.power_w * Zcomb))
    rp = pv.predict(c.kind, drv, p1, V=Vp * kv, f=f)
    Zw = r["Z"] * kz
    out = {"f": f, "Z": Zw, "x_mm": rp["x_peak_mm"], "port_v": rp["port_v_peak"], "voltage": Vp, "params": p,
           "two_way": two, "n_woofers": nw, "pr_x_mm": rp.get("pr_x_peak_mm")}
    if two:
        bw = (info or {}).get("outer_w") or (inner_w + 2 * c.wall if inner_w else 2 * seal_radius(drv) + 0.08)
        bs = _baffle_step(f, bw)
        if tw.kind == "compression":
            rt, pt = _cd_preview(tw, f)
        else:
            rt = pv.predict("sealed", tw, {"volume": 1.0}, V=2.83, f=f)   # rear chamber is in the tweeter's own data
            pt = _complex_p(rt)
            if c.tweeter_horn:
                pt = pt * horn_gain(c.tweeter_horn, tw.piston_radius, f)
        nt = n_tweeters(c)
        pt = pt * nt                       # identical tweeters in parallel: the pressures add on axis
        lp = _filter(tuple(xo_spec(c, False)), f, high=False)
        hp = _filter(tuple(xo_spec(c, True)), f, high=True)
        gt = 10 ** (c.tweeter_level_db / 20) * (1 if c.tweeter_polarity >= 0 else -1)
        tot = pw * bs * lp + pt * bs * hp * gt
        out.update(spl=20 * np.log10(np.abs(tot) / 2e-5 + 1e-30),
                   spl_woofer=20 * np.log10(np.abs(pw * bs * lp) / 2e-5 + 1e-30),
                   spl_tweeter=20 * np.log10(np.abs(pt * bs * hp * gt) / 2e-5 + 1e-30),
                   Z_tweeter=rt["Z"] / nt)
    else:
        out["spl"] = r["spl"] + 20 * np.log10(nw)
    out["spl_power"] = out["spl"] + 20 * np.log10(Vp / 2.83)
    f3, ref = pv.f3(f, out["spl"], drv.Fs)
    out["f3"], out["ref"] = f3, ref
    return out


def _predict_top(c: Choice, tw: Driver, _filter, inner_w=None, info=None) -> dict:
    """No woofer: the tweeters (or the compression driver on its horn) through the high-pass, on their own."""
    f = np.geomspace(10, 20000, 720)
    nt = n_tweeters(c)
    if tw.kind == "compression":
        rt, pt = _cd_preview(tw, f)
        x = np.zeros(len(f))
    else:
        rt = pv.predict("sealed", tw, {"volume": 1.0}, V=2.83, f=f)
        pt = _complex_p(rt)
        if c.tweeter_horn:
            pt = pt * horn_gain(c.tweeter_horn, tw.piston_radius, f)
        x = np.asarray(rt.get("x_peak_mm", np.zeros(len(f))), float)
    hp = _filter(tuple(xo_spec(c, True)), f, high=True)
    bw = (info or {}).get("outer_w") or (inner_w + 2 * c.wall if inner_w else 2 * _tweeter_room(c, tw) + 0.08)
    bs = 1.0 if tw.kind == "compression" else _baffle_step(f, bw)   # an on-horn rating is already 2 pi
    tot = pt * nt * hp * bs * 10 ** (c.tweeter_level_db / 20)
    zn = tw.nominal_impedance or ((tw.Re or 6.4) * 1.25)
    Vp = float(np.sqrt(c.power_w * zn / nt))
    spl = 20 * np.log10(np.abs(tot) / 2e-5 + 1e-30)
    out = {"f": f, "Z": np.abs(rt["Z"]) / nt, "x_mm": x * Vp / 2.83, "port_v": np.zeros(len(f)), "voltage": Vp,
           "params": {"volume": c.volume}, "two_way": False, "top_only": True, "n_woofers": 0, "pr_x_mm": None,
           "spl": spl, "spl_power": spl + 20 * np.log10(Vp / 2.83)}
    out["f3"], out["ref"] = pv.f3(f, spl, c.xo_freq / 1.5)
    return out


def match_tweeter_level(c: Choice, drv: Driver, tw: Driver, inner_w=None, info=None) -> float:
    """Tweeter trim (dB) that levels the tweeter's passband with the woofers' (rounded to 0.5 dB)."""
    if hf_only(c):
        return 0.0                       # nothing to match: a top on its own
    keep = (c.tweeter_level_db, c.xo_type)
    c.tweeter_level_db = 0.0
    pr = predict(c, drv, inner_w, info, tw)
    c.tweeter_level_db = keep[0]
    f = pr["f"]
    fx = c.xo_freq
    wband = (f > fx / 4) & (f < fx / 1.6)
    tband = (f > fx * 1.6) & (f < min(fx * 4, 12000))
    if not wband.any() or not tband.any():
        return 0.0
    d = float(np.mean(pr["spl_woofer"][wband]) - np.mean(pr["spl_tweeter"][tband]))
    return float(np.clip(np.round(d * 2) / 2, -30, 6)) + 0.0   # compression drivers: up to ~25 dB louder   # + 0.0: no "-0.0"


def crossover_dip(c: Choice, pred: dict) -> float:
    """How far (dB) the 2-way sum falls below the power sum of its two parts around the crossover (an octave
    either side): 0 when they add in step, large at a cancellation notch."""
    f = pred["f"]
    band = (f > c.xo_freq / 2) & (f < c.xo_freq * 2)
    if not band.any() or "spl_woofer" not in pred:
        return 0.0
    ps = 10 * np.log10(10 ** (pred["spl_woofer"][band] / 10) + 10 ** (pred["spl_tweeter"][band] / 10))
    return float(max(0.0, np.max(ps - pred["spl"][band])))


def _checks_top(c: Choice, pred: dict, tw: Driver) -> list:
    out = [("ok", "No woofer: a high-frequency top, for use above a separate bass or mid speaker. The crossover "
                  "slider sets its high-pass.")]
    fl = tw.Fs * 2.0 if tw.Fs else 2.0 * (getattr(tw, "f_low", None) or 500.0)
    if c.xo_freq < fl:
        out.append(("warn", f"High-pass at {c.xo_freq:.0f} Hz is low for this driver: keep it above about {fl:.0f} Hz "
                            "or it can be damaged."))
    else:
        out.append(("ok", f"High-pass {XO_NAMES.get(c.xo_type, c.xo_type)} at {c.xo_freq:.0f} Hz protects the "
                          "driver."))
    if tw.kind == "compression" and not c.tweeter_horn:
        out.append(("error", "A compression driver needs a horn or waveguide: choose one under Tweeter front."))
    return out


def checks(c: Choice, drv: Driver, pred: dict, info: dict | None = None, tw: Driver | None = None) -> list:
    """[(level, message)] with level in ok | warn | error."""
    out = []
    for msg in (info or {}).get("layout_problems", []):
        out.append(("error", msg))
    if hf_only(c) and tw is not None:
        return out + _checks_top(c, pred, tw)
    nw = pred.get("n_woofers", 1)
    if nw > 1:
        zn = drv.nominal_impedance or drv.Re * 1.25
        z = zn * wiring_factor(nw, c.woofer_wiring)[1]
        out.append(("ok" if z >= 3.2 else "warn",
                    f"{nw} woofers in {WIRING_NAMES.get(c.woofer_wiring, c.woofer_wiring)}: the amplifier sees about "
                    f"{z:.0f} Ω on the low channel"
                    + ("" if z >= 3.2 else " (too low for many amplifiers: consider series wiring)") + "."))
    if pred.get("two_way") and tw is not None:
        if tw.Fs and c.xo_freq < 2.0 * tw.Fs:
            out.append(("warn", f"Crossover {c.xo_freq:.0f} Hz is close to the tweeter's resonance ({tw.Fs:.0f} Hz): "
                                f"aim for at least {2 * tw.Fs:.0f} Hz, or use a steeper filter."))
        elif not tw.Fs:      # a compression driver: no resonance given, its rated lower limit instead
            fl = getattr(tw, "f_low", None) or 500.0
            if c.xo_freq < 2.0 * fl:
                out.append(("warn", f"Crossover {c.xo_freq:.0f} Hz is low for this compression driver (rated from "
                                    f"{fl:.0f} Hz): aim for at least {2 * fl:.0f} Hz, or use a steeper filter."))
        beam = 343.0 / (2 * drv.piston_radius)   # wavelength = cone diameter
        if c.xo_freq > beam:
            out.append(("warn", f"Crossover {c.xo_freq:.0f} Hz is high for this woofer: above about {beam:.0f} Hz its "
                                f"sound narrows (beams) before the tweeter takes over."))
        out.append(("ok", f"2-way: {XO_NAMES.get(c.xo_type, c.xo_type)} at {c.xo_freq:.0f} Hz; tweeter level "
                          f"{c.tweeter_level_db:+.1f} dB."))
        if c.tweeter_horn:
            from . import horn as hm
            h = hm.from_record(c.tweeter_horn)
            fm = max(h.mouth_frequency()) if hm.is_rect(h) else h.mouth_frequency()
            if c.xo_freq < 1.5 * fm:
                out.append(("warn", f"The tweeter's waveguide takes hold from about {fm:.0f} Hz (its gain climbs "
                                    f"steeply there): cross over above about {1.5 * fm:.0f} Hz for an even handover."))
        dip = crossover_dip(c, pred)
        if dip > 6.0:
            import copy
            c2 = copy.copy(c)
            c2.tweeter_polarity = -c.tweeter_polarity
            alt = crossover_dip(c2, predict(c2, drv, info=info, tw=tw))
            why = (" (the waveguide's gain rises steeply here, which turns the tweeter's phase)" if c.tweeter_horn
                   else "")
            if alt < dip - 3.0:
                out.append(("warn", f"The sum dips {dip:.0f} dB at the crossover{why}: inverting the tweeter's "
                                    f"polarity brings that to {alt:.0f} dB."))
            else:
                out.append(("warn", f"The sum dips {dip:.0f} dB at the crossover{why}: the two drivers are out of "
                                    "step there; try another crossover frequency or filter."))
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
    if c.kind == "passive":
        out += _radiator_checks(c, drv, pred)
    if pred["port_v"] is not None:
        v = float(np.nanmax(pred["port_v"]))
        name = "Line mouth" if c.kind in ("tl", "paraflex") else "Port"
        if v > PORT_NOISE:
            fix = ("use a larger line area" if c.kind in ("tl", "paraflex")
                   else "make the port larger (and longer to keep the tuning)")
            out.append(("warn", f"{name} air speed reaches {v:.0f} m/s at {c.power_w:.0f} W: audible chuffing likely; {fix}."))
        else:
            out.append(("ok", f"{name} air speed peaks at {v:.1f} m/s (quiet below ~17 m/s)."))
    eb = drv.Fs / drv.Qes if drv.Qes else None
    if eb:
        if c.kind == "sealed" and eb > 100:
            out.append(("warn", f"EBP {eb:.0f}: this driver prefers a vented box."))
        if c.kind in ("ported", "bandpass4") and eb < 50:
            out.append(("warn", f"EBP {eb:.0f}: this driver prefers a sealed box."))
    if c.kind == "paraflex":
        f_lo, f_hi = c.fb, c.f_htr
        if info and "f_quarter" in info:             # the tunings the built lines really give (a target out of
            f_lo, f_hi = info.get("fb", c.fb), info["f_quarter"]      # reach has its own warning below)
        ratio = f_hi / f_lo
        octv = np.log2(ratio)
        if octv < 1.0:
            out.append(("warn", f"The two tunings are only {octv:.1f} octaves apart: the resonances merge into one "
                                "peak. Spread them 1.5-2 octaves apart."))
        elif octv > 2.5:
            out.append(("warn", f"The tunings are {octv:.1f} octaves apart: expect a dip between them. "
                                "1.5-2 octaves is the usual spread."))
        else:
            out.append(("ok", f"Tunings {f_lo:.0f} Hz and {f_hi:.0f} Hz ({octv:.1f} octaves apart)."))
        if info and "ltr_length" in info:
            Ll, Lh, Ls = info["ltr_length"], info["htr_length"], info["shared_length"]
            if not (Ll > Lh > Ls):
                out.append(("error", "Line lengths break the para-flex rule (long > short > shared). "
                                     "Move the two tunings further apart."))
            rng = info.get("pf_range")
            if rng:                              # a box of the user's size
                for key, got, what in (("fb", info["fb"], "low"), ("f_htr", info["f_quarter"], "high")):
                    lo, hi = rng[key]
                    want = getattr(c, key)
                    if key in (c.pf_locks or []) and abs(got / want - 1) > 0.03:
                        out.append(("warn", f"The {what} tuning is locked at {want:.0f} Hz but this box reaches "
                                            f"{lo:.0f} to {hi:.0f} Hz: it gives {got:.0f} Hz. Unlock a side "
                                            "or change the size."))
            elif abs(info["fb"] / c.fb - 1) > 0.08:
                out.append(("warn", f"The box can only reach a long-line tuning of {info['fb']:.0f} Hz "
                                    f"(target {c.fb:.0f} Hz). Try another fold style or more folds."))
            if not rng and info["f_quarter"] < 0.92 * c.f_htr:
                out.append(("warn", f"The short line can only reach {info['f_quarter']:.0f} Hz (target "
                                    f"{c.f_htr:.0f} Hz): the driver needs a front column this deep. "
                                    "Lower the high tuning or use a smaller driver."))
    if info:
        if info.get("port_fits") is False:
            if np.isfinite(info.get("port_length", np.inf)) and info.get("net_volume", 1) > 0:
                out.append(("error", f"The port ({info['port_length'] * 1e3:.0f} mm) is longer than the box is deep. "
                                     "Use a smaller port, a deeper box or a slot port."))
            else:
                out.append(("error", "The port is too big for this box: its tube would take up all the air inside. "
                                     "Use a smaller port diameter or a bigger box."))
        if info.get("driver_fits") is False:
            out.append(("error", "The driver does not fit on the baffle. Choose wider proportions or a larger box."))
    return out


def _radiator_checks(c: Choice, drv: Driver, pred: dict) -> list:
    out = []
    pr = radiator(c)
    if pr is None:
        return [("error", "Choose a passive radiator (the library has none of that name).")]
    n = max(1, int(c.n_pr))
    m = pr_mass_for(c, pr)
    from ..lumped.reference import passive_radiator_box
    f_own = passive_radiator_box(drv, pr, c.volume, np.array([c.fb]), n_pr=n)["fb"]   # its tuning with no mass
    if m < 0:
        out.append(("error", f"The radiator alone already tunes this box to {f_own:.0f} Hz, below the {c.fb:.0f} Hz "
                             "asked for: use a lighter or stiffer radiator, a smaller box or a lower tuning."))
    elif pr.max_added_mass is not None and m > pr.max_added_mass:
        out.append(("warn", f"The tuning needs {m * 1e3:.0f} g of add-on mass per radiator, more than its maker allows "
                            f"({pr.max_added_mass * 1e3:.0f} g): use a bigger box, more radiators or a higher tuning."))
    else:
        out.append(("ok", f"Add {m * 1e3:.0f} g to each radiator for {c.fb:.0f} Hz."))
    area = n * pr.Sd / (max(1, int(c.n_woofers)) * drv.Sd)
    if area < 1.3:
        out.append(("warn", f"The radiators have {area:.1f}x the woofers' cone area: below ~1.5x they must move "
                            "much further than the cones. Use a bigger radiator or two."))
    x = pred.get("pr_x_mm")
    if pr.Xmax and x is not None:
        f = pred["f"]
        over = f[np.asarray(x) > pr.Xmax * 1e3]
        if len(over):
            out.append(("warn", f"At {c.power_w:.0f} W the radiator exceeds its Xmax ({pr.Xmax * 1e3:.0f} mm) around "
                                f"{over.min():.0f}-{over.max():.0f} Hz. Use a high-pass filter, less power or more "
                                "radiator area."))
        else:
            out.append(("ok", f"Radiator stays within Xmax at {c.power_w:.0f} W."))
    return out


# ------------------------------------------------------------------ baffle layout (multi-driver)
TWEETER_HORNS = {"none": "None (flush on the baffle)", "round": "Round waveguide, 90°",
                 "rect": "Rectangular waveguide, 90° × 50°"}


def tweeter_horn_preset(key: str, tw: Driver) -> dict | None:
    """A waveguide sized for this tweeter (record), or None."""
    from . import horn as hm
    if key == "round":
        return hm.starting_horn(tw.piston_radius, 90.0).to_record()
    if key == "rect":
        return hm.starting_rect_horn(tw.piston_radius, 90.0, 50.0).to_record()
    return None


def ensure_cd_horn(c: Choice, tw: Driver | None) -> None:
    """A compression driver can't sit flush on a baffle: give it the rectangular waveguide when it has none."""
    if tw is not None and tw.kind == "compression" and not c.tweeter_horn:
        c.tweeter_horn = tweeter_horn_preset("rect", tw)


def tweeter_horn_key(rec: dict | None, tw: Driver | None) -> str:
    """Which preset a record is ("custom" if it was edited)."""
    if not rec:
        return "none"
    if tw is not None:
        for k in ("round", "rect"):
            if tweeter_horn_preset(k, tw) == rec:
                return k
    return "custom"


def _front_room(r: float, horn: dict | None, cover: dict | None) -> float:
    """Radius a driver needs on the baffle: its frame, or what stands in front of it (a horn's block, largest half
    side, or a slotted horn's plate)."""
    if horn:
        from . import horn as hm
        h = hm.from_record(horn)
        r = max(r, max(h.outer) if hm.is_rect(h) else hm.outer_radius(h))
    if cover:
        from . import cover as cm
        r = max(r, cm.outer_radius(cm.from_record(cover)))
    return r


def _tweeter_room(c: Choice, tw: Driver) -> float:
    return _front_room(seal_radius(tw), c.tweeter_horn, getattr(c, "tweeter_cover", None))


def _woofer_room(c: Choice, drv: Driver) -> float:
    return _front_room(seal_radius(drv), getattr(c, "woofer_horn", None), getattr(c, "woofer_cover", None))


_GAIN_CACHE: dict = {}
GAIN_F = np.geomspace(300.0, 20000.0, 73)        # 1/12 octave: the gain turns sharply where the mouth takes over


def horn_gain(rec: dict, a: float, f) -> np.ndarray:
    """On-axis gain (complex ratio, with / without) of a waveguide on a flat exit of radius a, on an infinite
    baffle, from the axisymmetric solver (cached per horn; ~3 s the first time). A rectangular waveguide: the
    geometric mean of its two planes solved as round waveguides (approximate). 1 below 300 Hz (no effect there)."""
    import json
    from . import horn as hm
    key = (json.dumps(rec, sort_keys=True), round(a, 6))
    if key not in _GAIN_CACHE:
        from ..fem import axisym
        h = hm.from_record(rec)
        bare = axisym.sweep(axisym.horn_in_baffle(None, a=a), GAIN_F, angles_deg=(0.0,)).H[:, 0, 0]
        if hm.is_rect(h):
            w, hh = (float(v) for v in h.half_widths(h.length))
            planes = [hm.Horn(profile="os", throat_radius=h.throat_radius, mouth_radius=m, length=h.length,
                              rim=h.rim, shell=h.shell) for m in (w, hh)]
        else:
            planes = [h]
        g = [axisym.sweep(axisym.horn_in_baffle(ph, a=a), GAIN_F, angles_deg=(0.0,)).H[:, 0, 0] / bare
             for ph in planes]
        mag = np.exp(np.mean([np.log(np.abs(x)) for x in g], axis=0))
        ph = np.mean([np.unwrap(np.angle(x)) for x in g], axis=0)
        _GAIN_CACHE[key] = (np.log(GAIN_F), np.log(mag), ph)
    lf, lm, ph = _GAIN_CACHE[key]
    x = np.log(np.asarray(f, float))
    lo = x < lf[0]
    m = np.interp(x, lf, lm)
    p = np.interp(x, lf, ph)
    # fade to no effect below 300 Hz over an octave (the horn does nothing for a tweeter there)
    t = np.clip((x - (lf[0] - np.log(2))) / np.log(2), 0.0, 1.0)
    m = np.where(lo, m * t, m)
    p = np.where(lo, p * t, p)
    return np.exp(m + 1j * p)


def n_tweeters(c: Choice) -> int:
    return max(1, min(MAX_TWEETERS, int(getattr(c, "n_tweeters", 1) or 1)))


def face_of(c: Choice, key: str) -> str:
    """The panel a driver (or "P", the round port) sits on."""
    f = (getattr(c, "faces", None) or {}).get(key)
    if f in FACES:
        return f
    if key.startswith("R"):
        return c.pr_face if c.pr_face in FACES else "front"
    if key == "P":
        return "back" if c.port_face == "back" else "front"
    return "front"


def all_items(c: Choice, drv: Driver, tw: Driver | None = None, port_r: float | None = None):
    """[(key, hole radius, label)] of every driver (and the round port) on any face, in the default top-to-bottom
    order of the chosen arrangement."""
    nw = n_woofers(c)
    W = [(f"W{k + 1}", _woofer_room(c, drv), "Woofer" if nw == 1 else f"Woofer {k + 1}") for k in range(nw)]
    nt = n_tweeters(c)
    T = ([(f"T{k + 1}", _tweeter_room(c, tw), "Tweeter" if nt == 1 else f"Tweeter {k + 1}") for k in range(nt)]
         if (tw is not None and is_two_way(c)) else [])
    if c.arrangement == "mtm" and len(T) == 1 and nw == 2:
        items = [W[0], T[0], W[1]]
    else:
        items = T + W
    pr = radiator(c)
    if pr is not None:
        n = max(1, min(MAX_RADIATORS, int(c.n_pr)))
        items += [(f"R{k + 1}", seal_radius(pr), "Radiator" if n == 1 else f"Radiator {k + 1}") for k in range(n)]
    if port_r and c.kind == "ported" and c.port_shape == "round":
        items.append(("P", port_r, "Port"))
    return items


def layout_items(c: Choice, drv: Driver, tw: Driver | None = None, port_r: float | None = None, face="front"):
    """The items on one panel (default the front baffle, the one the layout editor shows)."""
    return [it for it in all_items(c, drv, tw, port_r) if face_of(c, it[0]) == face]


def _face_frame(face, w, h, d, t):
    """(U, V) outer size of a panel, the 3D center of a hole at (u, v) on it and its outward axis. Front / back: u = x,
    v = y (the back seen from the front); sides: u = z (front at u = D), v = y; top / bottom: u = x, v = z."""
    W, H, D = w + 2 * t, h + 2 * t, d + 2 * t
    return {"front": (W, H, lambda u, v: [u, v, D - t / 2], [0.0, 0.0, 1.0]),
            "back": (W, H, lambda u, v: [u, v, t / 2], [0.0, 0.0, -1.0]),
            "left": (D, H, lambda u, v: [t / 2, v, u], [-1.0, 0.0, 0.0]),
            "right": (D, H, lambda u, v: [W - t / 2, v, u], [1.0, 0.0, 0.0]),
            "top": (W, D, lambda u, v: [u, H - t / 2, v], [0.0, 1.0, 0.0]),
            "bottom": (W, D, lambda u, v: [u, t / 2, v], [0.0, -1.0, 0.0])}[face]


def layout_rows(items) -> list:
    """Rows of holes, top to bottom. One centered column, except three or more woofers without a tweeter (a
    subwoofer), which sit two abreast so a big multi-woofer box stays a sensible shape."""
    woofers = [it for it in items if it[0].startswith("W")]
    rads = [it for it in items if it[0].startswith("R")]
    tweet = any(it[0].startswith("T") for it in items)
    if len(woofers) + len(rads) >= 3 and not tweet and rads:
        both = woofers + rads                    # a subwoofer with radiators: two abreast, woofers first
        return [both[i:i + 2] for i in range(0, len(both), 2)] + [[it] for it in items
                                                                    if it[0][0] not in "WR"]
    if len(woofers) >= 3 and not tweet:
        rows = [woofers[i:i + 2] for i in range(0, len(woofers), 2)]
        return rows + [[it] for it in items if not it[0].startswith("W")]
    return [[it] for it in items]


def _row_h(row):
    return max(2 * r for _, r, _ in row)


def _row_w(row):
    return sum(2 * r for _, r, _ in row) + GAP * (len(row) - 1)


def stack_height(items) -> float:
    rows = layout_rows(items)
    return sum(_row_h(rw) for rw in rows) + GAP * max(len(rows) - 1, 0)


def stack_width(items) -> float:
    return max((_row_w(rw) for rw in layout_rows(items)), default=0.0)


def default_positions(items, W: float, H: float, t: float, bottom_reserved: float = 0.0) -> dict:
    """Rows top to bottom, spread evenly over the free baffle height; the holes of a row spread evenly across the
    width (outer coordinates). A single column is centered."""
    free_lo, free_hi = t + bottom_reserved + EDGE, H - t - EDGE
    rows = layout_rows(items)
    n = len(rows)
    diam = sum(_row_h(rw) for rw in rows)
    room = free_hi - free_lo - diam
    gap = max(GAP, room / (n + 1)) if n > 1 else 0.0          # between rows
    margin = max(0.0, (room - gap * (n - 1)) / 2)             # equal room above the first and below the last
    y = free_hi - margin
    pos = {}
    for rw in rows:
        h = _row_h(rw)
        yc = y - h / 2
        if len(rw) == 1:
            pos[rw[0][0]] = [W / 2, yc]
        else:
            inner_lo, inner_hi = t + EDGE, W - t - EDGE
            spare = max(0.0, inner_hi - inner_lo - _row_w(rw))
            g = GAP + spare / (len(rw) + 1)
            x = inner_lo + spare / (len(rw) + 1)
            for key, r, _ in rw:
                pos[key] = [x + r, yc]
                x += 2 * r + g
        y -= h + gap
    return pos


def layout_problems(items, pos, W, H, t, bottom_reserved=0.0) -> list:
    """Plain-language problems: holes outside the baffle, too close to the walls, or overlapping each other."""
    out = []
    for key, r, label in items:
        x, y = pos[key]
        if x - r < t + EDGE - 1e-6 or x + r > W - t - EDGE + 1e-6:
            out.append(f"{label} is too close to a side: keep at least {EDGE * 1000:.0f} mm of wood inside the walls.")
        if y - r < t + bottom_reserved + EDGE - 1e-6 or y + r > H - t - EDGE + 1e-6:
            out.append(f"{label} is too close to the top or bottom (or the slot port).")
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            (ka, ra, la), (kb, rb, lb) = items[i], items[j]
            d = float(np.hypot(pos[ka][0] - pos[kb][0], pos[ka][1] - pos[kb][1]))
            if d < ra + rb + GAP - 1e-6:
                out.append(f"{la} and {lb} overlap or are closer than {GAP * 1000:.0f} mm.")
    return out


def build(c: Choice, drv: Driver, tw: Driver | None = None) -> tuple[dict, list, dict]:
    """(wizard params, [driver instance dicts], info) for a choice; dimensions solved exactly.
    tw: the tweeter (2-way sealed/ported only)."""
    t = c.wall
    pf_range = None
    ratios = (np.array(c.proportions, float) if isinstance(c.proportions, (list, tuple))
              else np.array(PROPORTIONS.get(c.proportions, (0.618, 1.0, 0.618)), float))
    sr = _tweeter_room(c, tw) if (hf_only(c) and tw is not None) else seal_radius(drv)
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
    elif c.kind == "paraflex":
        p, pf_range = _build_paraflex(c, drv)
    elif c.kind == "bandpass4":
        total = c.rear_volume + c.front_volume
        s = (total * 1.08 / ratios.prod()) ** (1 / 3)
        w, h, d = ratios * s
        w, h = max(w, 2 * sr + 0.04), max(h, 2 * sr + 0.04)
        p = {"type": "bandpass4", "inner": [w, h, d], "wall": t,
             "bandpass": {"rear_fraction": 0.4, "panel": t,
                          "port": {"shape": "round", "radius": c.port_diameter / 2, "length": None, "fb": c.fb,
                                   "x": t + w / 2, "y": t + h - c.port_diameter / 2 - 0.03}}}
        w_min = 2 * sr + 0.04
        h_min = 2 * sr + c.port_diameter + 0.08      # driver on the partition with the port above it

        def size_depth():
            nonlocal d
            w, h = p["inner"][0], p["inner"][1]
            for _ in range(10):  # rear volume exact, front net volume via depth
                dr = c.rear_volume / (w * h)
                info = wizard.describe(p)
                d *= (c.front_volume / max(info["front_volume"], 1e-6)) ** 0.5 if info["front_volume"] > 0 else 1.2
                d = max(d, dr + t + 0.05)
                p["inner"][2] = d
                p["bandpass"]["rear_fraction"] = dr / d
            # driver on the partition, below the port so they don't collide
            p["bandpass"]["port"]["y"] = t + h - max(c.port_diameter / 2 + 0.02, h * 0.18)
        size_depth()
        for _ in range(30):   # the port must fit inside the front chamber: a smaller face makes the box deeper
            if wizard.describe(p).get("port_fits", True):
                break
            w, h = p["inner"][0], p["inner"][1]
            if w <= w_min * 1.01 and h <= h_min * 1.01:
                break
            p["inner"][0], p["inner"][1] = max(w_min, w * 0.95), max(h_min, h * 0.95)
            p["bandpass"]["port"]["x"] = t + p["inner"][0] / 2
            size_depth()
    else:
        s = (c.volume * 1.05 / ratios.prod()) ** (1 / 3)
        w, h, d = ratios * s
        w = max(w, 2 * sr + 0.03)
        p = {"type": "sealed" if c.kind == "passive" else c.kind, "inner": [w, h, d], "wall": t}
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
            # a port bigger than the box leaves no net air: grow the box and try again
            k = (c.volume / net) ** (1 / 3) if net > 0 else 1.26
            p["inner"] = [p["inner"][0] * k, p["inner"][1] * k, p["inner"][2] * k]
            p["inner"][0] = max(p["inner"][0], 2 * sr + 0.03)
    if c.kind in ("tl", "paraflex") and c.cavities:
        from . import cavity
        p["cavities"] = cavity.auto(p, c.cavities)
    if supports_multi(c.kind):
        return _finish_multi(c, drv, tw, p)
    m = wizard.mounts(p)[0]
    info = dict(wizard.describe(p))
    info["driver_fits"] = bool(m["max_radius"] >= sr - 1e-4)
    if pf_range:
        info["pf_range"] = pf_range                 # the tunings a box of the user's size can reach
    inst = {"label": "Woofer" if drv.kind != "compression" else "Driver", "driver_id": drv.id,
            "center": [float(v) for v in m["center"]], "axis": [float(v) for v in m["axis"]]}
    p["inner"] = [float(v) for v in p["inner"]]
    info["layout_problems"] = []
    return p, [inst], {k: (float(v) if isinstance(v, (np.floating, float)) else v) for k, v in info.items()}


def _driver_depth(d: Driver) -> float:
    """How far the driver reaches into the box (m): its datasheet mounting depth, else about half its frame."""
    md = getattr(d, "mounting_depth", None)
    if md:
        return float(md)
    return (0.4 if d.kind == "passive" else 1.0) * seal_radius(d)   # a radiator has no magnet: just its surround


def _finish_multi(c: Choice, drv: Driver, tw: Driver | None, p: dict):
    """Sealed/ported/passive: make every panel big enough for the drivers on it and the box deep enough between
    opposite panels for their magnets (the net volume kept where it can be: a box that has to be bigger to hold the
    drivers is bigger), then place every driver and the round port from the custom layout or the arrangement."""
    t = c.wall
    port = p.get("port")
    port_r = (port["radius"] + wizard.PORT_TUBE_WALL) if port and port.get("shape", "round") == "round" else None
    if port and port.get("shape") == "round":
        port["face"] = "back" if face_of(c, "P") == "back" else "front"
    two = tw is not None and is_two_way(c)
    items = all_items(c, drv, tw if two else None, port_r)
    prd = radiator(c)
    who = lambda k: tw if k.startswith("T") else (prd if k.startswith("R") else (None if k == "P" else drv))  # noqa: E731
    by_face = {}
    for it in items:
        by_face.setdefault(face_of(c, it[0]), []).append(it)
    slot_res = (port["slot_height"] + t) if port and port.get("shape") == "slot" else 0.0
    mins = [2 * (_tweeter_room(c, tw) if hf_only(c) and tw is not None else seal_radius(drv)) + 0.03, 0.0, 0.0]
    for face, its in by_face.items():
        iu, iv = FACE_AXES[face]
        mins[iu] = max(mins[iu], stack_width(its) + 2 * EDGE)
        mins[iv] = max(mins[iv], stack_height(its) + 2 * EDGE + (slot_res if face == "front" else 0.0))
    for pair, ix in ((("front", "back"), 2), (("left", "right"), 0), (("top", "bottom"), 1)):
        dep = sum(max((_driver_depth(who(k)) for k, _r, _l in by_face.get(f, []) if who(k) is not None), default=0.0)
                  for f in pair)
        if dep > 0:
            mins[ix] = max(mins[ix], dep + 0.015)
    if slot_res:
        mins[1] = max(mins[1], slot_res + 0.05)
    for _ in range(60):   # big enough for the drivers, volume kept in depth (then width / height), port fits
        w, h, d = p["inner"]
        changed = False
        for i in range(3):
            if p["inner"][i] < mins[i] - 1e-9:
                p["inner"][i], changed = mins[i], True
        w, h, d = p["inner"]
        info0 = wizard.describe(p)
        if port_r and not c.fixed_dims and info0.get("port_length", 0) + port_r + 0.03 > d:
            if w > mins[0] * 1.02:
                p["inner"][0] = max(mins[0], w * 0.94)   # trade width for depth so the port tube fits
                changed = True
            elif h > mins[1] * 1.02:
                p["inner"][1] = max(mins[1], h * 0.94)   # ... then height
                changed = True
        net = wizard.describe(p)["net_volume"]
        if net <= 0:
            p["inner"][2] *= 2.0     # the port tube fills the box: deepen it and try again
            changed = True
        elif abs(net / c.volume - 1) > 0.002:
            k = c.volume / net
            nd = max(p["inner"][2] * k, mins[2])
            if abs(nd - p["inner"][2]) > 1e-5:
                p["inner"][2], changed = nd, True
            elif k < 1:              # depth at its minimum: give the extra back from width and height
                for i in (0, 1):
                    ni = max(p["inner"][i] * k ** 0.5, mins[i])
                    if abs(ni - p["inner"][i]) > 1e-5:
                        p["inner"][i], changed = ni, True
        if not changed:
            break
    w, h, d = p["inner"]
    pos_all, probs = {}, []
    for face, its in by_face.items():
        U, V, _to3d, _ax = _face_frame(face, w, h, d, t)
        br = slot_res if face == "front" else 0.0
        if face == "back" and [k for k, _r, _l in its] == ["P"]:     # a rear port alone: high on the back
            pos = {"P": [U / 2, V - t - EDGE - port_r - 0.02]}
        else:
            pos = default_positions(its, U, V, t, br)
        if face in ("front", "back"):
            for key, xy in (c.layout or {}).items():
                if key in pos:
                    pos[key] = [float(xy[0]), float(xy[1])]
        pr_ = layout_problems(its, pos, U, V, t, br)
        if face != "front":
            pr_ = [f"{FACE_NAMES[face]} panel: {m}" for m in pr_]
        probs += pr_
        pos_all.update({k: (face, v) for k, v in pos.items()})
    if slot_res and by_face.get("bottom"):
        probs.append("The slot port runs along the bottom inside the box: drivers on the bottom panel would sit in "
                     "it. Move them to another panel or use a round port.")
    insts = []
    pr_mass = max(pr_mass_for(c, prd), 0.0) if prd is not None else 0.0
    for key, r, label in items:
        if key == "P":
            continue
        face, (u, v) = pos_all[key]
        _U, _V, to3d, ax = _face_frame(face, w, h, d, t)
        did = who(key).id
        insts.append({"label": label, "driver_id": did, "center": [float(x) for x in to3d(u, v)], "axis": list(ax)})
        if key.startswith("T"):
            for k_, v_ in (("horn", c.tweeter_horn), ("cover", c.tweeter_cover), ("device", c.tweeter_plug)):
                if v_:
                    insts[-1][k_] = dict(v_)
        if key.startswith("W"):
            for k_, v_ in (("horn", c.woofer_horn), ("device", c.woofer_plug), ("cover", c.woofer_cover)):
                if v_:
                    insts[-1][k_] = dict(v_)
        if key.startswith("R"):
            insts[-1]["added_mass"] = float(pr_mass)
    if port_r:
        port["x"], port["y"] = (float(v) for v in pos_all["P"][1])
    info = dict(wizard.describe(p))
    front = by_face.get("front", [])
    info["driver_fits"] = all(p["inner"][i] >= mins[i] - 1e-6 for i in range(3))
    info["min_inner"] = [float(m) for m in mins]
    info["layout_problems"] = probs
    info["layout"] = {k: [float(fv[1][0]), float(fv[1][1])] for k, fv in pos_all.items() if fv[0] == "front"}
    info["layout_items"] = [(k, float(r), lab) for k, r, lab in front]
    p["inner"] = [float(v) for v in p["inner"]]
    return p, insts, {k: (float(v) if isinstance(v, (np.floating, float)) else v) for k, v in info.items()}


# ------------------------------------------------------------------ para-flex sizing
def _pf_params(w, h, d, af, hj, htr, N, c: Choice, gap=None):
    t = c.wall
    p = {"type": "paraflex", "inner": [float(w), float(h), float(d)], "wall": t,
         "paraflex": {"front_depth": float(af), "panel": t, "folds": int(N), "junction_height": float(hj),
                      "htr_length": float(htr), "fold": c.pf_fold, "orientation": c.pf_orientation}}
    if gap is not None:
        p["paraflex"]["gap"] = float(gap)
    return p


def _pf_solve(c: Choice, drv: Driver, N: int, wf: float = 0.9):
    """Exact para-flex box for one fold count: hits the short-line length by the driver panel
    height and the long-line length by the depth (horizontal) or height (vertical)."""
    from ..lumped.reference import port_end_correction
    t = c.wall
    sr = seal_radius(drv)
    S = c.line_area_ratio * drv.Sd
    af = 2 * sr + 0.03  # the front column holds the driver
    w = max(2 * sr + 0.03, wf * np.sqrt(S))
    hj = S / w  # junction/mouth channel and line channels carry the line area
    ec = port_end_correction(np.sqrt(S / np.pi))
    Lt_l, Lt_h = C0 / (4 * c.fb) - ec, C0 / (4 * c.f_htr) - ec
    htr = max(Lt_h - hj / 2 - af / 2 - t, 0.05)
    if c.pf_fold == "vertical":
        cw = S / w
        d = af + t + N * cw + (N - 1) * t + t
        hx = max(cw, hj)
        h_min = hj + htr + t + hx + 0.04
        h = max(h_min, Lt_l / (N + 1))
        for _ in range(14):
            p = _pf_params(w, h, d, af, hj, htr, N, c)
            info = wizard.describe(p)
            htr = max(htr + (Lt_h - info["htr_length"]), 0.05)
            h_min = hj + htr + t + hx + 0.04
            h = max(h_min, h + (Lt_l - info["ltr_length"]) / (N + 1))
    else:
        hc = S / w
        # above the driver panel: the partition must still close the short line off from the long one (its top
        # edge = the bottom of the top rear channel, hc below the ceiling) and the motor needs room
        above = max(hc + 0.05, _driver_depth(drv) + 0.03, 0.07)
        h = max(hj + N * (hc + t), hj + htr + t + above)
        d = max(af + t + 0.1, Lt_l / (N + 1))
        for _ in range(14):
            p = _pf_params(w, h, d, af, hj, htr, N, c)
            info = wizard.describe(p)
            htr = max(htr + (Lt_h - info["htr_length"]), 0.05)
            hc = (h - hj - N * t) / N
            above = max(hc + 0.05, _driver_depth(drv) + 0.03, 0.07)
            h = max(hj + N * (S / w + t), hj + htr + t + above)
            d = max(af + t + 0.1, d + (Lt_l - info["ltr_length"]) / (N + 1))
    p = _pf_params(w, h, d, af, hj, htr, N, c)
    return p, wizard.describe(p)


def pf_fixed_size(c: Choice) -> list | None:
    """The inside [w, h, d] the user set for a para-flex (None: the tunings size the box)."""
    if c.fixed_dims and isinstance(c.proportions, (list, tuple)) and len(c.proportions) == 3:
        return [float(x) for x in c.proportions]
    return None


def _pf_htr_max(c: Choice, w, h, d, af, hj, N, hi, gap=None):
    """The longest driver-panel drop (short line) up to `hi` that the box still holds (None: not even the shortest)."""
    lo = 0.05
    if wizard._pf_geom(_pf_params(w, h, d, af, hj, hi, N, c, gap))["ok"]:
        return hi
    if not wizard._pf_geom(_pf_params(w, h, d, af, hj, lo, N, c, gap))["ok"]:
        return None
    for _ in range(24):
        mid = (lo + hi) / 2
        if wizard._pf_geom(_pf_params(w, h, d, af, hj, mid, N, c, gap))["ok"]:
            lo = mid
        else:
            hi = mid
    return lo


def _pf_fit(c: Choice, drv: Driver, w: float, h: float, d: float, N: int, af: float | None = None,
            gap: float | None = None):
    """A para-flex inside a box of this inside size and fold count, front-column depth `af` (None: just wide
    enough for the driver) and, for vertical folds, turn gap `gap` (None: the default): the line area sets the
    junction / mouth, the driver panel height is moved to hit the high tuning as nearly as the box allows; the long
    line takes what the box, folds, column and gaps give it. (params, describe(), geometry ok)."""
    from ..lumped.reference import port_end_correction
    t = c.wall
    sr = seal_radius(drv)
    S = c.line_area_ratio * drv.Sd
    af_min = 2 * sr + 0.03
    af = af_min if af is None else max(float(af), af_min)
    if d < af_min + t + 0.07 or w < 2 * sr + 0.01 or h < 0.15:
        raise ValueError("too small for the driver")
    hj = float(np.clip(S / w, 0.03, 0.4 * h))
    ec = port_end_correction(np.sqrt(w * hj / np.pi))
    Lt_h = C0 / (4 * c.f_htr) - ec
    htr = max(Lt_h - hj / 2 - af / 2 - t + 0.01, 0.05)
    for _ in range(3):
        info = wizard.describe(_pf_params(w, h, d, af, hj, htr, N, c, gap))
        htr = max(htr + (Lt_h - info["htr_length"]), 0.05)
    fit = _pf_htr_max(c, w, h, d, af, hj, N, htr, gap)
    ok = fit is not None
    p = _pf_params(w, h, d, af, hj, fit if ok else htr, N, c, gap)
    return p, wizard.describe(p), ok


def _pf_fixed(c: Choice, drv: Driver, size, cands):
    """A para-flex in the box the user sized. For each fold count one inside measure shortens the long line
    smoothly: the front column's depth (horizontal folds: shorter folds) or the turn gaps at the dividers' ends
    (vertical folds: shorter runs). So the long line takes any length between that count's two ends; the fewest
    folds that reach the low tuning are used, with the measure that hits it.
    (params, reachable ranges {"fb": (lo, hi), "f_htr": (lo, hi)})."""
    w, h, d = size
    t = c.wall
    vert = c.pf_fold == "vertical"

    def fit(N, x):
        return _pf_fit(c, drv, w, h, d, N, gap=x) if vert else _pf_fit(c, drv, w, h, d, N, af=x)

    rows = []                                    # (N, x0, x1, fb at x0, fb at x1)
    for N in cands:
        try:
            p0, i0, ok0 = _pf_fit(c, drv, w, h, d, N)
        except ValueError:
            continue
        if not ok0:
            continue
        pf = p0["paraflex"]
        a0, hj = pf["front_depth"], pf["junction_height"]
        if vert:
            G = wizard._pf_geom(p0)
            x0 = min(G["lw"], 0.3 * h)
            lo, hi = x0, 0.4 * h                 # the dividers keep at least a fifth of the height

            def ok(x):
                return wizard._pf_geom(_pf_params(w, h, d, a0, hj, 0.05, N, c, x))["ok"]
        else:
            x0, lo, hi = a0, a0, d - t

            def ok(x):
                return wizard._pf_geom(_pf_params(w, h, d, x, hj, 0.05, N, c))["ok"]
        if ok(hi):
            lo = hi
        for _ in range(22):                      # the furthest the measure goes with a working long line
            if hi - lo < 1e-4:
                break
            mid = (lo + hi) / 2
            if ok(mid):
                lo = mid
            else:
                hi = mid
        x1 = max(lo, x0)
        rows.append((N, x0, x1, fit(N, x0)[1]["fb"], fit(N, x1)[1]["fb"]))
    if not rows:
        raise ValueError("this box is too small for a para-flex with this driver: make it larger")
    fb_rng = (min(min(r[3], r[4]) for r in rows), max(max(r[3], r[4]) for r in rows))
    target = float(np.clip(c.fb, *fb_rng))
    inside = [r for r in rows if min(r[3], r[4]) <= target * 1.0005 and target <= max(r[3], r[4]) * 1.0005]
    if inside:
        N, x0, x1, f0, f1 = inside[0]
    else:
        N, x0, x1, f0, f1 = min(rows, key=lambda r: min(abs(np.log(target / r[3])), abs(np.log(target / r[4]))))
    lo, hi = (x0, x1) if f0 <= f1 else (x1, x0)  # lo: the measure that gives the lower tuning
    flo, fhi = min(f0, f1), max(f0, f1)
    if target <= flo:
        x = lo
    elif target >= fhi:
        x = hi
    else:
        for _ in range(26):
            mid = (lo + hi) / 2
            if fit(N, mid)[1]["fb"] < target:
                lo = mid
            else:
                hi = mid
        x = (lo + hi) / 2
    p, _info, _ok = fit(N, x)
    pf = p["paraflex"]
    g = pf.get("gap")
    hmax = _pf_htr_max(c, w, h, d, pf["front_depth"], pf["junction_height"], N, h, g)
    fq = [wizard.describe(_pf_params(w, h, d, pf["front_depth"], pf["junction_height"], y, N, c, g))["f_quarter"]
          for y in (hmax or pf["htr_length"], 0.05)]
    return p, {"fb": tuple(float(v) for v in fb_rng), "f_htr": (float(min(fq)), float(max(fq)))}


def _pf_scaled(c: Choice, drv: Driver, size, free, cands):
    """Some sides held, the sides in `free` scale together (one factor, their ratio kept): the factor nearest 1 that
    brings both tunings where they are asked for. (params, the tunings reachable over the factors tried)."""
    idx = {"w": 0, "h": 1, "d": 2}

    def at(k):
        sz = list(size)
        for f in free:
            sz[idx[f]] *= k
        try:
            p, rng = _pf_fixed(c, drv, sz, cands)
        except ValueError:
            return None
        i = wizard.describe(p)
        err = 12 * abs(np.log(i["fb"] / c.fb)) + 2 * abs(np.log(i["f_quarter"] / c.f_htr))
        return err + 0.4 * abs(np.log(k)), p, rng

    ks = np.unique(np.concatenate([np.geomspace(0.35, 1.0, 16), np.geomspace(1.0, 3.0, 14)]))
    res = [(k, at(k)) for k in ks]
    ok = [(k, r) for k, r in res if r is not None]
    if not ok:
        raise ValueError("this box is too small for a para-flex with this driver: make it larger")
    j = min(range(len(ok)), key=lambda n: ok[n][1][0])
    best = ok[j][1]
    a, b = ok[max(j - 1, 0)][0], ok[min(j + 1, len(ok) - 1)][0]
    g = (np.sqrt(5) - 1) / 2
    for _ in range(14):                          # golden section between the neighbours of the best factor
        if b - a < 1e-3:
            break
        x1, x2 = b - g * (b - a), a + g * (b - a)
        r1, r2 = at(x1), at(x2)
        s1 = r1[0] if r1 else np.inf
        s2 = r2[0] if r2 else np.inf
        for r in (r1, r2):
            if r is not None and r[0] < best[0]:
                best = r
        if s1 <= s2:
            b = x2
        else:
            a = x1
    rngs = [r[2] for _k, r in ok]
    lim = {"fb": (12.0, 200.0), "f_htr": (30.0, 600.0)}        # the sliders' own ends
    return best[1], {key: (max(min(x[key][0] for x in rngs), lim[key][0]),
                           min(max(x[key][1] for x in rngs), lim[key][1])) for key in ("fb", "f_htr")}


def _build_paraflex(c: Choice, drv: Driver):
    """Search fold count (or use the user's) and cabinet width for a well-proportioned box
    that hits both tunings, then return (exact params, None). With a size set by the user (pf_fixed_size) the box
    stays that size and the inside is fitted to it (_pf_fixed): (params, the tuning ranges that box reaches)."""
    if c.folds is not None:
        cands = [max(1, c.folds if c.folds % 2 == 1 else c.folds + 1)]
    else:
        cands = [1, 3, 5, 7]
    size = pf_fixed_size(c)
    if size is not None:
        free = [k for k in ("w", "h", "d") if k in (c.pf_free_dims or [])]
        if free:
            return _pf_scaled(c, drv, size, free, cands)
        return _pf_fixed(c, drv, size, cands)
    best, best_score = None, None
    hd = 1.2 if c.pf_fold == "vertical" else 1.1  # preferred height / depth
    for N in cands:
        for wf in (1.0, 1.3, 1.6, 2.0):
            try:
                p, info = _pf_solve(c, drv, N, wf)
                G = wizard._pf_geom(p)
            except Exception:  # noqa: BLE001
                continue
            w, h, d = p["inner"]
            score = (abs(np.log((h / d) / hd)) + 0.5 * abs(np.log((w / h) / 0.55))
                     + 12 * abs(np.log(info["fb"] / c.fb)) + 2 * abs(np.log(info["f_quarter"] / c.f_htr))
                     + (0 if G["ok"] else 100))
            if best_score is None or score < best_score:
                best, best_score = p, score
    if best is None:
        raise ValueError("could not size a para-flex for these tunings")
    return best, None


def choice_to_dict(c: Choice) -> dict:
    d = {k: v for k, v in c.__dict__.items() if k != "checks"}
    return d


def choice_from_dict(d: dict) -> Choice:
    fields = Choice.__dataclass_fields__
    return Choice(**{k: v for k, v in (d or {}).items() if k in fields})


def choice_from_design(params: dict, driver_ids: list, lib) -> Choice:
    """Wizard choices that reproduce an existing wizard-geometry design as closely as the wizard can (for designs
    that were not made with the wizard, or before it stored its choices): the recommended alignment for the
    driver, then the design's own measured values (volume, tuning, port, lines, wall) on top."""
    kind = params.get("type", "ported")
    drivers = [lib.get(i) for i in driver_ids]
    rads = [d for d in drivers if d.kind == "passive"]
    woofers = [d for d in drivers if d.kind not in ("tweeter", "passive")] or drivers
    tweeters = [d for d in drivers if d.kind == "tweeter"]
    drv = woofers[0]
    if rads and kind == "sealed":
        kind = "passive"
    c = recommended(kind, drv)
    if rads:
        c.pr_id, c.n_pr = rads[0].id, len(rads)
    info = wizard.describe(params)
    c.wall = float(params.get("wall", c.wall))
    c.n_woofers = max(1, len(woofers))
    if tweeters and supports_multi(kind):
        c.tweeter_id = tweeters[0].id
        c.n_tweeters = min(MAX_TWEETERS, len(tweeters))
    if info.get("net_volume"):
        c.volume = float(info["net_volume"])
    port = params.get("port") or (params.get("bandpass") or {}).get("port") or {}
    if info.get("fb") and kind in ("ported", "bandpass4", "paraflex"):
        c.fb = float(info["fb"])
    if port.get("shape") == "slot":
        c.port_shape, c.slot_height = "slot", float(port.get("slot_height", c.slot_height))
    elif port.get("radius"):
        c.port_shape, c.port_diameter = "round", 2.0 * float(port["radius"])
    if kind == "tl":
        c.line_length = float(info.get("line_length", c.line_length))
        if info.get("line_area"):
            c.line_area_ratio = float(info["line_area"]) / drv.Sd
        c.folds = int(params.get("tl", {}).get("folds", 0)) or None
    if kind == "bandpass4":
        c.front_volume = float(info.get("front_volume", c.front_volume))
        c.rear_volume = float(info.get("rear_volume", c.rear_volume))
    if kind == "paraflex":
        pf = params.get("paraflex", {})
        c.f_htr = float(info.get("f_quarter", c.f_htr))
        c.line_length = float(info.get("ltr_length", c.line_length))
        if info.get("ltr_area"):
            c.line_area_ratio = float(info["ltr_area"]) / drv.Sd
        c.pf_fold = pf.get("fold", c.pf_fold)
        c.pf_orientation = pf.get("orientation", c.pf_orientation)
        c.folds = int(pf.get("folds", 3))
    return c
