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
def make_graphs(only=None):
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

    def modes_session():
        """The bundled examples carry no box resonances: compute them for a working copy of the sealed example
        (the example file itself is not changed)."""
        from speakersim.project import pipeline
        doc = ProjectDocument.open(EX / "sealed_10" / "sealed_10.ssim")
        p = doc.project
        p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave, p.sweep.fem_fmax = 40.0, 1400.0, 3, 0
        p.sweep.engines = {"preset": "fast", "modes": {"on": True, "fmax": 1400.0, "count": 8}}
        rec = pipeline.run(doc, name="Box resonances")
        s = AnalysisSession()
        s.set_document(doc, rec.id)
        return s

    def movie_session():
        """The bundled examples carry no transient movie: run the transient solver on a working copy of the sealed
        example (GPU when there is one, else the compiled CPU kernels; the example file itself is not changed)."""
        from speakersim.project import pipeline
        doc = ProjectDocument.open(EX / "sealed_10" / "sealed_10.ssim")
        p = doc.project
        p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave, p.sweep.fem_fmax = 40.0, 3000.0, 6, 300.0
        p.sweep.engines = {"preset": "fdtd",
                           "fdtd": {"expert": True, "top": 3000.0, "window": "fast", "movie": True,
                                    "fields": True}}
        rec = pipeline.run(doc, name="Transient movie")
        s = AnalysisSession()
        s.set_document(doc, rec.id)
        return s

    def grab_surface(s, gd):
        """3D landscapes: the panel (controls + note) with the VTK render composited in."""
        from PySide6.QtGui import QImage, QPainter
        panel = GraphPanel(s, gd.id)
        panel.resize(980, 640)
        panel.show()
        panel.set_graph(gd.id)
        QTest.qWait(1500)
        view = panel.stack.currentWidget()
        if gd.id == "movie":           # a frame with the pulse well inside and outside the box, held still
            view.play.setChecked(True)
            view.time.setValue(int(view.time.maximum() * 0.35))
            QTest.qWait(600)
        if gd.id == "modes":           # a resonance with a clear pattern, held still at its peak
            view.play.setChecked(True)
            view.mode.setCurrentIndex(min(2, view.mode.count() - 1))
            QTest.qWait(600)
        view.plotter.render(); QTest.qWait(300)
        base = panel.grab().toImage()
        arr = np.ascontiguousarray(view.plotter.screenshot(return_img=True)[:, :, :3])
        h, w_ = arr.shape[:2]
        shot = QImage(arr.data, w_, h, 3 * w_, QImage.Format_RGB888).copy()
        it = view.plotter.interactor
        pos = it.mapTo(panel, it.rect().topLeft())
        p = QPainter(base)
        p.drawImage(pos, shot.scaled(it.width(), it.height(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        p.end()
        panel.close()
        return base

    def go():
        try:
            for gd in CATALOG:
                if only and gd.id not in only:
                    continue
                if gd.needs == "modes":
                    s = modes_session()
                    name = "sealed_10 (computed)"
                    panel = GraphPanel(s, gd.id)
                    panel.resize(980, 640); panel.show(); panel.set_graph(gd.id)
                    QTest.qWait(1500)
                    view = panel.stack.currentWidget()
                    view.mode.setCurrentIndex(min(2, view.mode.count() - 1))
                    view.play.setChecked(True)
                    QTest.qWait(800)
                    panel.close()
                    img = grab_surface(s, gd)
                    img.scaledToWidth(W, Qt.SmoothTransformation).save(str(OUT / f"graph_{gd.id}.png"))
                    print(f"wrote graph_{gd.id}.png  ({name})")
                    continue
                if gd.needs == "movie":
                    img = grab_surface(movie_session(), gd)
                    img.scaledToWidth(W, Qt.SmoothTransformation).save(str(OUT / f"graph_{gd.id}.png"))
                    print(f"wrote graph_{gd.id}.png  (sealed_10, transient)")
                    continue
                # directivity needs the widest band to show beaming: prefer the 800 Hz para-flex mid
                order = (["paraflex_mid"] + EXAMPLE_ORDER) if gd.category == "Directivity" or \
                    gd.id in ("balloon", "hmap3d", "vmap3d") else EXAMPLE_ORDER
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
                elif gd.kind == "surface3d":
                    img = grab_surface(s, gd)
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
    ax2.axvline(40, color=DIM, lw=1, ls=":")
    ax2.text(43, -33, "Fs", color=TEXT)
    ax2.set_xlabel("frequency (Hz)"); ax2.set_ylabel("cone motion (dB)")
    ax2.set_title("How easily it moves", color=TEXT)
    ax2.legend(fontsize=9, loc="lower left")
    ax2.grid(True, which="both", alpha=0.6)
    ax2.set_ylim(-35, 10)
    _save(fig, "concept_mass_spring")


def _driver_down(ax, x, y, size=0.5):
    """A cone driver lying on a horizontal panel at height y, firing DOWN (cone opening below the panel)."""
    from matplotlib.patches import Polygon, Rectangle
    s = size
    cone = [(x - s / 2, y), (x + s / 2, y), (x + 0.12 * s, y + 0.35 * s), (x - 0.12 * s, y + 0.35 * s)]
    ax.add_patch(Polygon(cone, closed=True, color=PINK, zorder=5))
    ax.add_patch(Rectangle((x - 0.16 * s, y + 0.35 * s), 0.32 * s, 0.22 * s, color="#777", zorder=5))


def _panel(ax, x0, y0, x1, y1):
    from matplotlib.patches import Rectangle
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, color=WOOD, zorder=3))


def _hole(ax, x, y0, y1, wall=0.12):
    """Opening in the front (left) wall between heights y0 and y1."""
    from matplotlib.patches import Rectangle
    ax.add_patch(Rectangle((x - 0.01, y0), wall + 0.02, y1 - y0, color=BG, zorder=4))


def c_enclosures(plt):
    """Side-view cross-sections of the five box families as SimCaste's wizard builds them
    (front = left). Paths: pink dotted = sound from the cone's front, blue dashed = from its rear."""
    fig, ax = _canvas(plt, 4.1)
    T = 0.07   # inner panels
    W = 0.12   # outer walls
    w, h, y0 = 1.15, 2.3, 0.95
    specs = [("Sealed", 0.25), ("Ported", 1.75), ("Transmission line", 3.25), ("Bandpass", 4.75), ("Para-flex", 6.25)]
    from matplotlib.transforms import Affine2D
    for name, x0 in specs:
        n_p, n_l, n_t = len(ax.patches), len(ax.lines), len(ax.texts)
        _box(ax, x0, y0, w, h)
        _label(ax, x0 + w / 2, 3.65, name, TEXT, 10.5, weight="bold")
        if name == "Sealed":
            _driver(ax, x0 + W, y0 + 1.25, 0.75)
            _arrow(ax, x0 - 0.02, y0 + 1.25, x0 - 0.22, y0 + 1.25)
            _label(ax, x0 + w / 2, 0.55, "air spring only", DIM, 9)
        elif name == "Ported":
            # driver low on the baffle, round port near the top running inward from the baffle
            _driver(ax, x0 + W, y0 + 0.75, 0.7)
            py, pr, pl = y0 + h - 0.42, 0.11, 0.6
            _panel(ax, x0 + W, py - pr - T, x0 + pl, py - pr)
            _panel(ax, x0 + W, py + pr, x0 + pl, py + pr + T)
            _hole(ax, x0, py - pr, py + pr)
            ax.plot([x0 + pl + 0.1, x0 + 0.15], [py, py], color=BLUE, lw=1.5, ls="--", zorder=6)
            _arrow(ax, x0 + 0.04, py, x0 - 0.22, py, BLUE)
            _arrow(ax, x0 - 0.02, y0 + 0.75, x0 - 0.22, y0 + 0.75)
            _label(ax, x0 + w / 2, 0.55, "port = air mass\non the box spring", DIM, 9)
        elif name == "Transmission line":
            # driver at the front of the top channel; horizontal partitions; mouth at the bottom front
            yA, yB = y0 + 1.5, y0 + 0.78
            _panel(ax, x0 + W, yA, x0 + w - 0.32, yA + T)          # gap at the back
            _panel(ax, x0 + 0.32, yB, x0 + w - W, yB + T)          # gap at the front
            _hole(ax, x0, y0 + W + 0.04, yB - 0.04)
            _driver(ax, x0 + W, y0 + 1.95, 0.55)
            xs = [x0 + 0.5, x0 + w - 0.2, x0 + w - 0.2, x0 + 0.2, x0 + 0.2, x0 + 0.12]
            ys = [y0 + 1.95, y0 + 1.95, y0 + 1.15, y0 + 1.15, y0 + 0.42, y0 + 0.42]
            ax.plot(xs, ys, color=BLUE, lw=1.5, ls="--", zorder=6)
            _arrow(ax, x0 + 0.04, y0 + 0.42, x0 - 0.22, y0 + 0.42, BLUE)
            _arrow(ax, x0 - 0.02, y0 + 1.95, x0 - 0.22, y0 + 1.95)
            _label(ax, x0 + w / 2, 0.55, "folded λ/4 line", DIM, 9)
        elif name == "Bandpass":
            # vertical inner panel 40 % from the back; driver on it firing forward; port high on the baffle
            xp = x0 + w - W - 0.4 * (w - 2 * W)
            _panel(ax, xp, y0 + W, xp + T, y0 + h - W)
            _driver(ax, xp, y0 + 1.0, 0.7)
            py, pr, pl = y0 + h - 0.4, 0.1, 0.42
            _panel(ax, x0 + W, py - pr - T, x0 + pl, py - pr)
            _panel(ax, x0 + W, py + pr, x0 + pl, py + pr + T)
            _hole(ax, x0, py - pr, py + pr)
            ax.plot([xp - 0.25, x0 + pl + 0.06, x0 + 0.15], [y0 + 1.0, py, py], color=PINK, lw=1.4, ls=":",
                    zorder=6)
            _arrow(ax, x0 + 0.04, py, x0 - 0.22, py, BLUE)
            _label(ax, (xp + x0 + w) / 2 + 0.03, y0 + 1.85, "sealed", DIM, 8)
            _label(ax, x0 + w / 2, 0.55, "driver hidden;\nonly the port speaks", DIM, 9)
        else:
            # para-flex (Hovorka): front column | partition | rear region with shelves (3 folds), driver on a
            # horizontal panel in the front column firing DOWN into the HTR; LTR from the panel's top over the
            # partition, folded down through the rear, forward along the bottom to the shared mouth
            af, hj = 0.36, 0.3
            xp = x0 + W + af                      # partition (front face)
            yj = y0 + W + hj                      # top of the junction channel = bottom of the partition
            top = y0 + h - W
            hc = (top - yj - 3 * T) / 3.6
            s0 = top - hc - T                     # shelf under the top channel
            s1 = s0 - hc - T
            s2 = s1 - hc - T
            part_top = s0 + T
            _panel(ax, xp, yj, xp + T, part_top)                       # partition
            back_in = x0 + w - W
            gap = 0.17
            _panel(ax, xp + T, s0, back_in - gap, s0 + T)             # shelf 0: gap at the back
            _panel(ax, xp + T + gap, s1, back_in, s1 + T)             # shelf 1: gap at the partition
            _panel(ax, xp + T, s2, back_in - gap, s2 + T)             # shelf 2: gap at the back
            yd = y0 + 1.25                                             # driver panel
            _panel(ax, x0 + W, yd, xp, yd + T)
            _driver_down(ax, x0 + W + af / 2, yd, 0.3)
            _hole(ax, x0, y0 + W + 0.03, yj - 0.03)                    # shared mouth
            xc = x0 + W + af / 2
            ym = y0 + W + hj / 2
            # HTR: from the cone front down the column to the mouth
            ax.plot([xc, xc, x0 + 0.14], [yd - 0.12, ym + 0.02, ym + 0.02], color=PINK, lw=1.4, ls=":", zorder=6)
            # LTR: from the cone back up, over the partition, down the folds, forward under the partition
            xr0, xr1 = xp + T + 0.08, back_in - 0.08
            ltr_x = [xc + 0.04, xc + 0.04, xr1, xr1, xr0, xr0, xr1, xr1, x0 + 0.14]
            ltr_y = [yd + 0.25, top - hc / 2, top - hc / 2, (s0 + s1 + T) / 2, (s0 + s1 + T) / 2,
                     (s1 + s2 + T) / 2, (s1 + s2 + T) / 2, ym - 0.03, ym - 0.03]
            ax.plot(ltr_x, ltr_y, color=BLUE, lw=1.4, ls="--", zorder=6)
            _arrow(ax, x0 + 0.04, ym, x0 - 0.22, ym, BLUE)
            _label(ax, x0 + w / 2, 0.55, "short + long line,\none shared mouth", DIM, 9)
        mirror = Affine2D().scale(-1, 1).translate(2 * (x0 + w / 2), 0) + ax.transData
        for art in ax.patches[n_p:] + ax.lines[n_l:] + ax.texts[n_t:]:
            art.set_transform(mirror)
    _label(ax, 3.8, 0.12, "side cut, front on the right (as in the wizard)  ·  pink: the cone's front  ·  "
           "blue dashed: the cone's rear wave", DIM, 8.5)
    _save(fig, "concept_enclosures")


def c_paraflex(plt):
    """Para-flex side sections drawn from SimCaste's own wizard geometry (geometry/wizard._pf_geom), so the
    picture is exactly what the wizard builds: horizontal shelves, vertical serpentine, and driver-up."""
    from matplotlib.patches import Rectangle
    from speakersim.geometry.wizard import _pf_geom
    base = {"type": "paraflex", "inner": [0.38, 0.62, 0.62], "wall": 0.019,
            "paraflex": {"front_depth": 0.22, "panel": 0.019, "folds": 3, "junction_height": 0.1,
                         "htr_length": 0.26, "fold": "horizontal", "orientation": "down"}}
    variants = [("Horizontal shelves · fires down", {}),
                ("Vertical serpentine · fires down", {"fold": "vertical"}),
                ("Flipped: fires up, mouth at the top", {"orientation": "up"})]
    fig = plt.figure(figsize=(7.6, 3.9))
    for i, (title, change) in enumerate(variants):
        p = {**base, "paraflex": {**base["paraflex"], **change}}
        G = _pf_geom(p)
        w, h, d = p["inner"]
        t = p["wall"]
        D, H = d + 2 * t, h + 2 * t
        ax = fig.add_axes([0.02 + i * 0.33, 0.17, 0.30, 0.66])
        ax.set_aspect("equal"); ax.axis("off")
        ax.set_xlim(-0.02, D + 0.12); ax.set_ylim(-0.02, H + 0.03)
        X = lambda z: z  # noqa: E731  (front, z = D, on the right, as in the wizard's section view)
        for r in ((0, 0, D, t), (0, H - t, D, t), (0, 0, t, H), (D - t, 0, t, H)):  # outer walls (z, y)
            ax.add_patch(Rectangle((X(r[0]), r[1]), r[2], r[3], color=WOOD))
        for lo, hi in G["boxes"]:
            ax.add_patch(Rectangle((X(lo[2]), lo[1]), hi[2] - lo[2], hi[1] - lo[1], color=WOOD))
        mlo, mhi = G["mouth"]
        ax.add_patch(Rectangle((X(D) - t - 0.002, mlo[1]), t + 0.004, mhi[1] - mlo[1], color=BG))
        # driver: cone on the panel, opening along its axis
        c, a = G["mount"]["center"], G["mount"]["axis"]
        r = min(G["mount"]["max_radius"], 0.11)
        s = -1 if a[1] < 0 else 1          # +1 fires up, -1 fires down
        yb = c[1] - s * 0.012               # panel face the cone sits on (behind the firing side)
        cone = [(X(c[2]) - r, yb), (X(c[2]) + r, yb), (X(c[2]) + 0.3 * r, yb - s * 0.6 * r),
                (X(c[2]) - 0.3 * r, yb - s * 0.6 * r)]
        from matplotlib.patches import Polygon
        ax.add_patch(Polygon(cone, closed=True, color=PINK, zorder=5))
        for path, col, ls, lab in ((G["htr"], PINK, ":", "HTR"), (G["ltr"], BLUE, "--", "LTR")):
            ax.plot([X(q[2]) for q in path], [q[1] for q in path], color=col, lw=1.6, ls=ls, zorder=6)
        ym = (mlo[1] + mhi[1]) / 2
        _arrow(ax, X(D) - 0.005, ym, X(D) + 0.09, ym, BLUE, 1.6)
        ax.set_title(title, color=TEXT, fontsize=9.5, pad=4)
    fig.text(0.5, 0.94, "Para-flex as SimCaste builds it (side cut, front on the right)", ha="center", color=TEXT,
             fontsize=11.5, weight="bold")
    fig.text(0.5, 0.045, "pink dotted: front of the cone → short High Tuned Resonator (HTR)\n"
             "blue dashed: rear of the cone → long folded Low Tuned Resonator (LTR)  ·  one shared mouth",
             ha="center", color=DIM, fontsize=8.5, linespacing=1.4)
    _save(fig, "concept_paraflex")


def c_wavelength(plt):
    """Wavelength vs frequency: why bass needs big boxes and why the mesh must be finer at high f."""
    fig = plt.figure(figsize=(7.6, 3.8))
    ax = fig.add_axes([0.08, 0.3, 0.88, 0.58])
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
    ax.legend(fontsize=9, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.24), frameon=False)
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
    ax = fig.add_axes([0.08, 0.32, 0.88, 0.52])
    x = np.linspace(0, 1, 300)
    ax.plot(x, np.cos(np.pi / 2 * x), color=PINK, lw=2.5, label="pressure (largest at the closed end)")
    ax.plot(x, np.sin(np.pi / 2 * x), color=BLUE, lw=2.5, label="air speed (largest at the open mouth)")
    ax.axvspan(-0.03, 0.0, color=TEXT)
    ax.text(0.01, 1.12, "closed end\n(driver here)", color=TEXT, fontsize=9, va="center")
    ax.text(0.99, 1.12, "open mouth", color=TEXT, fontsize=9, ha="right", va="center")
    ax.set_xlim(-0.05, 1.02); ax.set_ylim(0, 1.3)
    ax.set_xlabel("position along the line (fraction of its length L)"); ax.set_yticks([])
    ax.set_title("Quarter-wave resonance: L = λ/4, so f ≈ 343 / (4 L)", color=TEXT)
    ax.legend(fontsize=9, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.24), frameon=False)
    _save(fig, "concept_standing_wave")


def c_helmholtz(plt):
    """Port tuning: the air in the port is a mass bouncing on the springy air in the box."""
    fig = plt.figure(figsize=(7.6, 3.6))
    ax = fig.add_axes([0.0, 0.0, 0.45, 1]); ax.axis("off"); ax.set_xlim(-0.35, 3.4); ax.set_ylim(0, 3.6)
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
    ax2.axvline(fb, color=DIM, ls=":"); ax2.text(fb * 1.06, 1.5, "Fb", color=TEXT)
    ax2.set_ylim(-40, 6); ax2.set_xlabel("frequency (Hz)"); ax2.set_ylabel("SPL (dB)")
    ax2.set_title("More bass, steeper roll-off", color=TEXT)
    ax2.legend(fontsize=8.5, loc="lower right"); ax2.grid(True, which="both", alpha=0.5)
    _save(fig, "concept_helmholtz")


def c_phase(plt):
    """Phase: two waves the same size, one arriving later."""
    fig = plt.figure(figsize=(7.6, 3.2))
    ax = fig.add_axes([0.06, 0.32, 0.9, 0.52])
    t = np.linspace(0, 2, 600)
    ax.plot(t, np.sin(2 * np.pi * t), color=DIM, lw=2, label="input")
    ax.plot(t, np.sin(2 * np.pi * t - np.pi / 2), color=PINK, lw=2.5, label="output, 90° late")
    ax.plot(t, np.sin(2 * np.pi * t - np.pi), color=BLUE, lw=1.5, ls="--", label="180°: would cancel the input")
    ax.set_xlabel("time (cycles)"); ax.set_yticks([])
    ax.set_title("Phase = how far behind a wave is, as part of a 360° cycle", color=TEXT)
    ax.legend(fontsize=9, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.24), frameon=False); ax.set_ylim(-1.2, 1.2)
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
    ax.axhline(re, color=DIM, ls="--", lw=1); ax.text(10.5, re - 3.2, "Re (DC resistance)", color=DIM, fontsize=9)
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
    """Room placement: image sources for floor / wall / corner (each panel kept clear of its neighbours)."""
    fig, ax = _canvas(plt, 3.6)
    from matplotlib.patches import Circle, Rectangle
    for i, (name, walls) in enumerate((("Free space (4π)", 0), ("Floor (2π)", 1), ("Corner (π/2)", 3))):
        x0 = 0.35 + i * 2.55                       # panel spans about x0 - 0.25 .. x0 + 2.0
        bx = x0 + 0.8                               # speaker box: bx .. bx + 0.4
        _label(ax, x0 + 1.0, 3.35, name, TEXT, 10.5, weight="bold")
        ax.add_patch(Rectangle((bx, 1.55), 0.4, 0.5, color=PINK, zorder=4))
        if walls >= 1:
            ax.plot([x0 - (0.25 if walls >= 3 else -0.1), x0 + 1.75], [1.2, 1.2], color=TEXT, lw=2)
            ax.add_patch(Rectangle((bx, 0.35), 0.4, 0.5, color=PINK, alpha=0.3, zorder=4))
        if walls >= 3:
            xw = x0 + 0.5                           # side wall; its mirror images sit at 2*xw - box
            ax.plot([xw, xw], [0.25, 2.75], color=TEXT, lw=2)
            ax.add_patch(Rectangle((2 * xw - bx - 0.4, 1.55), 0.4, 0.5, color=PINK, alpha=0.3, zorder=4))
            ax.add_patch(Rectangle((2 * xw - bx - 0.4, 0.35), 0.4, 0.5, color=PINK, alpha=0.3, zorder=4))
        for r in (0.45, 0.75):
            ax.add_patch(Circle((bx + 0.2, 1.8), r, fill=False, ec=PINK, lw=1, alpha=0.6, zorder=3))
        gain = ["+0 dB", "up to +6 dB", "up to +18 dB"][i]
        _label(ax, x0 + 1.0, 0.1, f"bass gain {gain}", DIM, 9)
    _label(ax, 3.8, 3.0, "faded boxes = mirror images that model the hard surfaces", DIM, 9)
    _save(fig, "concept_boundaries")

def c_polar(plt):
    """Directivity: wide at low frequency, narrow at high."""
    fig = plt.figure(figsize=(7.6, 3.6))
    ax = fig.add_axes([0.22, 0.08, 0.56, 0.76], projection="polar")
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
    fig.legend(*ax.get_legend_handles_labels(), loc="lower left", bbox_to_anchor=(0.03, 0.06), fontsize=9,
               frameon=False)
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
    ax = fig.add_axes([0.09, 0.3, 0.87, 0.56])
    f = np.logspace(1, np.log10(2000), 500)
    fc = 80
    s = 1j * f / fc
    bw2 = s ** 2 + np.sqrt(2) * s + 1          # LR4 = two cascaded 2nd-order Butterworths
    lp = 1 / bw2 ** 2
    hp = s ** 4 / bw2 ** 2
    ax.semilogx(f, 20 * np.log10(np.abs(lp)), color=PINK, lw=2.3, label="low-pass (to the sub)")
    ax.semilogx(f, 20 * np.log10(np.abs(hp)), color=BLUE, lw=2.3, label="high-pass (to the mains)")
    ax.semilogx(f, 20 * np.log10(np.abs(lp + hp)), color=TEXT, lw=1.4, ls="--", label="sum (LR4: flat)")
    ax.axvline(fc, color=DIM, ls=":"); ax.text(fc * 0.92, -33, "crossover\n80 Hz", color=TEXT, fontsize=9, ha="right")
    ax.set_ylim(-40, 5); ax.set_xlabel("frequency (Hz)"); ax.set_ylabel("gain (dB)")
    ax.set_title("Crossover filters split the signal between speakers", color=TEXT)
    ax.legend(fontsize=9, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.24), frameon=False); ax.grid(True, which="both", alpha=0.5)
    _save(fig, "concept_crossover")


def c_absorbing(plt):
    """The simulation sphere: the air domain ends in a boundary that absorbs outgoing sound."""
    fig, ax = _canvas(plt, 3.6)
    from matplotlib.patches import Circle, Rectangle
    for r, a in ((1.55, 0.9), (1.2, 0.5), (0.85, 0.35)):
        ax.add_patch(Circle((3.8, 1.8), r, fill=False, ec=PINK if r == 1.55 else DIM, lw=2 if r == 1.55 else 1,
                            ls="-" if r == 1.55 else ":", alpha=a))
    ax.add_patch(Rectangle((3.45, 1.4), 0.7, 0.8, color=WOOD))
    _driver(ax, 3.45, 1.85, 0.45)
    for ang in np.linspace(0.3, 2 * np.pi + 0.3, 8, endpoint=False):
        _arrow(ax, 3.8 + 1.5 * np.cos(ang), 1.8 + 1.5 * np.sin(ang), 3.8 + 1.78 * np.cos(ang),
               1.8 + 1.78 * np.sin(ang), PINK, 1.4)
    _label(ax, 6.3, 3.0, "absorbing boundary:\nsound leaves and\nnever comes back", PINK, 9.5)
    _label(ax, 1.3, 3.0, "meshed air\n(solved exactly)", DIM, 9.5)
    _label(ax, 1.3, 0.6, "far field (1 m, 2 m, polars)\ncomputed from the sphere's\nsurface (Kirchhoff-Helmholtz)",
           DIM, 9.5)
    _save(fig, "concept_absorbing")


def c_mls(plt):
    """MLS: the sequence, its flat spectrum and its spike autocorrelation (from SimCaste's own generator)."""
    from speakersim.measure import mls
    seq = mls.sequence(10)
    L = len(seq)
    fig = plt.figure(figsize=(7.6, 3.0))
    a1 = fig.add_axes([0.05, 0.25, 0.27, 0.58]); a2 = fig.add_axes([0.385, 0.25, 0.27, 0.58])
    a3 = fig.add_axes([0.715, 0.25, 0.27, 0.58])
    n = 48
    a1.step(np.arange(n), seq[:n], where="post", color=PINK, lw=1.6)
    a1.set_ylim(-1.5, 1.5); a1.set_yticks([-1, 1]); a1.set_xlabel("samples")
    a1.set_title("MLS: +1 / −1 noise", color=TEXT, fontsize=11)
    S = np.abs(np.fft.rfft(seq)) ** 2 / L
    a2.plot(np.arange(1, len(S)), 10 * np.log10(S[1:]), color=PINK, lw=1.6)
    a2.set_ylim(-6, 6); a2.set_xlabel("frequency bin")
    a2.set_title("Spectrum (dB): perfectly flat", color=TEXT, fontsize=11)
    R = np.fft.irfft(np.abs(np.fft.rfft(seq)) ** 2, L)
    k = np.arange(-40, 41)
    a3.plot(k, np.roll(R, 40)[:81] / L, color=PINK, lw=1.6)
    a3.set_ylim(-0.15, 1.1); a3.set_xlabel("shift (samples)")
    a3.set_title("Autocorrelation: one spike", color=TEXT, fontsize=11)
    for ax in (a1, a2, a3):
        ax.grid(True, alpha=0.4)
    _save(fig, "concept_mls")


CONCEPTS = [c_mls, c_mass_spring, c_enclosures, c_paraflex, c_wavelength, c_decibels, c_log_axis, c_fem_mesh, c_pipeline,
            c_standing_wave, c_helmholtz, c_phase, c_impedance, c_boundaries, c_polar, c_time_domain, c_q_shapes,
            c_excursion, c_spl_reading, c_crossover, c_absorbing]


def make_plans_pages():
    """Two real pages of the build-plans PDF (the para-flex top example) for the help page about it."""
    import tempfile
    from PIL import Image
    from speakersim.post.plans import write_plans
    from speakersim.project.io import ProjectDocument
    doc = ProjectDocument.open(EX / "paraflex_top" / "paraflex_top.ssim")
    with tempfile.TemporaryDirectory() as td:
        write_plans(doc, f"{td}/p.pdf", units="in", png_dir=td)
        pages = sorted(Path(td).glob("page_*.png"))
        driver_panel = next(i for i, pg in enumerate(pages) if i >= 4 and _has_hole_page(doc, i))
        for src, name in ((pages[1], "plans_assembled"), (pages[driver_panel], "plans_panel")):
            im = Image.open(src).convert("RGB")
            im.resize((W, int(im.height * W / im.width)), Image.LANCZOS).save(OUT / f"{name}.png")
            print("wrote", f"{name}.png")


def _has_hole_page(doc, page_index):
    """True if the panel drawn on page `page_index` (0-based) has a hole (panel pages start after page 4)."""
    from speakersim.post.plans import build_cutlist_for
    cl = build_cutlist_for(doc)
    has_inner = any(b.role == "internal" for b in cl.boards)
    first_panel = 4 if has_inner else 3
    g = page_index - first_panel
    return 0 <= g < len(cl.groups) and bool(cl.groups[g][1][0].holes) and cl.groups[g][1][0].role == "internal"


def make_concepts():
    plt = _plt()
    OUT.mkdir(parents=True, exist_ok=True)
    for fn in CONCEPTS:
        fn(plt)
    make_plans_pages()


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("all", "concepts"):
        make_concepts()
    if what in ("all", "graphs"):
        make_graphs(sys.argv[2:] or None)        # e.g. make_help_images.py graphs modes field
