"""Graph catalogue. Each graph is a builder: Dataset -> plain plot data.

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
    hlines: list = field(default_factory=list)  # (y, label, colour)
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
    """A level landscape in 3D: x = frequency (log), y = a second axis (time, angle, position), height and colour =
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
    note: str = "Far-field directivity balloon (radius and colour = level re maximum)"


@dataclass
class GraphDef:
    id: str
    title: str
    category: str
    build: object  # (Dataset, GraphOptions) -> XY | Map | ...
    kind: str = "xy"
    blurb: str = ""
    needs: str = ""  # "sphere", "port", "line", "point" -> greyed out when absent
    freq_param: bool = False  # uses the panel's selected frequency (polar plots, line profiles)


def _f(ds):
    return ds.A["freqs"]


def _drv(ds):
    return ds.A["drivers"]


# ============================================================ frequency
def g_spl(ds, o):
    F = ds.A["frequency"]
    cs = [Curve("Total", _f(ds), F["spl"], 0, 2.6, db=True, fill=True)]
    if o.show_contributions and len(F["contributions"]) > 1:
        for i, (k, v) in enumerate(F["contributions"].items()):
            cs.append(Curve(k, _f(ds), v, i + 2, 1.4, db=True, main=False))
    for i, (k, pt) in enumerate(ds.A["ports"].items()):   # (no data above the 3D range: the line just stops)
        cs.append(Curve(f"{k} (monopole est.)", _f(ds), pt["spl_monopole"], 1, 1.3, "dash", db=True, main=False))
    m = ds.A["metrics"]
    v = [(m[k], k, None) for k in ("F3", "F6", "F10") if m.get(k)]
    return XY(cs, "SPL", "dB", vlines=v, shade=[(m["ref_band"][0], m["ref_band"][1], "reference band", None)],
              note=f"{m.get('drive_voltage', 0):.2f} V · 1 m · free field")


def g_phase(ds, o):
    F = ds.A["frequency"]
    return XY([Curve("Phase", _f(ds), F["phase_deg"], 0, 2.2),
               Curve("Minimum phase", _f(ds), _wrap(F["min_phase_deg"]), 1, 1.4, "dash", main=False),
               Curve("Excess phase", _f(ds), _wrap(F["excess_phase_deg"]), 2, 1.4, "dot", main=False)],
              "Phase", "°", yrange=(-180, 180))


def g_phase_unwrapped(ds, o):
    F = ds.A["frequency"]
    return XY([Curve("Unwrapped phase", _f(ds), F["phase_unwrapped_deg"], 0, 2.2),
               Curve("Minimum phase", _f(ds), F["min_phase_deg"], 1, 1.4, "dash", main=False),
               Curve("Excess phase", _f(ds), F["excess_phase_deg"], 2, 1.4, "dot", main=False)], "Phase", "°")


def g_gd(ds, o):
    F = ds.A["frequency"]
    return XY([Curve("Group delay", _f(ds), F["group_delay_ms"], 0, 2.2),
               Curve("Excess group delay", _f(ds), F["excess_group_delay_ms"], 1, 1.4, "dash", main=False)],
              "Group delay", "ms",
              note="Rule of thumb audibility thresholds (Blauert & Laws): ~3.2 ms at 50 Hz, ~2 ms at 100 Hz",
              hlines=[])


def _wrap(deg):
    return (np.asarray(deg) + 180) % 360 - 180


# ============================================================ directivity
def g_spin(ds, o):
    D = ds.A["directivity"]
    f = _f(ds)
    cs = [Curve("On-axis", f, D["on_axis"], 0, 2.4, db=True),
          Curve("Listening window", f, D["listening_window"], 1, 1.8, db=True, main=False),
          Curve("Early reflections", f, D["early_reflections"], 3, 1.6, db=True, main=False),
          Curve(f"Sound power ({D['sound_power_method']})", f, D["sound_power"], 4, 1.6, db=True, main=False),
          Curve("Predicted in-room", f, D["pir"], 5, 1.6, "dash", db=True, main=False),
          Curve("SP DI", f, D["sp_di"], 2, 1.4, right=True, main=False),
          Curve("ER DI", f, D["er_di"], 6, 1.4, "dash", right=True, main=False)]
    return XY(cs, "SPL", "dB", ylabel_right="DI (dB)", yrange_right=(-3, 30), note="CTA-2034-A spinorama")


def g_er(ds, o):
    D = ds.A["directivity"]
    cs = [Curve(k, _f(ds), v, i + 1, 1.5, db=True, main=False) for i, (k, v) in enumerate(D["er_groups"].items())]
    cs.insert(0, Curve("Early reflections", _f(ds), D["early_reflections"], 0, 2.4, db=True))
    return XY(cs, "SPL", "dB", note="CTA-2034-A early-reflection components")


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
    D = ds.A["directivity"]
    return XY([Curve("Horizontal −6 dB", _f(ds), D["beamwidth_h"], 0, 2.2),
               Curve("Vertical −6 dB", _f(ds), D["beamwidth_v"], 1, 2.2)], "Beamwidth", "°", yrange=(0, 370))


def g_hmap(ds, o):
    D = ds.A["directivity"]
    a = D["angles"]
    order = np.argsort(a)
    return Map(_f(ds), a[order], D["horizontal_map"][order], "Horizontal angle (°)", "dB re on-axis",
               levels=(-30, 3), contours=(-3, -6, -10, -20), note="Normalised horizontal directivity")


def g_vmap(ds, o):
    D = ds.A["directivity"]
    a = D["angles"]
    order = np.argsort(a)
    return Map(_f(ds), a[order], D["vertical_map"][order], "Vertical angle (°)", "dB re on-axis",
               levels=(-30, 3), contours=(-3, -6, -10, -20), note="Normalised vertical directivity")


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
    return Polar(a, cs, note=f"{plane} polar, normalised to the maximum")


# ============================================================ electrical
def g_z(ds, o):
    cs = []
    for i, (lab, d) in enumerate(_drv(ds).items()):
        cs.append(Curve(f"|Z| {lab}", _f(ds), d["Z_mag"], i * 2, 2.4))
        cs.append(Curve(f"Phase {lab}", _f(ds), d["Z_phase_deg"], i * 2 + 1, 1.4, "dash", right=True, main=False))
    hl = []
    for lab, d in _drv(ds).items():
        hl.append((d["Re"], f"Re {lab}", None))
    chans = ds.A.get("channels") or {}
    n = 2 * len(_drv(ds))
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
def g_x(ds, o):
    cs, hl = [], []
    for i, (lab, d) in enumerate(_drv(ds).items()):
        cs.append(Curve(f"Excursion {lab}", _f(ds), d["excursion_mm"], i, 2.4))
        if d["xmax_mm"]:
            hl.append((d["xmax_mm"], f"Xmax {lab} {d['xmax_mm']:g} mm", theme.current().error))
    return XY(cs, "Excursion (peak)", "mm", hlines=hl)


def g_v(ds, o):
    return XY([Curve(f"Velocity {lab}", _f(ds), d["velocity_ms"], i, 2.2) for i, (lab, d) in enumerate(_drv(ds).items())],
              "Cone velocity (peak)", "m/s")


def g_acc(ds, o):
    return XY([Curve(f"Acceleration {lab}", _f(ds), d["acceleration_g"], i, 2.2) for i, (lab, d) in enumerate(_drv(ds).items())],
              "Cone acceleration (peak)", "g")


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
    names = {"excursion": "Excursion (Xmax)", "thermal": "Thermal (rated power)", "port_velocity": "Port air velocity"}
    cs = [Curve("Max SPL", _f(ds), L["spl_max"], 0, 3.0, db=True, fill=True)]
    for i, (k, v) in enumerate(L["spl_max_by_limit"].items()):
        cs.append(Curve(names.get(k, k), _f(ds), v, i + 1, 1.3, "dash", db=True, main=False))
    return XY(cs, "Max SPL", "dB", note="Largest drive before the first limit is reached (1 m, free field)")


def g_vmax(ds, o):
    L = ds.A["limits"]
    if not L:
        raise LookupError("no limits")
    names = {"excursion": "Excursion", "thermal": "Thermal", "port_velocity": "Port velocity"}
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
    m, A = ds.A["metrics"], ds.A
    def fmt(v, u="", p=1):
        return (f"{v:.{p}f}", u) if isinstance(v, (int, float)) and v is not None else ("—", "")
    cards = [("Sensitivity", *fmt(m.get("sensitivity_db"), "dB"), f"{m.get('drive_voltage', 0):.2f} V / 1 m, ref. band "
              f"{m['ref_band'][0]:.0f}–{m['ref_band'][1]:.0f} Hz"),
             ("F3", *fmt(m.get("F3"), "Hz"), "−3 dB re passband"),
             ("F6", *fmt(m.get("F6"), "Hz"), "−6 dB re passband"),
             ("F10", *fmt(m.get("F10"), "Hz"), "−10 dB re passband"),
             ("Passband ripple", *fmt(m.get("ripple_db"), "dB"), "peak-to-peak in the reference band"),
             ("Max SPL", *fmt(m.get("max_spl_db"), "dB"), "best frequency, first limit reached")]
    for lab, d in A["drivers"].items():
        cards.append((f"Zmin {lab}", *fmt(d["Z_min"], "Ω", 2), f"at {d['Z_min_f']:.0f} Hz"))
        if m.get("fb_" + lab):
            cards.append(("Tuning fb", *fmt(m["fb_" + lab], "Hz"), "impedance minimum between peaks"))
        for k, pk in enumerate(d["impedance_peaks"][:3]):
            cards.append((f"Z peak {k + 1}", *fmt(pk["f"], "Hz"), f"{pk['value']:.1f} Ω, Q {pk['Q']:.1f}" if pk["Q"] else f"{pk['value']:.1f} Ω"))
        xm = d["excursion_mm"]
        cards.append((f"Max excursion {lab}", *fmt(float(xm.max()), "mm", 2),
                      f"at {A['freqs'][int(np.argmax(xm))]:.0f} Hz" + (f", Xmax {d['xmax_mm']:g} mm" if d["xmax_mm"] else "")))
    for k, p in A["ports"].items():
        u = p["velocity_peak_ms"]
        if np.isfinite(u).any():
            cards.append((f"{k} max air velocity", *fmt(float(np.nanmax(u)), "m/s", 2),
                          f"at {A['freqs'][int(np.nanargmax(u))]:.0f} Hz"))
    eff = A["acoustic"]["efficiency_pct"]
    cards.append(("Peak efficiency", *fmt(float(np.nanmax(eff)), "%", 2), f"at {A['freqs'][int(np.nanargmax(eff))]:.0f} Hz"))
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
    GraphDef("spin", "Spinorama (CTA-2034)", "Directivity", g_spin, blurb="LW, ER, SP, PIR, DI curves"),
    GraphDef("er", "Early reflections", "Directivity", g_er),
    GraphDef("di", "Directivity index", "Directivity", g_di),
    GraphDef("power", "Sound power", "Directivity", g_power, needs="sphere"),
    GraphDef("beam", "Beamwidth (−6 dB)", "Directivity", g_beam),
    GraphDef("hmap", "Horizontal polar map", "Directivity", g_hmap, "map"),
    GraphDef("vmap", "Vertical polar map", "Directivity", g_vmap, "map"),
    GraphDef("polar_h", "Horizontal polar plot", "Directivity", g_polar_h, "polar", freq_param=True),
    GraphDef("polar_v", "Vertical polar plot", "Directivity", g_polar_v, "polar", freq_param=True),
    GraphDef("z", "Impedance", "Electrical", g_z, blurb="Magnitude and phase"),
    GraphDef("nyquist", "Impedance locus (R + jX)", "Electrical", g_nyquist),
    GraphDef("current", "Current", "Electrical", g_current),
    GraphDef("epower", "Power", "Electrical", g_epower),
    GraphDef("eff", "Efficiency", "Electrical", g_eff),
    GraphDef("x", "Cone excursion", "Mechanical", g_x, blurb="Peak excursion vs Xmax"),
    GraphDef("v", "Cone velocity", "Mechanical", g_v),
    GraphDef("acc", "Cone acceleration", "Mechanical", g_acc),
    GraphDef("port_v", "Port air velocity", "Ports & lines", g_port_v, needs="port"),
    GraphDef("port_mach", "Port Mach number", "Ports & lines", g_port_mach, needs="port"),
    GraphDef("port_cone", "Port vs total output", "Ports & lines", g_port_vs_cone, needs="port"),
    GraphDef("line_p", "Line pressure map", "Ports & lines", g_line_p, "map", needs="line"),
    GraphDef("line_u", "Line velocity map", "Ports & lines", g_line_u, "map", needs="line"),
    GraphDef("interior", "Interior pressure", "Ports & lines", g_interior, needs="point"),
    GraphDef("maxspl", "Maximum SPL", "Limits", g_maxspl, blurb="Excursion, thermal and port limits"),
    GraphDef("vmax", "Maximum drive voltage", "Limits", g_vmax),
    GraphDef("impulse", "Impulse response", "Time domain", g_impulse),
    GraphDef("step", "Step response", "Time domain", g_step),
    GraphDef("etc", "Energy-time curve", "Time domain", g_etc),
    GraphDef("csd", "Waterfall (CSD)", "Time domain", g_csd, "waterfall"),
    GraphDef("csd_map", "Spectral decay map", "Time domain", g_csd_map, "map"),
    GraphDef("csd3d", "Waterfall (3D)", "3D field", g_csd3d, "surface3d", "Spectral decay as a 3D landscape"),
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


def available(gd: GraphDef, ds) -> bool:
    if ds is None:
        return False
    A = ds.A
    if gd.needs == "sphere":
        return "balloon_spl" in A["directivity"]
    if gd.needs == "port":
        return bool(A["ports"])
    if gd.needs == "line":
        return any(p["kind"] == "line" for p in A["probes"].values())
    if gd.needs == "point":
        return any(p["kind"] == "point" for p in A["probes"].values())
    if gd.needs == "measure":
        return "measure" in A
    if gd.needs == "movie":
        return bool(ds.A.get("has_movie"))
    if gd.needs == "modes":
        return len(A.get("modes", {}).get("freqs", [])) > 0
    return True


# measurement graphs (the Measure workspace): looked up by id like the others, but not in the simulation catalogue
from .mgraphs import MEASURE_CATALOG  # noqa: E402
BY_ID.update({g.id: g for g in MEASURE_CATALOG})
