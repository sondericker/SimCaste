"""Simulation plans: the engine catalog, every sensible plan for a project, its run time and fidelity, and the
recommendation for a time budget.

A plan is a chain of engines over the frequency range, e.g. 3D FEM 40-400 Hz -> transient (FDTD) 400 Hz-6 kHz ->
baffled piston 6-20 kHz. `candidates()` enumerates the plans that make sense for the project (presets x hand-over
frequencies x transient top / window), estimates each one's run time on this computer and scores its fidelity:

    fidelity = sum over physics aspects a of  w_a * (integral over log f of quality(engine(f), a) * relevance_a(f))
               / sum over aspects of w_a * (integral of relevance_a)                                  (0..100)

Aspects are what a speaker designer needs to see (box resonances, ports and lines, baffle diffraction, slots and odd
shapes, damping, directivity, 3D pictures); their weights follow the design (a sealed box has no port to get right,
damping counts only when there is damping, an imported CAD model has odd shapes). Engine qualities come from the
validation runs in docs/PLAN.md (solver accuracy table). The recommendation is the highest fidelity within the
budget; the Simulate page draws all candidates as time vs fidelity with the best-in-class (Pareto) front.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..constants import C0
from . import engines as E
from . import estimate as est

# ------------------------------------------------------------------ catalog
ENGINES = {
    "fem": {"name": "3D FEM", "long": "Full 3D finite elements (frequency domain)",
            "what": "Solves the wave equation in the air inside and around the cabinet, one frequency at a time. "
                    "Exact for everything the mesh resolves; cost grows steeply with frequency.",
            "strengths": "the reference: box modes, ports, lines, damping, diffraction, 3D fields",
            "limits": "slow above a few hundred Hz", "help": "eng:fem"},
    "fdtd": {"name": "Transient (FDTD)", "long": "Time-domain finite differences on cubes (GPU or multi-core CPU)",
             "what": "Fires a pulse from each cone and follows the sound through the whole cabinet and the air in "
                     "time; one run gives every frequency. Resonance continuation removes the time window's "
                     "smoothing, a dispersion-corrected transform keeps high frequencies in place.",
             "strengths": "whole cabinet to 20 kHz: slots, ports, diffraction, damping, 3D fields and a time movie",
             "limits": "needs an NVIDIA GPU for the top octaves (the CPU is fine to a few kHz)", "help": "eng:fdtd"},
    "line": {"name": "1D network", "long": "Ducts and chambers as exact lossy two-ports",
             "what": "Treats the box, ports and lines as one-dimensional ducts (with wall losses and fill): every "
                     "pipe resonance of a port or transmission line, almost instantly.",
             "strengths": "ports, lines, standing waves along them, in milliseconds",
             "limits": "no cross-modes, no shape detail; wizard designs only", "help": "eng:line"},
    "bem": {"name": "BEM radiation", "long": "Boundary elements on the real cabinet surface",
            "what": "Radiation from the cone and port openings over the real cabinet shape: baffle step, edge "
                    "diffraction and directivity.",
            "strengths": "cabinet shape and diffraction", "limits": "slower; wizard designs only", "help": "eng:bem"},
    "piston": {"name": "Baffled piston", "long": "Each cone as a piston on its baffle with edge diffraction",
               "what": "Closed-form radiation of a rigid piston, with the baffle edges' diffraction added.",
               "strengths": "instant, right on average at high frequencies",
               "limits": "ignores the box interior and the cabinet shape", "help": "eng:piston"},
    "modes": {"name": "Box resonances", "long": "Eigenmodes of the 3D model",
              "what": "The box's own resonances (frequency, Q, shape) from the 3D model, shown in 3D.",
              "strengths": "see where each resonance lives", "limits": "within the 3D range", "help": "eng:modes"},
}
# physics aspects: (label, help text)
ASPECTS = {
    "box": ("Box resonances", "standing waves inside the cabinet"),
    "ports": ("Ports & lines", "port tuning, pipe resonances of ports and lines"),
    "diffraction": ("Cabinet shape & edges", "baffle step, edge diffraction"),
    "geometry": ("Slots & odd shapes", "slotted panels, imported CAD detail, drivers behind panels"),
    "damping": ("Damping material", "lining and fill"),
    "directivity": ("Directivity", "off-axis response, polar maps, power response"),
    "fields": ("3D pictures", "pressure field animation, the time movie"),
}
# quality 0..1 of each engine (or engine pair) for each aspect, from the validation runs
QUALITY = {
    "fem": dict(box=1.0, ports=1.0, diffraction=1.0, geometry=1.0, damping=0.95, directivity=1.0, fields=1.0),
    "fdtd": dict(box=0.9, ports=0.92, diffraction=0.97, geometry=0.92, damping=0.92, directivity=0.97, fields=1.0),
    "line+bem": dict(box=0.55, ports=0.8, diffraction=0.9, geometry=0.2, damping=0.6, directivity=0.85, fields=0.0),
    "line+piston": dict(box=0.55, ports=0.8, diffraction=0.35, geometry=0.15, damping=0.6, directivity=0.45,
                        fields=0.0),
    "bem": dict(box=0.1, ports=0.15, diffraction=0.9, geometry=0.2, damping=0.1, directivity=0.85, fields=0.0),
    "piston": dict(box=0.1, ports=0.1, diffraction=0.35, geometry=0.1, damping=0.1, directivity=0.45, fields=0.0),
}
IMPRACTICAL_S = 3 * 3600          # longer than this: shown as not practical on this computer (can be overridden)


@dataclass
class Plan:
    key: str
    preset: str
    title: str
    chain: list                      # [(engine key, f_lo, f_hi)] for the sound outside
    inside: list                     # [(engine key, f_lo, f_hi)] for inside the box
    cut: float = 0.0                 # 3D FEM top (0 = no 3D)
    fdtd_top: float = 0.0
    window: str = "standard"
    cube: str = "auto"
    seconds: float = 0.0
    memory_gb: float = 0.0
    score: float = 0.0
    aspects: dict = field(default_factory=dict)
    available: bool = True
    reason: str = ""
    practical: bool = True
    where: str = ""                  # "GPU" / "CPU" for the transient solver
    notes: list = field(default_factory=list)

    def settings(self) -> dict:
        """What apply() writes into the project."""
        return {"preset": self.preset, "fem_fmax": self.cut, "fdtd_top": self.fdtd_top, "window": self.window,
                "cube": self.cube}


def _wizard(project):
    enc = project.enclosure
    return enc.params if (enc.kind == "wizard" and enc.params) else None


def weights(project) -> dict:
    """How much each aspect matters for this design."""
    p = _wizard(project)
    kind = p.get("type") if p else None
    from ..materials import damping
    behind = any(getattr(d, "mount", "wall") == "behind" for d in project.drivers)
    has_port = kind in ("ported", "tl", "bandpass4", "paraflex") or kind is None
    return {"box": 3.0, "ports": 3.0 if has_port else 0.0, "diffraction": 2.5,
            "geometry": 2.5 if (p is None or behind) else 0.5, "damping": 2.0 if damping.is_active(project) else 0.0,
            "directivity": 2.0, "fields": 1.5}


def _relevance(project, f):
    """Relevance of each aspect over frequency (1 where it matters)."""
    p = _wizard(project)
    if p:
        from ..geometry import wizard
        o = np.asarray(wizard.frame(p)["outer"], float)
    else:
        o = np.array([0.3, 0.45, 0.3])
    lmax, wb = float(o.max()), float(min(o[0], o[1]))
    lf = np.log(f)

    def below(fc):
        return 1.0 / (1.0 + np.exp((lf - np.log(fc)) * 4))

    def above(fc):
        return 1.0 / (1.0 + np.exp(-(lf - np.log(fc)) * 4))
    box_hi = 6 * C0 / (2 * lmax)
    return {"box": below(box_hi), "ports": below(2500.0), "diffraction": above(C0 / (2 * wb) / 2),
            "geometry": np.ones_like(f), "damping": below(3000.0), "directivity": above(1000.0),
            "fields": np.ones_like(f)}


def score(project, chain, inside, f_min, f_max, w=None):
    """Fidelity 0..100 and per-aspect 0..1 of an engine chain."""
    f = np.geomspace(max(f_min, 10.0), f_max, 160)
    w = w or weights(project)
    rel = _relevance(project, f)
    eng = np.empty(len(f), object)
    for key, lo, hi in chain:
        eng[(f >= lo * 0.999) & (f <= hi * 1.001)] = key
    eng_in = np.empty(len(f), object)
    for key, lo, hi in inside:
        eng_in[(f >= lo * 0.999) & (f <= hi * 1.001)] = key
    per, num, den = {}, 0.0, 0.0
    for a, wa in w.items():
        q = np.zeros(len(f))
        for i, k in enumerate(eng):
            k_out = k or "piston"
            k_in = eng_in[i]
            if a in ("box", "ports", "damping") and k_in is not None:
                # inside-the-box aspects follow the interior engine
                key = {"line": "line+piston"}.get(k_in, k_in)
            else:
                key = k_out
            q[i] = QUALITY.get(key, QUALITY["piston"])[a]
        r = rel[a]
        per[a] = float(np.sum(q * r) / max(np.sum(r), 1e-9))
        num += wa * np.sum(q * r)
        den += wa * np.sum(r)
    return 100.0 * num / max(den, 1e-9), per


# ------------------------------------------------------------------ machine
def total_ram_gb() -> float:
    """Installed memory (GB), without extra packages (Windows: GlobalMemoryStatusEx; macOS / Linux: sysconf)."""
    import os
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("avail", ctypes.c_ulonglong), ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong),
                            ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ave", ctypes.c_ulonglong)]
            m = MS()
            m.len = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.total / 1e9
        if hasattr(os, "sysconf"):
            return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    except Exception:  # noqa: BLE001
        pass
    return 16.0


def machine() -> dict:
    """What this computer offers the engines."""
    from ..fdtd import backend as FB
    from ..fdtd import cpu as FC
    from ..fdtd import plan as FP
    import os
    import platform
    gpu = FB.available()
    name = ""
    mem = 0.0
    if gpu:
        try:
            cp = FB.cupy()
            pr = cp.cuda.runtime.getDeviceProperties(0)
            name = pr["name"].decode()
            mem = cp.cuda.runtime.memGetInfo()[1] / 1e9
        except Exception:  # noqa: BLE001
            pass
    ram = total_ram_gb()
    cpu_ok = FC.available()
    return {"os": platform.system(), "mac": platform.system() == "Darwin", "gpu": gpu, "gpu_name": name,
            "gpu_mem_gb": mem, "gpu_reason": "" if gpu else (FB.reason() or "no NVIDIA GPU"),
            "cpu_threads": os.cpu_count() or 1, "cpu_compiled": cpu_ok, "ram_gb": ram,
            "fdtd_rate": FP.RATE["gpu"] if gpu else FP.RATE[FP.cpu_kind()]}


# ------------------------------------------------------------------ candidates
def _round_cut(x):
    for step in (50.0, 25.0):
        if x >= 4 * step:
            return float(round(x / step) * step)
    return float(round(x / 10.0) * 10.0)


def _fdtd_seconds(extent, top, ns, n_freqs, gpu, window, cube):
    from ..fdtd import plan as FP
    h = FP.cell_size(top) * E.FDTD_CUBES[cube][0]
    e = FP.estimate(extent, top, ns, max(n_freqs, 1), gpu, h=h, window=E.FDTD_WINDOWS[window][0])
    return e["seconds"] * 1.04 + 8.0, e["memory_gb"], h


def candidates(project, lib=None, ndofs_ref=None, extent=None, speed=1.0, mach=None) -> list:
    """Every sensible plan for this project with its estimated run time (s, on this computer) and fidelity.

    ndofs_ref: (unknowns, 3D top Hz, elements per wavelength, air volume m3) of a measured mesh, to scale the
    3D solver's size to other hand-over frequencies; extent: cabinet outside size (m), needed for the transient
    solver (wizard designs know it); speed: the app's learned 3D speed factor for this machine."""
    s = project.sweep
    mach = mach or machine()
    pl = E.plan(project, lib)
    ns = max(1, len(project.drivers))
    epw = project.mesh.elements_per_wavelength
    ext = extent if extent is not None else E._extent(project)
    w = weights(project)
    auto = est.auto_fem_fmax(project)
    lo_ok, hi_ok = s.f_min * 1.3, s.f_max / 1.2
    cuts = sorted({_round_cut(np.clip(c, lo_ok, hi_ok)) for c in (auto * 0.6, auto, auto * 1.6)})
    line_ok = pl["line"]["available"]
    forced = pl["line"]["forced"] and pl["preset"] != "instant"
    p = _wizard(project)
    internal = bool(p and p.get("type") in E.INTERNAL_TYPES)
    bem_ok = pl["bem"]["available"]
    fd_ok = pl["fdtd"]["available"]
    kinds = E._driver_kinds(project, lib)

    def nd_at(top):
        cell = est.cell_size(top, epw)
        if ndofs_ref:
            n0, t0, e0, vol = ndofs_ref
            return est.extrapolate_ndofs(n0, vol, est.cell_size(t0, e0), cell)
        if ext is not None:
            o = np.asarray(ext)
            R = 0.5 * float(np.linalg.norm(o)) + 0.05
            return est.extrapolate_ndofs(0, 4.19 * R ** 3, np.inf, cell)
        return est.extrapolate_ndofs(0, 0.2, np.inf, cell)

    def fem_time(cut):
        fp = est.plan(s.f_min, s.f_max, s.points_per_octave, cut)
        nd = nd_at(fp["fem_top"])
        t, _lo, _hi = est.seconds(nd, fp["n_fem"], fp["n_analytic"], speed, groups=fp["groups"], nsrc=ns,
                                  lowrank=121 if pl["fem"]["exterior"] == "dtn" else 0)
        return t, est.memory_gb(nd) * 1.2, fp

    out = []

    def add(plan):
        plan.score, plan.aspects = score(project, plan.chain, plan.inside, s.f_min, s.f_max, w)
        plan.practical = plan.available and plan.seconds <= IMPRACTICAL_S and plan.memory_gb <= mach["ram_gb"] * 0.8
        if plan.available and not plan.practical and not plan.reason:
            plan.reason = ("needs about %.0f GB of memory" % plan.memory_gb if plan.memory_gb > mach["ram_gb"] * 0.8
                           else "would take %s on this computer" % est.fmt_duration(plan.seconds))
        out.append(plan)

    inside_line = lambda lo, hi: [("line", lo, hi)] if (forced or internal) else []   # noqa: E731
    # Instant
    if line_ok:
        add(Plan("instant", "instant", "Instant", [("line+piston", s.f_min, s.f_max)], [("line", s.f_min, s.f_max)],
                 cut=0.0, seconds=2.0, memory_gb=0.3))     # measured ~1.5 s
    for cut in cuts:
        t3, m3, fp = fem_time(cut)
        f3 = [("fem", s.f_min, cut)]
        tag = f"{cut:.0f}"
        # Fast: 3D + piston
        add(Plan(f"fast@{tag}", "fast", "Fast", f3 + [("piston", cut, s.f_max)], f3 + inside_line(cut, s.f_max),
                 cut=cut, seconds=t3, memory_gb=m3))
        if line_ok and not internal:
            ltop = min(s.f_max, max(E._line_auto(project), cut * 1.5))
            add(Plan(f"lines@{tag}", "lines", "Ports & lines", f3 + [("line+piston", cut, s.f_max)],
                     f3 + [("line", cut, ltop)], cut=cut, seconds=t3 + 2, memory_gb=m3))
        if bem_ok:
            bfmax = min(pl["bem"]["cap"], max(2.0 * cut, 800.0))
            fb = [f for f in fp["freqs"] if cut / 1.12 <= f <= bfmax * 1.12]
            from ..geometry import wizard
            o = wizard.frame(p)["outer"]
            area = 2 * (o[0] * o[1] + o[1] * o[2] + o[0] * o[2])
            tb = est.bem_seconds(fb, area) * speed
            chain = f3 + [("line+bem" if line_ok else "bem", cut, bfmax), ("line+piston" if line_ok else "piston",
                                                                           bfmax, s.f_max)]
            add(Plan(f"detail@{tag}", "detail", "Full detail", chain,
                     f3 + ([("line", cut, s.f_max)] if line_ok else []), cut=cut, seconds=t3 + tb, memory_gb=m3))
        if fd_ok and "compression" not in kinds:
            tops = sorted({min(s.f_max, x) for x in (3000.0, 6000.0, 10000.0, s.f_max) if x >= cut * 3})
            for top in tops:
                for win in ("fast", "standard"):
                    if ext is None:
                        tf, mf, h = 60.0, 1.0, 0.0
                        reason = "the cabinet's size is measured with the mesh (a few seconds)"
                    else:
                        fpt = est.plan(s.f_min, top, s.points_per_octave, cut)
                        tf, mf, h = _fdtd_seconds(ext, top, ns, fpt["n_analytic"], mach["gpu"], win, "auto")
                        reason = ""
                    chain = f3 + [("fdtd", cut, top)] + ([("piston", top, s.f_max)] if top < s.f_max / 1.12 else [])
                    inside = f3 + [("fdtd", cut, top)] + inside_line(top, s.f_max)
                    pln = Plan(f"fdtd@{tag}/{top:.0f}/{win}", "fdtd", "GPU transient" if mach["gpu"] else "Transient",
                               chain, inside, cut=cut, fdtd_top=top, window=win, seconds=t3 + tf,
                               memory_gb=max(m3, mf if not mach["gpu"] else 0.0), where="GPU" if mach["gpu"] else "CPU",
                               reason=reason)
                    if mach["gpu"] and mf > 0.85 * max(mach["gpu_mem_gb"], 1.0):
                        pln.notes.append("the cubes are enlarged to fit the GPU's memory")
                    add(pln)
                    if win == "fast":
                        pln.score -= 1.5          # 10 ms window: resonances a little less sharp (continued)
    # All 3D
    t3, m3, _fp = fem_time(0.0)
    add(Plan("all3d", "all3d", "All 3D", [("fem", s.f_min, s.f_max)], [("fem", s.f_min, s.f_max)], cut=0.0,
             seconds=t3, memory_gb=m3))
    return out


def pareto(plans) -> list:
    """The best-in-class plans: no other plan is both faster and higher fidelity."""
    ok = sorted([p for p in plans if p.available and p.practical], key=lambda p: (p.seconds, -p.score))
    front, best = [], -1.0
    for p in ok:
        if p.score > best + 0.05:
            front.append(p)
            best = p.score
    return front


def recommend(plans, budget_s: float):
    """Highest fidelity within the budget (practical plans only); a point of fidelity is worth halving the time."""
    ok = [p for p in plans if p.available and p.practical and p.seconds <= budget_s]
    if not ok:
        ok = sorted([p for p in plans if p.available and p.practical], key=lambda p: p.seconds)[:1]
    if not ok:
        return None
    return max(ok, key=lambda p: p.score - 1.0 * np.log2(max(p.seconds, 1.0) / 60.0) * 0.5)


def reasons(project, plan, mach, lib=None) -> list:
    """Plain-language reasons for a plan, for the recommendation card."""
    out = []
    p = _wizard(project)
    kind = p.get("type") if p else None
    names = {"sealed": "sealed box", "ported": "ported box", "tl": "transmission line", "bandpass4": "bandpass box",
             "paraflex": "para-flex"}
    if plan.cut > 0:
        why = {"tl": "the line's resonances", "paraflex": "the folded lines", "bandpass4": "the two chambers",
               "ported": "the port and the box", "sealed": "the box"}.get(kind, "the cabinet")
        out.append(f"3D up to {plan.cut:.0f} Hz: {why} behave three-dimensionally there"
                   + (f" ({names[kind]})" if kind in names else ""))
    if plan.preset == "fdtd":
        where = (f"on the {mach['gpu_name'] or 'NVIDIA GPU'}" if mach["gpu"] else
                 f"on the CPU ({mach['cpu_threads']} threads{'' if mach['cpu_compiled'] else ', NumPy'})")
        out.append(f"Transient solver {where} from {plan.cut:.0f} Hz to {plan.fdtd_top / 1000:.0f} kHz: the whole "
                   "cabinet, slots, ports and edge diffraction in one run, with 3D pictures and a time movie")
        if plan.fdtd_top < project.sweep.f_max / 1.12:
            out.append(f"Above {plan.fdtd_top / 1000:.0f} kHz each cone as a baffled piston (the cabinet matters "
                       "less there, and it saves time)")
        from ..materials import damping
        if damping.is_active(project):
            out.append("Your damping (" + damping.summary(project) + ") is included in the transient solver")
    elif plan.preset in ("lines", "detail", "instant"):
        out.append("The 1D network follows the ports and lines up the range in milliseconds")
        if plan.preset == "detail":
            out.append("BEM radiation from the real cabinet shape for the baffle step and edges")
    elif plan.preset == "fast":
        out.append("Above the 3D range each cone as a piston on its baffle: fast, right on average")
    if not p:
        out.append("Imported CAD: the 1D network and BEM need a wizard design, so 3D and the transient solver do "
                   "the work")
    if not mach["gpu"] and plan.preset == "fdtd":
        out.append("No NVIDIA GPU here" + (" (Mac)" if mach["mac"] else "") + ": the transient solver runs on the "
                   "CPU, fine up to a few kHz; higher tops are marked if they would take too long")
    return out


def apply(project, plan_or_settings) -> None:
    """Write a plan's engines and hand-over frequencies into the project's sweep settings."""
    st = plan_or_settings.settings() if isinstance(plan_or_settings, Plan) else dict(plan_or_settings)
    s = project.sweep
    eng = dict(getattr(s, "engines", None) or {})
    eng["preset"] = st["preset"]
    eng.pop("line", None)
    eng.pop("bem", None)
    fd = dict(eng.get("fdtd") or {})
    if st["preset"] == "fdtd":
        fd.update(top=float(st.get("fdtd_top") or 0.0), window=st.get("window", "standard"),
                  cube=st.get("cube", "auto"))
    eng["fdtd"] = fd
    s.engines = eng
    if st["preset"] == "all3d":
        s.fem_fmax = 0.0
    elif st["preset"] != "instant":
        s.fem_fmax = float(st["fem_fmax"])
    from .pipeline import fem_top
    project.mesh.f_max = fem_top(project)


def describe(project, eng) -> dict:
    """The current settings as lanes for the plan diagram: {"outside", "inside", "fields": [(engine, lo, hi)],
    "handles": [dict(key, f, lo, hi, label)], "seam": (lo, hi) | None, "score", "aspects", "weights"}.
    eng: engines.plan(project)."""
    s = project.sweep
    f0, f1 = float(s.f_min), float(s.f_max)
    preset = eng.get("preset", "fast")
    cut = float(eng.get("cut") or 0)
    ln = eng["line"]
    forced = ln["available"] and ln["forced"] and preset != "instant"
    handles, seam = [], None
    cut_handle = dict(key="cut", f=cut, lo=f0 * 1.3, hi=f1 / 1.2, label="3D up to")
    if preset == "instant":
        out, ins, fld = [("line+piston", f0, f1)], [("line", f0, f1)], []
    elif not eng["hybrid"]:
        out = ins = fld = [("fem", f0, f1)]
        if preset != "all3d":
            handles.append(cut_handle)
    else:
        f3 = [("fem", f0, cut)]
        fd = eng.get("fdtd") or {}
        if preset == "fdtd" and fd.get("on"):
            top = float(fd["top"])
            out = f3 + [("fdtd", cut, top)] + ([("piston", top, f1)] if fd["piston_above"] else [])
            ins = f3 + [("fdtd", cut, top)] + ([("line", top, f1)] if (forced and fd["piston_above"]) else [])
            fld = f3 + ([("fdtd", cut, top)] if fd["options"].get("fields", True) else [])
            cut_handle["hi"] = min(f1 / 1.2, top / 2)
            handles += [cut_handle, dict(key="fdtd_top", f=top, lo=max(cut * 2, 500.0), hi=f1,
                                         label="Transient up to")]
            seam = (cut / E.SEAM_RANGE, cut)
        else:
            handles.append(cut_handle)
            bm = eng["bem"]
            line_on = ln["available"] and ln["on"]
            rad = "line+piston" if line_on else "piston"
            if bm["available"] and bm["on"] and bm["fmax"] > cut:
                out = f3 + [("line+bem" if line_on else "bem", cut, bm["fmax"]), (rad, bm["fmax"], f1)]
            else:
                out = f3 + [(rad, cut, f1)]
            ltop = f1 if ln.get("forced") else min(f1, ln.get("fmax") or f1)
            ins = f3 + ([("line", cut, ltop)] if line_on else [])
            fld = f3
    sc, asp = score(project, out, ins, f0, f1)
    return {"outside": out, "inside": ins, "fields": fld, "handles": handles, "seam": seam, "score": sc,
            "aspects": asp, "weights": weights(project)}
