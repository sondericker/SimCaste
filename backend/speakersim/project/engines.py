"""Solver engines and how they share the frequency range (SweepSettings.engines / .exterior / .fem_fmax).

    f_min ── 3D FEM ──┬── fem_fmax ── (above the 3D range) ──────────────────────────── f_max
                      │  inside the box:  1D box & line model up to line.fmax (lumped/boxmodel.py)
                      │  radiation:       BEM up to bem.fmax (fem/bem.py), then the baffled piston (fem/analytic.py)
    eigenmodes (box resonances) from the 3D model, up to modes.fmax (fem/modes.py)

Every engine produces the same per-source transfer arrays as the FEM (Za, D, H, probe rows G), so all graphs work
unchanged. Neighbouring engines are blended in log frequency over a band of x/1.12 ... x*1.12.

Inside the box (above the 3D range) the 1D model gives the load each cone sees from inside and the volume velocity
leaving every port / mouth; the radiation engine turns the cone fronts and the openings into sound outside. For
designs whose driver sits inside the box (bandpass, para-flex) the 1D model is the only way sound gets out above
the 3D range, so it always runs there.
"""
from __future__ import annotations

import logging

import numpy as np

log = logging.getLogger("speakersim.engines")
BLEND = 1.12
LINE_TYPES = ("sealed", "ported", "bandpass4", "tl", "paraflex")
INTERNAL_TYPES = ("bandpass4", "paraflex")
DEFAULTS = {"preset": "fast", "line": {"on": False, "fmax": 0.0}, "bem": {"on": False, "fmax": 0.0},
            "modes": {"on": False, "fmax": 0.0, "count": 12}}
# solver configurations (the Simulate page offers these; each sets which engines run above the 3D range)
PRESETS = {
    "fast": ("Fast (3D FEM / baffled piston)", "Recommended: the 3D simulation, then each cone as a piston on its "
                                                      "baffle", False, False),
    "lines": ("Ports & lines (3D FEM / 1D duct network / baffled piston)", "3D, then the 1D box & line model for ports and lines, plus the baffled piston",
              True, False),
    "detail": ("Full detail (3D FEM / 1D duct network / BEM / baffled piston)", "3D, then the 1D box & line model and BEM radiation from the real cabinet shape "
               "(slower)", True, True),
    "fdtd": ("GPU transient (3D FEM / FDTD to the top)", "3D in the bass, then the time-domain solver on the GPU for the "
             "whole cabinet up to the top: box resonances, ports, slots and diffraction included", False, False),
    "all3d": ("All 3D (3D FEM over the full band)", "The full 3D simulation over the whole range: the most exact, much slower at high "
              "frequencies", False, False),
}


def settings(project) -> dict:
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULTS.items()}
    for k, v in (getattr(project.sweep, "engines", None) or {}).items():
        if k in out and isinstance(v, dict):
            out[k].update(v)
        elif k == "preset" and v in PRESETS:
            out["preset"] = v
    # the configuration decides which engines run above the 3D range
    _n, _d, line, bem = PRESETS[out["preset"]]
    out["line"]["on"], out["bem"]["on"] = line, bem
    return out


def _wizard(project):
    enc = project.enclosure
    return enc.params if (enc.kind == "wizard" and enc.params) else None


def exterior(project) -> str:
    """The outside-air treatment actually used. "auto" is the exact boundary: on every example it needs 25-45 %
    fewer unknowns than the absorbing sphere, with better accuracy."""
    e = getattr(project.sweep, "exterior", "auto") or "auto"
    if e == "auto":
        return "dtn"
    return e if e in ("sphere", "dtn", "pml") else "dtn"


def plan(project, lib=None) -> dict:
    """What each engine will do for this project: availability, reason when unavailable, and its range."""
    from .pipeline import fem_top
    s = project.sweep
    st = settings(project)
    p = _wizard(project)
    kind = p.get("type") if p else None
    cut = float(getattr(s, "fem_fmax", 0) or 0)
    hybrid = cut > 0 and s.f_max > cut * BLEND
    out = {"fem": {"top": fem_top(project), "exterior": exterior(project),
                   "exterior_setting": getattr(s, "exterior", "auto") or "auto"},
           "hybrid": hybrid, "cut": cut, "f_max": float(s.f_max)}
    # 1D box & line model
    line = {"available": False, "forced": False, "on": False, "fmax": 0.0, "auto_fmax": 0.0, "reason": ""}
    if not p:
        line["reason"] = "needs a design-wizard enclosure (SimCaste must know its chambers and lines)"
    elif kind not in LINE_TYPES:
        line["reason"] = f"not available for this enclosure type"
    else:
        line["available"] = True
        line["forced"] = kind in INTERNAL_TYPES
        auto = s.f_max if line["forced"] else _line_auto(project)
        line["auto_fmax"] = auto
        line["on"] = line["forced"] or bool(st["line"]["on"])
        line["fmax"] = s.f_max if line["forced"] else (float(st["line"]["fmax"]) or auto)
        if line["forced"]:
            line["reason"] = "always on: the driver is inside the box, so above the 3D range all sound leaves " \
                             "through the port or mouth"
    out["line"] = line
    # BEM radiation
    bem = {"available": False, "on": False, "fmax": 0.0, "cap": 0.0, "reason": ""}
    if not p:
        bem["reason"] = "needs a design-wizard enclosure (the cabinet's outside shape must be known)"
    else:
        from ..fem import bem as B
        from ..geometry import wizard
        fr = wizard.frame(p)
        cap = B.max_freq([0, 0, 0], fr["outer"])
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
    # transient (FDTD) above the 3D range
    out["fdtd"] = fdtd_plan(project, lib, st["preset"] == "fdtd")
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
    """The transient solver's part: availability, cube size and the size / time of the run."""
    from ..fdtd import backend as FB
    from ..fdtd import plan as FP
    s = project.sweep
    out = {"available": True, "on": bool(on), "reason": "", "gpu": False, "h": FP.cell_size(s.f_max),
           "estimate": None}
    if "compression" in _driver_kinds(project, lib):
        out.update(available=False, on=False, reason="not available with compression drivers yet")
        return out
    out["gpu"] = FB.available() if on else False
    if not out["gpu"] and on:
        out["reason"] = f"no usable NVIDIA GPU ({FB.reason() or 'not found'}): runs on the CPU, much slower"
    ext = extent or _extent(project)
    if ext is not None:
        from .estimate import plan as fplan
        fp = fplan(s.f_min, s.f_max, s.points_per_octave, float(getattr(s, "fem_fmax", 0) or 0))
        e = FP.estimate(ext, s.f_max, max(1, len(project.drivers)), max(1, fp["n_analytic"]), out["gpu"])
        out["estimate"] = e
        out["h"] = e["h"]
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
    the first cross-mode of the line's widest channel, at least 1.5 x the 3D range."""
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


# ------------------------------------------------------------------ above the 3D range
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
    doc: the project document (the transient solver needs the enclosure's files); status(text): progress text."""
    from ..constants import C0
    from ..fem.analytic import hf_transfer, radiation_impedance
    from ..fem.simulation import SweepResult, image_points
    pl_ = plan(project)
    cut = pl_["cut"]
    lo, hi = cut / BLEND, cut * BLEND
    f_an = freqs[freqs >= lo]
    kinds = list(sweep.source_kinds)
    ns = len(placements)
    widx = [j for j, kd in enumerate(kinds) if kd != "compression"]
    wall = mesh.walls()
    P = mesh.points[np.unique(wall)] if len(wall) else mesh.points
    box_lo, box_hi = P.min(axis=0), P.max(axis=0)
    Za_a, D_a, H_a = hf_transfer(placements, kinds, obs, f_an, box_lo, box_hi, image_points=image_points)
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
    H = np.zeros_like(H_a)
    fd = pl_.get("fdtd") or {}
    if fd.get("on") and doc is not None:
        Za, H, G_a, info = _fdtd_band(doc, sweep, f_an, placements, obs, fd, status)
        timings.update(info)
        net, surfaces = None, {}
        f_an_loop = []
    else:
        f_an_loop = f_an
    for i, f in enumerate(f_an_loop):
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
            from ..fem import bem as B
            band = int(np.floor(2 * np.log2(f / 50.0)))           # half-octave bands
            if band not in surfaces:
                f_band_top = 50.0 * 2 ** ((band + 1) / 2)
                surfaces[band] = _bem_surface(project, placements, exposed, net, B.mesh_size(min(f_band_top,
                                                                                                bem["fmax"] * BLEND)))
            s, patches = surfaces[band]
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

    # ---- blend with the FEM across the cut-over
    nf = len(freqs)
    Za_o = np.zeros((nf,) + sweep.Za.shape[1:], complex)
    D_o = np.zeros((nf,) + sweep.D.shape[1:], complex)
    H_o = np.zeros((nf,) + sweep.H.shape[1:], complex)
    G_o = np.zeros((nf,) + sweep.G.shape[1:], complex) if sweep.G is not None else None
    ffem = list(np.asarray(sweep.freqs))
    fan = list(f_an)
    for i, f in enumerate(freqs):
        a = ffem.index(f) if f in ffem else None
        b = fan.index(f) if f in fan else None
        if a is not None and b is not None:
            t = float(np.clip((np.log(f) - np.log(lo)) / (np.log(hi) - np.log(lo)), 0, 1))
            Za_o[i] = (1 - t) * sweep.Za[a] + t * Za[b]
            D_o[i] = (1 - t) * sweep.D[a] + t * D_a[b]
            H_o[i] = (1 - t) * sweep.H[a] + t * H[b]
            if G_o is not None:
                G_o[i] = (1 - t) * sweep.G[a] + t * G_a[b]
        elif a is not None:
            Za_o[i], D_o[i], H_o[i] = sweep.Za[a], sweep.D[a], sweep.H[a]
            if G_o is not None:
                G_o[i] = sweep.G[a]
        else:
            Za_o[i], D_o[i], H_o[i] = Za[b], D_a[b], H[b]
            if G_o is not None:
                G_o[i] = G_a[b]
    engines_used = (["fem", "fdtd"] if timings.get("fdtd") else
                    ["fem"] + (["line"] if net is not None else []) + (["bem"] if surfaces else []) + ["piston"])
    timings = {**sweep.timings, **timings, "fem_fmax": float(cut), "hybrid": True, "fem_freqs": len(ffem),
               "analytic_freqs": len(fan), "engines": engines_used,
               "line_fmax": float(line["fmax"]) if net is not None else 0.0,
               "bem_fmax": float(bem["fmax"]) if surfaces else 0.0}
    return SweepResult(np.asarray(freqs), sweep.source_labels, sweep.source_kinds, Za_o, D_o, H_o, sweep.obs,
                       sweep.snap_freqs, sweep.snap_fields, timings, sweep.mesh_summary, sweep.probes, G_o)


def _fdtd_band(doc, sweep, f_an, placements, obs, fd, status=None):
    """Za, H and probe rows G above the cut-over from the transient solver, with the probe rows laid out like the
    FEM's (sweep.probes), so the two blend and every graph reads them the same way."""
    import time as _time
    from ..fdtd import engine as FE
    from ..fdtd import plan as FP
    from ..fdtd.grid import build_grid
    from .pipeline import probes_for
    project = doc.project
    say = status or (lambda _t: None)
    gpu = bool(fd.get("gpu"))
    h = fd.get("h") or FP.cell_size(float(f_an[-1]))
    if gpu:
        from ..fdtd import backend as FB
        free = FB.cupy().cuda.runtime.memGetInfo()[0] / 1e9
        ext = _extent(project)
        if ext is not None:
            h = max(h, FP.fit_memory(ext, float(f_an[-1]), len(f_an), 0.7 * free))
    t0 = _time.time()
    say(f"transient solver: building the {h * 1000:.1f} mm grid")
    g = build_grid(doc, placements, h)
    for line in g.log:
        log.info("FDTD: %s", line)
    from ..materials import damping
    if damping.is_active(project):
        log.warning("FDTD: box damping (lining, fill) is not in the transient solver yet; above %.0f Hz the box "
                    "is simulated without it", f_an[0])
    res = FE.run(g, placements, list(sweep.source_kinds), f_an, obs, probes=probes_for(project), f_top=float(f_an[-1]),
                 use_gpu=gpu, progress=lambda d, n, m: say(f"transient solver: {m}"))
    # probe rows in the FEM's layout
    nrows = sweep.G.shape[1] if sweep.G is not None else 0
    G = np.zeros((len(f_an), nrows, len(placements)), complex)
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
    info = {"fdtd": True, "fdtd_h": h, "fdtd_cells": int(g.ncells), "fdtd_steps": int(res.timings["steps"]),
            "fdtd_s": _time.time() - t0, "fdtd_gpu": bool(res.timings["gpu"]),
            "fdtd_rate": float(res.timings["cell_updates_per_s"])}
    log.info("transient solver: %.0f - %.0f Hz on %.1f M cubes of %.1f mm in %.0f s", f_an[0], f_an[-1],
             g.ncells / 1e6, h * 1000, info["fdtd_s"])
    return res.Za, res.H, G, info


def _bem_surface(project, placements, exposed, net, h):
    """The cabinet's outside surface for the BEM at cell size h, with the cone fronts and openings as patches."""
    from ..fem import bem as B
    from ..geometry import wizard
    p = _wizard(project)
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
    """(nverts,) vertices inside the cabinet (for telling box resonances from artefacts of the air ball)."""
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
