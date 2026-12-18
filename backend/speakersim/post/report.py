"""Design report (multi-page PDF) for a stored run, rendered with matplotlib (Qt-free).

    from speakersim.post.report import write_report
    write_report(doc, run_id, "design.pdf")
"""
from __future__ import annotations

from datetime import datetime

import numpy as np

BRAND = "#f2449a"  # = app theme.BRAND_RED (engine stays Qt-free)
INK = "#111113"
DIM = "#62626a"
GRID = "#e1e1e5"
SERIES = [BRAND, "#111113", "#7a7a82", "#2f6fbf", "#b7791f", "#2f9e7a"]


def _style():
    import matplotlib as mpl
    mpl.rcParams.update({
        "font.family": "sans-serif", "font.size": 8.5, "axes.edgecolor": "#c8c8cc", "axes.labelcolor": DIM,
        "axes.titlesize": 10, "axes.titleweight": "bold", "axes.titlecolor": INK, "xtick.color": DIM,
        "ytick.color": DIM, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "lines.linewidth": 1.6,
        "legend.frameon": False, "legend.fontsize": 7.5, "figure.facecolor": "white"})


def _freq_axis(ax):
    from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter
    ax.set_xscale("log")
    ax.xaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v / 1000:g}k" if v >= 1000 else f"{v:g}"))
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.set_xlabel("Frequency (Hz)")


def _page(pdf, title, subtitle=""):
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(8.27, 11.69))  # A4 portrait
    fig.text(0.07, 0.965, "SUBCASTE SOUND  ·  SIMCASTE", color=BRAND, fontsize=8, fontweight="bold")
    fig.text(0.07, 0.94, title, fontsize=16, family="serif", color=INK)
    if subtitle:
        fig.text(0.07, 0.922, subtitle, fontsize=8.5, color=DIM)
    fig.add_artist(plt.Line2D([0.07, 0.93], [0.912, 0.912], color=BRAND, lw=1.5))
    return fig


ENGINE_NAMES = {"fem": "3D FEM", "fdtd": "Transient (FDTD)", "line": "1D duct network", "bem": "BEM radiation",
                "piston": "Baffled piston"}


def _len(m: float, units: str) -> str:
    return f"{m / 0.0254:.1f} in" if units == "in" else f"{m * 1000:.0f} mm"


def _vol(m3: float, units: str) -> str:
    return f"{m3 * 1000:.1f} L ({m3 / 0.0283168:.2f} ft³)" if units == "in" else f"{m3 * 1000:.1f} L"


def _hz(f: float) -> str:
    return f"{f / 1000:.3g} kHz" if f >= 1000 else f"{f:.0f} Hz"


def simulation_facts(rec, snap, nfreq: int = 0) -> dict:
    """How a stored run was simulated, in words: the solver configuration, which engine covered which frequencies,
    the 3D FEM mesh and outside air, damping, the transient solver and the smart seam. Works for older runs too (their
    timings lack the newer keys)."""
    from ..fem.exterior import EXTERIORS, margins
    from ..materials.damping import FILLS, LININGS, WALLS
    from ..project.engines import PRESETS
    from ..project.estimate import QUALITY
    tm = rec.timings or {}
    sw = snap.sweep
    units = snap.units
    f0, f1 = float(sw.f_min), float(sw.f_max)
    preset = (sw.engines or {}).get("preset", "fast")
    hybrid = bool(tm.get("hybrid"))
    no_fem = bool(tm.get("no_fem"))
    cut = float(tm.get("fem_fmax") or f1) if hybrid else f1
    rows, bands = [], []
    rows.append(("Solver", PRESETS[preset][0] if preset in PRESETS else "3D FEM"))
    rows.append(("Frequencies", f"{_hz(f0)} – {_hz(f1)}, {sw.points_per_octave} per octave"
                 + (f" ({nfreq} in all)" if nfreq else "")))
    if no_fem:
        rows.append(("3D FEM limit", "none: no 3D simulation"))
    else:
        rows.append(("3D FEM limit", f"{_hz(cut)}" + ("" if hybrid else " (3D over the whole range)")
                     + (f" · {tm.get('fem_freqs')} frequencies in 3D" if tm.get("fem_freqs") else "")))
    # which engine covered which frequencies
    eng = list(tm.get("engines") or ["fem"])
    seam = float(tm.get("seam_f") or 0)
    if "fdtd" in eng:
        top = float(tm.get("fdtd_top") or f1)
        bands += [("fem", f0, seam or cut), ("fdtd", seam or cut, min(top, f1))]
        if "piston" in eng and top < f1:
            bands.append(("piston", top, f1))
    else:
        lo = f0 if no_fem else cut
        if "fem" in eng and not no_fem:
            bands.append(("fem", f0, cut))
        if "line" in eng:
            bands.append(("line", lo, min(float(tm.get("line_fmax") or f1), f1)))
        if "bem" in eng:
            bands.append(("bem", lo, min(float(tm.get("bem_fmax") or f1), f1)))
        if "piston" in eng:
            bands.append(("piston", float(tm.get("bem_fmax") or lo) if "bem" in eng else lo, f1))
    bands = [b for b in bands if b[2] > b[1]]
    rows.append(("Engines", " · ".join(f"{ENGINE_NAMES[k]} {_hz(a)}–{_hz(b)}" for k, a, b in bands)))
    if not no_fem:
        ms = rec.mesh_summary or {}
        epw = float(snap.mesh.elements_per_wavelength)
        q = min(QUALITY, key=lambda k: abs(QUALITY[k] - epw))
        cells = f" · cells up to {_len(float(ms['h_max']), units)}" if ms.get("h_max") else ""
        rows.append(("3D FEM mesh", f"{q} · {int(tm.get('ndofs') or 0):,} unknowns · {int(ms.get('tets') or 0):,} "
                                f"tetrahedra{cells}"))
        ext = tm.get("exterior") or "sphere"
        clear = float(getattr(sw, "air_clearance", 0) or 0)
        if clear > 0:
            air = f"{_len(clear, units)} of air around the cabinet (set by you)"
        else:
            air = f"{_len(margins(ext, float(ms.get('h_max') or 0.05))[0], units)} of air around the cabinet (automatic)"
        rows.append(("Outside air", f"{EXTERIORS.get(ext, ext)} · {air}"))
        rows.append(("Wall losses", "on (viscous and thermal boundary layers)" if sw.boundary_losses else "off"))
    d = sw.damping or {}
    lin = LININGS.get(d.get("lining", "none"), LININGS["none"])[0]
    fil = FILLS.get(d.get("fill", "none"), FILLS["none"])[0]
    rows.append(("Box damping", "none" if lin == "None" and fil == "None" else f"lining: {lin.lower()} · fill: {fil.lower()}"))
    # runs from before the setting existed (no "walls" in their snapshot) had rigid walls
    wk = d.get("walls", "rigid" if rec is not None and getattr(rec, "snapshot", None) else "typical")
    rows.append(("Cabinet walls", WALLS.get(wk, WALLS["typical"])[0]))
    pl = (sw.placement or {}).get("preset", "free")
    rows.append(("Placement", {"free": "free field (no room boundaries)", "floor": "on the floor",
                               "floor_back": "floor and back wall", "corner": "in a corner"}.get(pl, pl)))
    if tm.get("fdtd"):
        h = float(tm.get("fdtd_h") or 0)
        ref = [n for k, n in (("fdtd_continuation", "resonance continuation"), ("fdtd_warp", "dispersion correction"))
               if tm.get(k)]
        media = tm.get("fdtd_media") or []
        rows.append(("Transient solver", f"{float(tm.get('fdtd_cells') or 0) / 1e6:.1f} M cubes of {h * 1000:.1f} mm · "
                     f"{_gpu_label(tm)} · {float(tm.get('fdtd_window') or 0) * 1000:.0f} ms "
                     f"window · {float(tm.get('fdtd_s') or 0):.0f} s"))
        if ref or media:
            rows.append(("", " · ".join(ref + [f"damping as porous cubes ({', '.join(media)})"] if media else ref)))
    if seam:
        rows.append(("Smart seam", f"3D and transient joined at {_hz(seam)}: {float(tm.get('seam_db', 0)):.2f} dB apart "
                     f"there, {float(tm.get('overlap_db', 0)):.2f} dB median over "
                     f"{_hz(float(tm.get('overlap_lo', 0)))}–{_hz(float(tm.get('overlap_hi', 0)))}"))
    if tm.get("modes"):
        rows.append(("Box resonances", f"{tm['modes']} found from the 3D model"))
    wall = float(tm.get("wall_s") or 0)
    if wall:
        be = "NVIDIA GPU" if tm.get("backend") == "gpu" else "CPU"
        rows.append(("Run time", f"{wall:.0f} s" + ("" if no_fem else f" · 3D FEM solver on the {be}")))
    return {"rows": rows, "bands": bands, "cut": None if (no_fem or not hybrid) else (seam or cut), "f0": f0, "f1": f1}


def write_report(doc, run_id: str, path: str, opts=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    from ..geometry import wizard
    from ..project.model import Project
    from ..project.pipeline import analyze_run
    _style()
    rec = next(r for r in doc.project.runs if r.id == run_id)
    # the project as it was when this run was made (the design may have changed since)
    p = Project.from_dict({**rec.snapshot, "runs": []}) if rec.snapshot else doc.project
    p.name = doc.project.name
    units = p.units
    res, A = analyze_run(doc, run_id, opts)
    f = A["freqs"]
    m = A["metrics"]
    sim = simulation_facts(rec, p, len(f))
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    sub = f"{p.name}  ·  {rec.name}  ·  generated {stamp}"
    with PdfPages(path) as pdf:
        # ------------------------------------------------ 1 summary
        fig = _page(pdf, p.name, sub)
        rows = []
        enc = p.enclosure
        if enc.kind == "wizard" and enc.params:
            info = wizard.describe(enc.params)
            fr = wizard.frame(enc.params)
            rows += [("Enclosure", wizard.TYPES.get(enc.params["type"], enc.params["type"])),
                     ("Outside W × H × D", " × ".join(_len(x, units).split()[0] for x in fr["outer"])
                      + (" in" if units == "in" else " mm")),
                     ("Net volume", _vol(info["net_volume"], units))]
            if "fb" in info:
                rows.append(("Port tuning", f"{info['fb']:.1f} Hz, length {_len(info['port_length'], units)}"))
            if "line_length" in info:
                rows.append(("Line", f"{_len(info['line_length'], units)}, quarter-wave {info['f_quarter']:.0f} Hz"))
        else:
            rows.append(("Enclosure", f"{enc.kind.upper()} model {enc.asset} ({enc.units})"))
        from ..drivers.library import DriverLibrary
        lib = DriverLibrary()
        for d in p.drivers:
            try:
                dv = lib.get(d.driver_id)
                txt = f"{dv.manufacturer} {dv.model}" + (" (generic placeholder data)" if dv.generic else "")
                if dv.source and not dv.generic:
                    txt += f" · data: {dv.source}"
            except Exception:  # noqa: BLE001 - a driver missing from this library still gets its id
                txt = d.driver_id
            rows.append((f"Driver: {d.label}", txt if len(txt) <= 72 else txt[:71] + "…"))
        from ..crossover import system as xsys
        xo = doc.project.crossover or {}          # the results below are evaluated with the current crossover
        xo_on = bool(xo.get("enabled")) and bool(xo.get("channels"))
        rows += [("Simulation", f"{dict(sim['rows'])['Solver'].split(' (')[0]} · {len(f)} frequencies "
                                f"{_hz(f[0])}–{_hz(f[-1])} · {rec.timings.get('wall_s', 0):.0f} s (details on the last page)"),
                 ("Crossover", xsys.headline(xo) + (" · page 3" if xo_on else "")),
                 ("Drive", f"{m.get('drive_voltage', 0):.2f} V rms "
                           + ("at the amplifier" if xo_on else "per driver"))]
        from ..project.role import describe
        role = m.get("role", "")
        rows.insert(1, ("Speaker role", describe(doc.project)))
        y = 0.88
        for k, v in rows:
            fig.text(0.07, y, k, color=DIM, fontsize=9)
            fig.text(0.34, y, v, color=INK, fontsize=9)
            y -= 0.022
        if role in ("", "sub"):
            cards = [("Sensitivity", m.get("sensitivity_db"), "dB"), ("F3", m.get("F3"), "Hz"),
                     ("F6", m.get("F6"), "Hz"), ("F10", m.get("F10"), "Hz"),
                     ("Max SPL in band", m.get("max_spl_band", m.get("max_spl_db")), "dB"),
                     ("Ripple", m.get("ripple_db"), "dB")]
        else:
            cards = [("Sensitivity", m.get("sensitivity_db"), "dB"), ("Low −3 dB", m.get("F3"), "Hz"),
                     ("High −3 dB", m.get("F3_hi"), "Hz"), ("Coverage H", m.get("coverage_h"), "°"),
                     ("Coverage V", m.get("coverage_v"), "°"),
                     ("Max SPL at low edge", m.get("max_spl_low_edge"), "dB") if role in ("mid", "top") else
                     ("Directivity index", m.get("di_avg"), "dB")]
        y -= 0.02
        for i, (k, v, u) in enumerate(cards):
            x = 0.07 + (i % 3) * 0.29
            yy = y - (i // 3) * 0.075
            fig.add_artist(plt.Line2D([x, x], [yy - 0.05, yy + 0.008], color=BRAND, lw=2.5))
            fig.text(x + 0.012, yy, k.upper(), color=BRAND, fontsize=7.5, fontweight="bold")
            txt = "—" if v is None else (f"{v:.0f}" if u in ("°", "Hz") and v >= 100 else f"{v:.1f}")
            fig.text(x + 0.012, yy - 0.035, txt, fontsize=20, family="serif", color=INK)
            if v is not None:
                fig.text(x + 0.018 + 0.022 * len(txt), yy - 0.035, u, fontsize=9, color=DIM)
        ax = fig.add_axes([0.1, 0.08, 0.83, 0.33])
        ax.plot(f, A["frequency"]["spl"], color=BRAND, lw=2.2, label="On-axis SPL")
        ax.fill_between(f, A["frequency"]["spl"], A["frequency"]["spl"].min() - 20, color=BRAND, alpha=0.08)
        marks = (("F3", "F3"), ("F6", "F6"), ("F10", "F10")) if role in ("", "sub") else             (("F3", "−3 dB"), ("F3_hi", "−3 dB"))
        for k, lab in marks:
            if m.get(k):
                ax.axvline(m[k], color=DIM, ls=":", lw=1)
                ax.text(m[k], A["frequency"]["spl"].max() + 2, lab, color=DIM, fontsize=7, ha="center")
        _freq_axis(ax)
        ax.set_ylabel("SPL (dB, 1 m)")
        ax.set_ylim(A["frequency"]["spl"].max() - 35, A["frequency"]["spl"].max() + 5)
        ax.set_title("Frequency response")
        pdf.savefig(fig)
        plt.close(fig)

        # ------------------------------------------------ the designer's own notes (only when there are some)
        notes = (doc.project.notes or "").strip()
        if notes:
            fig = _page(pdf, "About this design", sub)
            y = 0.88
            for para in notes.splitlines():
                for part in _wrap(para, 92) if para.strip() else [""]:
                    if y < 0.06:
                        break
                    fig.text(0.07, y, part, color=INK, fontsize=9.5)
                    y -= 0.019
            pdf.savefig(fig)
            plt.close(fig)

        # ------------------------------------------------ 2 electrical & mechanical
        fig = _page(pdf, "Electrical, mechanical and limits", sub)
        axs = [fig.add_axes([0.1, 0.66 - i * 0.29, 0.83, 0.22]) for i in range(3)]
        if A.get("amp_load") is not None:     # passive crossover: what the amplifier sees, all ways in parallel
            al = A["amp_load"]
            axs[0].plot(f, al["Z_mag"], color=INK, lw=2.4, ls="--", label="|Z| amplifier load (whole speaker)")
            axs[0].set_ylim(0, max(4 * float(np.nanmedian(al["Z_mag"])), 16.0))
        for i, (lab, d) in enumerate(A["drivers"].items()):
            axs[0].plot(f, d["Z_mag"], color=SERIES[i], label=f"|Z| {lab}")
            axs[1].plot(f, d["excursion_mm"], color=SERIES[i], label=f"Excursion {lab}")
            if d["xmax_mm"]:
                axs[1].axhline(d["xmax_mm"], color=BRAND, ls="--", lw=1)
                axs[1].text(f[0], d["xmax_mm"] * 1.03, f"Xmax {d['xmax_mm']:g} mm", color=BRAND, fontsize=7)
        axs[0].set_ylabel("|Z| (Ω)"); axs[0].set_title("Impedance")
        axs[1].set_ylabel("Peak excursion (mm)"); axs[1].set_title(f"Cone excursion at {m.get('drive_voltage', 0):.2f} V")
        L = A["limits"]
        if L:
            axs[2].plot(f, L["spl_max"], color=BRAND, lw=2.2, label="Max SPL")
            for i, (k, v) in enumerate(L["spl_max_by_limit"].items()):
                axs[2].plot(f, v, color=SERIES[i + 1], ls="--", lw=1, label=k.replace("_", " "))
            axs[2].set_ylim(np.nanmin(L["spl_max"]) - 5, np.nanmax(L["spl_max"]) + 10)
        axs[2].set_ylabel("SPL (dB, 1 m)"); axs[2].set_title("Maximum SPL (first limit reached)")
        for ax in axs:
            _freq_axis(ax); ax.legend(loc="best")
        pdf.savefig(fig)
        plt.close(fig)

        # ------------------------------------------------ crossover (when there is one)
        if xo_on:
            fig = _page(pdf, "Crossover", sub)
            y = 0.88
            fig.text(0.07, y, xsys.headline(xo), color=INK, fontsize=10)
            y -= 0.035
            for name, lines in xsys.channel_lines(xo):
                if y < 0.42:
                    break
                fig.text(0.07, y, name.upper(), color=BRAND, fontsize=7.5, fontweight="bold")
                y -= 0.022
                for ln in lines:
                    for part in _wrap(ln, 88):
                        fig.text(0.09, y, part, color=INK, fontsize=9)
                        y -= 0.019
                y -= 0.012
            if xsys.is_passive(xo):
                fig.text(0.07, y, "Values as designed; Design ▸ Filters & crossover ▸ Standard part values rounds "
                         "them to parts you can buy.", color=DIM, fontsize=7.5)
            ax = fig.add_axes([0.1, 0.07, 0.83, 0.28])
            spl_tot = A["frequency"]["spl"]
            ax.plot(f, spl_tot, color=BRAND, lw=2.2, label="Whole speaker")
            from .response import spl as _spl
            off = float(np.nanmedian(spl_tot - _spl(res["on_axis"])))   # the analysis's distance and scaling
            for i, (lab, c) in enumerate((res.get("contrib_on_axis") or {}).items()):
                ax.plot(f, _spl(np.asarray(c)) + off, color=SERIES[(i + 1) % len(SERIES)], lw=1.1, label=lab)
            _freq_axis(ax)
            ax.set_ylim(np.nanmax(spl_tot) - 40, np.nanmax(spl_tot) + 5)
            ax.set_ylabel("SPL (dB, 1 m)"); ax.set_title("Each source through its filters"); ax.legend(loc="lower right")
            pdf.savefig(fig)
            plt.close(fig)

        # ------------------------------------------------ 3 directivity & ports
        D = A["directivity"]
        fig = _page(pdf, "Directivity and ports", sub)
        ax = fig.add_axes([0.1, 0.62, 0.83, 0.26])
        if role in ("", "full"):     # the CTA-2034 curves describe a whole speaker in a room
            for i, (k, lab) in enumerate((("on_axis", "On-axis"), ("listening_window", "Listening window"),
                                          ("early_reflections", "Early reflections"), ("sound_power", "Sound power"),
                                          ("pir", "Predicted in-room"))):
                ax.plot(f, D[k], color=SERIES[i % len(SERIES)], lw=2 if i == 0 else 1.2, label=lab)
            ax.set_ylabel("SPL (dB)"); ax.set_title("Spinorama (CTA-2034-A)")
        elif role == "sub" and A.get("limits"):
            ax.plot(f, A["limits"]["spl_max"], color=BRAND, lw=2, label="Max SPL (first limit)")
            for i, (k, v) in enumerate(A["limits"]["spl_max_by_limit"].items()):
                ax.plot(f, v, color=SERIES[(i + 1) % len(SERIES)], lw=1, ls="--", label=k.replace("_", " "))
            ax.set_ylabel("SPL (dB, 1 m)"); ax.set_title("Maximum SPL")
            ax.set_ylim(np.nanmax(A["limits"]["spl_max"]) - 40, np.nanmax(A["limits"]["spl_max"]) + 5)
        else:                        # sections and tops: coverage
            ax.plot(f, D["beamwidth_h"], color=SERIES[0], lw=2, label="Horizontal −6 dB")
            ax.plot(f, D["beamwidth_v"], color=SERIES[1], lw=2, label="Vertical −6 dB")
            if m.get("usable_band"):
                ax.axvspan(*m["usable_band"], color=BRAND, alpha=0.06)
            ax.set_ylim(0, 370); ax.set_ylabel("Beamwidth (°)"); ax.set_title("Coverage (beamwidth)")
        _freq_axis(ax); ax.legend(loc="lower right")
        ax2 = fig.add_axes([0.1, 0.33, 0.73, 0.22])
        ang = D["angles"]
        order = np.argsort(ang)
        im = ax2.pcolormesh(f, ang[order], np.clip(D["horizontal_map"][order], -30, 3), cmap="magma", shading="auto",
                            vmin=-30, vmax=3)
        ax2.contour(f, ang[order], D["horizontal_map"][order], levels=[-6, -3], colors="white", linewidths=0.6)
        _freq_axis(ax2); ax2.set_ylabel("Horizontal angle (°)"); ax2.set_title("Horizontal directivity (normalized)")
        fig.colorbar(im, cax=fig.add_axes([0.85, 0.33, 0.02, 0.22]), label="dB")
        ax3 = fig.add_axes([0.1, 0.06, 0.83, 0.2])
        if A["ports"]:
            for i, (k, pt) in enumerate(A["ports"].items()):
                ax3.plot(f, pt["velocity_peak_ms"], color=SERIES[i], label=f"{k} air speed")
            ax3.axhline(17, color=BRAND, ls="--", lw=1)
            ax3.text(f[0], 17.5, "noise onset ≈ 17 m/s", color=BRAND, fontsize=7)
            ax3.set_ylabel("Peak air speed (m/s)"); ax3.set_title(f"Port air speed at {m.get('drive_voltage', 0):.2f} V")
        else:
            ax3.plot(f, D["di"], color=BRAND, label="Directivity index")
            ax3.set_ylabel("DI (dB)"); ax3.set_title("Directivity index")
        _freq_axis(ax3); ax3.legend(loc="best")
        pdf.savefig(fig)
        plt.close(fig)

        # ------------------------------------------------ 4 phase & time
        T = A["time"]
        F = A["frequency"]
        fig = _page(pdf, "Phase and time domain", sub)
        ax = fig.add_axes([0.1, 0.66, 0.83, 0.22])
        ax.plot(f, F["phase_deg"], color=BRAND, label="Phase")
        ax.plot(f, (np.asarray(F["min_phase_deg"]) + 180) % 360 - 180, color=DIM, ls="--", lw=1, label="Minimum phase")
        _freq_axis(ax); ax.set_ylim(-180, 180); ax.set_ylabel("Phase (°)"); ax.set_title("Phase"); ax.legend()
        ax = fig.add_axes([0.1, 0.37, 0.83, 0.22])
        ax.plot(f, F["group_delay_ms"], color=BRAND, label="Group delay")
        _freq_axis(ax); ax.set_ylabel("ms"); ax.set_title("Group delay")
        ax = fig.add_axes([0.1, 0.08, 0.38, 0.22])
        msk = (T["t"] > -0.01) & (T["t"] < 0.2)
        ax.plot(T["t"][msk] * 1000, T["impulse"][msk], color=BRAND, lw=1)
        ax.set_xlabel("Time (ms)"); ax.set_title("Impulse response")
        ax = fig.add_axes([0.55, 0.08, 0.38, 0.22])
        msk = (T["t"] > -0.01) & (T["t"] < 0.3)
        ax.plot(T["t"][msk] * 1000, T["step"][msk], color=BRAND, lw=1.2)
        ax.set_xlabel("Time (ms)"); ax.set_title("Step response")
        pdf.savefig(fig)
        plt.close(fig)

        # ------------------------------------------------ 5 how it was simulated
        fig = _page(pdf, "How it was simulated", sub)
        y = 0.88
        for k, v in sim["rows"]:
            fig.text(0.07, y, k, color=DIM, fontsize=9)
            for j, line in enumerate(_wrap(v, 78)):
                fig.text(0.27, y, line, color=INK, fontsize=9)
                y -= 0.019
            y -= 0.005
        if sim["bands"]:
            names = list(dict.fromkeys(k for k, _a, _b in sim["bands"]))
            ax = fig.add_axes([0.22, y - 0.035 - 0.032 * len(names), 0.71, 0.032 * len(names)])
            col = {"fem": BRAND, "fdtd": INK, "line": "#7a7a82", "bem": "#b5b5bb", "piston": "#d9d9de"}
            for k, a, b in sim["bands"]:
                r = names.index(k)
                ax.barh(r, b - a, left=a, height=0.62, color=col.get(k, DIM))
            if sim["cut"]:
                ax.axvline(sim["cut"], color=BRAND, ls="--", lw=1)
            ax.set_yticks(range(len(names)), [ENGINE_NAMES[k] for k in names])
            ax.invert_yaxis()
            ax.set_xlim(sim["f0"], sim["f1"])
            _freq_axis(ax)
            ax.grid(axis="y", visible=False)
            ax.set_title("Which engine covered which frequencies", loc="left")
            y = y - 0.11 - 0.032 * len(names)
        M = A.get("modes")
        if M is not None and len(M["freqs"]):
            fig.text(0.07, y, "BOX RESONANCES (3D MODEL)", color=BRAND, fontsize=7.5, fontweight="bold")
            y -= 0.022
            for i, (fm, qm, wm) in enumerate(zip(M["freqs"], M["q"], M["where"])):
                if y < 0.06:
                    break
                fig.text(0.07, y, f"{i + 1}", color=DIM, fontsize=8.5)
                fig.text(0.11, y, f"{fm:.1f} Hz", color=INK, fontsize=8.5)
                fig.text(0.22, y, f"Q {qm:.1f}", color=INK, fontsize=8.5)
                fig.text(0.32, y, str(wm), color=DIM, fontsize=8.5)
                y -= 0.017
        fig.text(0.07, 0.03, "Results are simulations, not measurements. Driver data from the library entries "
                 "named on the first page.", color=DIM, fontsize=7)
        pdf.savefig(fig)
        plt.close(fig)
    return path


def _wrap(text: str, width: int) -> list:
    import textwrap
    return textwrap.wrap(str(text), width) or [""]


def _gpu_label(tm: dict) -> str:
    """Where the transient solver ran (runs before Apple GPU support were NVIDIA or CPU)."""
    if not tm.get("fdtd_gpu"):
        return "CPU"
    return "Apple GPU (Metal)" if tm.get("fdtd_gpu_kind") == "metal" else "NVIDIA GPU"
