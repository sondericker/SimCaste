"""The whole speaker through its crossover: every channel's filter (active) or network (passive) applied to that
channel's own response and impedance, then summed.

A "source" is one crossover channel's acoustic and electrical behavior on its own: the complex on-axis pressure at
1 m per volt at the channel's terminals, `p`, and the complex impedance of the channel's drivers, `Z`. Sources come
either from the instant box model (lumped driver-in-box model with a baffle-step estimate) or from a finished 3D
simulation (the FEM run evaluated with only that channel driven), so the same crossover is judged both ways.
"""
from __future__ import annotations

import numpy as np

from ..constants import C0, P_REF
from . import network

F_DEFAULT = np.geomspace(10, 20000, 600)


def is_passive(xo: dict) -> bool:
    return (xo or {}).get("type") == "passive"


def headline(xo: dict) -> str:
    """'Passive 2-way, Passive hi-fi, LR2 (complete) at 2 kHz' / 'Active 3-way' / 'none' (reports)."""
    xo = xo or {}
    if not xo.get("enabled"):
        return "none"
    n = len(xo.get("channels", []))
    out = f"{'Passive' if is_passive(xo) else 'Active'} {n}-way" if n > 1 else "Filters on one channel"
    from .design import XO_BY_ID
    t = XO_BY_ID.get(xo.get("template", ""))
    if t is not None:
        fc = xo.get("fc")
        out += f" · {t.title}" + (f" at {fc / 1000:g} kHz" if fc and fc >= 1000 else
                                          f" at {fc:.0f} Hz" if fc else "")
    elif xo.get("template") == "custom":
        out += ", edited by hand"
    return out


def channel_lines(xo: dict) -> list:
    """[(channel name, [line, ...])]: a passive way's parts in order from the amplifier, an active way's filters
    and DSP blocks, then its level, delay and polarity (reports and exports)."""
    from . import dsp
    passive = is_passive(xo)
    out = []
    for ch in (xo or {}).get("channels", []):
        lines = []
        if passive:
            for i, p in enumerate(ch.get("network") or []):
                if p.get("on", True):
                    lines.append(f"{i + 1}. {network.describe(p)}")
            if not lines:
                lines.append("no parts (driver straight on the amplifier)")
        else:
            for spec, name in ((ch.get("hp"), "high-pass"), (ch.get("lp"), "low-pass")):
                if spec:
                    k = {"bw": "Butterworth", "lr": "Linkwitz-Riley"}.get(spec[0], str(spec[0]))
                    lines.append(f"{k} order {int(spec[1])} {name} at {float(spec[2]):.0f} Hz")
            lines += [dsp.describe(b) for b in ch.get("dsp") or [] if b.get("on", True)]
            if not lines:
                lines.append("no filters")
        extra = []
        if ch.get("gain_db"):
            extra.append(f"level {float(ch['gain_db']):+.1f} dB")
        if ch.get("delay_s"):
            extra.append(f"delay {float(ch['delay_s']) * 1000:.3f} ms")
        if int(ch.get("polarity", 1)) < 0:
            extra.append("driver wired with inverted polarity")
        if extra:
            lines.append(", ".join(extra))
        out.append((ch.get("name", "Channel"), lines))
    return out


def filter_tf(ch: dict, f: np.ndarray) -> np.ndarray:
    """Active channel: the ideal high-pass x low-pass transfer, then the channel's DSP blocks (crossover/dsp.py)."""
    from ..post.response import _filter
    from .dsp import chain_tf
    h = chain_tf(ch.get("dsp"), f)
    if ch.get("hp"):
        h = h * _filter(tuple(ch["hp"]), f, high=True)
    if ch.get("lp"):
        h = h * _filter(tuple(ch["lp"]), f, high=False)
    return h


def trims(ch: dict, f: np.ndarray, passive: bool) -> np.ndarray:
    """Level, polarity and delay. A passive channel has no gain stage (levels come from L-pads), so its gain is 1."""
    g = 1.0 if passive else 10 ** (float(ch.get("gain_db", 0.0)) / 20)
    return g * int(ch.get("polarity", 1)) * np.exp(-2j * np.pi * f * float(ch.get("delay_s", 0.0)))


def channel_transfer(xo: dict, ch: dict, f: np.ndarray, Zload: np.ndarray) -> dict:
    """{"H": channel terminal voltage per amplifier volt (filters, trims), "Zamp": impedance the amplifier sees}."""
    passive = is_passive(xo)
    if passive:
        sol = network.solve(ch.get("network") or [], f, Zload)
        H, Zamp = sol["H"], sol["Zin"]
    else:
        H, Zamp = filter_tf(ch, f), np.asarray(Zload, complex)
    return {"H": H * trims(ch, f, passive), "Zamp": Zamp}


def evaluate(xo: dict, sources: dict, f: np.ndarray) -> dict:
    """sources: {channel name: {"p": complex Pa per volt at 1 m, "Z": complex ohm, optional "p_off": {deg: ...}}}.

    Returns {"f", "total", "spl", "channels": {name: {"p", "spl", "H", "Zamp", "Zload", "p_raw"}}, "Zamp": the
    impedance the amplifier sees (passive: all channels in parallel on one amplifier; active: per channel only),
    "off": {deg: complex total} (when the sources carry off-axis data)}."""
    V = float(xo.get("voltage", 2.83))
    total = np.zeros(len(f), complex)
    off = {}
    chans = {}
    Yamp = np.zeros(len(f), complex)
    for ch in xo.get("channels", []):
        src = sources.get(ch["name"])
        if src is None:
            continue
        t = channel_transfer(xo, ch, f, src["Z"])
        p = V * t["H"] * src["p"]
        total = total + p
        for deg, po in (src.get("p_off") or {}).items():
            off[deg] = off.get(deg, 0) + V * t["H"] * po
        Yamp = Yamp + 1.0 / t["Zamp"]
        chans[ch["name"]] = {"p": p, "spl": spl(p), "H": t["H"], "Zamp": t["Zamp"], "Zload": src["Z"],
                             "p_raw": V * src["p"], "role": ch.get("role")}
    out = {"f": f, "total": total, "spl": spl(total), "channels": chans, "off": off}
    out["Zamp"] = 1.0 / Yamp if is_passive(xo) and chans else None
    return out


def spl(p):
    return 20 * np.log10(np.abs(p) / P_REF + 1e-30)


def summary(res: dict, band=(200.0, 15000.0)) -> dict:
    """Numbers for the status line: summed-response deviation in the band, the minimum impedance."""
    f, s = res["f"], res["spl"]
    m = (f >= band[0]) & (f <= min(band[1], f[-1]))
    out = {}
    if m.sum() > 4:
        ref = float(np.median(s[m]))
        out["ref_db"] = ref
        out["dev_db"] = (float(np.min(s[m]) - ref), float(np.max(s[m]) - ref))
    Z = res.get("Zamp")
    if Z is not None:
        a = np.abs(Z)
        i = int(np.nanargmin(a))
        out["zmin"] = (float(a[i]), float(f[i]))
    return out


def mid_band(fc_lo: float, fc: float) -> tuple:
    """Where a band-pass mid plays at full level: between its two crossover points (their middle third-octave when
    they're close)."""
    if fc / fc_lo > 1.6 ** 2:
        return fc_lo * 1.25, fc / 1.25
    c = float(np.sqrt(fc_lo * fc))
    return c / 1.12, c * 1.12


def match_level(res: dict, low: str, high: str, fc: float, low_band=None, high_band=None) -> float:
    """dB to ADD to the high channel so its passband (1.6-4 x fc) matches the low channel's (fc/4 - fc/1.6).
    low_band / high_band (Hz, Hz): a way's own passband instead, for a mid that stops at the next crossover."""
    f = res["f"]
    lo = res["channels"].get(low)
    hi = res["channels"].get(high)
    if lo is None or hi is None:
        return 0.0
    a, b = low_band or (fc / 4, fc / 1.6)
    wb = (f > a) & (f < b)
    a, b = high_band or (fc * 1.6, min(fc * 4, 15000))
    tb = (f > a) & (f < b)
    if not wb.any() or not tb.any():
        return 0.0
    from ..post.refine import log_weights
    w = log_weights(f)
    return float(np.average(lo["spl"][wb], weights=w[wb]) - np.average(hi["spl"][tb], weights=w[tb]))


# ------------------------------------------------------------------ sources
def _combine(parts, wiring):
    """Members of one channel (each {"p" per volt, "Z"}): parallel = each gets the channel voltage; series =
    the voltage divides by impedance, one current."""
    if wiring == "series_parallel" and len(parts) > 3:
        h = len(parts) // 2
        return _combine([_combine(parts[:h], "series"), _combine(parts[h:], "series")], "parallel")
    if wiring == "series" and len(parts) > 1:
        Zs = sum(q["Z"] for q in parts)
        return {"p": sum(q["p"] * q["Z"] / Zs for q in parts), "Z": Zs}
    Y = sum(1.0 / q["Z"] for q in parts)
    return {"p": sum(q["p"] for q in parts), "Z": 1.0 / Y}


def baffle_width(project) -> float:
    from ..geometry import wizard
    if project.enclosure.kind == "wizard" and project.enclosure.params:
        try:
            return float(wizard.frame(project.enclosure.params)["outer"][0])
        except Exception:   # noqa: BLE001
            pass
    return 0.25


def sources_box_model(project, lib, f=F_DEFAULT, channels=None) -> dict:
    """Instant sources: each driver in its box (lumped model), a baffle-step estimate from the front's width.
    Woofers sharing a wizard box each get an equal share of it; tweeters use their own sealed back chamber."""
    from ..geometry import wizard
    from ..geometry.wizard_design import _baffle_step
    from ..lumped import preview as pv
    prm = project.enclosure.params if project.enclosure.kind == "wizard" else None
    box = None
    if prm and prm.get("type") in ("sealed", "ported"):
        try:
            info = wizard.describe(prm)
            box = {"kind": prm["type"], "volume": info["net_volume"], "port_area": info.get("port_area"),
                   "port_length": info.get("port_length")}
        except Exception:   # noqa: BLE001
            box = None
    # transmission lines, bandpass and para-flex: the wizard's own instant model for the type (the same curves the
    # wizard showed while designing), from its stored choices (or reconstructed ones for older designs)
    wiz = None
    if prm and prm.get("type") in ("tl", "bandpass4", "paraflex"):
        try:
            from ..geometry import wizard_design as wd
            enc = project.enclosure
            ids = [i.driver_id for i in project.drivers]
            c = (wd.choice_from_dict(enc.wizard_choice) if getattr(enc, "wizard_choice", None)
                 else wd.choice_from_design(prm, ids, lib))
            woofer = next((lib.get(i) for i in ids if lib.get(i).kind not in ("tweeter", "compression", "passive")),
                          None)
            if woofer is not None:
                pp = wd.preview_params(c, woofer, prm["inner"][0])
                if prm["type"] == "paraflex":
                    pp.update(wd._pf_targets(c, woofer, wizard.describe(prm)))
                else:
                    info = wizard.describe(prm)
                    if prm["type"] == "tl":
                        pp.update(line_length=info["line_length"], line_area=info["line_area"])
                    else:
                        pp.update(rear_volume=info["rear_volume"], front_volume=info["front_volume"],
                                  port_length=info["port_length"])
                wiz = (prm["type"], pp)
        except Exception:   # noqa: BLE001 - fall back to the closed-baffle estimate below
            wiz = None
    bs = _baffle_step(f, baffle_width(project))
    insts = {i.id: i for i in project.drivers}
    models = {}
    for i in project.drivers:
        try:
            models[i.id] = lib.for_instance(i)
        except Exception:   # noqa: BLE001
            pass
    in_box = [i for i in project.drivers if i.id in models and models[i.id].kind not in ("tweeter", "compression",
                                                                                          "passive")]
    nbox = max(len(in_box), 1)

    def one(iid):
        d = models[iid]
        if d.kind == "compression":     # no T/S data: its datasheet on-horn level (the wizard's model), at 1 V
            from ..geometry.wizard_design import _cd_preview
            rt, pc = _cd_preview(d, f)
            p = pc / 2.83 * np.exp(2j * np.pi * f / C0)        # on its horn: no baffle step; phase at 1 m as below
            return {"p": p, "Z": np.asarray(rt["Z"], complex)}
        if d.kind == "tweeter":
            r = pv.predict("sealed", d, {"volume": 1.0}, V=1.0, f=f)
        elif wiz is not None:
            kind, pp = wiz
            q = dict(pp)
            if nbox > 1:                       # n woofers share the box: each gets 1/n of its air and openings
                for k_ in ("volume", "rear_volume", "front_volume", "port_area", "line_area", "htr_area",
                           "mouth_area"):
                    if q.get(k_):
                        q[k_] = q[k_] / nbox
            r = pv.predict(kind, d, q, V=1.0, f=f)
        elif box and box["kind"] == "ported" and box.get("port_area"):
            r = pv.predict("ported", d, {"volume": box["volume"] / nbox, "port_area": box["port_area"] / nbox,
                                         "port_length": box["port_length"]}, V=1.0, f=f)
        elif box:
            r = pv.predict("sealed", d, {"volume": box["volume"] / nbox}, V=1.0, f=f)
        else:   # not a wizard box: the driver on a large closed baffle
            r = pv.predict("sealed", d, {"volume": max(20 * (d.Vas or 0.05), 0.2)}, V=1.0, f=f)
        # phase referenced at 1 m (the model includes the 1 m travel time; the 3D results remove it too)
        p = 10 ** (r["spl"] / 20) * P_REF * np.exp(1j * np.radians(r["phase"])) * bs * np.exp(2j * np.pi * f / C0)
        return {"p": p, "Z": r["Zc"]}

    out = {}
    for ch in channels if channels is not None else (project.crossover or {}).get("channels", []):
        mem = [m for m in ch.get("drivers", []) if m in insts and m in models and models[m].kind != "passive"]
        if mem:
            out[ch["name"]] = _combine([one(m) for m in mem], ch.get("wiring", "parallel"))
    return out


def sources_from_run(doc, run_id, lib, channels=None, off_angles=(30, 60)) -> tuple[np.ndarray, dict]:
    """(f, sources) from a stored 3D run: each channel driven alone at 1 V (unfiltered), the other drivers shorted
    by their amplifier. Superposition of these is exact for an active crossover; for a passive one, the other
    channels' drivers are loaded by their networks rather than shorted, a small difference."""
    from ..post.response import Drive, evaluate as fem_eval
    from ..project.model import Project
    sweep = doc.load_run(run_id)
    rec = next(r for r in doc.project.runs if r.id == run_id)
    snap = Project.from_dict({**rec.snapshot, "runs": []}) if rec.snapshot else doc.project
    insts = snap.drivers
    from ..project.pipeline import eval_driver
    lab = {d.label: d for d in doc.project.drivers}
    drv = [eval_driver(lib, i, lab.get(i.label)) for i in insts]
    cur = {d.id: d for d in doc.project.drivers}

    def ident(i):
        return (cur.get(i.id) or lab.get(i.label) or i).id
    out = {}
    angles = list(sweep.obs.angles_deg) if hasattr(sweep.obs, "angles_deg") else []
    for ch in channels if channels is not None else (doc.project.crossover or {}).get("channels", []):
        members = set(ch.get("drivers", []))
        mem = [j for j, i in enumerate(insts) if i.id in members or ident(i) in members]
        if not mem:
            continue
        drives = [Drive(voltage=1.0, enabled=j in mem) for j in range(len(insts))]
        r = fem_eval(sweep, drv, drives, [{"name": ch["name"], "members": mem, "wiring": ch.get("wiring", "parallel")}])
        src = {"p": r["on_axis"], "Z": r["channels"][ch["name"]]["impedance"]}
        hor = r.get("horizontal")
        if hor is not None and len(angles):
            po = {}
            for a in off_angles:
                k = int(np.argmin(np.abs(np.asarray(angles) - a)))
                if abs(angles[k] - a) < 8:
                    po[a] = hor[k]
            src["p_off"] = po
        out[ch["name"]] = src
    return sweep.freqs, out
