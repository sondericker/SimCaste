"""Solver engines and how they share the frequency range (SweepSettings.engines / .exterior / .fem_fmax).

    f_min ── 3D FEM ──┬── fem_fmax ── (above the 3D FEM range) ──────────────────────────── f_max
                      │  inside the box:  1D box & line model up to line.fmax (lumped/boxmodel.py)
                      │  radiation:       BEM up to bem.fmax (fem/bem.py), then the baffled piston (fem/analytic.py)
    eigenmodes (box resonances) from the 3D model, up to modes.fmax (fem/modes.py)

Every engine produces the same per-source transfer arrays as the FEM (Za, D, H, probe rows G), so all graphs work
unchanged. Neighboring engines are blended in log frequency over a band of x/1.12 ... x*1.12.

Inside the box (above the 3D FEM range) the 1D model gives the load each cone sees from inside and the volume velocity
leaving every port / mouth; the radiation engine turns the cone fronts and the openings into sound outside. For
designs whose driver sits inside the box (bandpass, para-flex) the 1D model is the only way sound gets out above
the 3D FEM range, so it always runs there.
"""
from __future__ import annotations

import logging

import numpy as np

log = logging.getLogger("speakersim.engines")
BLEND = 1.12
LINE_TYPES = ("sealed", "ported", "bandpass4", "tl", "paraflex")
INTERNAL_TYPES = ("bandpass4", "paraflex")
DEFAULTS = {"preset": "fast", "line": {"on": False, "fmax": 0.0}, "bem": {"on": False, "fmax": 0.0},
            "modes": {"on": False, "fmax": 0.0, "count": 12},
            # transient solver: top (0 = the sweep's stop; above it the baffled piston), window length, resonance
            # continuation, dispersion-corrected transform, box damping, cube size, 3D fields and the time movie
            "fdtd": {"top": 0.0, "window": "standard", "continuation": True, "warp": True, "damping": True,
                     "cube": "auto", "fields": True, "movie": True}}
FDTD_WINDOWS = {"fast": (0.010, "Fast (10 ms)"), "standard": (0.015, "Standard (15 ms)"),
                "sharp": (0.030, "Sharp resonances (30 ms)")}
FDTD_CUBES = {"draft": (1.4, "Draft (bigger cubes, ~3x faster)"), "auto": (1.0, "Automatic (9.5 per wavelength)"),
              "fine": (0.8, "Fine (smaller cubes, ~2.5x slower)")}
FDTD_GAP_CUBES = 4       # a loading device's narrowest gap must be at least this many transient-solver cubes across
FDTD_GAP_MIN_H = 0.0015  # ...but cubes no smaller than this (memory and time); finer gaps get a warning
SEAM_RANGE = 1.5          # the smart seam may move down to cut / 1.5 where the engines agree best
# solver configurations (the Simulate page offers these; each sets which engines run above the 3D FEM range)
PRESETS = {
    "instant": ("Instant (1D network / baffled piston)", "No 3D at all: the box, ports and lines as a 1D network and "
                "each cone as a piston on its baffle. Seconds, like the classic box calculators but with standing "
                "waves", True, False),
    "fast": ("Fast (3D FEM / baffled piston)", "Recommended: the 3D FEM simulation, then each cone as a piston on its "
                                                      "baffle", False, False),
    "lines": ("Ports & lines (3D FEM / 1D duct network / baffled piston)", "3D FEM, then the 1D box & line model for ports and lines, plus the baffled piston",
              True, False),
    "detail": ("Full detail (3D FEM / 1D duct network / BEM / baffled piston)", "3D FEM, then the 1D box & line model and BEM radiation from the real cabinet shape "
               "(slower)", True, True),
    "fdtd": ("Transient (3D FEM / FDTD to the top)", "3D FEM in the bass, then the time-domain solver (3D too) (NVIDIA GPU, or all CPU cores) for the "
             "whole cabinet up to the top: box resonances, ports, slots and diffraction included", False, False),
    "all3d": ("All 3D FEM (over the full band)", "The full 3D FEM simulation over the whole range: the most exact, much slower at high "
              "frequencies", False, False),
}


def settings(project) -> dict:
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULTS.items()}
    for k, v in (getattr(project.sweep, "engines", None) or {}).items():
        if k == "fdtd" and not (isinstance(v, dict) and v.get("expert")):
            # the transient solver's settings are automatic (the Simulate page has no controls for them); values
            # saved by older versions (e.g. a 3 kHz top, which meant coarse cubes) are ignored. Scripts and tools
            # can still set them with "expert": True.
            continue
        if k in out and isinstance(v, dict):
            out[k].update(v)
        elif k == "preset" and v in PRESETS:
            out["preset"] = v
    if out["fdtd"]["window"] not in FDTD_WINDOWS:
        out["fdtd"]["window"] = "standard"
    if out["fdtd"]["cube"] not in FDTD_CUBES:
        out["fdtd"]["cube"] = "auto"
    # a loading device (phase plug) must be solved by an engine that sees it: above the 3D FEM range that is the
    # transient solver (the 1D model, BEM and the baffled piston model the cone as a bare piston)
    out["device_forced"] = False
    out["mesh_forced"] = False
    if getattr(project.enclosure, "kind", "") == "mesh" and out["preset"] != "all3d":
        # an imported volume mesh is known only as tetrahedra: the other engines need the cabinet's construction
        out["preset"] = "all3d"
        out["mesh_forced"] = True
    if out["preset"] not in ("fdtd", "all3d") and has_device(project):
        out["preset"] = "fdtd"
        out["device_forced"] = True
    # the configuration decides which engines run above the 3D FEM range
    _n, _d, line, bem = PRESETS[out["preset"]]
    out["line"]["on"], out["bem"]["on"] = line, bem
    return out


def has_device(project) -> bool:
    """A loading device (phase plug), a horn or a slotted cover on any driver: only the 3D solvers see them."""
    return any(getattr(d, "device", None) or getattr(d, "horn", None) or getattr(d, "cover", None)
               for d in project.drivers)


def device_names(project) -> str:
    """What is fitted, for messages: "a phase plug", "a horn" or "a phase plug and a horn"."""
    kinds = []
    if any(getattr(d, "device", None) for d in project.drivers):
        kinds.append("a phase plug")
    if any(getattr(d, "horn", None) for d in project.drivers):
        kinds.append("a horn")
    if any(getattr(d, "cover", None) for d in project.drivers):
        kinds.append("a slotted cover")
    if len(kinds) > 2:
        return ", ".join(kinds[:-1]) + " and " + kinds[-1]
    return " and ".join(kinds)


def device_gap(project, lib=None):
    """Narrowest gap (m) between a loading device and its cone (or a slotted cover's slot or chamber) over all
    drivers, or None without devices."""
    if not has_device(project):
        return None
    from .pipeline import resolve_drivers
    try:
        placements, _ = resolve_drivers(project, lib)
    except (KeyError, ValueError):
        return None
    gaps = [pl.device.min_gap(pl.cone) for pl in placements
            if getattr(pl, "device", None) is not None and getattr(pl, "cone", None) is not None]
    from ..geometry.cover import min_gap
    gaps += [min_gap(pl.cover, getattr(pl, "cone", None)) for pl in placements if getattr(pl, "cover", None) is not None]
    gaps = [g for g in gaps if g > 1e-4]          # touching (no gap) is a design error said by the checks, not a size
    return min(gaps) if gaps else None


def _wizard(project):
    enc = project.enclosure
    return enc.params if (enc.kind == "wizard" and enc.params) else None


def _outside_key(project) -> str:
    import json
    from dataclasses import asdict
    return json.dumps([asdict(project.enclosure), [(d.driver_id, list(d.center), list(d.axis)) for d in project.drivers]],
                      sort_keys=True, default=str)


def set_outside(project, desc) -> None:
    """Remember what outside(doc) found on the project object (never saved), for plan()."""
    if desc is not None:
        project.__dict__["_outside"] = (_outside_key(project), desc)


def known_outside(project):
    """The imported cabinet's outside (geometry/outer.describe), or None when it hasn't been worked out for this
    model and these driver positions."""
    got = project.__dict__.get("_outside")
    return got[1] if got and got[0] == _outside_key(project) else None


def outside(doc, placements) -> dict:
    """Work out (once) the outside of an imported cabinet for the BEM. Loads the model: not for the GUI thread."""
    p = doc.project
    got = known_outside(p)
    if got is None:
        from ..geometry import outer
        from .pipeline import enclosure_geometry
        try:
            kind, geo = enclosure_geometry(doc, None, cut_holes=False)
            if kind == "occ":
                import trimesh

                from ..geometry.tessellate import tessellate_occ
                t = tessellate_occ(geo)
                geo = trimesh.Trimesh(t.points, t.tris, process=True)
            got = outer.describe(geo, placements) if kind != "none" else {"reason": "there is no enclosure yet"}
        except Exception as e:  # noqa: BLE001 - BEM is optional: the run goes on without it
            got = {"reason": f"the cabinet's model couldn't be read ({type(e).__name__}: {e})"}
        set_outside(p, got)
    return got


def exterior(project) -> str:
    """The outside-air treatment actually used. "auto" is the exact boundary: on every example it needs 25-45 %
    fewer unknowns than the absorbing sphere, with better accuracy."""
    e = getattr(project.sweep, "exterior", "auto") or "auto"
    if e == "auto" or (e == "pml" and getattr(project.enclosure, "kind", "") == "mesh"):   # imports: no PML shell
        return "dtn"
    return e if e in ("sphere", "dtn", "pml") else "dtn"


def transient_only(project) -> bool:
    """The Transient configuration with its 3D FEM limit at (or below) Start: no 3D FEM band, the transient solver
    covers the whole sweep."""
    s = project.sweep
    cut = float(getattr(s, "fem_fmax", 0) or 0)
    return settings(project)["preset"] == "fdtd" and 0 < cut <= float(s.f_min) * (1 + 1e-6)


def plan(project, lib=None, extent=None) -> dict:
    """What each engine will do for this project: availability, reason when unavailable, and its range."""
    from .pipeline import fem_top
    s = project.sweep
    st = settings(project)
    p = _wizard(project)
    kind = p.get("type") if p else None
    cut = float(getattr(s, "fem_fmax", 0) or 0)
    instant = st["preset"] == "instant"
    fdtd_only = transient_only(project)
    if instant or fdtd_only:
        cut = float(s.f_min)
    hybrid = instant or fdtd_only or (cut > 0 and s.f_max > cut * BLEND)
    out = {"fem": {"top": fem_top(project), "exterior": exterior(project),
                   "exterior_setting": getattr(s, "exterior", "auto") or "auto"},
           "hybrid": hybrid, "cut": cut, "f_max": float(s.f_max), "preset": st["preset"],
           "no_fem": instant or fdtd_only, "transient_only": fdtd_only, "device_forced": st["device_forced"]}
    # 1D box & line model
    line = {"available": False, "forced": False, "on": False, "fmax": 0.0, "auto_fmax": 0.0, "reason": ""}
    if not p:
        line["reason"] = "needs a design-wizard enclosure (SimCaste must know its chambers and lines)"
    elif kind not in LINE_TYPES:
        line["reason"] = "not available for this enclosure type"
    else:
        line["available"] = True
        line["forced"] = kind in INTERNAL_TYPES or instant
        auto = s.f_max if line["forced"] else _line_auto(project)
        line["auto_fmax"] = auto
        line["on"] = line["forced"] or bool(st["line"]["on"])
        line["fmax"] = s.f_max if line["forced"] else (float(st["line"]["fmax"]) or auto)
        if line["forced"]:
            line["reason"] = "always on: the driver is inside the box, so above the 3D FEM range all sound leaves " \
                             "through the port or mouth"
    out["line"] = line
    # BEM radiation
    bem = {"available": False, "on": False, "fmax": 0.0, "cap": 0.0, "reason": ""}
    found = None if p else known_outside(project)
    if not p and found is None:
        bem["reason"] = "the cabinet's outside shape hasn't been checked yet"
    elif not p and "reason" in found:
        bem["reason"] = found["reason"]
    else:
        from ..fem import bem as B
        if p:
            from ..geometry import wizard
            o = wizard.frame(p)["outer"]
            bem["area"], bem["box"] = 2 * (o[0] * o[1] + o[1] * o[2] + o[0] * o[2]), True
            cap = B.max_freq([0, 0, 0], o)
        else:
            from ..geometry.outer import PER_CELL
            bem["area"], bem["box"] = found["area"], False
            cap = B.max_freq_area(found["area"], B.max_elements_fast(), PER_CELL)
        kinds = _driver_kinds(project, lib)
        if "compression" in kinds:
            bem["reason"] = "not available with compression drivers"
        else:
            bem["available"] = True
            bem["cap"] = cap
            bem["on"] = bool(st["bem"]["on"])
            want = float(st["bem"]["fmax"]) or min(cap, max(2.0 * (cut or 250.0), 800.0))
            bem["fmax"] = min(want, cap)
    out["bem"] = bem
    # transient (FDTD) above the 3D FEM range
    out["fdtd"] = fdtd_plan(project, lib, st["preset"] == "fdtd", extent=extent)
    out["instant"] = {"available": line["available"], "reason": line["reason"]}
    # eigenmodes
    m = st["modes"]
    out["modes"] = {"available": True, "on": bool(m["on"]), "count": int(m.get("count", 12) or 12),
                    "fmax": float(m.get("fmax") or 0.0) or fem_top(project)}
    return out


def _extent(project):
    """Outside size of the cabinet (m), when it is known without loading geometry (wizard designs)."""
    p = _wizard(project)
    if not p:
        return None
    from ..geometry import wizard
    try:
        return [float(x) for x in wizard.frame(p)["outer"]]
    except Exception:  # noqa: BLE001
        return None


def fdtd_plan(project, lib=None, on=False, extent=None) -> dict:
    """The transient solver's part: availability, its band (cut .. top), cube size, options and the size / time of
    the run."""
    from ..fdtd import backend as FB
    from ..fdtd import plan as FP
    s = project.sweep
    o = settings(project)["fdtd"]
    top = float(o.get("top") or 0) or float(s.f_max)
    top = min(top, float(s.f_max))
    window = FDTD_WINDOWS[o["window"]][0]
    h = FP.cell_size(top) * FDTD_CUBES[o["cube"]][0]
    gap = device_gap(project, lib) if on else None
    gap_note = ""
    if gap is not None and gap / FDTD_GAP_CUBES < h:       # resolve the device's narrowest gap
        h = max(gap / FDTD_GAP_CUBES, FDTD_GAP_MIN_H)
        def ln(x):                                       # in the user's units (the engine itself is SI)
            return f"{x / 0.0254:.3f} in" if getattr(project, "units", "mm") == "in" else f"{x * 1000:.1f} mm"
        gap_note = (f"cubes of {ln(h)} for the {ln(gap)} gap at the loading device"
                    + ("" if gap / h >= FDTD_GAP_CUBES - 1e-9 else
                       f" (only {gap / h:.1f} cubes across: finer cubes would not fit; the gap is approximate)"))
    out = {"available": True, "on": bool(on), "reason": "", "gpu": False, "h": h, "top": top,
           "piston_above": top < float(s.f_max) / BLEND, "window": window, "options": dict(o), "estimate": None,
           "device_gap": gap, "gap_note": gap_note}
    out["gpu"] = FB.available() if on else False
    if not out["gpu"] and on:
        out["reason"] = f"no usable GPU ({FB.reason() or 'not found'}): runs on the CPU, much slower"
    ext = extent or _extent(project)
    if ext is not None:
        from .estimate import plan as fplan
        fp = fplan(s.f_min, top, s.points_per_octave, float(getattr(s, "fem_fmax", 0) or 0))
        e = FP.estimate(ext, top, max(1, len(project.drivers)), max(1, fp["n_analytic"]), out["gpu"], h=h,
                        window=window)
        if o.get("continuation", True):
            e["seconds"] *= 1.04            # three windows instead of one: a few % more accumulation
        out["estimate"] = e
    return out


def _driver_kinds(project, lib=None):
    from ..drivers import DriverLibrary
    lib = lib or DriverLibrary()
    out = []
    for inst in project.drivers:
        try:
            out.append(lib.get(inst.driver_id).kind)
        except KeyError:
            out.append("")
    return out


def _line_auto(project) -> float:
    """Automatic top of the 1D model for designs with an exposed driver. Sealed / ported: 2 kHz (ports are narrow
    and stay one-dimensional far up; the chamber's own depth resonances are in the model too). Transmission lines:
    the first cross-mode of the line's widest channel, at least 1.5 x the 3D FEM range."""
    p = _wizard(project)
    if p and p.get("type") in ("sealed", "ported", "bandpass4"):
        return 2000.0
    from .pipeline import resolve_drivers
    try:
        from ..lumped.boxmodel import BoxNetwork
        pl, _ = resolve_drivers(project)
        f = BoxNetwork(project, pl).valid_fmax()
    except Exception:  # noqa: BLE001
        f = 1000.0
    cut = float(getattr(project.sweep, "fem_fmax", 0) or 250.0)
    return float(min(2000.0, max(1.5 * cut, f)))


def _weight(f, top):
    """1 below top/BLEND, 0 above top*BLEND, log-linear in between."""
    lo, hi = top / BLEND, top * BLEND
    if f <= lo:
        return 1.0
    if f >= hi:
        return 0.0
    return float(1 - (np.log(f) - np.log(lo)) / (np.log(hi) - np.log(lo)))


# ------------------------------------------------------------------ above the 3D FEM range
def _opening_field(op, f, pts_groups, box_lo, box_hi):
    """Pressure at the observation points per unit volume velocity out of an opening (baffled piston of the same
    area, with edge diffraction from its face): (nf, nobs)."""
    from ..constants import C0
    from ..fem.analytic import _field, baffle_outline
    f = np.asarray(f, float)
    w = 2 * np.pi * f
    k = w / C0
    a = np.sqrt(op["area"] / np.pi)
    c = np.asarray(op["center"], float)
    edges, ewts = baffle_outline(c, op["normal"], box_lo, box_hi)
    H = 0
    for q in pts_groups:
        H = H + _field(c, op["normal"], a, k, w, np.asarray(q, float), edges, ewts)
    return H / (np.pi * a * a)


def extend(sweep, freqs, project, placements, obs, mesh, progress=None, doc=None, status=None):
    """The full sweep: the FEM result below the cut-over, the engines above it, blended across the cut-over.
    doc: the project document (the transient solver needs the enclosure's files); status(text[, fraction]): progress
    of the transient solver (fraction of its steps done, when known)."""
    from ..constants import C0
    from ..fem.analytic import hf_transfer, radiation_impedance, throat_pt
    from ..fem.simulation import SweepResult, image_points
    if doc is not None and not _wizard(project) and settings(project)["bem"]["on"]:
        found = outside(doc, placements)
        if "reason" in found:
            log.warning("no BEM radiation for this cabinet: %s; the baffled piston takes its place", found["reason"])
    pl_ = plan(project)
    cut = pl_["cut"]
    lo, hi = cut / BLEND, cut * BLEND
    no_fem = bool(pl_.get("no_fem"))
    fd = pl_.get("fdtd") or {}
    use_fdtd = bool(fd.get("on")) and doc is not None and (pl_.get("transient_only") or not no_fem)
    seam_lo = cut / SEAM_RANGE / BLEND if use_fdtd else lo
    f_an = freqs if no_fem else freqs[freqs >= min(lo, seam_lo)]
    kinds = list(sweep.source_kinds)
    ns = len(placements)
    widx = [j for j, kd in enumerate(kinds) if kd != "compression"]
    wall = mesh.walls()
    P = mesh.points[np.unique(wall)] if len(wall) else mesh.points
    box_lo, box_hi = P.min(axis=0), P.max(axis=0)
    Za_a, D_a, H_a = hf_transfer(placements, kinds, obs, f_an, box_lo, box_hi, image_points=image_points)
    Pt = throat_pt(placements, kinds, f_an)          # compression drivers' throat pressure (analytic; FDTD below)
    pts = obs.points()
    groups = image_points(pts, obs.planes) if obs.planes else [pts]
    nrows = sweep.G.shape[1] if sweep.G is not None else 0
    G_a = np.zeros((len(f_an), nrows, ns), complex)
    timings = {}

    # ---- 1D box & line model
    line = pl_["line"]
    net = None
    if line["available"] and line["on"]:
        from ..lumped.boxmodel import BoxNetwork
        net = BoxNetwork(project, placements)
        log.info("1D box & line model: %d duct pieces, %d opening(s), up to %.0f Hz", len(net.pieces),
                 len(net.openings), line["fmax"])
    exposed = net.exposed if net is not None else [True] * ns
    if net is not None:
        H_open = [_opening_field(op, f_an, groups, box_lo, box_hi) for op in net.openings]
    k_all = 2 * np.pi * f_an / C0
    Zr = np.array([radiation_impedance(placements[j].radius, k_all) for j in range(ns)])   # (ns, nf)
    two_sided = np.array([not getattr(placements[j], "one_sided", False) for j in range(ns)])

    # ---- BEM radiation
    bem = pl_["bem"]
    surfaces = {}
    n_bem = sum(1 for f in f_an if bem["on"] and bem["available"] and _weight(f, bem["fmax"]) > 0)
    done_bem = 0

    Za = np.zeros((len(f_an),) + Za_a.shape[1:], complex)
    D = D_a.copy()
    H = np.zeros_like(H_a)
    fd_res = None
    fd_extra = None
    if use_fdtd:
        top = float(fd["top"])
        sel_fd = f_an <= top * BLEND
        fd_res = _fdtd_band(doc, sweep, f_an[sel_fd], placements, obs, fd, status)
        timings.update(fd_res["info"])
        # extra frequencies the transient solver added around sharp resonances: kept where it alone gives the
        # answer (above the seam's blend band, see below; under the piston's), the rest stays on the sweep's grid
        ff = np.asarray(fd_res["freqs"], float)
        on = np.isin(ff, f_an[sel_fd])
        ex = ~on & (ff > cut / SEAM_RANGE) & (ff < top / BLEND)
        if ex.any():
            f_ex = ff[ex]
            fd_extra = {"f": f_ex, "Za": fd_res["Za"][ex], "H": fd_res["H"][ex], "G": fd_res["G"][ex],
                        "D": fd_res["D"][ex], "Pt": fd_res["Pt"][ex]}
        for key in ("Za", "D", "H", "G", "Pt"):
            fd_res[key] = fd_res[key][on]
        # above the transient solver's top: the analytic engines (baffled piston, the 1D model when it is forced)
        f_an_loop = f_an[f_an >= top / BLEND] if fd["piston_above"] else f_an[:0]
        if not fd["piston_above"]:
            net, surfaces = None, {}
    else:
        f_an_loop = f_an
    loop_index = {f: i for i, f in enumerate(f_an)}

    def band_of(f):                     # half-octave bands share a surface mesh
        return int(np.floor(2 * np.log2(f / 50.0)))
    if bem["on"] and bem["available"]:
        from ..fem import bem as B
        from ..geometry.outer import OuterError
        try:
            for band in sorted({band_of(f) for f in f_an_loop if _weight(f, bem["fmax"]) > 0}):
                top_h = min(50.0 * 2 ** ((band + 1) / 2), bem["fmax"] * BLEND)
                surfaces[band] = _bem_surface(project, placements, exposed, net, B.mesh_size(top_h))
        except OuterError as e:         # never lose a finished 3D sweep over it
            log.warning("no BEM radiation for this cabinet: %s; the baffled piston takes its place", e)
            bem["on"], n_bem, surfaces = False, 0, {}
    for f in f_an_loop:
        i = loop_index[f]
        wl = (1.0 if line["forced"] else _weight(f, line["fmax"])) if net is not None else 0.0
        wb = _weight(f, bem["fmax"]) if (bem["available"] and bem["on"]) else 0.0
        # inside the box
        if wl > 0:
            sol = net.solve(f)
            Za_int, Qo = sol["Za"], sol["Q"]
            if nrows:
                G_a[i] = wl * net.probe_rows(sweep.probes, sol, f, nrows)
        else:
            Za_int, Qo = np.zeros((ns, ns), complex), np.zeros((0, ns), complex)
        # radiation: analytic
        Hana = H_a[i] * np.array(exposed, float)[None, :]
        if wl > 0:
            for o, op in enumerate(net.openings):
                Hana = Hana + wl * H_open[o][i][:, None] * Qo[o][None, :]
        Zfront = Za_a[i].copy()          # analytic: diag = front + an equal back load for two-sided drivers
        for r_, j in enumerate(widx):
            if two_sided[j]:
                Zfront[r_, r_] -= Zr[j, i]          # front only here; the back is added below
        # radiation: BEM
        if wb > 0:
            s, patches = surfaces[band_of(f)]
            vn = np.zeros((s.N, ns), complex)
            for j in range(ns):
                for kp, ptc in enumerate(patches):
                    sel = s.patch == kp
                    if ptc["src"] == j and exposed[j]:
                        vn[sel, j] = s.scale[kp]
                    elif ptc["src"] is None and wl > 0:          # an opening
                        vn[sel, j] = wl * Qo[ptc["open"], j] / ptc["area"] * s.scale[kp]
            ps = B.solve_surface(s, f, vn)
            Hb = sum(B.field(s, f, ps, vn, q) for q in groups)
            Zb = np.zeros((len(widx), len(widx)), complex)
            for r_, i_ in enumerate(widx):
                for kp, ptc in enumerate(patches):
                    if ptc["src"] == i_ and exposed[i_]:
                        sel = s.patch == kp
                        Zb[r_] = [(ps[sel, j] * s.A[sel]).sum() * s.scale[kp] for j in widx]
            Hext = wb * Hb + (1 - wb) * Hana
            Zext = wb * Zb + (1 - wb) * Zfront
            done_bem += 1
            if progress:
                progress(done_bem, n_bem, f)
            if done_bem == 1 or done_bem % 5 == 0 or done_bem == n_bem:
                log.info("BEM radiation: %.0f Hz on %d surface elements (%d/%d)", f, s.N, done_bem, n_bem)
        else:
            Hext, Zext = Hana, Zfront
        # totals
        Zt = Zext
        for r_, j in enumerate(widx):
            if not exposed[j]:
                Zt[r_, :] = 0
                Zt[:, r_] = 0
        Zi = Za_int[np.ix_(widx, widx)]
        Zt = Zt + wl * Zi
        for r_, j in enumerate(widx):
            if exposed[j] and two_sided[j]:
                Zt[r_, r_] += (1 - wl) * Zr[j, i]       # the back of the cone, when the 1D model is off
        Za[i] = Zt
        H[i] = Hext
    if surfaces:
        timings["bem_elements"] = int(max(s.N for s, _p in surfaces.values()))
    if fd_res is not None:
        idx = np.nonzero(sel_fd)[0]
        for k, i in enumerate(idx):
            w = _weight(f_an[i], top) if fd["piston_above"] else 1.0
            Za[i] = w * fd_res["Za"][k] + (1 - w) * Za[i]
            D[i] = w * fd_res["D"][k] + (1 - w) * D[i]
            Pt[i] = w * fd_res["Pt"][k] + (1 - w) * Pt[i]
            H[i] = w * fd_res["H"][k] + (1 - w) * H[i]
            G_a[i] = w * fd_res["G"][k] + (1 - w) * G_a[i]
        if no_fem:                      # transient only: no 3D band to join
            log.info("transient solver over the whole sweep (%.0f - %.0f Hz): no 3D FEM band", f_an[0], f_an[-1])
            if f_an[0] < 1.0 / float(fd.get("window") or 0.015):
                log.warning("the transient solver's window (%.0f ms) is short for %.0f Hz: below about %.0f Hz the "
                            "bass is smoothed (a 3D FEM limit above Start solves the bass exactly)",
                            1000 * float(fd.get("window") or 0.015), f_an[0], 1.0 / float(fd.get("window") or 0.015))
        else:
            seam, agree = smart_seam(sweep, f_an, H, Za, cut, widx)
            lo, hi = seam / BLEND, seam * BLEND
            if fd_extra is not None:
                keep = fd_extra["f"] > hi
                fd_extra = {k: v[keep] for k, v in fd_extra.items()} if keep.any() else None
            timings.update(seam_f=float(seam), **agree)
            log.info("smart seam: the 3D and transient results agree best at %.0f Hz (%.2f dB there, %.2f dB median "
                     "over the overlap %.0f-%.0f Hz)", seam, agree["seam_db"], agree["overlap_db"],
                     agree["overlap_lo"], agree["overlap_hi"])

    # ---- blend with the FEM across the cut-over
    nf = len(freqs)
    Za_o = np.zeros((nf,) + sweep.Za.shape[1:], complex)
    D_o = np.zeros((nf,) + sweep.D.shape[1:], complex)
    H_o = np.zeros((nf,) + sweep.H.shape[1:], complex)
    G_o = np.zeros((nf,) + sweep.G.shape[1:], complex) if sweep.G is not None else None
    # the FEM part's throat pressures (a FEM result without them: none in the output, a matched load is assumed)
    Pt_fem = sweep.Pt if sweep.Pt is not None else np.zeros((len(sweep.freqs), Pt.shape[1]), complex)
    Pt_o = np.zeros((nf, Pt.shape[1]), complex)
    ffem = list(np.asarray(sweep.freqs))
    fan = list(f_an)
    for i, f in enumerate(freqs):
        a = ffem.index(f) if f in ffem else None
        b = fan.index(f) if f in fan else None
        if a is not None and b is not None:
            t = 1.0 if no_fem else float(np.clip((np.log(f) - np.log(lo)) / (np.log(hi) - np.log(lo)), 0, 1))
            Za_o[i] = (1 - t) * sweep.Za[a] + t * Za[b]
            D_o[i] = (1 - t) * sweep.D[a] + t * D[b]
            H_o[i] = (1 - t) * sweep.H[a] + t * H[b]
            Pt_o[i] = (1 - t) * Pt_fem[a] + t * Pt[b]
            if G_o is not None:
                G_o[i] = (1 - t) * sweep.G[a] + t * G_a[b]
        elif a is not None:
            Za_o[i], D_o[i], H_o[i] = sweep.Za[a], sweep.D[a], sweep.H[a]
            Pt_o[i] = Pt_fem[a]
            if G_o is not None:
                G_o[i] = sweep.G[a]
        else:
            Za_o[i], D_o[i], H_o[i] = Za[b], D[b], H[b]
            Pt_o[i] = Pt[b]
            if G_o is not None:
                G_o[i] = G_a[b]
    if fd_extra is not None:
        fa = np.concatenate([np.asarray(freqs, float), fd_extra["f"]])
        o = np.argsort(fa, kind="stable")
        freqs = fa[o]
        Za_o = np.concatenate([Za_o, fd_extra["Za"]])[o]
        D_o = np.concatenate([D_o, fd_extra["D"]])[o]
        Pt_o = np.concatenate([Pt_o, fd_extra["Pt"]])[o]
        H_o = np.concatenate([H_o, fd_extra["H"]])[o]
        if G_o is not None:
            G_o = np.concatenate([G_o, fd_extra["G"]])[o]
        timings["refined_fdtd"] = int(len(fd_extra["f"]))
    if timings.get("fdtd"):
        engines_used = ([] if no_fem else ["fem"]) + ["fdtd"] + (["piston"] if fd["piston_above"] else [])
    else:
        engines_used = (([] if no_fem else ["fem"]) + (["line"] if net is not None else [])
                        + (["bem"] if surfaces else []) + ["piston"])
    timings = {**sweep.timings, **timings, "fem_fmax": float(cut), "hybrid": True, "fem_freqs": len(ffem),
               "analytic_freqs": len(fan), "engines": engines_used,
               "line_fmax": float(line["fmax"]) if net is not None else 0.0,
               "bem_fmax": float(bem["fmax"]) if surfaces else 0.0, "no_fem": no_fem,
               "fdtd_top": float(fd["top"]) if timings.get("fdtd") else 0.0}
    out = SweepResult(np.asarray(freqs), sweep.source_labels, sweep.source_kinds, Za_o, D_o, H_o, sweep.obs,
                      sweep.snap_freqs, sweep.snap_fields, timings, sweep.mesh_summary, sweep.probes, G_o,
                      Pt=Pt_o if (sweep.Pt is not None or no_fem) else None)
    out.fdtd_volume = fd_res["volume"] if fd_res is not None else None
    out.fdtd_movie = fd_res["movie"] if fd_res is not None else None
    return out


def geometry_top(project) -> float:
    """Highest frequency solved by an engine that sees the real driver geometry (the 3D FEM solver, and the transient
    solver when it runs); above it the analytic / 1D engines model drivers as pistons."""
    from .pipeline import fem_top, no_fem
    if settings(project)["preset"] == "fdtd":
        return float(project.sweep.f_max)
    return 0.0 if no_fem(project) else float(fem_top(project))


def fem_only_top(project) -> float:
    """Below this frequency a hybrid run's answer is the 3D FEM solver's alone (extend blends other engines in above)."""
    pl_ = plan(project)
    if pl_.get("no_fem"):
        return 0.0
    fd = pl_.get("fdtd") or {}
    return float(pl_["cut"]) / BLEND / (SEAM_RANGE if fd.get("on") else 1.0)


def smart_seam(sweep, f_an, H, Za, cut, widx):
    """Where the 3D and the transient results agree best. Both exist over cut / SEAM_RANGE .. cut * BLEND (the
    transient solver gives every frequency of its band from one run, so the overlap costs nothing). The seam is
    the frequency whose blend band (x / BLEND .. x * BLEND) has the smallest on-axis level difference; the
    agreement numbers go into the run's timings as a confidence check."""
    ffem = np.asarray(sweep.freqs)
    common = [f for f in f_an if f in set(ffem.tolist()) and f >= cut / SEAM_RANGE / BLEND]
    if len(common) < 3:
        return cut, {"seam_db": float("nan"), "overlap_db": float("nan"), "overlap_lo": cut, "overlap_hi": cut}
    ia = [int(np.nonzero(ffem == f)[0][0]) for f in common]
    ib = [int(np.nonzero(f_an == f)[0][0]) for f in common]
    db = lambda x: 20 * np.log10(np.abs(x) + 1e-30)   # noqa: E731
    d = np.mean([np.abs(db(sweep.H[ia, 0, j]) - db(H[ib, 0, j])) for j in range(H.shape[2])], axis=0)
    za = (np.mean([np.abs(sweep.Za[ia, r, r] - Za[ib, r, r]) / (np.abs(sweep.Za[ia, r, r]) + 1e-30)
                   for r in range(len(widx))], axis=0) if len(widx) else 0.0)
    score = d + 4.0 * za                               # 25 % cone-load difference counts like 1 dB
    fc = np.asarray(common)
    best, best_s = cut, np.inf
    for f in fc:
        if f > cut or f < cut / SEAM_RANGE:
            continue
        band = (fc >= f / BLEND) & (fc <= f * BLEND)
        s = float(np.mean(score[band]))
        if s < best_s - 1e-9:
            best, best_s = float(f), s
    band = (fc >= best / BLEND) & (fc <= best * BLEND)
    return best, {"seam_db": float(np.mean(d[band])), "overlap_db": float(np.median(d)),
                  "overlap_lo": float(fc[0]), "overlap_hi": float(fc[-1])}


def _fdtd_band(doc, sweep, f_an, placements, obs, fd, status=None):
    """Za, H and probe rows G over f_an from the transient solver, with the probe rows laid out like the FEM's
    (sweep.probes) so the two blend and every graph reads them the same way; plus the 3D fields and the movie.
    Returns {"Za", "D", "H", "G", "info", "volume", "movie"}."""
    import time as _time
    from ..fdtd import engine as FE
    from ..fdtd import plan as FP
    from ..fdtd.grid import build_grid
    from .pipeline import probes_for
    project = doc.project
    say = status or (lambda _t, _f=-1.0: None)
    o = fd.get("options") or DEFAULTS["fdtd"]
    gpu = bool(fd.get("gpu"))
    top = float(f_an[-1])
    h = fd.get("h") or FP.cell_size(top)
    if gpu:
        from ..fdtd import backend as FB
        free = FB.free_memory_gb()
        ext = _extent(project)
        if ext is not None:
            # start from the planned cubes (fine ones for narrow gaps: covers, plugs, slots) and coarsen only as far
            # as the GPU's memory needs; starting from the default size for Stop threw the fine cubes away
            fit = FP.fit_memory(ext, top, len(f_an), 0.6 * free, start=h)
            if fit > h * 1.001:
                log.warning("FDTD: cubes %.1f mm instead of the planned %.1f mm to fit the GPU's memory",
                            fit * 1000, h * 1000)
                say(f"transient solver: {fit * 1000:.1f} mm cubes instead of {h * 1000:.1f} mm, to fit the "
                    f"GPU's memory (narrow gaps are resolved more coarsely)")
            h = fit
    t0 = _time.time()
    say(f"transient solver: building the {h * 1000:.1f} mm grid")
    from ..materials import damping
    damp = bool(o.get("damping", True)) and damping.is_active(project)
    g = build_grid(doc, placements, h, damping_band=(float(f_an[0]), top) if damp else None,
                   progress=lambda f, m: say(f"transient solver: building the {h * 1000:.1f} mm grid: {m}", f))
    for line in g.log:
        log.info("FDTD: %s", line)
    if damping.is_active(project) and not damp:
        log.warning("FDTD: box damping is switched off for the transient solver; above %.0f Hz the box is "
                    "simulated without it", f_an[0])
    ff = field_freqs(float(f_an[0]), top) if o.get("fields", True) else []
    from ..fdtd.grid import interior
    inside = interior(g)
    wall = inside if getattr(project.sweep, "boundary_losses", True) else None   # the walls' own loss, as in 3D
    cab = damping.cabinet_rate(project, *inside)                                   # the panels' loss, as in 3D
    if wall:
        log.info("FDTD: wall losses for %.1f L of inside air and %.2f m2 of wall", wall[0] * 1000, wall[1])
    if cab:
        log.info("FDTD: cabinet walls '%s' damp resonances by %.1f /s", damping.settings(project)["walls"], cab)
    res = FE.run(g, placements, list(sweep.source_kinds), f_an, obs, probes=probes_for(project), f_top=top,
                 window=float(fd.get("window") or FP.WINDOW), use_gpu=gpu,
                 continuation=bool(o.get("continuation", True)), warp=bool(o.get("warp", True)),
                 field_freqs=ff, field_points=FIELD_POINTS, movie_frames=MOVIE_FRAMES if o.get("movie", True) else 0,
                 movie_points=MOVIE_POINTS if gpu else MOVIE_POINTS_CPU, wall_losses=wall, cabinet_loss=cab,
                 refine=bool(o.get("refine", True)),
                 progress=lambda d, n, m: say(f"transient solver: {m}", d / max(n, 1)))
    # probe rows in the FEM's layout
    nrows = sweep.G.shape[1] if sweep.G is not None else 0
    G = np.zeros((len(res.freqs), nrows, len(placements)), complex)
    by_name = {(m["name"], m["kind"]): m for m in res.probes}
    for m in sweep.probes:
        if not m.get("valid"):
            continue
        r = by_name.get((m["name"], m["kind"]))
        a0, a1 = m["rows"]
        if r is None or not r.get("valid"):
            continue
        b0, b1 = r["rows"]
        if (a1 - a0) == (b1 - b0):
            G[:, a0:a1] = res.G[:, b0:b1]
    cont = res.timings.get("continued") or []
    info = {"fdtd": True, "fdtd_h": h, "fdtd_cells": int(g.ncells), "fdtd_steps": int(res.timings["steps"]),
            "fdtd_s": _time.time() - t0, "fdtd_gpu": bool(res.timings["gpu"]),
            "fdtd_gpu_kind": res.timings.get("gpu_kind", ""), "fdtd_gpu_name": res.timings.get("gpu_name", ""),
            "fdtd_rate": float(res.timings["cell_updates_per_s"]), "fdtd_window": float(res.timings["window"]),
            "fdtd_continuation": bool(res.timings["continuation"]), "fdtd_warp": bool(res.timings["warp"]),
            "fdtd_media": [m["name"] for m in g.media], "fdtd_continued": float(np.mean(cont)) if cont else 0.0,
            "fdtd_fields": len(ff), "fdtd_movie": bool(res.movie is not None)}
    log.info("transient solver: %.0f - %.0f Hz on %.1f M cubes of %.1f mm in %.0f s", f_an[0], f_an[-1],
             g.ncells / 1e6, h * 1000, info["fdtd_s"])
    Pt = res.Pt if res.Pt is not None else np.zeros((len(res.freqs), 0), complex)
    return {"Za": res.Za, "D": res.D, "H": res.H, "G": G, "Pt": Pt, "info": info, "volume": res.volume,
            "movie": res.movie,
            "freqs": np.asarray(res.freqs, float)}


FIELD_POINTS = 250_000      # sampled cubes for the transient solver's 3D pressure fields
MOVIE_POINTS = 300_000      # ... and for its time movie (GPU)
MOVIE_POINTS_CPU = 120_000  # (CPU: fewer, the per-step gather and low-pass run on the cores)
MOVIE_FRAMES = 72


def field_freqs(f_lo: float, f_hi: float, per_octave: float = 2.0) -> list:
    """3D field frequencies of the transient solver: per_octave from f_lo to f_hi (both included)."""
    n = max(2, int(np.ceil(np.log2(f_hi / f_lo) * per_octave)) + 1)
    return [float(x) for x in np.geomspace(f_lo, f_hi, n)]


def _bem_surface(project, placements, exposed, net, h):
    """The cabinet's outside surface for the BEM at cell size h, with the cone fronts and openings as patches."""
    from ..fem import bem as B
    p = _wizard(project)
    if not p:                              # an imported cabinet: its convex outline, the drivers in its panels
        from ..geometry import outer
        hull = outer.hull_of(known_outside(project))
        patches = [{**outer.driver_patch(hull, pl.front_center, pl.axis, pl.radius), "src": j, "open": None}
                   for j, pl in enumerate(placements) if exposed[j]]
        return outer.bem_surface(hull, h, patches), patches
    from ..geometry import wizard
    fr = wizard.frame(p)
    patches = []
    for j, pl in enumerate(placements):
        if not exposed[j]:
            continue
        ax = np.asarray(pl.axis, float)
        ai = int(np.argmax(np.abs(ax)))
        nrm = np.zeros(3); nrm[ai] = np.sign(ax[ai])
        c = np.asarray(pl.front_center, float).copy()
        c[ai] = fr["outer"][ai] if nrm[ai] > 0 else 0.0
        patches.append({"src": j, "open": None, "kind": "disc", "center": c, "normal": nrm, "radius": pl.radius,
                        "area": np.pi * pl.radius ** 2})
    if net is not None:
        for o, op in enumerate(net.openings):
            d = {"src": None, "open": o, "kind": op["kind"], "center": np.asarray(op["center"], float),
                 "normal": np.asarray(op["normal"], float), "area": op["area"]}
            if op["kind"] == "disc":
                d["radius"] = op["radius"]
            else:
                d["half"], d["axes"] = op["half"], op["axes"]
            patches.append(d)
    s = B.box_surface([0.0, 0.0, 0.0], fr["outer"], h, patches)
    return s, patches


# ------------------------------------------------------------------ eigenmodes
def inside_mask(project, mesh):
    """(nverts,) vertices inside the cabinet (for telling box resonances from artifacts of the air ball)."""
    p = _wizard(project)
    X = mesh.points
    if p:
        from ..materials.damping import _inside, _port_zones
        m = _inside(p, X, 1e-6)
        for z in _port_zones(p):
            m |= z(X)
        return m
    wall = mesh.walls()
    W = mesh.points[np.unique(wall)] if len(wall) else X
    lo, hi = W.min(axis=0), W.max(axis=0)
    return np.all((X > lo) & (X < hi), axis=1)


def describe_mode(project, mesh, shape) -> str:
    """Where a resonance lives, in words: a standing wave across a chamber (width / height / depth, how many
    half-waves), along the line, or in the port."""
    p = _wizard(project)
    X = mesh.points
    a = np.abs(shape)
    if p:
        from ..materials.damping import _port_zones, _inside
        pz = np.zeros(len(X), bool)
        for z in _port_zones(p):
            pz |= z(X)
        inside = _inside(p, X, 1e-6)
        e = a ** 2
        if pz.any() and e[pz].sum() > 0.35 * e[inside | pz].sum():
            return "in the port"
        if p["type"] in ("tl", "paraflex"):
            return "along the line"
        from ..geometry import wizard
        fr = wizard.frame(p)
        lo, hi = np.array(fr["inner_min"]), np.array(fr["inner_max"])
    else:
        inside = inside_mask(project, mesh)
        wall = mesh.walls()
        W = mesh.points[np.unique(wall)] if len(wall) else X
        lo, hi = W.min(axis=0), W.max(axis=0)
    xs = X[inside]
    v = shape[inside].real
    if len(xs) < 20:
        return ""
    # best match to a rigid-box standing wave cos(nx pi x/W) cos(ny pi y/H) cos(nz pi z/D)
    names = ("width", "height", "depth")
    best, idx = 0.0, None
    u = [(xs[:, a] - lo[a]) / max(hi[a] - lo[a], 1e-9) for a in range(3)]
    for nx in range(4):
        for ny in range(4):
            for nz in range(4):
                basis = np.cos(nx * np.pi * u[0]) * np.cos(ny * np.pi * u[1]) * np.cos(nz * np.pi * u[2])
                c = abs(np.dot(v, basis)) / (np.linalg.norm(v) * np.linalg.norm(basis) + 1e-30)
                if c > best:
                    best, idx = c, (nx, ny, nz)
    if best < 0.6 or idx is None:
        return "in the cabinet"
    if idx == (0, 0, 0):
        return "the whole box breathes (Helmholtz)" if p and p.get("type") in ("ported", "bandpass4") else             "the whole box breathes"
    parts = [(names[a], n) for a, n in enumerate(idx) if n]
    words = " and ".join(nm + ("" if n == 1 else f" ({n} half-waves)") for nm, n in parts)
    return "across the " + words
