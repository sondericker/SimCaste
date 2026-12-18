"""Graph catalog. Each graph is a builder: Dataset -> plain plot data.

Builders return one of:
  XY(curves, ...)          line plots (frequency log-x, or linear x for time / Nyquist)
  Map(x, y, z, ...)        heat maps (polar maps, line pressure maps, CSD image)
  Polar(angles, curves)    circular polar plots at selected frequencies
  Waterfall(...)           cumulative spectral decay, 2.5-D stacked slices
  Dashboard(cards, ...)    key metrics
The GraphPanel draws them and applies the shared tools uniformly.
Overlay datasets (other runs) are asked for their `main` curves only.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from speakersim.post.response import spl as spl_db

from .. import theme


@dataclass
class Curve:
    name: str
    x: np.ndarray
    y: np.ndarray
    color: object = 0  # series index or colour string
    width: float = 2.0
    style: str | None = None
    db: bool = False  # level in dB: eligible for smoothing / normalisation / difference
    main: bool = True  # drawn for overlay runs too
    fill: bool = False
    right: bool = False  # secondary y axis


@dataclass
class XY:
    curves: list
    ylabel: str
    yunit: str | None = None
    xlog: bool = True
    xlabel: str = "Frequency (Hz)"
    hlines: list = field(default_factory=list)  # (y, label, colour[, curve name: drawn only while it shows])
    vlines: list = field(default_factory=list)  # (x, label, colour)
    yrange: tuple | None = None
    ylabel_right: str | None = None
    yrange_right: tuple | None = None
    shade: list = field(default_factory=list)  # (x0, x1, label, colour)
    equal_aspect: bool = False
    note: str = ""


@dataclass
class Map:
    x: np.ndarray  # frequencies (log) or linear
    y: np.ndarray
    z: np.ndarray  # (ny, nx)
    ylabel: str
    zlabel: str
    levels: tuple = (-30, 0)
    cmap: str = "brand"
    contours: tuple = ()
    xlog: bool = True
    note: str = ""


@dataclass
class Polar:
    angles_deg: np.ndarray
    curves: list  # Curve with x = angles, y = dB
    rng: float = 40.0
    note: str = ""


@dataclass
class Waterfall:
    f: np.ndarray
    t_ms: np.ndarray
    z: np.ndarray  # (slices, nf) dB re peak
    floor: float = -40.0


@dataclass
class Dashboard:
    cards: list  # (title, value, unit, detail)
    note: str = ""


@dataclass
class Surface3D:
    """A level landscape in 3D: x = frequency (log), y = a second axis (time, angle, position), height and color =
    level. style "waterfall" draws each y slice as a ridge line (cumulative spectral decay)."""
    x: np.ndarray            # frequencies (Hz)
    y: np.ndarray
    z: np.ndarray            # (ny, nx), in zlabel units (dB)
    ylabel: str
    zlabel: str
    span: float = 40.0       # default dB range shown below the maximum
    style: str = "surface"   # "surface" | "waterfall"
    contours: tuple = ()     # iso-level lines (absolute, in z units)
    note: str = ""


@dataclass
class Field3D:
    note: str = "Sound pressure on a section plane through the air (drag to orbit, scroll to zoom)"


@dataclass
class Movie3D:
    note: str = "The transient solver's pulse moving through the air: watch it leave the cone, wrap round the " \
                "cabinet and ring inside the box"


@dataclass
class Modes3D:
    note: str = "The box's own resonances: pick one to see where its pressure is high (pink) or low (blue)"


@dataclass
class Balloon:
    note: str = "Far-field directivity balloon (radius and color = level re maximum)"


@dataclass
class GraphDef:
    id: str
    title: str
    category: str
    build: object  # (Dataset, GraphOptions) -> XY | Map | ...
    kind: str = "xy"
    blurb: str = ""
    needs: str = ""  # "sphere", "port", "line", "point", "cone" -> greyed out when absent
    freq_param: bool = False  # uses the panel's selected frequency (polar plots, line profiles)
    roles: tuple = ()  # speaker roles (project/role.py) it is offered for; () = every role


def _f(ds):
    return ds.A["freqs"]


from speakersim.constants import C0 as C_AIR  # noqa: E402  (the solver's speed of sound: the flight time)


def _dist(o) -> float:
    """The distance absolute levels are shown at (m). The run's on-axis and polar responses are far-field results
    (evaluated several metres out, outside the 3D model) scaled to 1 m by 1/r, so any distance is the same far-field
    curve shifted by -20 log10(d): there is no near-field data to show instead."""
    return float(getattr(o, "ref_distance", 1.0) or 1.0)


def _dist_db(o) -> float:
    return -20 * np.log10(_dist(o))


def _dist_note(o) -> str:
    return f"{_dist(o):g} m (far field, scaled)"


def _shift_s(o) -> float:
    """Seconds of delay to take out of the stored phase (referenced to 1 m: it holds 1 m of flight time).
    'tof': all of it (phase at the reference point on the baffle); 'raw': the flight time to the shown distance."""
    if getattr(o, "phase_ref", "tof") == "tof":
        return 1.0 / C_AIR
    return -(_dist(o) - 1.0) / C_AIR


def _phase_note(o) -> str:
    if getattr(o, "phase_ref", "tof") == "tof":
        return "flight time removed (re the baffle)"
    return f"raw, with {_dist(o) / C_AIR * 1e3:.2f} ms flight time to {_dist(o):g} m"


def _drv(ds):
    return ds.A["drivers"]


# ============================================================ frequency
def g_spl(ds, o):
    F = ds.A["frequency"]
    k_db = _dist_db(o)
    cs = [Curve("Total", _f(ds), F["spl"] + k_db, 0, 2.6, db=True, fill=True)]
    if o.show_contributions and len(F["contributions"]) > 1:
        for i, (k, v) in enumerate(F["contributions"].items()):
            cs.append(Curve(k, _f(ds), v + k_db, i + 2, 1.4, db=True, main=False))
    for i, (k, pt) in enumerate(ds.A["ports"].items()):   # (no data above the 3D FEM range: the line just stops)
        cs.append(Curve(f"{k} (monopole est.)", _f(ds), pt["spl_monopole"] + k_db, 1, 1.3, "dash", db=True,
                        main=False))
    m = ds.A["metrics"]
    if role_of(ds) in ("", "sub"):   # bass extension: how far down it goes
        v = [(m[k], k, None) for k in ("F3", "F6", "F10") if m.get(k)]
        if m.get("F3_hi") and (m.get("passband_edges") or (None, None))[1]:
            v.append((m["F3_hi"], "F3 (high)", None))
    else:                            # a band: both edges
        v = [(m[k], lab, None) for k, lab in (("F3", "F3 (low)"), ("F3_hi", "F3 (high)")) if m.get(k)]
    fo = ds.A.get("flex_onset")
    if fo and _f(ds)[0] < fo < _f(ds)[-1]:   # real-shaped cones: the trend above here, not the exact curve
        v.append((fo, "Breakup", None))
    return XY(cs, "SPL", "dB", vlines=v, shade=[(m["ref_band"][0], m["ref_band"][1], "reference band", None)],
              note=f"{m.get('drive_voltage', 0):.2f} V · {_dist_note(o)} · free field")


def _phases(ds, o):
    """(unwrapped phase, excess phase) in degrees with the chosen reference (see _shift_s). A pure delay is a
    straight line in phase vs frequency, so taking it out adds 360 f tau; the minimum phase has no delay in it."""
    F = ds.A["frequency"]
    f = _f(ds)
    rot = 360.0 * f * _shift_s(o)
    return F["phase_unwrapped_deg"] + rot, F["excess_phase_deg"] + rot - rot[0]


def g_phase(ds, o):
    F = ds.A["frequency"]
    ph, exc = _phases(ds, o)
    return XY([Curve("Phase", _f(ds), _wrap(ph), 0, 2.2),
               Curve("Minimum phase", _f(ds), _wrap(F["min_phase_deg"]), 1, 1.4, "dash", main=False),
               Curve("Excess phase", _f(ds), _wrap(exc), 2, 1.4, "dot", main=False)],
              "Phase", "°", yrange=(-180, 180), note=_phase_note(o).capitalize())


def g_phase_unwrapped(ds, o):
    F = ds.A["frequency"]
    ph, exc = _phases(ds, o)
    return XY([Curve("Unwrapped phase", _f(ds), ph, 0, 2.2),
               Curve("Minimum phase", _f(ds), F["min_phase_deg"], 1, 1.4, "dash", main=False),
               Curve("Excess phase", _f(ds), exc, 2, 1.4, "dot", main=False)], "Phase", "°",
              note=_phase_note(o).capitalize())


def g_gd(ds, o):
    F = ds.A["frequency"]
    tau_ms = _shift_s(o) * 1e3
    return XY([Curve("Group delay", _f(ds), F["group_delay_ms"] - tau_ms, 0, 2.2),
               Curve("Excess group delay", _f(ds), F["excess_group_delay_ms"] - tau_ms, 1, 1.4, "dash", main=False)],
              "Group delay", "ms",
              note=f"{_phase_note(o).capitalize()}. Rule of thumb audibility thresholds (Blauert & Laws): "
                   "~3.2 ms at 50 Hz, ~2 ms at 100 Hz",
              hlines=[])


def _wrap(deg):
    return (np.asarray(deg) + 180) % 360 - 180


# ============================================================ directivity
def g_spin(ds, o):
    D = ds.A["directivity"]
    f = _f(ds)
    k = _dist_db(o)
    cs = [Curve("On-axis", f, D["on_axis"] + k, 0, 2.4, db=True),
          Curve("Listening window", f, D["listening_window"] + k, 1, 1.8, db=True, main=False),
          Curve("Early reflections", f, D["early_reflections"] + k, 3, 1.6, db=True, main=False),
          Curve(f"Sound power ({D['sound_power_method']})", f, D["sound_power"] + k, 4, 1.6, db=True, main=False),
          Curve("Predicted in-room", f, D["pir"] + k, 5, 1.6, "dash", db=True, main=False),
          Curve("Sound power DI (right axis)", f, D["sp_di"], 2, 1.4, right=True, main=False),
          Curve("Early reflections DI (right axis)", f, D["er_di"], 6, 1.4, "dash", right=True, main=False)]
    return XY(cs, "Level", "dB", ylabel_right="Directivity index (dB)", yrange_right=(-3, 30),
              note=f"CTA-2034-A spinorama at {_dist_note(o)}: levels on the left axis, the two DI curves on the "
                   "right axis")


def g_er(ds, o):
    D = ds.A["directivity"]
    kd = _dist_db(o)
    cs = [Curve(k, _f(ds), v + kd, i + 1, 1.5, db=True, main=False) for i, (k, v) in enumerate(D["er_groups"].items())]
    cs.insert(0, Curve("Early reflections", _f(ds), D["early_reflections"] + kd, 0, 2.4, db=True))
    return XY(cs, "SPL", "dB", note=f"CTA-2034-A early-reflection components at {_dist_note(o)}")


def g_di(ds, o):
    D = ds.A["directivity"]
    return XY([Curve("Directivity index", _f(ds), D["di"], 0, 2.4),
               Curve("SP DI (LW − SP)", _f(ds), D["sp_di"], 1, 1.4, "dash", main=False),
               Curve("ER DI (LW − ER)", _f(ds), D["er_di"], 2, 1.4, "dot", main=False)],
              "DI", "dB", hlines=[(3.0, "half-space (2π)", None), (6.0, "quarter-space", None)])


def g_power(ds, o):
    Aa = ds.A["acoustic"]
    return XY([Curve("Sound power level", _f(ds), Aa["power_level_dB"], 0, 2.4, db=True)], "Lw", "dB re 1 pW",
              note="Total radiated power from the full far-field sphere")


def g_beam(ds, o):
    D, m = ds.A["directivity"], ds.A["metrics"]
    ub = m.get("usable_band")
    hl = [(m[k], f"{n} coverage {m[k]:.0f}°", None) for k, n in (("coverage_h", "H"), ("coverage_v", "V"))
          if m.get(k) and m[k] < 359]
    return XY([Curve("Horizontal −6 dB", _f(ds), D["beamwidth_h"], 0, 2.2),
               Curve("Vertical −6 dB", _f(ds), D["beamwidth_v"], 1, 2.2)], "Beamwidth", "°", yrange=(0, 370),
              hlines=hl, shade=[(ub[0], ub[1], "usable band", None)] if ub else [],
              note="Coverage = median −6 dB angle over the usable band (between the −3 dB points)")


def g_load(ds, o):
    """Acoustic load on each cone (front and back together) in dB re rho c Sd^2: 0 dB = one side of a large piston.
    The resistance R sets the output for a given cone velocity (power = R u^2), so +3 dB of R is +3 dB of sound;
    |X| (air mass or box spring) is stored and given back, not radiated."""
    def db(x):
        return 10 * np.log10(np.maximum(np.abs(np.asarray(x, float)), 1e-4))
    cs = []
    drv = {k: d for k, d in _drv(ds).items() if "load_R" in d}
    if not drv:
        raise LookupError("this run has no acoustic load data; run the simulation again")
    for i, (lab, d) in enumerate(drv.items()):
        cs.append(Curve(f"R {lab}", _f(ds), db(d["load_eff_R"]), i, 2.4))
        cs.append(Curve(f"|X| {lab}", _f(ds), db(d["load_eff_X"]), i, 1.3, "dash", main=False))
        if len(drv) > 1:   # the cone alone, without its neighbours' push
            cs.append(Curve(f"R {lab} (alone)", _f(ds), db(d["load_R"]), i, 1.2, "dot", main=False))
    return XY(cs, "Load", "dB re ρc·Sd²", yrange=(-30, 30),
              hlines=[(0.0, "one side of a large piston", None)],
              note="Acoustic load on the cone. R (solid): the part that becomes sound, +3 dB of R = +3 dB output at "
                   "the same cone speed. |X| (dashed): air mass or box spring, stored, not radiated.")


def g_hmap(ds, o):
    D = ds.A["directivity"]
    a = D["angles"]
    order = np.argsort(a)
    return Map(_f(ds), a[order], D["horizontal_map"][order], "Horizontal angle (°)", "dB re on-axis",
               levels=(-30, 3), contours=(-3, -6, -10, -20), note="Normalized horizontal directivity")


def g_vmap(ds, o):
    D = ds.A["directivity"]
    a = D["angles"]
    order = np.argsort(a)
    return Map(_f(ds), a[order], D["vertical_map"][order], "Vertical angle (°)", "dB re on-axis",
               levels=(-30, 3), contours=(-3, -6, -10, -20), note="Normalized vertical directivity")


def g_polar_h(ds, o):
    return _polar(ds, o, "horizontal_spl", "Horizontal")


def g_polar_v(ds, o):
    return _polar(ds, o, "vertical_spl", "Vertical")


def _polar(ds, o, key, plane):
    D = ds.A["directivity"]
    f = _f(ds)
    a = D["angles"]
    freqs = o.polar_freqs or list(np.geomspace(f[0] * 1.5, f[-1], 4))
    cs = []
    for i, fq in enumerate(freqs):
        j = int(np.argmin(np.abs(np.log(f / fq))))
        y = D[key][:, j]
        cs.append(Curve(f"{f[j]:.0f} Hz", a, y - y.max(), i, 2.0))
    return Polar(a, cs, note=f"{plane} polar, normalized to the maximum")


# ============================================================ electrical
def g_z(ds, o):
    cs = []
    al = ds.A.get("amp_load")
    if al is not None:      # passive crossover: what the amplifier sees, first (the curve shown at the start)
        cs.append(Curve("|Z| Amplifier load (whole speaker)", _f(ds), al["Z_mag"], 0, 3.0))
        cs.append(Curve("Phase Amplifier load", _f(ds), al["Z_phase_deg"], 0, 1.4, "dash", right=True, main=False))
    o0 = 1 if al is not None else 0
    for i, (lab, d) in enumerate(_drv(ds).items()):
        cs.append(Curve(f"|Z| {lab}", _f(ds), d["Z_mag"], o0 + i * 2, 2.4))
        cs.append(Curve(f"Phase {lab}", _f(ds), d["Z_phase_deg"], o0 + i * 2 + 1, 1.4, "dash", right=True,
                        main=False))
    hl = []
    for lab, d in _drv(ds).items():
        hl.append((d["Re"], f"Re {lab}", None))
    chans = ds.A.get("channels") or {}
    n = 2 * len(_drv(ds)) + o0
    for k, (name, ch) in enumerate(chans.items()):   # what the amplifier channel sees (drivers as wired)
        cs.append(Curve(f"|Z| {name} channel ({ch['wiring']})", _f(ds), ch["Z_mag"], n + k, 3.0))
    note = "Amplifier channels are drawn thicker" if chans else ""
    return XY(cs, "|Z|", "Ω", ylabel_right="Phase (°)", yrange_right=(-90, 90), hlines=hl, note=note)


def g_nyquist(ds, o):
    cs = [Curve(f"Z {lab}", d["R"], d["X"], i, 2.2) for i, (lab, d) in enumerate(_drv(ds).items())]
    return XY(cs, "Reactance X", "Ω", xlog=False, xlabel="Resistance R (Ω)", equal_aspect=True,
              note="Impedance locus (complex plane), frequency increases along the curve")


def g_current(ds, o):
    return XY([Curve(f"Current {lab}", _f(ds), d["current_A"], i, 2.2) for i, (lab, d) in enumerate(_drv(ds).items())],
              "Current", "A rms")


def g_epower(ds, o):
    Aa = ds.A["acoustic"]
    cs = [Curve("Electrical power (real)", _f(ds), Aa["electrical_power_W"], 0, 2.2)]
    for i, (lab, d) in enumerate(_drv(ds).items()):
        cs.append(Curve(f"Apparent power {lab}", _f(ds), d["apparent_VA"], i + 1, 1.4, "dash", main=False))
    cs.append(Curve("Acoustic power ×1000", _f(ds), Aa["power_W"] * 1000, 3, 1.6, main=False))
    return XY(cs, "Power", "W")


def g_eff(ds, o):
    return XY([Curve("Efficiency", _f(ds), ds.A["acoustic"]["efficiency_pct"], 0, 2.4)], "Efficiency", "%",
              note="Radiated acoustic power / real electrical input power")


# ============================================================ mechanical
def _cones(ds):
    """Driven cones, then passive radiators (moved by the box air): (label, data, is_radiator)."""
    return ([(lab, d, False) for lab, d in _drv(ds).items()]
            + [(lab, d, True) for lab, d in (ds.A.get("passive") or {}).items()])


def g_x(ds, o):
    cs, hl = [], []
    for i, (lab, d, pr) in enumerate(_cones(ds)):
        name = f"Excursion {lab}" + (" (radiator)" if pr else "")
        cs.append(Curve(name, _f(ds), d["excursion_mm"], i, 2.4))
        if d["xmax_mm"]:   # with its curve: a hidden radiator's 15 mm line would squash the woofer's 2 mm
            hl.append((d["xmax_mm"], f"Xmax {lab} {d['xmax_mm']:g} mm", theme.current().error, name))
    return XY(cs, "Excursion (peak)", "mm", hlines=hl)


def g_v(ds, o):
    return XY([Curve(f"Velocity {lab}" + (" (radiator)" if pr else ""), _f(ds), d["velocity_ms"], i, 2.2)
               for i, (lab, d, pr) in enumerate(_cones(ds))], "Cone velocity (peak)", "m/s")


def g_acc(ds, o):
    return XY([Curve(f"Acceleration {lab}" + (" (radiator)" if pr else ""), _f(ds), d["acceleration_g"], i, 2.2)
               for i, (lab, d, pr) in enumerate(_cones(ds))], "Cone acceleration (peak)", "g")


# ============================================================ ports / lines / interior
def g_port_v(ds, o):
    cs = [Curve(f"{k} air velocity", _f(ds), p["velocity_peak_ms"], i, 2.4) for i, (k, p) in enumerate(ds.A["ports"].items())]
    lim = ds.A["limits"].get("port_velocity_limit", 17.0) if ds.A["limits"] else 17.0
    return XY(cs, "Air velocity (peak)", "m/s", hlines=[(lim, f"noise onset ≈ {lim:g} m/s", theme.current().error)],
              note="Mean particle velocity across the duct at the drive voltage")


def g_port_mach(ds, o):
    return XY([Curve(f"{k} Mach", _f(ds), p["mach"] * 100, i, 2.2) for i, (k, p) in enumerate(ds.A["ports"].items())],
              "Mach number", "% of c", hlines=[(5.0, "5 % (≈17 m/s)", theme.current().warn)])


def g_port_vs_cone(ds, o):
    F = ds.A["frequency"]
    cs = [Curve("Total", _f(ds), F["spl"], 0, 2.4, db=True)]
    for i, (k, p) in enumerate(ds.A["ports"].items()):
        cs.append(Curve(f"{k} (monopole)", _f(ds), p["spl_monopole"], i + 1, 1.8, db=True, main=False))
    return XY(cs, "SPL", "dB", note="Port output estimated as a monopole from the measured duct volume velocity")


def g_interior(ds, o):
    cs = [Curve(k, _f(ds), p["spl"], i, 2.2, db=True) for i, (k, p) in enumerate(ds.A["probes"].items())
          if p["kind"] == "point"]
    return XY(cs, "Interior SPL", "dB", note="Pressure at interior probe points")


def g_line_p(ds, o):
    name, pr = _first_line(ds)
    return Map(_f(ds), pr["s"] * 1000, pr["p_spl"], "Position along line (mm)", "SPL (dB)",
               levels=(float(np.percentile(pr["p_spl"], 5)), float(pr["p_spl"].max())),
               note=f"{name}: pressure standing-wave pattern")


def g_line_u(ds, o):
    name, pr = _first_line(ds)
    return Map(_f(ds), pr["s"] * 1000, pr["u_db"], "Position along line (mm)", "dB re 1 m/s",
               levels=(float(np.percentile(pr["u_db"], 5)), float(pr["u_db"].max())),
               note=f"{name}: particle-velocity pattern")


def _first_line(ds):
    for k, p in ds.A["probes"].items():
        if p["kind"] == "line":
            return k, p
    raise LookupError("no line probe")


# ============================================================ limits
def g_maxspl(ds, o):
    L = ds.A["limits"]
    if not L:
        raise LookupError("no limits")
    # one curve: the level each limit allows is on the "Max input voltage" graph (in volts, where it belongs)
    return XY([Curve("Max SPL", _f(ds), L["spl_max"] + _dist_db(o), 0, 3.0, db=True, fill=True)], "Max SPL", "dB",
              note=f"Largest drive before the first limit is reached ({_dist_note(o)}, free field)"
              + (f". {', '.join(L['unrated'])}: no power rating, excursion only" if L.get("unrated") else ""))


# ============================================================ distortion (stored large-signal results)
def _ls_tables(ds):
    """[(label, table)] of the run's stored stepped-sine tables: each 'Distortion at one level' result, and each
    level of the latest 'Compression vs level' result."""
    out = []
    store = ds.A.get("large_signal") or {}
    for name in sorted(store):
        r = store[name]
        if r.get("analysis") == "sine" and (r.get("sine") or {}).get("f"):
            lev = (r.get("spec") or {}).get("level")
            out.append((f"{lev:g} V" if lev else name, r["sine"]))
    lv = [store[n] for n in sorted(store) if store[n].get("analysis") == "levels"]
    if lv:
        for L in lv[-1].get("levels") or []:
            if (L.get("sine") or {}).get("f"):
                out.append((f"{L['level']:g} V (levels)", L["sine"]))
    return out


def g_thd(ds, o):
    tabs = _ls_tables(ds)
    if not tabs:
        raise LookupError("no stored stepped-sine result: run Large-signal behavior ▸ Distortion at one level")
    cs = []
    single = [t for t in tabs if not t[0].endswith("(levels)")]
    main_lab, main = single[-1] if single else tabs[-1]     # the latest one-level result leads, with its H2 / H3
    f = np.asarray(main["f"], float)
    h = np.asarray(main.get("harm_pct") or [], float)
    cs.append(Curve(f"THD at {main_lab}", f, np.asarray(main["thd"], float), 0, 2.6))
    if h.ndim == 2 and h.shape[1] >= 2:
        cs.append(Curve(f"H2 at {main_lab}", f, h[:, 0], 1, 1.6, "dash", main=False))
        cs.append(Curve(f"H3 at {main_lab}", f, h[:, 1], 2, 1.6, "dot", main=False))
    for i, (lab, t) in enumerate(tb for tb in tabs if tb[0] != main_lab):
        cs.append(Curve(f"THD at {lab}", np.asarray(t["f"], float), np.asarray(t["thd"], float), i + 3, 1.3,
                        main=False))
    peak = max([float(np.nanmax(c.y)) for c in cs if np.isfinite(c.y).any()] + [0.0])
    top = min(max(peak * 1.1, 12.0), 50.0)       # far below the tuning THD can pass 100 %: keep the useful range
    note = "Stored large-signal results, % of the fundamental (harmonics above the run's range not counted)"
    if peak > top:
        note = f"Axis stops at {top:g} % (peak {peak:.0f} %) · " + note
    return XY(cs, "Distortion", "%", yrange=(0, top), note=note,
              hlines=[(1.0, "1 %", None), (10.0, "10 %", theme.current().warn)])


def g_vmax(ds, o):
    L = ds.A["limits"]
    if not L:
        raise LookupError("no limits")
    names = {"excursion": "Excursion", "thermal": "Thermal", "port_velocity": "Port velocity",
             "radiator_excursion": "Radiator excursion"}
    cs = [Curve("Max voltage", _f(ds), L["v_max"], 0, 2.6)]
    for i, (k, v) in enumerate(L["voltage_limits"].items()):
        cs.append(Curve(names.get(k, k), _f(ds), v, i + 1, 1.3, "dash", main=False))
    top = float(np.nanmax(L["v_max"])) * 2.5
    return XY(cs, "Drive voltage", "V rms", yrange=(0, top), note="Voltage at which each limit is reached")


# ============================================================ time domain
def g_impulse(ds, o):
    T = ds.A["time"]
    m = (T["t"] > -0.02) & (T["t"] < 0.25)
    return XY([Curve("Impulse", T["t"][m] * 1000, T["impulse"][m], 0, 1.8)], "Amplitude (norm.)", None,
              xlog=False, xlabel="Time (ms)")


def g_step(ds, o):
    T = ds.A["time"]
    m = (T["t"] > -0.02) & (T["t"] < 0.4)
    return XY([Curve("Step", T["t"][m] * 1000, T["step"][m], 0, 2.0)], "Amplitude (norm.)", None,
              xlog=False, xlabel="Time (ms)")


def g_etc(ds, o):
    T = ds.A["time"]
    m = (T["t"] > -0.02) & (T["t"] < 0.4)
    return XY([Curve("Energy-time curve", T["t"][m] * 1000, T["etc"][m], 0, 1.8)], "Level", "dB re peak",
              xlog=False, xlabel="Time (ms)", yrange=(-60, 3))


def g_csd(ds, o):
    T = ds.A["time"]
    return Waterfall(T["csd_f"], T["csd_t_ms"], T["csd"])


def g_csd_map(ds, o):
    T = ds.A["time"]
    return Map(T["csd_f"], T["csd_t_ms"], T["csd"], "Time (ms)", "dB re peak", levels=(-40, 0),
               note="Cumulative spectral decay (image)")


# ============================================================ summary
def g_csd3d(ds, o):
    T = ds.A["time"]
    return Surface3D(T["csd_f"], T["csd_t_ms"], T["csd"], "Time (ms)", "dB re peak", span=40.0, style="waterfall",
                     note="Cumulative spectral decay in 3D: front ridge = full response, ridges behind = what is "
                          "still ringing later")


def g_hmap3d(ds, o):
    m = g_hmap(ds, o)
    return Surface3D(m.x, m.y, m.z, m.ylabel, m.zlabel, span=30.0, contours=(-3.0, -6.0, -10.0),
                     note="Horizontal directivity as a landscape: the ridge is on-axis; lines at -3, -6, -10 dB")


def g_vmap3d(ds, o):
    m = g_vmap(ds, o)
    return Surface3D(m.x, m.y, m.z, m.ylabel, m.zlabel, span=30.0, contours=(-3.0, -6.0, -10.0),
                     note="Vertical directivity as a landscape: the ridge is on-axis; lines at -3, -6, -10 dB")


def g_line3d(ds, o):
    m = g_line_p(ds, o)
    return Surface3D(m.x, m.y, m.z, m.ylabel, m.zlabel, span=40.0,
                     note=m.note + " (3D): peaks along the line are pressure maxima of each standing wave")


def g_dashboard(ds, o):
    """Headline numbers, chosen for the speaker's role: bass extension (F3/F6/F10) for subs; both band edges,
    coverage and directivity for everything else."""
    m, A = ds.A["metrics"], ds.A
    role = role_of(ds)
    f = A["freqs"]

    def fmt(v, u="", p=1):
        return (f"{v:.{p}f}", u) if isinstance(v, (int, float)) and v is not None and np.isfinite(v) else ("—", "")

    def edge(v, lo):
        """A -3 dB point, or why there is none."""
        if v:
            return fmt(v, "Hz", 0 if v >= 100 else 1)
        return (f"<{f[0]:.0f}" if lo else f">{f[-1]:.0f}", "Hz")

    def nodata(lo):
        return f"below the simulated range ({f[0]:.0f} Hz)" if lo else f"above the simulated range ({f[-1]:.0f} Hz)"

    rb = m["ref_band"]
    cards = [("Sensitivity", *fmt(m.get("sensitivity_db"), "dB"), f"{m.get('drive_voltage', 0):.2f} V / 1 m, average "
              f"{rb[0]:.0f}–{rb[1]:.0f} Hz")]
    if role in ("", "sub"):
        cards += [("F3", *edge(m.get("F3"), True), "−3 dB re passband" if m.get("F3") else nodata(True)),
                  ("F6", *edge(m.get("F6"), True), "−6 dB re passband" if m.get("F6") else nodata(True)),
                  ("F10", *edge(m.get("F10"), True), "−10 dB: in a room often the real limit" if m.get("F10")
                   else nodata(True))]
        if (m.get("passband_edges") or (None, None))[1]:
            cards.append(("F3 (high)", *edge(m.get("F3_hi"), False), "where the low-pass takes over"
                          if m.get("F3_hi") else nodata(False)))
        cards.append(("Passband ripple", *fmt(m.get("ripple_db"), "dB"), "peak-to-peak in the reference band"))
        if m.get("max_spl_band") is not None:
            cards.append(("Max SPL in band", *fmt(m["max_spl_band"], "dB"),
                          f"lowest across {m['usable_band'][0]:.0f}–{m['usable_band'][1]:.0f} Hz, at "
                          f"{m['max_spl_band_f']:.0f} Hz"))
        un = m.get("max_spl_unrated") or []
        rb = m.get("ref_band")
        cards.append(("Max SPL", *fmt(m.get("max_spl_db"), "dB"),
                      f"best in {rb[0]:.0f}–{rb[1]:.0f} Hz, excursion only: no power rating for {', '.join(un)}"
                      if un and rb else "best frequency, first limit reached"))
        if m.get("gd_at_F3_ms") is not None:
            cards.append(("Group delay at F3", *fmt(m["gd_at_F3_ms"], "ms"), "how late the deepest bass arrives"))
    else:
        ub = m.get("usable_band") or rb
        cards += [("F3 (low)", *edge(m.get("F3"), True), "lower band edge" if m.get("F3") else nodata(True)),
                  ("F3 (high)", *edge(m.get("F3_hi"), False), "upper band edge" if m.get("F3_hi") else nodata(False)),
                  ("Passband ripple", *fmt(m.get("ripple_db"), "dB"), f"peak-to-peak, {rb[0]:.0f}–{rb[1]:.0f} Hz")]
        for k, n in (("h", "horizontal"), ("v", "vertical")):
            c = m.get(f"coverage_{k}")
            if c is not None:
                lo, hi = m.get(f"coverage_{k}_range", (c, c))
                cards.append((f"Coverage {k.upper()}", *fmt(c, "°", 0),
                              "no pattern control (all round)" if c >= 359 else
                              f"{n} −6 dB, {lo:.0f}–{hi:.0f}° over {ub[0]:.0f}–{ub[1]:.0f} Hz"))
        if m.get("di_avg") is not None:
            lo, hi = m.get("di_range", (m["di_avg"], m["di_avg"]))
            cards.append(("Directivity index", *fmt(m["di_avg"], "dB"), f"average in band ({lo:.1f}–{hi:.1f} dB)"))
        if m.get("max_spl_band") is not None:
            cards.append(("Max SPL in band", *fmt(m["max_spl_band"], "dB"),
                          f"lowest across the band, at {m['max_spl_band_f']:.0f} Hz"))
        if role in ("mid", "top") and m.get("max_spl_low_edge") is not None:
            cards.append(("Max SPL at low edge", *fmt(m["max_spl_low_edge"], "dB"),
                          f"at {ub[0]:.0f} Hz, where excursion or power runs out first"))
    if A.get("amp_load") is not None:
        al = A["amp_load"]
        cards.append(("Zmin amplifier", *fmt(al["Z_min"], "Ω", 2), f"whole speaker, at {al['Z_min_f']:.0f} Hz"))
    for lab, d in A["drivers"].items():
        cards.append((f"Zmin {lab}", *fmt(d["Z_min"], "Ω", 2), f"at {d['Z_min_f']:.0f} Hz"))
        if m.get("fb_" + lab):
            cards.append(("Tuning fb", *fmt(m["fb_" + lab], "Hz"), "impedance minimum between peaks"))
        peaks = d["impedance_peaks"][:(1 if role in ("mid", "top") else 3)]
        for k, pk in enumerate(peaks):
            cards.append(("Resonance" if role in ("mid", "top") else f"Z peak {k + 1}", *fmt(pk["f"], "Hz"),
                          f"{pk['value']:.1f} Ω, Q {pk['Q']:.1f}" if pk["Q"] else f"{pk['value']:.1f} Ω"))
        xm = d["excursion_mm"]
        cards.append((f"Max excursion {lab}", *fmt(float(np.nanmax(xm)), "mm", 2),
                      f"at {f[int(np.nanargmax(xm))]:.0f} Hz" + (f", Xmax {d['xmax_mm']:g} mm" if d["xmax_mm"] else "")))
    for lab, d in (A.get("passive") or {}).items():
        xm = d["excursion_mm"]
        cards.append((f"Max excursion {lab}", *fmt(float(np.nanmax(xm)), "mm", 2),
                      f"radiator, at {f[int(np.nanargmax(xm))]:.0f} Hz"
                      + (f", Xmax {d['xmax_mm']:g} mm" if d["xmax_mm"] else "")))
    for k, p in A["ports"].items():
        u = p["velocity_peak_ms"]
        if np.isfinite(u).any():
            cards.append((f"{k} max air velocity", *fmt(float(np.nanmax(u)), "m/s", 2),
                          f"at {f[int(np.nanargmax(u))]:.0f} Hz"))
    eff = A["acoustic"]["efficiency_pct"]
    if np.isfinite(eff).any():
        cards.append(("Peak efficiency", *fmt(float(np.nanmax(eff)), "%", 2), f"at {f[int(np.nanargmax(eff))]:.0f} Hz"))
    return Dashboard(cards)


def g_field(ds, o):
    return Field3D()


def g_balloon(ds, o):
    return Balloon()


def g_modes(ds, o):
    return Modes3D()


def g_movie(ds, o):
    return Movie3D()


CATALOG: list[GraphDef] = [
    GraphDef("dashboard", "Key metrics", "Summary", g_dashboard, "dashboard", "Headline numbers at a glance"),
    GraphDef("spl", "SPL (on-axis)", "Frequency response", g_spl, blurb="On-axis SPL, contributions, F3/F6/F10"),
    GraphDef("phase", "Phase", "Frequency response", g_phase, blurb="Wrapped, minimum and excess phase"),
    GraphDef("phase_u", "Phase (unwrapped)", "Frequency response", g_phase_unwrapped),
    GraphDef("gd", "Group delay", "Frequency response", g_gd, blurb="Total and excess group delay"),
    GraphDef("spin", "Spinorama (CTA-2034-A)", "Directivity", g_spin, blurb="LW, ER, SP, PIR, DI curves",
             roles=("full",)),
    GraphDef("er", "Early reflections", "Directivity", g_er, roles=("full",)),
    GraphDef("di", "Directivity index", "Directivity", g_di),
    GraphDef("power", "Sound power", "Directivity", g_power, needs="sphere"),
    GraphDef("beam", "Beamwidth (−6 dB)", "Directivity", g_beam, roles=("full", "bassmid", "mid", "top")),
    GraphDef("hmap", "Horizontal polar map", "Directivity", g_hmap, "map"),
    GraphDef("vmap", "Vertical polar map", "Directivity", g_vmap, "map"),
    GraphDef("polar_h", "Horizontal polar plot", "Directivity", g_polar_h, "polar", freq_param=True),
    GraphDef("polar_v", "Vertical polar plot", "Directivity", g_polar_v, "polar", freq_param=True),
    GraphDef("z", "Impedance", "Electrical", g_z, blurb="Magnitude and phase", needs="cone"),
    GraphDef("nyquist", "Impedance locus (R + jX)", "Electrical", g_nyquist, needs="cone"),
    GraphDef("current", "Current", "Electrical", g_current, needs="cone"),
    GraphDef("epower", "Power", "Electrical", g_epower),
    GraphDef("eff", "Efficiency", "Electrical", g_eff),
    GraphDef("x", "Cone excursion", "Mechanical", g_x, blurb="Peak excursion vs Xmax", needs="cone"),
    GraphDef("v", "Cone velocity", "Mechanical", g_v, needs="cone"),
    GraphDef("acc", "Cone acceleration", "Mechanical", g_acc, needs="cone"),
    GraphDef("load", "Acoustic load on the cone", "Mechanical", g_load,
             blurb="Radiation resistance and reactance on each cone: how well the box or horn loads it", needs="cone"),
    GraphDef("port_v", "Port air velocity", "Ports & lines", g_port_v, needs="port"),
    GraphDef("port_mach", "Port Mach number", "Ports & lines", g_port_mach, needs="port"),
    GraphDef("port_cone", "Port vs total output", "Ports & lines", g_port_vs_cone, needs="port"),
    GraphDef("line_p", "Line pressure map", "Ports & lines", g_line_p, "map", needs="line"),
    GraphDef("line_u", "Line velocity map", "Ports & lines", g_line_u, "map", needs="line"),
    GraphDef("interior", "Interior pressure", "Ports & lines", g_interior, needs="point"),
    GraphDef("maxspl", "Maximum SPL", "Limits", g_maxspl, blurb="Excursion, thermal and port limits"),
    GraphDef("vmax", "Maximum drive voltage", "Limits", g_vmax),
    GraphDef("thd", "Harmonic distortion (THD, H2, H3)", "Limits", g_thd,
             blurb="From the run's stored large-signal results", needs="distortion"),
    GraphDef("impulse", "Impulse response", "Time domain", g_impulse),
    GraphDef("step", "Step response", "Time domain", g_step),
    GraphDef("etc", "Energy-time curve", "Time domain", g_etc, roles=("full", "bassmid", "mid", "top")),
    GraphDef("csd", "Waterfall (CSD)", "Time domain", g_csd, "waterfall"),
    GraphDef("csd_map", "Spectral decay map", "Time domain", g_csd_map, "map"),
    GraphDef("csd3d", "Waterfall (3D)", "Time domain", g_csd3d, "surface3d", "Spectral decay as a 3D landscape"),
    GraphDef("hmap3d", "Horizontal directivity (3D)", "3D field", g_hmap3d, "surface3d"),
    GraphDef("vmap3d", "Vertical directivity (3D)", "3D field", g_vmap3d, "surface3d"),
    GraphDef("line3d", "Line pressure (3D)", "3D field", g_line3d, "surface3d", needs="line"),
    GraphDef("field", "Pressure field (3D)", "3D field", g_field, "field3d", "Animated pressure on a section plane"),
    GraphDef("movie", "Sound in motion (3D)", "3D field", g_movie, "movie3d",
             "The pulse from each driver moving through and around the cabinet", needs="movie"),
    GraphDef("balloon", "Directivity balloon (3D)", "3D field", g_balloon, "balloon", needs="sphere"),
    GraphDef("modes", "Box resonances (3D)", "3D field", g_modes, "modes3d", "The box's own resonances and their shapes",
             needs="modes"),
]
BY_ID = {g.id: g for g in CATALOG}


def role_of(ds) -> str:
    """The speaker role the run was analyzed for ("" = none: every graph, sub-style metrics)."""
    return (ds.A.get("metrics") or {}).get("role", "") if ds is not None else ""


def offered(gd: GraphDef, role: str) -> bool:
    """Whether a graph means anything for this kind of speaker (hidden otherwise, not just greyed out)."""
    return not gd.roles or not role or role in gd.roles


def available(gd: GraphDef, ds) -> bool:
    if ds is None:
        return False
    A = ds.A
    if not offered(gd, role_of(ds)):
        return False
    if gd.needs == "cone":
        return bool(A["drivers"])
    if gd.needs == "sphere":
        return "balloon_spl" in A["directivity"]
    if gd.needs == "port":
        return bool(A["ports"])
    if gd.needs == "line":
        return any(p["kind"] == "line" for p in A["probes"].values())
    if gd.needs == "point":
        return any(p["kind"] == "point" for p in A["probes"].values())
    if gd.needs == "movie":
        return bool(ds.A.get("has_movie"))
    if gd.needs == "modes":
        return len(A.get("modes", {}).get("freqs", [])) > 0
    if gd.needs == "distortion":
        return bool(_ls_tables(ds))
    return True

