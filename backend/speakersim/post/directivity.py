"""Directivity exports for room-acoustics and research tools: AES69 SOFA (FreeFieldDirectivityTF) and the CLF2 v2
text format (Common Loudspeaker Format), plus readers used to check them.

Both start from an evaluated run (`evaluate()` output): the on-axis point, the horizontal and vertical orbits and
the full-sphere set, all normalised to 1 m. Directions are given in the speaker's own frame, the one SOFA and CLF
share: x forward (on axis), y to the speaker's LEFT (the listener's right when facing it), z up.

SOFA keeps the run's own directions and frequencies (complex pressure, nothing interpolated). CLF needs a fixed
5-degree grid and 1/3-octave bands, so the values are band averages (power for the level, complex average for the
phase) interpolated over the sphere; how fine the run's sphere is sets how much detail survives (see `clf_check`).

CLF note (decision D8, docs/PLAN.md): the text format is openly published and other software writes it; the binary
CF1 / CF2 files can only be made by the CLF group's registered reader (CLF.exe), which stamps the author's key and
is meant for measured data. SimCaste writes the text format only and labels it as simulated.
"""
from __future__ import annotations

import datetime as _dt
from pathlib import Path

import numpy as np

from ..constants import C0, P_REF

# ------------------------------------------------------------------ directions
def fibonacci_local(n: int) -> np.ndarray:
    """The run's sphere points in the local frame (x forward, y left, z up): the same quasi-uniform Fibonacci set
    fem.simulation.Observation.sphere_dirs makes (there in the global frame)."""
    if n <= 0:
        return np.zeros((0, 3))
    k = np.arange(n) + 0.5
    z = 1 - 2 * k / n
    phi = np.pi * (1 + 5 ** 0.5) * k
    r = np.sqrt(1 - z * z)
    return np.c_[r * np.cos(phi), r * np.sin(phi), z]


def observation_set(res: dict):
    """(dirs (R, 3) local unit vectors, p (R, nf) complex Pa at 1 m, labels): on axis, the orbits and the sphere,
    with repeated directions (the orbits' 0 degrees) taken once."""
    if res.get("planes"):
        raise ValueError("This run has room boundaries (a floor or walls): directivity exports need free space.")
    a = np.radians(np.asarray(res.get("angles", []), float))
    dirs = [np.array([[1.0, 0.0, 0.0]])]
    vals = [np.asarray(res["on_axis"])[None, :]]
    labels = ["on axis"]
    if len(a):
        dirs += [np.c_[np.cos(a), np.sin(a), 0 * a], np.c_[np.cos(a), 0 * a, np.sin(a)]]
        vals += [np.asarray(res["horizontal"]), np.asarray(res["vertical"])]
        deg = np.degrees(a)
        labels += [f"horizontal {d:g}" for d in deg] + [f"vertical {d:g}" for d in deg]
    sph = res.get("sphere")
    if sph is not None and len(sph):
        dirs.append(fibonacci_local(len(sph)))
        vals.append(np.asarray(sph))
        labels += [f"sphere {i}" for i in range(len(sph))]
    D = np.vstack(dirs)
    P = np.vstack(vals)
    keep, seen = [], []
    for i, d in enumerate(D):
        if any(np.dot(d, s) > 1 - 1e-9 for s in seen):
            continue
        seen.append(d)
        keep.append(i)
    return D[keep], P[keep], [labels[i] for i in keep]


def sphere_spacing_deg(n_points: int) -> float:
    """Typical angle between neighbouring points of a quasi-uniform set of n points on the sphere."""
    return float(np.degrees(np.sqrt(4 * np.pi / max(n_points, 1))))


# ------------------------------------------------------------------ SOFA (AES69) FreeFieldDirectivityTF
# required (m) / read-only required (rm) attributes and variables of FreeFieldDirectivityTF 1.1 (SOFA 2.1,
# AES69-2022), from the convention table at sofaconventions.org: name -> (dimensions, default)
SOFA_GLOBAL = {
    "Conventions": "SOFA", "Version": "2.1", "SOFAConventions": "FreeFieldDirectivityTF",
    "SOFAConventionsVersion": "1.1", "DataType": "TF", "RoomType": "free field", "Title": None,
    "DateCreated": None, "DateModified": None, "APIName": None, "APIVersion": None, "AuthorContact": None,
    "Organization": None, "License": None, "DatabaseName": None, "SourceType": None, "SourceManufacturer": None,
}
SOFA_FIXED = ("Conventions", "Version", "SOFAConventions", "SOFAConventionsVersion", "DataType")
SOFA_VARIABLES = {
    "ListenerPosition": (("I", "C"), {"Type": "cartesian", "Units": "metre"}),
    "ListenerView": (("I", "C"), {"Type": "cartesian", "Units": "metre"}),
    "ListenerUp": (("I", "C"), {}),
    "ReceiverPosition": (("R", "C"), {"Type": "spherical", "Units": "degree, degree, metre"}),
    "SourcePosition": (("I", "C"), {"Type": "cartesian", "Units": "metre", "Reference": None}),
    "SourceView": (("I", "C"), {"Type": "cartesian", "Units": "metre", "Reference": None}),
    "SourceUp": (("I", "C"), {"Reference": None}),
    "EmitterPosition": (("E", "C"), {"Type": "cartesian", "Units": "metre"}),
    "Data.Real": (("M", "R", "N"), {}),
    "Data.Imag": (("M", "R", "N"), {}),
    "N": (("N",), {"LongName": "frequency", "Units": "hertz"}),
}


def _spherical(d: np.ndarray) -> np.ndarray:
    """(azimuth deg, elevation deg, radius m = 1) of local unit vectors; azimuth counter-clockwise from the front
    towards the speaker's left (+y), elevation up."""
    az = np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 360.0
    el = np.degrees(np.arcsin(np.clip(d[:, 2], -1, 1)))
    return np.c_[az, el, np.ones(len(d))]


def write_sofa(path, f, dirs, P, *, title, descriptions=None, source_type="loudspeaker", manufacturer="",
               organization="", author_contact="", comment="", source_reference="", app_version="") -> Path:
    """A FreeFieldDirectivityTF file: P (M, R, N) complex pressure (Pa at 1 m) at directions dirs (R, 3, local
    frame) and frequencies f (N). Written as netCDF-4 (HDF5) through h5netcdf, as AES69 requires."""
    import h5netcdf
    P = np.asarray(P, complex)
    if P.ndim == 2:
        P = P[None]
    M, R, N = P.shape
    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    desc = list(descriptions or [""] * M)
    S = max([len(s) for s in desc] + [1])
    with h5netcdf.File(str(path), "w") as h:
        h.dimensions = {"I": 1, "C": 3, "M": M, "R": R, "E": 1, "N": N, "S": S}
        g = {"Conventions": "SOFA", "Version": "2.1", "SOFAConventions": "FreeFieldDirectivityTF",
             "SOFAConventionsVersion": "1.1", "DataType": "TF", "RoomType": "free field", "Title": title,
             "DateCreated": now, "DateModified": now, "APIName": "SimCaste SOFA writer (h5netcdf)",
             "APIVersion": app_version or "1", "AuthorContact": author_contact, "Organization": organization,
             "License": "No license provided, ask the author for permission", "DatabaseName": "SimCaste",
             "SourceType": source_type, "SourceManufacturer": manufacturer,
             "ApplicationName": "SimCaste", "ApplicationVersion": app_version,
             "Comment": comment, "Origin": "simulation (SimCaste), not a measurement",
             "History": "", "References": "", "Description": ""}
        for k, v in g.items():
            h.attrs[k] = str(v)

        def var(name, dims, data, attrs=None, dtype="f8"):
            v = h.create_variable(name, dims, dtype)
            v[...] = data
            for k, val in (attrs or {}).items():
                v.attrs[k] = val
            return v
        var("ListenerPosition", ("I", "C"), [[0.0, 0.0, 0.0]], {"Type": "cartesian", "Units": "metre"})
        var("ListenerView", ("I", "C"), [[1.0, 0.0, 0.0]], {"Type": "cartesian", "Units": "metre"})
        var("ListenerUp", ("I", "C"), [[0.0, 0.0, 1.0]])
        var("ReceiverPosition", ("R", "C"), _spherical(np.asarray(dirs, float)),
            {"Type": "spherical", "Units": "degree, degree, metre"})
        var("SourcePosition", ("I", "C"), [[0.0, 0.0, 0.0]],
            {"Type": "cartesian", "Units": "metre",
             "Reference": source_reference or "the run's acoustic reference point (on the listening axis)"})
        var("SourceView", ("I", "C"), [[1.0, 0.0, 0.0]],
            {"Type": "cartesian", "Units": "metre", "Reference": "the listening axis (on axis, forward)"})
        var("SourceUp", ("I", "C"), [[0.0, 0.0, 1.0]], {"Reference": "the speaker's up direction"})
        var("EmitterPosition", ("E", "C"), [[0.0, 0.0, 0.0]], {"Type": "cartesian", "Units": "metre"})
        var("N", ("N",), np.asarray(f, float), {"LongName": "frequency", "Units": "hertz"})
        var("Data.Real", ("M", "R", "N"), P.real)
        var("Data.Imag", ("M", "R", "N"), P.imag)
        chars = np.zeros((M, S), "S1")
        for m, s in enumerate(desc):
            b = s.encode("utf-8", "replace")[:S]
            chars[m, :len(b)] = np.frombuffer(b, "S1")
        var("Descriptions", ("M", "S"), chars, dtype="S1")
    return Path(path)


def read_sofa(path) -> dict:
    """{"attrs": global attributes, "vars": {name: array}, "var_attrs": {name: attrs}, "dims": {name: size}} of a
    SOFA file (h5netcdf)."""
    import h5netcdf
    out = {"attrs": {}, "vars": {}, "var_attrs": {}, "dims": {}}
    with h5netcdf.File(str(path), "r") as h:
        out["attrs"] = {k: (v.decode() if isinstance(v, bytes) else v) for k, v in h.attrs.items()}
        out["dims"] = {k: int(d.size) for k, d in h.dimensions.items()}
        for name, v in h.variables.items():
            out["vars"][name] = np.asarray(v[...])
            out["var_attrs"][name] = {k: (a.decode() if isinstance(a, bytes) else a) for k, a in v.attrs.items()}
            out.setdefault("var_dims", {})[name] = tuple(v.dimensions)
    return out


def sofa_check(path) -> list[str]:
    """Problems against the FreeFieldDirectivityTF 1.1 convention's required entries (empty = conforms): global
    attributes present (and the fixed ones with their fixed values), required variables with the right dimensions
    and attributes, dimension sizes consistent with the data."""
    s = read_sofa(path)
    bad = []
    for k, val in SOFA_GLOBAL.items():
        if k not in s["attrs"]:
            bad.append(f"missing global attribute {k}")
        elif k in SOFA_FIXED and str(s["attrs"][k]) != val:
            bad.append(f"global attribute {k} = {s['attrs'][k]!r}, convention requires {val!r}")
    for d, n in (("I", 1), ("C", 3)):
        if s["dims"].get(d) != n:
            bad.append(f"dimension {d} must be {n}")
    for name, (dims, attrs) in SOFA_VARIABLES.items():
        if name not in s["vars"]:
            bad.append(f"missing variable {name}")
            continue
        if s["var_dims"][name] != dims:
            bad.append(f"variable {name} has dimensions {s['var_dims'][name]}, convention: {dims}")
        for a, val in attrs.items():
            if a not in s["var_attrs"][name]:
                bad.append(f"variable {name} lacks attribute {a}")
            elif val is not None and str(s["var_attrs"][name][a]) != val:
                bad.append(f"{name}:{a} = {s['var_attrs'][name][a]!r}, convention: {val!r}")
    if "Data.Real" in s["vars"] and "N" in s["vars"]:
        if s["vars"]["Data.Real"].shape[-1] != len(s["vars"]["N"]):
            bad.append("Data and N lengths differ")
    return bad


def sofa_data(path):
    """(f, dirs (R, 3) local unit vectors, P (M, R, N) complex) back from a SOFA file."""
    s = read_sofa(path)
    rp = s["vars"]["ReceiverPosition"]
    az, el = np.radians(rp[:, 0]), np.radians(rp[:, 1])
    dirs = np.c_[np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)]
    return s["vars"]["N"], dirs, s["vars"]["Data.Real"] + 1j * s["vars"]["Data.Imag"]


# ------------------------------------------------------------------ 1/3-octave bands
def third_octave_centres(lo=25.0, hi=20000.0) -> tuple[np.ndarray, list]:
    """(exact centres 1000 * 2^(k/3), nominal labels) from lo to hi."""
    nominal = [25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000,
               2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000]
    k = np.arange(-16, 14)
    exact = 1000.0 * 2.0 ** (k / 3)
    sel = [(e, n) for e, n in zip(exact, nominal) if lo * 0.99 <= n <= hi * 1.01]
    return np.array([e for e, _ in sel]), [n for _, n in sel]


def band_average(f, X, fc, power=True):
    """X (..., nf) averaged over each 1/3-octave band (log-uniform weights, 32 points per band interpolated on the
    run's grid): power (mean |X|^2) or complex (mean X). NaN where a band is not covered by the run."""
    f = np.asarray(f, float)
    X = np.asarray(X)
    lf = np.log(f)
    out = np.full(X.shape[:-1] + (len(fc),), np.nan, complex if not power else float)
    flat = X.reshape(-1, X.shape[-1])
    for b, c in enumerate(fc):
        lo, hi = c * 2 ** (-1 / 6), c * 2 ** (1 / 6)
        if lo < f[0] * 0.999 or hi > f[-1] * 1.001:
            continue
        g = np.log(np.geomspace(lo, hi, 32))
        if power:
            q = np.abs(flat) ** 2
            v = np.array([np.interp(g, lf, row) for row in q]).mean(axis=1)
        else:
            v = np.array([np.interp(g, lf, row.real) + 1j * np.interp(g, lf, row.imag) for row in flat]).mean(axis=1)
        out.reshape(-1, len(fc))[:, b] = v
    return out


# ------------------------------------------------------------------ CLF2 v2 text
CLF_ARCS = np.arange(0, 360, 5)          # rotation (arc) angles, default order: 0 top, 90 left, 180 bottom, 270 right
CLF_POINTS = np.arange(0, 181, 5)        # along each arc, 0 = on axis (front) ... 180 = rear


def clf_grid() -> np.ndarray:
    """(72, 37, 3) local unit vectors of the CLF2 balloon grid (Fig. 1 of the CLF specification: arcs counter-
    clockwise as seen from the rear, starting at the top)."""
    ph = np.radians(CLF_ARCS)[:, None]
    th = np.radians(CLF_POINTS)[None, :]
    return np.stack([np.cos(th) + 0 * ph, np.sin(th) * np.sin(ph), np.sin(th) * np.cos(ph)], axis=-1)


def _interp_sphere(dirs, values, targets):
    """Smooth interpolation of values (R, k) given at unit vectors dirs onto targets (T, 3): thin-plate RBF in 3D
    (exact at the given points)."""
    from scipy.interpolate import RBFInterpolator
    rbf = RBFInterpolator(np.asarray(dirs, float), np.asarray(values, float), kernel="thin_plate_spline",
                          degree=1)
    return rbf(np.asarray(targets, float))


def clf_check(res: dict) -> list[str]:
    """Why a run cannot give a useful CLF balloon (empty = fine), in words for the export dialog."""
    out = []
    if res.get("planes"):
        out.append("The run has room boundaries; a CLF balloon needs free space.")
    sph = res.get("sphere")
    n = 0 if sph is None else len(sph)
    if n == 0:
        out.append("The run has no full-sphere directions (Simulation ▸ sphere points). Without them only the two "
                   "orbits are known and the balloon between them would be guessed.")
    elif n < 600:
        out.append(f"The run's {n} sphere points are about {sphere_spacing_deg(n):.0f}° apart; CLF uses a 5° grid, "
                   "so finer detail is smoothed. Use 1000 or more sphere points for CLF.")
    f = np.asarray(res["freqs"], float)
    if f[-1] < 18000:
        out.append(f"The run stops at {f[-1]:.0f} Hz; CLF bands above that are left out (the top band is "
                   f"{third_octave_centres(50, f[-1] / 2 ** (1 / 6))[1][-1] if f[-1] > 56 else '-'} Hz).")
    return out


def clf_balloon(res: dict, bands_fc=None, phase=True):
    """Band-averaged balloon on the CLF grid: (fc, nominal, mag_db (B, 72, 37) relative to on axis, phase_deg or
    None, axis_power (B,) on-axis band power, axis_complex (B,) on-axis sensitivity without the 1 m flight time)."""
    f = np.asarray(res["freqs"], float)
    if bands_fc is None:
        lo = max(50.0, f[0] * 2 ** (1 / 6))
        hi = f[-1] / 2 ** (1 / 6)
        fc, nom = third_octave_centres(lo, min(hi, 20000.0))
    else:
        fc, nom = bands_fc
    dirs, P, _ = observation_set(res)
    ax = P[0]
    with np.errstate(divide="ignore", invalid="ignore"):
        rel = P / np.where(np.abs(ax) > 0, ax, 1e-30)[None, :]
    pw = band_average(f, P, fc, power=True)                  # (R, B)
    grid = clf_grid().reshape(-1, 3)
    ldb = 10 * np.log10(np.maximum(pw / pw[:1], 1e-12))     # relative to on axis, dB
    mag = _interp_sphere(dirs, ldb, grid).T.reshape(len(fc), len(CLF_ARCS), len(CLF_POINTS))
    mag[:, :, 0] = 0.0                                       # the on-axis point is the reference
    ph = None
    if phase:
        cavg = band_average(f, rel, fc, power=False)          # complex smoothing of H / H_axis
        ri = _interp_sphere(dirs, np.c_[cavg.real, cavg.imag], grid)
        nb = len(fc)
        c = (ri[:, :nb] + 1j * ri[:, nb:]).T.reshape(nb, len(CLF_ARCS), len(CLF_POINTS))
        ph = np.degrees(np.angle(c))
        ph[:, :, 0] = 0.0
    s1 = ax * np.exp(1j * 2 * np.pi * f / C0)              # S = H / (e^-jkr / r) at r = 1 m: no 1 m flight time
    axc = band_average(f, s1[None, :], fc, power=False)[0]
    return np.asarray(fc), list(nom), mag, ph, pw[0], axc


def _fmt(v, nd=2):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return "<nodata>"
    return f"{v:.{nd}f}"


def write_clf_text(path, *, model, manufacturer="", description="", bands, sensitivity, sensitivity_phase=None,
                   impedance=None, axial=None, balloon, balloon_phase=None, kind="passive", active_info="",
                   note="", impedance_info="", voltage=2.83, website="", weight=None, max_input=None) -> Path:
    """A CLF2 v2 text file (TAB-separated, CR LF lines) as section 12.2 of the CLF specification lays out.
    bands: nominal 1/3-octave centres (MINBAND..MAXBAND); sensitivity, impedance: per band; axial: 30 values
    25 Hz..20 kHz (None = <nodata>); balloon (B, 72, 37) dB relative to on axis; balloon_phase in degrees or None;
    max_input: ("power", W, info) or ("voltage", Vrms, info) or None (<nodata>)."""
    T = "\t"
    lines = []

    def row(*cells):
        lines.append(T.join(str(c) for c in cells))
    nb = len(bands)
    row("<CLF2>")
    row("<VERSION>", 2)
    row("<MODELNAME>", model or "#")
    row("<PART>", 1, "<OF>", 1, "<INFO>", "Complete speaker")
    row("<INFOFILE>", "#")
    row("<MANUFACTURER>", manufacturer or "#")
    row("<WEB-SITE>", website or "#")
    row("<DESCRIPTION>", (description or "#")[:256])
    row("<COLORS>", "#")
    row("<MOUNTING>", "#")
    row("<WEIGHT>", f"{weight:g}" if weight else "#")
    row("<MINBAND>", bands[0])
    row("<MAXBAND>", bands[-1])
    row("<PHASEDATA>", "<yes>" if balloon_phase is not None else "<no>", "<UNIT>", "<deg>")
    row("<MEASUREMENT-CONTACT>", "#")
    row("<MEASUREMENT-EMAIL>", "#")
    row("<MEASUREMENT-DATE>", _dt.date.today().strftime("%Y-%b-%d").upper())
    row("<MEASUREMENT-NOTE>", (note or "Simulated with SimCaste (not measured)").replace(T, " ")[:256])
    row("<MEASUREMENT-ENVIRONMENT>", "simulation, free field (anechoic)")
    row("<MEASUREMENT-DISTANCE>", 1)
    row("<MEASUREMENT-INPUTVOLTAGE>", *[f"{voltage:g}"] * nb)
    if kind == "active":
        row("<TYPE>", "<active>", "<INFO>", (active_info or "active crossover (DSP) before the amplifiers")[:256])
    else:
        row("<TYPE>", "<passive>")
    row("<SENSITIVITY>", *[_fmt(v) for v in sensitivity])
    if balloon_phase is not None:
        row("<SENSITIVITY-PHASE>", *[_fmt(v) for v in sensitivity_phase])
    row("<SENSITIVITY-INFO>", f"Simulated SPL at 1 m for {voltage:g} V (1/3-octave power average)")
    if balloon_phase is not None:
        row("<FILTER>", "<no>")
    if impedance is not None:
        row("<IMPEDANCE>", *[_fmt(v) for v in impedance])
        row("<IMPEDANCE-INFO>", impedance_info or "Simulated, 1/3-octave average of |Z|")
    else:
        row("<IMPEDANCE>", *["<nodata>"] * nb)
        row("<IMPEDANCE-INFO>", "Not available for this run")
    if max_input:
        what, val, info = max_input
        row(f"<TOTMAXINPUT>", f"<{what}>", f"{val:g}", "<METHOD>", "<custom>", "<INFO>", (info or "#")[:256])
        row("<CUSTOM-SPECTRUM>", *["0"] * 30)
    else:
        row("<TOTMAXINPUT>", "<power>", "<nodata>", "<METHOD>", "<custom>", "<INFO>",
            "Not rated: a simulation does not test power handling")
        row("<CUSTOM-SPECTRUM>", *["0"] * 30)
    row("<RADIATION>", "<fullsphere>")
    row("<AXIAL-SPECTRUM>", *[_fmt(v) for v in (axial if axial is not None else [None] * 30)])
    row("<AXIAL-SPECTRUM-INFO>", f"Simulated on-axis SPL at 1 m for {voltage:g} V")
    row("<BALLOON-SYMMETRY>", "<none>")
    row("<BALLOON-ARC-ORDER>", "<default>", "<ROTATE>", 0)
    row("<BALLOON-REF>", "<relative>", "<SIGN>", "<actual>")
    for b in range(nb):
        row("<BAND>", bands[b], "#Magnitude", "(dB)")
        for k in range(len(CLF_ARCS)):
            row(*[f"{v:.2f}" for v in balloon[b, k]])
        row()
        if balloon_phase is not None:
            row("<PHASE>")
            for k in range(len(CLF_ARCS)):
                row(*[f"{v:.2f}" for v in balloon_phase[b, k]])
            row()
    row("<CLF2END>")
    data = ("\r\n".join(lines) + "\r\n").encode("latin-1", "replace")
    Path(path).write_bytes(data)
    return Path(path)


def read_clf_text(path) -> dict:
    """The parts of a CLF2 text file SimCaste writes (and the CLF samples use): {"fields": {LABEL: [values]},
    "bands": [...], "balloon": (B, 72, 37) dB, "phase": (B, 72, 37) or None}. Balloon symmetry 'none', default arc
    order, no rotation."""
    fields, bands, mags, phs = {}, [], [], []
    cur, target = None, None
    for raw in Path(path).read_text(encoding="latin-1").splitlines():
        cells = [c.strip() for c in raw.split("\t")]
        while cells and cells[-1] == "":
            cells.pop()
        if not cells or not cells[0]:
            continue
        head = cells[0].upper()
        if head == "<BAND>":
            bands.append(float(cells[1]))
            cur = []
            mags.append(cur)
            target = "mag"
            continue
        if head == "<PHASE>" and target == "mag":
            cur = []
            phs.append(cur)
            target = "phase"
            continue
        if head.startswith("<"):
            target = None
            vals = [c for c in cells[1:] if not c.startswith("#")]
            fields[head.strip("<>")] = vals
            continue
        if target:
            cur.append([float(c.replace(",", ".")) for c in cells if not c.startswith("#")])
    bal = np.array(mags, float) if mags else None
    ph = np.array(phs, float) if phs else None
    return {"fields": fields, "bands": bands, "balloon": bal, "phase": ph}


def balloon_metrics(mag_db: np.ndarray) -> dict:
    """DI (dB) and -6 dB beamwidths (degrees, horizontal and vertical) of one band's CLF balloon (72, 37) dB rel.
    on axis: DI from the power average over the sphere (sin-theta weights on the arc grid), widths from the
    horizontal (arcs 90 / 270) and vertical (arcs 0 / 180) arcs, interpolated to the -6 dB crossing."""
    th = np.radians(CLF_POINTS)
    w = np.sin(th)
    w[0] = w[-1] = (1 - np.cos(np.radians(2.5))) / np.radians(5.0)   # polar caps (area of a 2.5-degree cap per arc)
    p = 10 ** (np.asarray(mag_db) / 10)
    mean = float((p * w[None, :]).sum() / (w.sum() * p.shape[0]))
    di = -10 * np.log10(mean)

    def half(arc):
        lv = mag_db[arc]
        below = np.nonzero(lv <= -6.0)[0]
        if not len(below):
            return 180.0
        i = int(below[0])
        if i == 0:
            return 0.0
        a, b = lv[i - 1], lv[i]
        return float(CLF_POINTS[i - 1] + 5.0 * (-6.0 - a) / (b - a))
    k = {int(a): i for i, a in enumerate(CLF_ARCS)}
    return {"di": di, "hor": half(k[90]) + half(k[270]), "ver": half(k[0]) + half(k[180])}


def clf_from_res(res: dict, path, *, model, manufacturer="", description="", kind="passive", note="",
                 impedance=None, impedance_info="", phase=True, voltage=2.83, drive_voltage=None,
                 max_input=None) -> dict:
    """Write a CLF2 v2 text file from an evaluated run. The response is scaled from the run's drive voltage to
    `voltage` (CLF's standard input, 2.83 V). impedance: complex |Z| curve on the run's grid (or None).
    Returns {"path", "bands", "notes"}."""
    f = np.asarray(res["freqs"], float)
    v0 = float(drive_voltage or voltage)
    scale = voltage / v0
    r = dict(res)
    fc, nom, mag, ph, axp, axc = clf_balloon(r, phase=phase)
    sens = 10 * np.log10(np.maximum(axp * scale ** 2, 1e-30) / P_REF ** 2)
    sph = np.degrees(np.angle(axc)) if phase else None
    afc, _ = third_octave_centres(25, 20000)
    ax_full = band_average(f, np.asarray(res["on_axis"])[None, :] * scale, afc, power=True)[0]
    axial = [None if not np.isfinite(v) else 10 * np.log10(max(v, 1e-30) / P_REF ** 2) for v in ax_full]
    imp = None
    if impedance is not None:
        zz = band_average(f, np.abs(np.asarray(impedance))[None, :], fc, power=True)[0]
        imp = np.sqrt(zz)
    write_clf_text(path, model=model, manufacturer=manufacturer, description=description, bands=nom,
                   sensitivity=sens, sensitivity_phase=sph, impedance=imp, axial=axial, balloon=mag,
                   balloon_phase=ph, kind=kind, note=note, impedance_info=impedance_info, voltage=voltage,
                   max_input=max_input)
    return {"path": Path(path), "bands": nom, "notes": clf_check(res)}


# ------------------------------------------------------------------ from a project run
def _run_context(doc, run_id, lib=None):
    """(res, drive voltage, 'passive' | 'active', impedance curve or None, impedance info, max input or None) of
    a stored run with the current drive and crossover."""
    from ..drivers import DriverLibrary
    from ..project.pipeline import evaluate_inputs, run_inputs
    lib = lib or DriverLibrary()
    inputs = run_inputs(doc, run_id, lib)
    res = evaluate_inputs(*inputs)
    _sweep, drv, dr, _ch, insts = inputs
    xo = doc.project.crossover or {}
    xtype = xo.get("type") if xo.get("channels") else None
    live = [k for k, d in enumerate(drv) if getattr(d, "kind", "") != "passive"]
    volts = [float(dr[k].voltage) for k in live] or [2.83]
    imp, info = None, ""
    if res.get("amp_impedance") is not None:
        imp, info = res["amp_impedance"], "Simulated: what the amplifier sees through the passive crossover"
    elif len(live) == 1:
        lab = insts[live[0]].label
        imp = res["drivers"].get(lab, {}).get("impedance")
        info = f"Simulated impedance of {lab}"
    elif res.get("channels"):
        name, c = next(iter(res["channels"].items()))
        imp, info = c.get("impedance"), f"Simulated impedance of the {name} channel (each channel has its own amp)"
    max_in = None
    rating = getattr(drv[live[0]], "power_aes", None) if len(live) == 1 else None
    if rating:
        max_in = ("power", float(rating), "The driver's datasheet AES power rating; the speaker was not tested")
    return res, volts[0], ("active" if xtype and xtype != "passive" else "passive"), imp, info, max_in


def write_clf_run(doc, run_id, path, *, lib=None, phase=True, manufacturer="", description="") -> dict:
    """CLF2 v2 text file of a stored run (whole speaker, current drive and crossover)."""
    res, v0, kind, imp, info, max_in = _run_context(doc, run_id, lib)
    return clf_from_res(res, path, model=doc.project.name, manufacturer=manufacturer, description=description,
                        kind=kind, note="Simulated with SimCaste (not measured)", impedance=imp,
                        impedance_info=info, phase=phase, drive_voltage=v0, max_input=max_in)


def write_sofa_run(doc, run_id, path, *, lib=None, per_driver=False, organization="") -> Path:
    """SOFA FreeFieldDirectivityTF file of a stored run: measurement 1 = the whole speaker (current drive and
    crossover), then (per_driver) each electrically driven source alone at 2.83 V."""
    from ..project.pipeline import evaluate_run
    res = evaluate_run(doc, run_id, lib)
    dirs, P, _ = observation_set(res)
    data, desc = [P], ["whole speaker (current drive and crossover)"]
    if per_driver:
        from .exchange import driver_responses
        per = driver_responses(doc, run_id, lib)
        for lab in per["_labels"]:
            if lab in per:
                data.append(observation_set(per[lab])[1])
                desc.append(f"{lab} alone, 2.83 V, no filters")
    return write_sofa(path, res["freqs"], dirs, np.array(data), title=doc.project.name, descriptions=desc,
                      organization=organization,
                      comment="Complex sound pressure (Pa, rms) at 1 m from the acoustic reference point; "
                              "time convention e^(+j omega t); frame x forward, y left, z up.")
