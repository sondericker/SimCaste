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


def write_report(doc, run_id: str, path: str, opts=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    from ..geometry import wizard
    from ..project.pipeline import analyze_run
    _style()
    p = doc.project
    rec = next(r for r in p.runs if r.id == run_id)
    res, A = analyze_run(doc, run_id, opts)
    f = A["freqs"]
    m = A["metrics"]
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
                     ("Outside W × H × D", " × ".join(f"{x * 1000:.0f}" for x in fr["outer"]) + " mm"),
                     ("Net volume", f"{info['net_volume'] * 1000:.1f} L")]
            if "fb" in info:
                rows.append(("Port tuning", f"{info['fb']:.1f} Hz, length {info['port_length'] * 1000:.0f} mm"))
            if "line_length" in info:
                rows.append(("Line", f"{info['line_length'] * 1000:.0f} mm, quarter-wave {info['f_quarter']:.0f} Hz"))
        else:
            rows.append(("Enclosure", f"{enc.kind.upper()} model {enc.asset} ({enc.units})"))
        for d in p.drivers:
            rows.append((f"Driver: {d.label}", d.driver_id))
        rows += [("Simulation", f"{len(f)} frequencies {f[0]:.0f}–{f[-1]:.0f} Hz · "
                                f"{rec.timings.get('ndofs', 0):,} unknowns · {rec.timings.get('wall_s', 0):.0f} s"),
                 ("Drive", f"{m.get('drive_voltage', 0):.2f} V rms per driver")]
        y = 0.88
        for k, v in rows:
            fig.text(0.07, y, k, color=DIM, fontsize=9)
            fig.text(0.34, y, v, color=INK, fontsize=9)
            y -= 0.022
        cards = [("Sensitivity", m.get("sensitivity_db"), "dB"), ("F3", m.get("F3"), "Hz"), ("F6", m.get("F6"), "Hz"),
                 ("F10", m.get("F10"), "Hz"), ("Max SPL", m.get("max_spl_db"), "dB"),
                 ("Ripple", m.get("ripple_db"), "dB")]
        y -= 0.02
        for i, (k, v, u) in enumerate(cards):
            x = 0.07 + (i % 3) * 0.29
            yy = y - (i // 3) * 0.075
            fig.add_artist(plt.Line2D([x, x], [yy - 0.05, yy + 0.008], color=BRAND, lw=2.5))
            fig.text(x + 0.012, yy, k.upper(), color=BRAND, fontsize=7.5, fontweight="bold")
            txt = "—" if v is None else f"{v:.1f}"
            fig.text(x + 0.012, yy - 0.035, txt, fontsize=20, family="serif", color=INK)
            fig.text(x + 0.018 + 0.022 * len(txt), yy - 0.035, u, fontsize=9, color=DIM)
        ax = fig.add_axes([0.1, 0.08, 0.83, 0.33])
        ax.plot(f, A["frequency"]["spl"], color=BRAND, lw=2.2, label="On-axis SPL")
        ax.fill_between(f, A["frequency"]["spl"], A["frequency"]["spl"].min() - 20, color=BRAND, alpha=0.08)
        for k in ("F3", "F6", "F10"):
            if m.get(k):
                ax.axvline(m[k], color=DIM, ls=":", lw=1)
                ax.text(m[k], A["frequency"]["spl"].max() + 2, k, color=DIM, fontsize=7, ha="center")
        _freq_axis(ax)
        ax.set_ylabel("SPL (dB, 1 m)")
        ax.set_ylim(A["frequency"]["spl"].max() - 35, A["frequency"]["spl"].max() + 5)
        ax.set_title("Frequency response")
        pdf.savefig(fig)
        plt.close(fig)

        # ------------------------------------------------ 2 electrical & mechanical
        fig = _page(pdf, "Electrical, mechanical and limits", sub)
        axs = [fig.add_axes([0.1, 0.66 - i * 0.29, 0.83, 0.22]) for i in range(3)]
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

        # ------------------------------------------------ 3 directivity & ports
        D = A["directivity"]
        fig = _page(pdf, "Directivity and ports", sub)
        ax = fig.add_axes([0.1, 0.62, 0.83, 0.26])
        for i, (k, lab) in enumerate((("on_axis", "On-axis"), ("listening_window", "Listening window"),
                                      ("early_reflections", "Early reflections"), ("sound_power", "Sound power"),
                                      ("pir", "Predicted in-room"))):
            ax.plot(f, D[k], color=SERIES[i % len(SERIES)], lw=2 if i == 0 else 1.2, label=lab)
        _freq_axis(ax); ax.legend(loc="lower right"); ax.set_ylabel("SPL (dB)"); ax.set_title("Spinorama (CTA-2034-A)")
        ax2 = fig.add_axes([0.1, 0.33, 0.73, 0.22])
        ang = D["angles"]
        order = np.argsort(ang)
        im = ax2.pcolormesh(f, ang[order], np.clip(D["horizontal_map"][order], -30, 3), cmap="magma", shading="auto",
                            vmin=-30, vmax=3)
        ax2.contour(f, ang[order], D["horizontal_map"][order], levels=[-6, -3], colors="white", linewidths=0.6)
        _freq_axis(ax2); ax2.set_ylabel("Horizontal angle (°)"); ax2.set_title("Horizontal directivity (normalised)")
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
    return path
