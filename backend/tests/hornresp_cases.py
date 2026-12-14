"""Reference designs for the Hornresp cross-check (improvement plan B4), shared by tools/hornresp_run.py (which
runs Hornresp on them) and test_hornresp.py (which compares SimCaste with the stored Hornresp results).

Each case is a SimCaste wizard design at round dimensions plus the Hornresp input record of the same air:
chambers as Vrc / Lrc (volume, length), lines as horn segments (area, length), ports as Ap / Lpt. Both programs get
the same driver numbers (rounded to the digits a Hornresp record holds) and no losses: SimCaste without wall
boundary layers or cabinet loss, Hornresp with the vented-box leakage QL = 100. What is compared is then the acoustic
modelling itself (duct network, driver coupling, radiation), not loss models.

SimCaste side (`simcaste`): the 1D box & line network (lumped/boxmodel.py) gives the load on the cone from inside
the box and the volume velocity out of every opening; the front of an exposed cone carries the baffled piston
load. Every source then radiates the way Hornresp's "acoustical power" chart assumes: its power spread evenly over
half space (Ang = 2 pi), the sources summed with their phases and no path difference. The driver is solved by
SimCaste's own evaluate() (post/response.py).
"""
from __future__ import annotations

import copy
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parent / "data" / "hornresp"
TEMPLATES = DATA / "templates"
WALL = 0.019
QL = 100.0       # Hornresp's vented-box leakage Q: as high as it accepts (SimCaste side: lossless)

# case: (enclosure params, library driver id, Hornresp template)
CASES = {
    "sealed": ({"type": "sealed", "inner": [0.40, 0.50, 0.30], "wall": WALL}, "generic-12-woofer", "closed"),
    "ported": ({"type": "ported", "inner": [0.40, 0.50, 0.30], "wall": WALL,
                "port": {"shape": "round", "radius": 0.05, "length": 0.20, "fb": None,
                         "x": WALL + 0.20, "y": WALL + 0.40}}, "generic-12-woofer", "reflex"),
    "tl": ({"type": "tl", "inner": [0.30, 0.30, 1.60], "wall": WALL, "tl": {"folds": 0, "panel": WALL}},
           "generic-10-woofer", "tl"),
    # para-flex with one cross-section everywhere (front column, folds, under-partition run and shared section all
    # 0.24 m x 0.30 m), so it maps onto Hornresp's type 3 paraflex horn without any taper-or-step ambiguity
    "paraflex": ({"type": "paraflex", "inner": [0.30, 0.80, 1.017], "wall": WALL,
                  "paraflex": {"front_depth": 0.24, "panel": WALL, "folds": 3, "junction_height": 0.24,
                               "htr_length": 0.30, "fold": "vertical", "orientation": "down"}},
                 "generic-10-woofer", "paraflex3"),
}


def project(name):
    """The SimCaste project of a case (lossless, as the comparison needs)."""
    from speakersim.geometry import wizard
    from speakersim.project.model import DriverInstance, EnclosureSpec, Project
    params, did, _ = CASES[name]
    params = copy.deepcopy(params)
    m = wizard.mounts(params)[0]
    p = Project(name=f"hornresp {name}", enclosure=EnclosureSpec(kind="wizard", params=params),
                drivers=[DriverInstance(label="Woofer", driver_id=did, center=list(m["center"]),
                                        axis=list(m["axis"]))])
    p.sweep.boundary_losses = False
    p.sweep.damping = {"walls": "rigid"}
    return p


def _rounded_driver(did):
    """The library driver with its parameters rounded the way a Hornresp record stores them (both sides use these)."""
    from speakersim.drivers import DriverLibrary
    d = copy.deepcopy(DriverLibrary().get(did))
    d.Re = round(d.Re, 2)
    d.Le = round((d.Le or 0.0) * 1e3, 2) * 1e-3
    d.L2 = d.R2 = None
    d.Bl = round(d.Bl, 2)
    d.Rms = round(d.Rms, 2)
    d.Mmd = round(d.Mmd * 1e3, 2) * 1e-3
    d.Cms = float(f"{d.Cms:.2E}")
    return d


def _network(name):
    from speakersim.lumped.boxmodel import BoxNetwork
    from speakersim.project import pipeline
    p = project(name)
    pl, _ = pipeline.resolve_drivers(p)
    return p, pl, BoxNetwork(p, pl)


# ------------------------------------------------------------------ Hornresp record
def _fmt(v, sci=False):
    return f"{v:.2E}" if sci else f"{v:.2f}"


def _set(lines, key, value, nth=0):
    """Set the nth 'key = ...' line (keys repeat: S2, Con, ...)."""
    k = 0
    for i, ln in enumerate(lines):
        if ln.split("=")[0].strip() == key:
            if k == nth:
                lines[i] = f"{key} = {value}"
                return
            k += 1
    raise KeyError(f"{key} #{nth} not in the template")


def record(name) -> str:
    """The Hornresp input record of a case (from the template Hornresp's Input Wizard exported for the topology)."""
    from speakersim.geometry import wizard
    params, did, tpl = CASES[name]
    p, pl, net = _network(name)
    d = _rounded_driver(did)
    lines = (TEMPLATES / f"{tpl}.txt").read_text(encoding="latin-1").splitlines()
    _set(lines, "Comment", f"SimCaste cross-check: {name} ({did}, wizard design at round sizes)")
    _set(lines, "Ang", "2.0 x Pi")
    _set(lines, "Eg", "2.83")
    _set(lines, "Rg", "0.00")
    Sd = np.pi * pl[0].radius ** 2
    for k, v in (("Sd", _fmt(Sd * 1e4)), ("Bl", _fmt(d.Bl)), ("Cms", _fmt(d.Cms, True)), ("Rms", _fmt(d.Rms)),
                 ("Mmd", _fmt(d.Mmd * 1e3)), ("Le", _fmt(d.Le * 1e3)), ("Re", _fmt(d.Re))):
        _set(lines, k, v)
    w, h, dep = params["inner"]
    if tpl in ("closed", "reflex"):
        _set(lines, "Vrc", _fmt(w * h * dep * 1e3))
        _set(lines, "Lrc", _fmt(dep * 1e2))
        if tpl == "reflex":
            _set(lines, "Cir", _fmt(-(100 + 10 * QL)))           # a vented box keeps QL in this slot
            op = wizard.openings(params)[0]
            _set(lines, "Ap", _fmt(op["area"] * 1e4))
            _set(lines, "Lpt", _fmt(op["length"] * 1e2))
    elif tpl == "tl":
        S = w * h
        L = sum(pc["l"] for pc in net.pieces)
        for k, v in (("S1", S), ("S2", S)):
            _set(lines, k, _fmt(v * 1e4))
        _set(lines, "Con", "0.01", 0)                           # driver at the closed end (help: L12 = 0.01 cm)
        _set(lines, "S2", _fmt(S * 1e4), 1)
        _set(lines, "S3", _fmt(net.openings[0]["area"] * 1e4))
        _set(lines, "Con", _fmt(L * 1e2), 1)
    elif tpl == "paraflex3":
        # Hornresp PH3: driver side 1 -> H5 stub | H6 -> junction; side 2 -> H7 -> H1 stub | H2 -> H3 -> junction;
        # H4 junction -> mouth. SimCaste: HTR = H6, LTR = H7 + H2 + H3, shared section = H4.
        htr, ltr, shared, S = _paraflex_lengths(net)
        A = _fmt(S * 1e4)
        for k, nth in (("S1", 0), ("S2", 0), ("S2", 1), ("S3", 0), ("S3", 1), ("S4", 0), ("S4", 1),
                       ("S6", 0), ("S8", 0), ("S9", 0)):
            _set(lines, k, A, nth)
        _set(lines, "S5", _fmt(net.openings[0]["area"] * 1e4))
        for nth, L in enumerate((0.0001, 0.40 * ltr, 0.40 * ltr, shared, 0.0001, htr, 0.20 * ltr)):
            _set(lines, "Con", _fmt(L * 1e2), nth)       # L12, L23, L34, L45, L67, L78, L89
    elif tpl == "bp4":
        bp = params["bandpass"]
        dr = dep * bp["rear_fraction"]
        df = dep - dr - bp["panel"]
        op = wizard.openings(params)[0]
        for k, v in (("Vc1", w * h * df * 1e3), ("Lc1", df * 1e2), ("Ap1", op["area"] * 1e4),
                     ("Lp1", op["length"] * 1e2), ("Vc2", w * h * dr * 1e3), ("Lc2", dr * 1e2)):
            _set(lines, k, _fmt(v))
        _set(lines, "QL", _fmt(QL))
    return "\r\n".join(lines) + "\r\n"


def _paraflex_lengths(net):
    """(HTR, LTR, shared) path lengths and the (single) cross-section of a para-flex network: driver front node to
    the junction, driver back node to the junction, junction to the mouth."""
    import heapq
    adj = {}
    for pc in net.pieces:
        adj.setdefault(pc["a"], []).append((pc["b"], pc["l"]))
        adj.setdefault(pc["b"], []).append((pc["a"], pc["l"]))

    def dist(a):
        d = {a: 0.0}
        q = [(0.0, a)]
        while q:
            x, n = heapq.heappop(q)
            for m, l in adj[n]:
                if x + l < d.get(m, 1e9):
                    d[m] = x + l
                    heapq.heappush(q, (x + l, m))
        return d
    front, back = net.inj[0][0][0], net.inj[0][1][0]
    J = next(n for n, e in adj.items() if len(e) == 3)
    mouth = net.openings[0]["node"]
    areas = {round(pc["S"], 5) for pc in net.pieces}
    assert len(areas) == 1, f"the para-flex case must have one cross-section, has {sorted(areas)}"
    return dist(front)[J], dist(back)[J], dist(J)[mouth], net.pieces[0]["S"]


# ------------------------------------------------------------------ SimCaste side
def _power_factor(a, k):
    """|p| of a baffled piston from its radiated power (spread over 2 pi) relative to the small-source value."""
    from speakersim.fem.analytic import radiation_impedance
    x = 2 * k * a
    R = np.real(radiation_impedance(a, k)) / (1.2 * 343.0 * np.pi * a * a)     # R1(2ka); only the ratio matters
    return np.sqrt(np.where(x > 1e-6, R / np.maximum(x * x / 8, 1e-30), 1.0))


def simcaste(name, freqs):
    """{f, Ze (complex), spl (dB re 20 uPa at 1 m, 2.83 V), xd (mm, peak)} of the SimCaste model of a case."""
    from speakersim.constants import C0, RHO0
    from speakersim.fem.analytic import radiation_impedance
    from speakersim.fem.simulation import Observation, SweepResult
    from speakersim.post.response import Drive, evaluate
    params, did, _ = CASES[name]
    p, pl, net = _network(name)
    d = _rounded_driver(did)
    f = np.asarray(freqs, float)
    w = 2 * np.pi * f
    k = w / C0
    a = pl[0].radius
    Sd = np.pi * a * a
    Za = np.zeros((len(f), 1, 1), complex)
    pr = np.zeros(len(f), complex)
    for i, fi in enumerate(f):
        sol = net.solve(fi)
        Za[i, 0, 0] = sol["Za"][0, 0]
        q = []
        if net.exposed[0]:
            Za[i, 0, 0] += radiation_impedance(a, k[i])
            q.append((Sd, a))
        for op, Q in zip(net.openings, sol["Q"][:, 0]):
            q.append((Q, np.sqrt(op["area"] / np.pi)))
        pr[i] = sum(1j * w[i] * RHO0 * qq / (2 * np.pi) * _power_factor(ae, k[i]) for qq, ae in q)
    obs = Observation(ref=np.zeros(3), forward=np.array([0, 0, 1.0]), up=np.array([0, 1.0, 0]), r_eval=1.0,
                      angles_deg=np.array([0.0]))
    npts = len(obs.points())
    H = np.repeat(pr[:, None, None], npts, axis=1)
    sw = SweepResult(freqs=f, source_labels=["Woofer"], source_kinds=["woofer"], Za=Za,
                     D=np.zeros((len(f), 1, 0), complex), H=H, obs=obs, snap_freqs=np.zeros(0),
                     snap_fields=np.zeros((0, 0, 1), complex), timings={}, mesh_summary={})
    r = evaluate(sw, [d], [Drive(voltage=2.83)])
    dr = r["drivers"]["Woofer"]
    return {"f": f, "Ze": dr["impedance"], "spl": 20 * np.log10(np.abs(r["on_axis"]) / 20e-6),
            "xd": np.abs(dr["excursion"]) * np.sqrt(2) * 1e3, "valid_fmax": net.valid_fmax()}


def hornresp(name):
    """The stored Hornresp chart data of a case: {f, Ze (magnitude), ze_phase (deg), spl, xd}."""
    path = DATA / f"{name}.txt"
    rows = [ln.split("\t") for ln in path.read_text(encoding="latin-1").splitlines()[1:] if ln.strip()]
    A = np.array([[float(x) for x in r] for r in rows])
    return {"f": A[:, 0], "spl": A[:, 4], "Ze": A[:, 5], "xd": A[:, 6], "ze_phase": A[:, 15]}
