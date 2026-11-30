"""Make the illustrations for the ELI5 / Help Center pages.

    python tools/make_help_images.py            # everything
    python tools/make_help_images.py graphs     # only the real graph screenshots
    python tools/make_help_images.py concepts   # only the teaching diagrams

Writes app/speakersim_app/theme/help/*.png:
  graph_<id>.png   every Analysis graph, rendered by the real app from the bundled example runs
  <concept>.png    teaching diagrams drawn with matplotlib (see CONCEPTS below)
Re-run after changing a graph or the brand colours.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "app" / "speakersim_app" / "theme" / "help"
EX = ROOT / "app" / "speakersim_app" / "examples"
W = 760  # stored width in px (the help window scales down to fit)
# examples tried in order for each graph: the first whose run has the data the graph needs
EXAMPLE_ORDER = ["ported_12", "tl_10", "paraflex_top", "sealed_10", "bandpass_12", "slot_15", "paraflex_mid",
                 "paraflex_sub"]

# brand palette (matches theme/__init__.py tokens; dark theme)
PINK = "#F2449A"
PINK_DEEP = "#B8236C"
BG = "#141417"
PANEL = "#1c1c20"
TEXT = "#ECECEE"
DIM = "#9a9aa2"
GRID = "#2c2c32"
BLUE = "#4aa8ff"  # suction / negative pressure (the field view's cold colour)
WOOD = "#3a3a40"


# ====================================================================== real graphs
def make_graphs():
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from speakersim.project.io import ProjectDocument
    from speakersim_app import theme
    from speakersim_app.analysis.graph_panel import GraphPanel
    from speakersim_app.analysis.graphs import CATALOG, available
    from speakersim_app.analysis.session import AnalysisSession

    app = QApplication.instance() or QApplication(sys.argv)
    try:
        theme.apply(app)
    except Exception:  # noqa: BLE001
        pass
    OUT.mkdir(parents=True, exist_ok=True)
    sessions = {}

    def session_for(name):
        if name not in sessions:
            s = AnalysisSession()
            s.set_document(ProjectDocument.open(EX / name / f"{name}.ssim"))
            sessions[name] = s
        return sessions[name]

    def grab_3d(s, kind):
        """3D views: VTK renders outside Qt's grab, so composite its own screenshot onto the widget grab."""
        from PySide6.QtGui import QImage, QPainter
        from speakersim_app.analysis.field_view import BalloonView, FieldView
        view = (FieldView if kind == "field3d" else BalloonView)(s)
        view.resize(980, 600)
        view.show()
        QTest.qWait(800)
        view.refresh()
        QTest.qWait(1000)
        if kind == "balloon":   # highest frequency: the balloon has a shape (at low f it is a plain sphere)
            view.slider.setValue(view.slider.maximum())
        else:                   # a mid-band frequency, pressure view, so standing waves show in the section
            view.freq.setCurrentIndex(int(view.freq.count() * 0.7))
            view.qty.setCurrentIndex(2 if False else 0)
        QTest.qWait(2000)
        view.plotter.render()
        QTest.qWait(300)
        base = view.grab().toImage()
        arr = np.ascontiguousarray(view.plotter.screenshot(return_img=True)[:, :, :3])
        h, w_ = arr.shape[:2]
        shot = QImage(arr.data, w_, h, 3 * w_, QImage.Format_RGB888).copy()
        it = view.plotter.interactor
        pos = it.mapTo(view, it.rect().topLeft())
        dpr = base.devicePixelRatio()
        p = QPainter(base)
        p.drawImage(pos, shot.scaled(it.width(), it.height(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        p.end()
        view.plotter.close()
        view.close()
        return base

    def go():
        try:
            for gd in CATALOG:
                # directivity needs the widest band to show beaming: prefer the 800 Hz para-flex mid
                order = (["paraflex_mid"] + EXAMPLE_ORDER) if gd.category == "Directivity" or gd.id == "balloon" \
                    else EXAMPLE_ORDER
                for name in order:
                    s = session_for(name)
                    ds = s.primary_data()
                    if ds is not None and available(gd, ds):
                        break
                else:
                    print("skip (no example has data for)", gd.id)
                    continue
                if gd.kind in ("field3d", "balloon"):
                    img = grab_3d(s, gd.kind)
                    panel = None
                else:
                    panel = GraphPanel(s, gd.id)
                    panel.resize(980, 600)
                    panel.show()
                    panel.set_graph(gd.id)
                    QTest.qWait(500)
                    img = panel.grab().toImage()
                img.scaledToWidth(W, Qt.SmoothTransformation).save(str(OUT / f"graph_{gd.id}.png"))
                print(f"wrote graph_{gd.id}.png  ({name})")
                if panel is not None:
                    panel.close()
                    panel.deleteLater()
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()
        app.quit()

    QTimer.singleShot(300, go)
    app.exec()


# ====================================================================== teaching diagrams
def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "figure.facecolor": BG, "axes.facecolor": PANEL, "savefig.facecolor": BG,
        "text.color": TEXT, "axes.labelcolor": TEXT, "xtick.color": DIM, "ytick.color": DIM,
        "axes.edgecolor": GRID, "grid.color": GRID, "font.size": 11, "axes.titlesize": 13,
        "axes.titleweight": "bold", "legend.facecolor": PANEL, "legend.edgecolor": GRID,
    })
    return plt


def _save(fig, name):
    fig.savefig(OUT / f"{name}.png", dpi=W / fig.get_figwidth(), bbox_inches=None)
    import matplotlib.pyplot as plt
    plt.close(fig)
    print("wrote", f"{name}.png")


def _canvas(plt, h=4.2):
    fig = plt.figure(figsize=(7.6, h))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 7.6)
    ax.set_ylim(0, h)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_facecolor(BG)
    return fig, ax


def _box(ax, x, y, w, h, wall=0.12, color=WOOD):
    from matplotlib.patches import Rectangle
    for r in ((x, y, w, wall), (x, y + h - wall, w, wall), (x, y, wall, h), (x + w - wall, y, wall, h)):
        ax.add_patch(Rectangle(r[:2], r[2], r[3], color=color, zorder=3))


def _driver(ax, x, y, size=0.9, facing="left"):
    """Side view of a cone driver mounted in a vertical baffle at x (cone opening to `facing`)."""
    from matplotlib.patches import Polygon, Rectangle
    s = size
    d = -1 if facing == "left" else 1
    cone = [(x, y - s / 2), (x, y + s / 2), (x - d * 0.35 * s, y + 0.12 * s), (x - d * 0.35 * s, y - 0.12 * s)]
    ax.add_patch(Polygon(cone, closed=True, color=PINK, zorder=5))
    ax.add_patch(Rectangle((x - d * 0.35 * s - (0.22 * s if d > 0 else 0), y - 0.16 * s), 0.22 * s, 0.32 * s,
                           color="#777", zorder=5))


def _label(ax, x, y, s, color=TEXT, size=11, ha="center", **kw):
    ax.text(x, y, s, color=color, fontsize=size, ha=ha, va="center", zorder=10, **kw)


def _arrow(ax, x0, y0, x1, y1, color=PINK, lw=2.0, style="-|>"):
    from matplotlib.patches import FancyArrowPatch
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle=style, mutation_scale=14, color=color, lw=lw,
                                 zorder=8))


def c_mass_spring(plt):
    """A driver is a mass on a spring, pushed by a motor; Fs is where it bounces most easily."""
    fig = plt.figure(figsize=(7.6, 3.8))
    ax = fig.add_axes([0.0, 0.0, 0.48, 1]); ax.axis("off"); ax.set_xlim(0, 3.6); ax.set_ylim(0, 3.8)
    ax.set_aspect("equal")
    from matplotlib.patches import Rectangle
    ax.add_patch(Rectangle((0.3, 3.2), 3.0, 0.15, color="#777"))
    zz_x = 1.8 + 0.25 * np.array([0, 1, -1, 1, -1, 1, -1, 0])
    zz_y = np.linspace(3.2, 2.2, len(zz_x))
    ax.plot(zz_x, zz_y, color=DIM, lw=2.5)
    _label(ax, 2.7, 2.75, "spring\n(suspension:\nCms, Vas)", DIM, 9.5)
    ax.add_patch(Rectangle((1.3, 1.5), 1.0, 0.7, color=PINK))
    _label(ax, 1.8, 1.85, "mass\n(cone: Mms)", "#fff", 9.5)
    ax.plot([1.6, 1.6, 2.0, 2.0], [1.5, 1.05, 1.05, 1.5], color=DIM, lw=2)
    ax.add_patch(Rectangle((1.55, 0.75), 0.5, 0.3, color="#555"))
    _label(ax, 0.55, 1.0, "damper\n(Rms: Qms)", DIM, 9.5)
    _arrow(ax, 1.8, 0.35, 1.8, 0.75, PINK)
    _label(ax, 1.8, 0.18, "motor force = Bl × current", PINK, 9.5)
    ax2 = fig.add_axes([0.58, 0.18, 0.39, 0.7])
    f = np.logspace(np.log10(5), np.log10(400), 400)
    for q, ls in ((2.0, "-"), (0.7, "--"), (0.4, ":")):
        fs = 40.0
        h = 1 / np.sqrt((1 - (f / fs) ** 2) ** 2 + (f / fs / q) ** 2)
        ax2.semilogx(f, 20 * np.log10(h), color=PINK if q == 2.0 else DIM, ls=ls, lw=2, label=f"Q = {q}")
    ax2.axvline(40, color=GRID, lw=1)
    ax2.text(42, -28, "Fs", color=TEXT)
    ax2.set_xlabel("frequency (Hz)"); ax2.set_ylabel("cone motion (dB)")
    ax2.set_title("How easily it moves", color=TEXT)
    ax2.legend(fontsize=9, loc="lower left")
    ax2.grid(True, which="both", alpha=0.6)
    ax2.set_ylim(-35, 10)
    _save(fig, "concept_mass_spring")


def c_enclosures(plt):
    """Side-view cross-sections of the five box families, with where the sound comes out."""
    fig, ax = _canvas(plt, 4.0)
    specs = [("Sealed", 0.25), ("Ported", 1.75), ("Transmission line", 3.25), ("Bandpass", 4.75),
             ("Para-flex", 6.25)]
    for name, x0 in specs:
        w, h, y0 = 1.15, 2.3, 0.9
        _box(ax, x0, y0, w, h)
        _label(ax, x0 + w / 2, 3.55, name, TEXT, 10.5, weight="bold")
        if name == "Sealed":
            _driver(ax, x0 + 0.12, y0 + 1.5, 0.7)
            _arrow(ax, x0 - 0.05, y0 + 1.5, x0 - 0.2, y0 + 1.5)
            _label(ax, x0 + w / 2, 0.5, "air spring only", DIM, 9)
        elif name == "Ported":
            _driver(ax, x0 + 0.12, y0 + 1.6, 0.7)
            from matplotlib.patches import Rectangle
            ax.add_patch(Rectangle((x0, y0 + 0.35), 0.55, 0.06, color=WOOD, zorder=3))
            ax.add_patch(Rectangle((x0, y0 + 0.62), 0.55, 0.06, color=WOOD, zorder=3))
            ax.add_patch(Rectangle((x0 - 0.01, y0 + 0.41), 0.14, 0.21, color=BG, zorder=4))
            _arrow(ax, x0 + 0.05, y0 + 0.515, x0 - 0.22, y0 + 0.515, BLUE)
            _label(ax, x0 + w / 2, 0.5, "port = air mass\non the box spring", DIM, 9)
        elif name == "Transmission line":
            from matplotlib.patches import Rectangle
            ax.add_patch(Rectangle((x0, y0 + 1.15), w * 0.78, 0.07, color=WOOD, zorder=3))
            ax.add_patch(Rectangle((x0 + w * 0.22, y0 + 0.6), w * 0.78, 0.07, color=WOOD, zorder=3))
            ax.add_patch(Rectangle((x0 - 0.01, y0 + 0.12), 0.14, 0.45, color=BG, zorder=4))
            _driver(ax, x0 + 0.12, y0 + 1.75, 0.6)
            xs = [x0 + 0.6, x0 + 0.85, x0 + 0.85, x0 + 0.35, x0 + 0.35, x0 + 0.1]
            ys = [y0 + 1.75, y0 + 1.75, y0 + 0.9, y0 + 0.9, y0 + 0.35, y0 + 0.35]
            ax.plot(xs, ys, color=BLUE, lw=1.5, ls="--", zorder=6)
            _arrow(ax, x0 + 0.05, y0 + 0.35, x0 - 0.22, y0 + 0.35, BLUE)
            _label(ax, x0 + w / 2, 0.5, "folded λ/4 pipe", DIM, 9)
        elif name == "Bandpass":
            from matplotlib.patches import Rectangle
            ax.add_patch(Rectangle((x0, y0 + 1.1), w, 0.07, color=WOOD, zorder=3))
            _driver(ax, x0 + w / 2, y0 + 1.14, 0.55, "left")
            ax.add_patch(Rectangle((x0 - 0.01, y0 + 1.6), 0.14, 0.2, color=BG, zorder=4))
            _arrow(ax, x0 + 0.05, y0 + 1.7, x0 - 0.22, y0 + 1.7, BLUE)
            _label(ax, x0 + w / 2, 0.5, "driver hidden;\nonly ports speak", DIM, 9)
        else:  # para-flex
            from matplotlib.patches import Rectangle
            ax.add_patch(Rectangle((x0, y0 + 1.25), w * 0.8, 0.06, color=WOOD, zorder=3))
            ax.add_patch(Rectangle((x0 + w * 0.2, y0 + 0.75), w * 0.8, 0.06, color=WOOD, zorder=3))
            ax.add_patch(Rectangle((x0 - 0.01, y0 + 0.2), 0.14, 0.35, color=BG, zorder=4))
            _driver(ax, x0 + 0.12, y0 + 1.8, 0.55)
            _arrow(ax, x0 + 0.05, y0 + 0.38, x0 - 0.22, y0 + 0.38, BLUE)
            _label(ax, x0 + w / 2, 0.5, "chambers + slots,\ntwo tunings", DIM, 9)
    _label(ax, 3.8, 0.12, "pink: the cone's sound  ·  blue: sound leaving a port or line mouth", DIM, 9)
    _save(fig, "concept_enclosures")


def c_wavelength(plt):
    """Wavelength vs frequency: why bass needs big boxes and why the mesh must be finer at high f."""
    fig = plt.figure(figsize=(7.6, 3.6))
    ax = fig.add_axes([0.08, 0.17, 0.88, 0.7])
    x = np.linspace(0, 4, 800)
    for f, col, lw in ((86, DIM, 1.5), (343, PINK, 2.2)):
        lam = 343 / f
        ax.plot(x, np.sin(2 * np.pi * x / lam), color=col, lw=lw, label=f"{f} Hz → λ = {lam:.1f} m")
    ax.annotate("", xy=(1.0, 1.25), xytext=(0, 1.25), arrowprops=dict(arrowstyle="<->", color=PINK))
    ax.text(0.5, 1.38, "1 wavelength (λ)", color=PINK, ha="center")
    ax.set_ylim(-1.3, 1.7)
    ax.set_xlabel("distance (m)")
    ax.set_yticks([])
    ax.set_title("λ = speed of sound ÷ frequency = 343 m/s ÷ f", color=TEXT)
    ax.legend(loc="lower right", fontsize=9)
    ax.grid(True, alpha=0.5)
    _save(fig, "concept_wavelength")


def c_decibels(plt):
    """dB ladder with everyday references."""
    fig = plt.figure(figsize=(7.6, 3.4))
    ax = fig.add_axes([0.04, 0.18, 0.92, 0.6])
    ax.set_xlim(0, 130); ax.set_ylim(0, 1); ax.set_yticks([])
    for spine in ("left", "right", "top"):
        ax.spines[spine].set_visible(False)
    import matplotlib.colors as mc
    cmap = mc.LinearSegmentedColormap.from_list("b", [PANEL, PINK_DEEP, PINK])
    ax.imshow(np.linspace(0, 1, 256)[None, :], extent=(0, 130, 0.35, 0.65), aspect="auto", cmap=cmap)
    refs = [(0, "hearing\nthreshold"), (30, "whisper"), (60, "talking"), (85, "loud\nmusic"), (100, "club"),
            (120, "pain")]
    for v, s in refs:
        ax.plot([v, v], [0.3, 0.7], color=TEXT, lw=1)
        ax.text(v, 0.85, s, ha="center", va="center", fontsize=9, color=TEXT)
    ax.set_xlabel("sound pressure level, dB SPL")
    fig.text(0.5, 0.92, "+6 dB = twice the pressure  ·  +10 dB ≈ twice as loud  ·  +3 dB = twice the power",
             ha="center", color=PINK, fontsize=10.5)
    _save(fig, "concept_decibels")


def c_log_axis(plt):
    """Octaves on the log frequency axis."""
    fig = plt.figure(figsize=(7.6, 2.6))
    ax = fig.add_axes([0.04, 0.35, 0.92, 0.3])
    ax.set_xscale("log"); ax.set_xlim(20, 20000); ax.set_yticks([])
    for spine in ("left", "right", "top"):
        ax.spines[spine].set_visible(False)
    bands = [(20, 60, "sub-bass"), (60, 250, "bass"), (250, 2000, "midrange"), (2000, 6000, "presence"),
             (6000, 20000, "treble")]
    cols = [PINK_DEEP, PINK, "#c06090", "#8a5a78", "#5a4a58"]
    for (a, b, s), c in zip(bands, cols):
        ax.axvspan(a, b, color=c, alpha=0.85)
        ax.text(np.sqrt(a * b), 0.5, s, ha="center", va="center", color="#fff", fontsize=9.5, weight="bold")
    ax.set_xticks([20, 40, 80, 160, 320, 640, 1280, 2560, 5120, 10240, 20000])
    ax.set_xticklabels(["20", "40", "80", "160", "320", "640", "1.3k", "2.6k", "5k", "10k", "20k"])
    ax.set_xlabel("frequency (Hz): each tick is one octave (×2)")
    fig.text(0.5, 0.85, "Graphs use a log axis: every doubling of frequency gets the same width",
             ha="center", color=TEXT, fontsize=10.5)
    _save(fig, "concept_log_axis")


def c_fem_mesh(plt):
    """2D analogue of the FEM: a domain cut into triangles, and the 'tent' basis functions."""
    import matplotlib.tri as mtri
    fig = plt.figure(figsize=(7.6, 3.8))
    ax = fig.add_axes([0.01, 0.06, 0.5, 0.86]); ax.set_aspect("equal"); ax.axis("off")
    rng = np.random.default_rng(3)
    # air around a box: points in a disc minus a rectangle
    pts = []
    for r in np.linspace(0.25, 1.0, 7):
        n = int(14 + 40 * r)
        th = np.linspace(0, 2 * np.pi, n, endpoint=False) + rng.uniform(0, 0.2)
        pts += list(zip(r * np.cos(th), r * np.sin(th)))
    pts = np.array(pts)
    inside = (np.abs(pts[:, 0]) < 0.3) & (np.abs(pts[:, 1]) < 0.22)
    pts = pts[~inside]
    tri = mtri.Triangulation(pts[:, 0], pts[:, 1])
    c = pts[tri.triangles].mean(axis=1)
    tri.set_mask((np.abs(c[:, 0]) < 0.3) & (np.abs(c[:, 1]) < 0.22))
    p = np.cos(7 * np.hypot(pts[:, 0], pts[:, 1] - 0.05)) / (0.4 + np.hypot(pts[:, 0], pts[:, 1]))
    import matplotlib.colors as mc
    cmap = mc.LinearSegmentedColormap.from_list("pb", [BLUE, PANEL, PINK])
    ax.tripcolor(tri, p, cmap=cmap, shading="gouraud", alpha=0.9)
    ax.triplot(tri, color="#ffffff", lw=0.35, alpha=0.55)
    from matplotlib.patches import Rectangle
    ax.add_patch(Rectangle((-0.3, -0.22), 0.6, 0.44, color=WOOD))
    ax.text(0, 0, "box", ha="center", va="center", color=TEXT, fontsize=10)
    ax.set_title("1 · cut the air into small pieces (mesh)", color=TEXT, fontsize=11)
    ax2 = fig.add_axes([0.58, 0.18, 0.39, 0.66])
    x = np.linspace(0, 6, 601)
    nodes = np.arange(0, 7)
    vals = np.array([0.2, 0.7, 1.0, 0.4, -0.3, -0.6, -0.1])
    total = np.interp(x, nodes, vals)
    for i, v in zip(nodes, vals):
        tent = np.clip(1 - np.abs(x - i), 0, None) * v
        ax2.plot(x, tent, color=DIM, lw=1, ls="--")
    ax2.plot(x, total, color=PINK, lw=2.5, label="approximate pressure")
    ax2.plot(nodes, vals, "o", color=PINK)
    ax2.set_title("2 · pressure = sum of simple 'tents'", color=TEXT, fontsize=11)
    ax2.set_xlabel("position along the air"); ax2.set_yticks([])
    ax2.legend(fontsize=8.5, loc="lower left")
    ax2.grid(True, alpha=0.4)
    _save(fig, "concept_fem_mesh")


def c_pipeline(plt):
    """Theory of operation: the stages of one simulation."""
    fig, ax = _canvas(plt, 2.6)
    from matplotlib.patches import FancyBboxPatch
    steps = ["Geometry\n(box, drivers)", "Mesh\n(tetrahedra)", "FEM solve\n(every frequency)",
             "Store\n(per-source fields)", "Drive & analyse\n(instant)"]
    xs = np.linspace(0.85, 6.75, len(steps))
    for i, (x, s) in enumerate(zip(xs, steps)):
        col = PINK if i == 2 else PANEL
        ax.add_patch(FancyBboxPatch((x - 0.62, 1.0), 1.24, 0.95, boxstyle="round,pad=0.04", fc=col,
                                    ec=PINK, lw=1.4, zorder=3))
        _label(ax, x, 1.475, s, "#fff" if i == 2 else TEXT, 9.5)
        if i < len(steps) - 1:
            _arrow(ax, x + 0.66, 1.475, xs[i + 1] - 0.66, 1.475, DIM, 1.6)
    _label(ax, 3.8, 0.55, "Seconds to minutes (left of 'Store')  ·  instant, no re-solve (right)", DIM, 9.5)
    _label(ax, 3.8, 2.3, "What happens when you press Run simulation", TEXT, 11.5, weight="bold")
    _save(fig, "concept_pipeline")


def c_standing_wave(plt):
    """Quarter-wave pipe: pressure and air speed along a line closed at one end."""
    fig = plt.figure(figsize=(7.6, 3.4))
    ax = fig.add_axes([0.08, 0.2, 0.88, 0.62])
    x = np.linspace(0, 1, 300)
    ax.plot(x, np.cos(np.pi / 2 * x), color=PINK, lw=2.5, label="pressure (largest at the closed end)")
    ax.plot(x, np.sin(np.pi / 2 * x), color=BLUE, lw=2.5, label="air speed (largest at the open mouth)")
    ax.axvspan(-0.03, 0.0, color=TEXT)
    ax.text(0.01, 1.12, "closed end\n(driver here)", color=TEXT, fontsize=9, va="center")
    ax.text(0.99, 1.12, "open mouth", color=TEXT, fontsize=9, ha="right", va="center")
    ax.set_xlim(-0.05, 1.02); ax.set_ylim(0, 1.3)
    ax.set_xlabel("position along the line (fraction of its length L)"); ax.set_yticks([])
    ax.set_title("Quarter-wave resonance: L = λ/4, so f ≈ 343 / (4 L)", color=TEXT)
    ax.legend(loc="center right", fontsize=9)
    _save(fig, "concept_standing_wave")


def c_helmholtz(plt):
    """Port tuning: the air in the port is a mass bouncing on the springy air in the box."""
    fig = plt.figure(figsize=(7.6, 3.6))
    ax = fig.add_axes([0.0, 0.0, 0.45, 1]); ax.axis("off"); ax.set_xlim(0, 3.4); ax.set_ylim(0, 3.6)
    ax.set_aspect("equal")
    _box(ax, 0.4, 0.5, 2.4, 2.5)
    from matplotlib.patches import Rectangle
    ax.add_patch(Rectangle((0.4, 1.05), 1.1, 0.08, color=WOOD, zorder=3))
    ax.add_patch(Rectangle((0.4, 1.47), 1.1, 0.08, color=WOOD, zorder=3))
    ax.add_patch(Rectangle((0.39, 1.13), 0.14, 0.34, color=BG, zorder=4))
    ax.add_patch(Rectangle((0.55, 1.15), 0.9, 0.3, color=BLUE, alpha=0.6, zorder=4))
    _label(ax, 1.0, 1.3, "air mass", "#fff", 8.5)
    _label(ax, 1.95, 2.35, "box air =\nspring", DIM, 10)
    _arrow(ax, 0.3, 1.3, -0.05, 1.3, BLUE)
    _arrow(ax, 1.65, 1.3, 1.95, 1.3, BLUE, style="<|-|>")
    ax2 = fig.add_axes([0.55, 0.18, 0.42, 0.68])
    f = np.logspace(np.log10(10), np.log10(300), 400)
    fb = 38
    s = 1j * f / fb
    sealed = np.abs(s ** 2 / (s ** 2 + s / 0.707 + 1))
    ported = np.abs(s ** 4 / (s ** 4 + 2.613 * s ** 3 + 3.414 * s ** 2 + 2.613 * s + 1))
    ax2.semilogx(f, 20 * np.log10(sealed), color=DIM, lw=2, ls="--", label="sealed (12 dB/oct)")
    ax2.semilogx(f, 20 * np.log10(ported), color=PINK, lw=2.5, label="ported (24 dB/oct)")
    ax2.axvline(fb, color=GRID); ax2.text(fb * 1.05, -36, "Fb", color=TEXT)
    ax2.set_ylim(-40, 5); ax2.set_xlabel("frequency (Hz)"); ax2.set_ylabel("SPL (dB)")
    ax2.set_title("More bass, steeper roll-off", color=TEXT)
    ax2.legend(fontsize=8.5, loc="lower right"); ax2.grid(True, which="both", alpha=0.5)
    _save(fig, "concept_helmholtz")


def c_phase(plt):
    """Phase: two waves the same size, one arriving later."""
    fig = plt.figure(figsize=(7.6, 3.2))
    ax = fig.add_axes([0.06, 0.2, 0.9, 0.62])
    t = np.linspace(0, 2, 600)
    ax.plot(t, np.sin(2 * np.pi * t), color=DIM, lw=2, label="input")
    ax.plot(t, np.sin(2 * np.pi * t - np.pi / 2), color=PINK, lw=2.5, label="output, 90° late")
    ax.plot(t, np.sin(2 * np.pi * t - np.pi), color=BLUE, lw=1.5, ls="--", label="180°: would cancel the input")
    ax.set_xlabel("time (cycles)"); ax.set_yticks([])
    ax.set_title("Phase = how far behind a wave is, as part of a 360° cycle", color=TEXT)
    ax.legend(fontsize=9, loc="lower right", ncol=3); ax.set_ylim(-1.6, 1.3)
    ax.grid(True, alpha=0.4)
    _save(fig, "concept_phase")


def c_impedance(plt):
    """Annotated impedance curve of a ported box."""
    fig = plt.figure(figsize=(7.6, 3.6))
    ax = fig.add_axes([0.09, 0.17, 0.87, 0.7])
    f = np.logspace(np.log10(10), np.log10(1000), 600)
    re, le = 5.6, 1.2e-3

    def peak(f0, q, a):
        x = f / f0
        return a / np.sqrt(1 + q ** 2 * (x - 1 / x) ** 2)
    z = re + peak(24, 3.5, 40) + peak(62, 3.0, 38) + 2 * np.pi * f * le * 0.6
    ax.semilogx(f, z, color=PINK, lw=2.5)
    ax.axhline(re, color=DIM, ls="--", lw=1); ax.text(500, re + 1.2, "Re (DC resistance)", color=DIM, fontsize=9)
    ax.annotate("lower peak", (24, z[np.argmin(abs(f - 24))]), (12, 52), color=TEXT,
                arrowprops=dict(arrowstyle="->", color=DIM))
    ax.annotate("upper peak", (62, z[np.argmin(abs(f - 62))]), (110, 52), color=TEXT,
                arrowprops=dict(arrowstyle="->", color=DIM))
    ax.annotate("minimum ≈ port tuning Fb", (38, z[np.argmin(abs(f - 38))]), (60, 25), color=TEXT,
                arrowprops=dict(arrowstyle="->", color=DIM))
    ax.annotate("rising: coil inductance Le", (700, z[-60]), (180, 35), color=TEXT,
                arrowprops=dict(arrowstyle="->", color=DIM))
    ax.set_xlabel("frequency (Hz)"); ax.set_ylabel("|Z| (Ω)")
    ax.set_title("Reading an impedance curve (ported box)", color=TEXT)
    ax.grid(True, which="both", alpha=0.5); ax.set_ylim(0, 60)
    _save(fig, "concept_impedance")


def c_boundaries(plt):
    """Room placement: image sources for floor / wall / corner."""
    fig, ax = _canvas(plt, 3.4)
    from matplotlib.patches import Circle, Rectangle
    for i, (name, walls) in enumerate((("Free space (4π)", 0), ("Floor (2π)", 1), ("Corner (π/2)", 3))):
        x0 = 0.4 + i * 2.5
        _label(ax, x0 + 1.0, 3.1, name, TEXT, 10.5, weight="bold")
        ax.add_patch(Rectangle((x0 + 0.8, 1.55), 0.4, 0.5, color=PINK, zorder=4))
        if walls >= 1:
            ax.plot([x0, x0 + 2.1], [1.2, 1.2], color=TEXT, lw=2)
            ax.add_patch(Rectangle((x0 + 0.8, 0.35), 0.4, 0.5, color=PINK, alpha=0.3, zorder=4))
        if walls >= 3:
            ax.plot([x0 + 0.45, x0 + 0.45], [0.2, 2.8], color=TEXT, lw=2)
            ax.add_patch(Rectangle((x0 - 0.3, 1.55), 0.4, 0.5, color=PINK, alpha=0.3, zorder=4))
            ax.add_patch(Rectangle((x0 - 0.3, 0.35), 0.4, 0.5, color=PINK, alpha=0.3, zorder=4))
        for r in (0.45, 0.75):
            ax.add_patch(Circle((x0 + 1.0, 1.8), r, fill=False, ec=PINK, lw=1, alpha=0.6, zorder=3))
        gain = ["+0 dB", "up to +6 dB", "up to +18 dB"][i]
        _label(ax, x0 + 1.0, 0.08, f"bass gain {gain}", DIM, 9)
    _label(ax, 3.8, 2.75, "faded boxes = mirror images that model the hard surfaces", DIM, 9)
    _save(fig, "concept_boundaries")


def c_polar(plt):
    """Directivity: wide at low frequency, narrow at high."""
    fig = plt.figure(figsize=(7.6, 3.6))
    ax = fig.add_axes([0.05, 0.04, 0.9, 0.78], projection="polar")
    th = np.linspace(-np.pi, np.pi, 721)
    a = 0.13
    from scipy.special import j1
    for f, col, lw in ((200, DIM, 1.6), (1500, "#c06090", 2.0), (4000, PINK, 2.5)):
        ka = 2 * np.pi * f / 343 * a
        x = ka * np.sin(np.minimum(np.abs(th), np.pi / 2)) + 1e-9
        d = np.abs(2 * j1(x) / x) * ((1 + np.cos(th)) / 2) ** (0.5 * ka)   # piston + gradual rear shadow
        db = np.clip(20 * np.log10(d + 1e-6), -30, 0) + 30
        ax.plot(th, db, color=col, lw=lw, label=f"{f} Hz")
    ax.set_theta_zero_location("N"); ax.set_yticklabels([]); ax.set_rlim(0, 31)
    ax.set_title("A 10-inch cone: wide in the bass, beaming in the treble", color=TEXT, pad=12)
    ax.legend(loc="lower left", bbox_to_anchor=(-0.32, 0.0), fontsize=9)
    ax.set_facecolor(PANEL)
    _save(fig, "concept_polar")


def c_time_domain(plt):
    """Impulse and step of a ported vs sealed box."""
    from scipy import signal
    fig = plt.figure(figsize=(7.6, 3.4))
    ax = fig.add_axes([0.08, 0.2, 0.88, 0.62])
    w0 = 2 * np.pi * 38
    sealed = signal.lti([1, 0, 0], [1, w0 / 0.707, w0 ** 2])
    ported = signal.lti([1, 0, 0, 0, 0], np.poly1d([1, 2.613 * w0, 3.414 * w0 ** 2, 2.613 * w0 ** 3, w0 ** 4]).coeffs)
    t = np.linspace(0, 0.08, 2000)
    for sys_, col, lab, ls in ((sealed, DIM, "sealed", "--"), (ported, PINK, "ported", "-")):
        _, y = signal.step(sys_, T=t)
        ax.plot(t * 1000, y, color=col, lw=2.3, ls=ls, label=lab)
    ax.axhline(0, color=GRID)
    ax.set_xlabel("time (ms)"); ax.set_yticks([])
    ax.set_title("Step response: ported boxes ring longer (more bass, less control)", color=TEXT)
    ax.legend(fontsize=9)
    ax.grid(True, alpha=0.4)
    _save(fig, "concept_time_domain")


def c_q_shapes(plt):
    """Alignment Q: how Qtc shapes a sealed box's bass."""
    fig = plt.figure(figsize=(7.6, 3.4))
    ax = fig.add_axes([0.09, 0.18, 0.87, 0.66])
    f = np.logspace(np.log10(10), np.log10(400), 400)
    for q, col in ((0.5, DIM), (0.707, PINK), (1.0, "#c06090"), (1.4, BLUE)):
        s = 1j * f / 50
        h = np.abs(s ** 2 / (s ** 2 + s / q + 1))
        ax.semilogx(f, 20 * np.log10(h), color=col, lw=2.3 if q == 0.707 else 1.6, label=f"Qtc {q}")
    ax.set_ylim(-30, 6); ax.set_xlabel("frequency (Hz)"); ax.set_ylabel("SPL (dB)")
    ax.set_title("Box Q: low = tight and early roll-off, high = boomy hump", color=TEXT)
    ax.legend(fontsize=9, loc="lower right"); ax.grid(True, which="both", alpha=0.5)
    _save(fig, "concept_q_shapes")


def c_excursion(plt):
    """Cone excursion vs Xmax: the bass limit."""
    fig = plt.figure(figsize=(7.6, 3.4))
    ax = fig.add_axes([0.09, 0.18, 0.87, 0.66])
    f = np.logspace(np.log10(10), np.log10(300), 400)
    s = 1j * f / 38
    # sealed: the box air stiffens the suspension; ported: below Fb the port unloads the cone
    x_sealed = 6.5 * np.abs(1 / (s ** 2 + s / 0.707 + 1))
    x_port = 13 * np.abs((s ** 2 + s / 7 + 1) / (s ** 4 + 2.613 * s ** 3 + 3.414 * s ** 2 + 2.613 * s + 1))
    ax.semilogx(f, x_sealed, color=DIM, lw=2, ls="--", label="sealed")
    ax.semilogx(f, x_port, color=PINK, lw=2.5, label="ported: dip at Fb, rises below")
    ax.axhline(7, color=PINK_DEEP, lw=1.5); ax.text(160, 7.4, "Xmax (limit)", color=PINK, fontsize=9.5)
    ax.set_xlabel("frequency (Hz)"); ax.set_ylabel("peak excursion (mm)")
    ax.set_title("Cone travel: stay under Xmax", color=TEXT)
    ax.legend(fontsize=9, loc="upper right"); ax.grid(True, which="both", alpha=0.5); ax.set_ylim(0, 16)
    _save(fig, "concept_excursion")


def c_spl_reading(plt):
    """How to read a frequency response: F3, slope, ripple."""
    fig = plt.figure(figsize=(7.6, 3.6))
    ax = fig.add_axes([0.09, 0.17, 0.87, 0.7])
    f = np.logspace(np.log10(10), np.log10(1000), 600)
    s = 1j * f / 40
    h = np.abs(s ** 4 / (s ** 4 + 2.613 * s ** 3 + 3.414 * s ** 2 + 2.613 * s + 1))
    spl = 88 + 20 * np.log10(h) + 1.2 * np.sin(np.log(f) * 4) * (f > 100)
    ax.semilogx(f, spl, color=PINK, lw=2.5)
    ax.axhline(85, color=DIM, ls=":", lw=1)
    ax.annotate("F3: 3 dB below\nthe passband", (40, 85), (14, 92), color=TEXT,
                arrowprops=dict(arrowstyle="->", color=DIM))
    ax.annotate("roll-off slope\n(24 dB/octave)", (22, 70), (60, 66), color=TEXT,
                arrowprops=dict(arrowstyle="->", color=DIM))
    ax.annotate("ripple: small ups\nand downs", (300, 88.5), (330, 78), color=TEXT,
                arrowprops=dict(arrowstyle="->", color=DIM))
    ax.set_ylim(55, 98); ax.set_xlabel("frequency (Hz)"); ax.set_ylabel("SPL (dB)")
    ax.set_title("Reading a frequency response", color=TEXT); ax.grid(True, which="both", alpha=0.5)
    _save(fig, "concept_spl_reading")


def c_crossover(plt):
    """High-pass and low-pass filters and their sum."""
    fig = plt.figure(figsize=(7.6, 3.4))
    ax = fig.add_axes([0.09, 0.18, 0.87, 0.66])
    f = np.logspace(1, np.log10(2000), 500)
    fc = 80
    s = 1j * f / fc
    bw2 = s ** 2 + np.sqrt(2) * s + 1          # LR4 = two cascaded 2nd-order Butterworths
    lp = 1 / bw2 ** 2
    hp = s ** 4 / bw2 ** 2
    ax.semilogx(f, 20 * np.log10(np.abs(lp)), color=PINK, lw=2.3, label="low-pass (to the sub)")
    ax.semilogx(f, 20 * np.log10(np.abs(hp)), color=BLUE, lw=2.3, label="high-pass (to the mains)")
    ax.semilogx(f, 20 * np.log10(np.abs(lp + hp)), color=TEXT, lw=1.4, ls="--", label="sum (LR4: flat)")
    ax.axvline(fc, color=GRID); ax.text(fc * 1.05, -34, "crossover 80 Hz", color=TEXT, fontsize=9)
    ax.set_ylim(-40, 5); ax.set_xlabel("frequency (Hz)"); ax.set_ylabel("gain (dB)")
    ax.set_title("Crossover filters split the signal between speakers", color=TEXT)
    ax.legend(fontsize=9, loc="lower center", ncol=3); ax.grid(True, which="both", alpha=0.5)
    _save(fig, "concept_crossover")


def c_absorbing(plt):
    """The simulation sphere: the air domain ends in a boundary that absorbs outgoing sound."""
    fig, ax = _canvas(plt, 3.6)
    from matplotlib.patches import Circle, Rectangle
    for r, a in ((1.6, 0.9), (1.2, 0.5), (0.85, 0.35)):
        ax.add_patch(Circle((3.8, 1.8), r, fill=False, ec=PINK if r == 1.6 else DIM, lw=2 if r == 1.6 else 1,
                            ls="-" if r == 1.6 else ":", alpha=a))
    ax.add_patch(Rectangle((3.45, 1.4), 0.7, 0.8, color=WOOD))
    _driver(ax, 3.45, 1.85, 0.45)
    for ang in np.linspace(0.3, 2 * np.pi + 0.3, 8, endpoint=False):
        _arrow(ax, 3.8 + 1.65 * np.cos(ang), 1.8 + 1.65 * np.sin(ang), 3.8 + 1.95 * np.cos(ang),
               1.8 + 1.95 * np.sin(ang), PINK, 1.4)
    _label(ax, 6.3, 3.0, "absorbing boundary:\nsound leaves and\nnever comes back", PINK, 9.5)
    _label(ax, 1.3, 3.0, "meshed air\n(solved exactly)", DIM, 9.5)
    _label(ax, 1.3, 0.6, "far field (1 m, 2 m, polars)\ncomputed from the sphere's\nsurface (Kirchhoff-Helmholtz)",
           DIM, 9.5)
    _save(fig, "concept_absorbing")


CONCEPTS = [c_mass_spring, c_enclosures, c_wavelength, c_decibels, c_log_axis, c_fem_mesh, c_pipeline,
            c_standing_wave, c_helmholtz, c_phase, c_impedance, c_boundaries, c_polar, c_time_domain, c_q_shapes,
            c_excursion, c_spl_reading, c_crossover, c_absorbing]


def make_concepts():
    plt = _plt()
    OUT.mkdir(parents=True, exist_ok=True)
    for fn in CONCEPTS:
        fn(plt)


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("all", "concepts"):
        make_concepts()
    if what in ("all", "graphs"):
        make_graphs()
