"""One analysis graph with its toolbar, renderers and interactive tools."""
from __future__ import annotations

import csv
import logging
from dataclasses import dataclass, field

import numpy as np
import pyqtgraph as pg
import pyqtgraph.exporters  # noqa: F401
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QGuiApplication
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QMenu, QMessageBox, QScrollArea, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout,
                               QWidget)

from speakersim.post import reference
from speakersim.post.analysis import find_resonances, smooth_oct

from .. import theme
from ..theme.icons import icon
from . import plotkit as pk
REF_GRAPHS = {"spl": "spl", "z": "z"}        # graph id -> the kind of measured curve drawn on it

from .graphs import BY_ID, CATALOG, XY, Balloon, Curve, Dashboard, Field3D, Map, Modes3D, Movie3D, Polar, Surface3D, Waterfall, available, offered

log = logging.getLogger("speakersim.app.graph")


@dataclass
class GOpts:
    show_contributions: bool = True
    polar_freqs: list = field(default_factory=list)
    ref_distance: float = 1.0      # m, absolute levels (far field scaled by 1/r)
    phase_ref: str = "tof"         # phase / group delay: "tof" (time of flight removed) or "raw"


def _tool(text, tip, checkable=True, ic=None):
    b = QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setAutoRaise(True)
    if ic:
        b.setIcon(icon(ic, theme.current().text))
    return b


def _unit_of(label):
    """'Resistance R (Ω)' -> 'Ω', 'Amplitude (norm.)' -> 'norm.', 'Phase (°)' -> '°', else ''."""
    if label and "(" in label and label.rstrip().endswith(")"):
        return label[label.rindex("(") + 1:label.rstrip().rindex(")")].strip()
    return ""


def _with_unit(v, unit, fmt="{:.2f}"):
    """A value with its unit, always: '87.3 dB', '12.5°', '0.84 norm.'."""
    txt = fmt.format(v)
    if not unit:
        return txt
    return txt + ("" if unit in ("°", "%") else " ") + unit


def catalog_layout(catalog) -> list:
    """[(category, [ids])] in catalog order."""
    out = []
    for g in catalog:
        if not out or out[-1][0] != g.category:
            out.append((g.category, []))
        out[-1][1].append(g.id)
    return out


class _CardGrid(QWidget):
    """Metric cards in as many columns as fit (re-flows when the tile is resized)."""

    def __init__(self, cards, min_width=180, parent=None):
        super().__init__(parent)
        self.cards, self.min_width, self.cols = cards, min_width, 0
        self.grid = QGridLayout(self)
        self.grid.setSpacing(8)
        self.grid.setContentsMargins(4, 4, 4, 4)
        self._flow(max(1, len(cards)))

    def _flow(self, cols):
        cols = max(1, min(cols, 4, len(self.cards) or 1))
        if cols == self.cols:
            return
        self.cols = cols
        for c in self.cards:
            self.grid.removeWidget(c)
        for i, c in enumerate(self.cards):
            self.grid.addWidget(c, i // cols, i % cols)
        for k in range(4):
            self.grid.setColumnStretch(k, 1 if k < cols else 0)
        self.grid.setRowStretch(len(self.cards) // cols + 1, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._flow(int((self.width() - 8) / (self.min_width + 8)))
        # small tiles: name and number only, the explanation moves to the tooltip, whenever the full cards
        # would not fit in the visible height (or the columns are narrow)
        if not hasattr(self, "_full_h"):
            self._full_h = [c.sizeHint().height() for c in self.cards]
        rows = [max(self._full_h[i:i + self.cols]) for i in range(0, len(self.cards), self.cols)]
        need = sum(rows) + 8 * len(rows) + 8
        vp = self.parentWidget()
        avail = vp.height() if vp is not None else self.height()
        compact = need > avail * 1.05 or (self.width() - 8) / self.cols < 230
        if compact:                       # compact cards are short: they can also be narrower
            self._flow(int((self.width() - 8) / (130 + 8)))
        for c in self.cards:
            d = getattr(c, "detail", None)
            if d is not None and d.isHidden() != compact:
                d.setVisible(not compact)
                c.setToolTip(c.detail_text if compact else "")
                c.layout().setContentsMargins(*((12, 4, 12, 5) if compact else (12, 8, 12, 8)))


class GraphPanel(QFrame):
    focused = Signal(object)

    def __init__(self, session, graph_id="spl", parent=None, layout=None):
        """layout: [(category, [graph ids])] offered in the graph menu (default: the simulation catalog)."""
        super().__init__(parent)
        self.setObjectName("card")
        self.session = session
        self.layout_spec = layout or catalog_layout(CATALOG)
        self.graph_id = graph_id
        self._curves = []  # drawn (Curve, axis) for readouts: list of (Curve(processed), on_right)
        self._spec = None
        self._xlog = True
        self._items = {}
        self.polar_freqs = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)
        # ---- header
        hdr = QHBoxLayout()
        hdr.setSpacing(4)
        self.combo = QComboBox()
        self.combo.setMinimumWidth(150)
        self._fill_combo()
        self.combo.currentIndexChanged.connect(self._combo_changed)
        hdr.addWidget(self.combo)
        self.note = QLabel("")
        self.note.setObjectName("dim")
        self.note.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        hdr.addWidget(self.note, 1)
        self.b_ab = _tool("A|B", "Two cursors with differences")
        self.b_peaks = _tool("Peaks", "Label peaks and dips")
        self.b_band = _tool("Band", "Statistics over a band")
        self.b_target = _tool("Ref", "Reference level line")
        self.b_marker = _tool("Mark", "Double-click to drop a marker")
        self.b_marker.setChecked(True)
        self.freq_spin = QDoubleSpinBox()
        self.freq_spin.setRange(1, 40000)
        self.freq_spin.setDecimals(0)
        self.freq_spin.setSuffix(" Hz")
        self.freq_spin.setToolTip("Polar plot frequency")
        self.freq_spin.setVisible(False)
        self.freq_spin.editingFinished.connect(self._polar_freq_changed)
        for b in (self.b_ab, self.b_peaks, self.b_band, self.b_target, self.b_marker):
            b.toggled.connect(lambda *_: self.redraw())
            hdr.addWidget(b)
        hdr.addWidget(self.freq_spin)
        from ..explain import tag
        for b, k in ((self.b_ab, "tool:ab"), (self.b_peaks, "tool:peaks"), (self.b_band, "tool:band"),
                     (self.b_target, "tool:ref"), (self.b_marker, "tool:mark")):
            tag(b, k)
        self.setFocusPolicy(Qt.ClickFocus)
        self.b_menu = _tool("⋯", "Export and graph options", checkable=False)
        self.b_menu.setPopupMode(QToolButton.InstantPopup)
        self.b_menu.setMenu(self._build_menu())
        # in narrow tiles the tool buttons live in the menu instead (the header must never overlap)
        menu = self.b_menu.menu()
        menu.addSeparator()
        self._tool_actions = []
        for b, txt in ((self.b_ab, "A|B cursors"), (self.b_peaks, "Peaks"), (self.b_band, "Band statistics"),
                       (self.b_target, "Reference line"), (self.b_marker, "Markers")):
            act = menu.addAction(txt)
            act.setCheckable(True)
            act.setChecked(b.isChecked())
            act.toggled.connect(b.setChecked)
            b.toggled.connect(act.setChecked)
            act.setVisible(False)
            self._tool_actions.append(act)
        self._narrow = False
        tag(self.b_menu, "view:graph_menu")
        hdr.addWidget(self.b_menu)
        lay.addLayout(hdr)
        # ---- body
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        self.readout = QLabel("")
        self.readout.setObjectName("dim")
        self.readout.setTextFormat(Qt.RichText)
        self.readout.setWordWrap(True)
        self.readout.setMinimumHeight(18)
        f = self.readout.font(); f.setFamily("Consolas"); f.setPointSizeF(8.5); self.readout.setFont(f)
        lay.addWidget(self.readout)
        self.pw = None
        session.changed.connect(self.redraw)
        session.cursorMoved.connect(self._external_cursor)
        session.markersChanged.connect(self._draw_markers)

    # ------------------------------------------------------------------ chrome
    def set_role(self, role):
        """Offer only the graphs that mean something for this kind of speaker (graphs.offered)."""
        if role == getattr(self, "_role", ""):
            return
        self._role = role
        if self.graph_id in BY_ID and not offered(BY_ID[self.graph_id], role):
            self.graph_id = "spl"
        self._fill_combo()

    def _fill_combo(self):
        from ..eli5 import TIP
        from ..explain_kb import brief
        role = getattr(self, "_role", "")
        self.combo.blockSignals(True)
        self.combo.clear()
        for cat, ids in self.layout_spec:
            ids = [gid for gid in ids if offered(BY_ID[gid], role)]
            if not ids:
                continue
            self.combo.addItem(f"— {cat} —")
            idx = self.combo.count() - 1
            self.combo.model().item(idx).setEnabled(False)
            for gid in ids:
                g = BY_ID[gid]
                self.combo.addItem("   " + g.title, g.id)
                self.combo.setItemData(self.combo.count() - 1, TIP.get(f"graph:{g.id}") or brief(f"graph:{g.id}"),
                                       Qt.ToolTipRole)
        i = self.combo.findData(self.graph_id)
        self.combo.setCurrentIndex(max(i, 0))
        self.combo.blockSignals(False)

    def set_graph(self, gid):
        self.graph_id = gid
        i = self.combo.findData(gid)
        if i >= 0:
            self.combo.blockSignals(True)
            self.combo.setCurrentIndex(i)
            self.combo.blockSignals(False)
        self.redraw()

    def _combo_changed(self):
        gid = self.combo.currentData()
        if gid:
            self.graph_id = gid
            self.redraw()

    def _build_menu(self):
        m = QMenu(self)
        m.addAction("Export image (PNG, high resolution)…", self.export_png)
        m.addAction("Copy image to clipboard", self.copy_image)
        m.addAction("Export data (CSV)…", self.export_csv)
        m.addSeparator()
        m.addAction("Export SPL as FRD (frequency, dB, phase)…", lambda: self.export_frd("spl"))
        m.addAction("Export impedance as ZMA (frequency, Ω, phase)…", lambda: self.export_frd("z"))
        m.addSeparator()
        m.addAction("Add a measured curve (FRD or ZMA)…", self.add_reference)
        m.addAction("Digitize a datasheet graph…", self.digitize_reference)
        m.addAction("Line up measured levels with this run", self.align_references)
        m.addAction("Remove the measured curves", self.remove_references)
        m.addSeparator()
        m.addAction("Clear markers on this graph", lambda: self.session.clear_markers(self.graph_id))
        m.addAction("Reset zoom", self.reset_zoom)
        return m

    def resizeEvent(self, e):
        super().resizeEvent(e)
        tools = (self.b_ab, self.b_peaks, self.b_band, self.b_target, self.b_marker)
        need = (self.combo.minimumSizeHint().width() + self.b_menu.sizeHint().width() + 80
                + sum(b.sizeHint().width() + 4 for b in tools))
        narrow = self.width() < need
        if narrow != self._narrow:
            self._narrow = narrow
            self._sync_tools()

    def _sync_tools(self):
        gd = BY_ID.get(self.graph_id)
        xy = gd is not None and gd.kind == "xy"
        for b, act in zip((self.b_ab, self.b_peaks, self.b_band, self.b_target, self.b_marker), self._tool_actions):
            b.setVisible(xy and not self._narrow)
            act.setVisible(xy and self._narrow)

    def mousePressEvent(self, e):
        self.focused.emit(self)
        super().mousePressEvent(e)

    # ------------------------------------------------------------------ drawing
    def redraw(self):
        gd = BY_ID.get(self.graph_id)
        self.setProperty("eli5", f"graph:{self.graph_id}")
        dsets = self.session.datasets()
        self.freq_spin.setVisible(bool(gd and gd.freq_param))
        if gd and gd.freq_param and dsets and self.freq_spin.value() <= 1:
            self.freq_spin.blockSignals(True)
            self.freq_spin.setValue(round(float(np.sqrt(dsets[0].A["freqs"][0] * dsets[0].A["freqs"][-1]))))
            self.freq_spin.blockSignals(False)
        self._sync_tools()
        if not dsets or gd is None:
            err = self.session.errors.get(self.session.primary) if self.session.primary else None
            self._show_message(f"This run could not be analyzed: {err}. The Log has the details; please report it."
                               if err else "No results yet. Run a simulation to analyze it here.")
            return
        if not available(gd, dsets[0]):
            need = {"sphere": "a full-sphere far field (Simulation ▸ More options ▸ Full-sphere points)",
                    "port": "a port probe (ported wizard enclosures add one automatically)",
                    "line": "a line probe along the enclosure path", "point": "an interior point probe",
                    "modes": "the box resonances (Simulation ▸ Solvers ▸ Box resonances, then run again)",
                    "cone": "a cone driver (compression drivers have no cone model)",
                    "distortion": "a stored large-signal result: Deeper analysis ▸ Large-signal behavior… ▸ "
                                  "Distortion at one level (stepped sine) or Compression vs level"}
            if not offered(gd, getattr(self, "_role", "")):
                self._show_message(f"{gd.title} isn't shown for this kind of speaker (Design ▸ Speaker role).")
            else:
                self._show_message(f"{gd.title} needs {need.get(gd.needs, gd.needs)}.")
            return
        v = self.session.view
        o = GOpts(v.show_contributions, self.polar_freqs, v.ref_distance, v.phase_ref)
        try:
            spec = gd.build(dsets[0], o)
        except LookupError as e:
            self._show_message(f"{gd.title}: not available for this run ({e}).")
            return
        except Exception as e:  # noqa: BLE001
            log.exception("graph %s failed", gd.id)
            self._show_message(f"{gd.title} failed: {e}")
            return
        if isinstance(spec, XY) and gd.id in REF_GRAPHS:
            self._add_references(gd, spec, dsets[0])
        self._spec = spec
        self.note.setText(getattr(spec, "note", ""))
        if isinstance(spec, XY):
            self._draw_xy(gd, spec, dsets, o)
        elif isinstance(spec, Map):
            self._draw_map(gd, spec)
        elif isinstance(spec, Polar):
            self._draw_polar(gd, spec, dsets, o)
        elif isinstance(spec, Waterfall):
            self._draw_waterfall(gd, spec)
        elif isinstance(spec, Dashboard):
            self._draw_dashboard(spec, dsets)
        elif isinstance(spec, (Field3D, Balloon)):
            self._draw_3d(spec)
        elif isinstance(spec, Modes3D):
            self._draw_modes(spec)
        elif isinstance(spec, Movie3D):
            self._draw_movie(spec)
        elif isinstance(spec, Surface3D):
            self._draw_surface(gd, spec)

    def _show_message(self, text):
        w = QLabel(text)
        w.setAlignment(Qt.AlignCenter)
        w.setObjectName("dim")
        w.setWordWrap(True)
        self._set_body(w)
        self.note.setText("")
        self.readout.setText("")

    def _set_body(self, w):
        while self.stack.count():
            old = self.stack.widget(0)
            self.stack.removeWidget(old)
            if hasattr(old, "plotter"):  # release the VTK render window (remembering its camera first)
                old.save_camera() if hasattr(old, "save_camera") else None
                old.timer.stop() if hasattr(old, "timer") else None
                old.plotter.close()
            old.deleteLater()
        self.stack.addWidget(w)
        self.pw = w if isinstance(w, pg.PlotWidget) else None

    # ------------------------------------------------------------------ XY
    def _process(self, c: Curve, primary_main: Curve | None, ds_primary):
        y = np.asarray(c.y, float)
        v = self.session.view
        if c.db and v.smoothing_oct and len(c.x) > 3:
            y = smooth_oct(np.asarray(c.x), y, v.smoothing_oct)
        elif v.smoothing_oct and len(c.x) > 3 and getattr(self, "_smooth_lin", False) and \
                (self._yu_r if c.right else self._yu) != "°":   # ohms, mm, m/s, ms...: plain average (not phase)
            y = _smooth_lin(np.asarray(c.x, float), y, v.smoothing_oct)
        if c.db and v.normalize == "at_freq":
            y = y - np.interp(np.log(v.normalize_freq), np.log(c.x), y)
        elif c.db and v.normalize == "on_axis" and ds_primary is not None:
            ref = ds_primary.A["frequency"]["spl"]
            if v.smoothing_oct:
                ref = smooth_oct(ds_primary.A["freqs"], ref, v.smoothing_oct)
            y = y - np.interp(np.log(c.x), np.log(ds_primary.A["freqs"]), ref)
        return y

    def _draw_xy(self, gd, spec: XY, dsets, o):
        t = theme.current()
        self._xlog = spec.xlog
        self._yu = spec.yunit or _unit_of(spec.ylabel)
        self._yu_r = _unit_of(spec.ylabel_right) if spec.ylabel_right else ""
        self._xu = "Hz" if spec.xlog else _unit_of(spec.xlabel)
        if spec.xlog:
            pw = pk.freq_plot(None, spec.ylabel, spec.yunit)
        else:
            pw = pg.PlotWidget(background=t.plot_bg)
            pk.style_plot(pw.getPlotItem(), None, spec.xlabel, spec.ylabel, spec.yunit)
            pk.add_legend(pw.getPlotItem())
            pw.getPlotItem().getViewBox().setMouseMode(pg.ViewBox.RectMode)
        pi = pw.getPlotItem()
        self._set_body(pw)
        vb2 = None
        if spec.ylabel_right:
            vb2 = pg.ViewBox()
            pi.showAxis("right")
            pi.scene().addItem(vb2)
            pi.getAxis("right").linkToView(vb2)
            pi.getAxis("right").setLabel(spec.ylabel_right, color=t.text_dim)
            vb2.setXLink(pi)

            def upd():
                vb2.setGeometry(pi.vb.sceneBoundingRect())
                vb2.linkedViewChanged(pi.vb, vb2.XAxis)
            pi.vb.sigResized.connect(upd)
            upd()
            if spec.yrange_right:
                vb2.setYRange(*spec.yrange_right, padding=0.02)
        X = (lambda x: np.log10(x)) if spec.xlog else (lambda x: x)  # noqa: E731
        self._smooth_lin = spec.xlog and spec.xlabel.startswith("Frequency")
        self._curves = []
        self._tokens = None
        hidden = self.session.hidden
        hidden_curves = []   # still used for the axis ranges when every curve of the graph is hidden
        try:   # a click on a legend entry hides/shows that trace on every graph (and in the readouts)
            pi.legend.sigSampleClicked.connect(self._legend_clicked)
        except Exception:  # noqa: BLE001
            pass
        primary = dsets[0]
        prim_main = None
        diff = self.session.view.difference and len(dsets) > 1
        for ds in dsets:
            cs = spec.curves if ds.primary else [c for c in gd.build(ds, o).curves if c.main]
            for j, c in enumerate(cs):
                y = self._process(c, prim_main, primary)
                if ds.primary:
                    if c.main and prim_main is None:
                        prim_main = Curve(c.name, np.asarray(c.x), y, db=c.db)
                    color, style, width, name = c.color, c.style, c.width, c.name
                else:
                    # compared runs differ in pattern as well as shade (the brand palette's greys and pinks are
                    # close: three dashed overlays looked alike)
                    color, width = ds.index, max(1.6, c.width - 0.4)
                    style = ("dash", "dot", "dashdot")[(ds.index - 1) % 3]
                    name = f"{c.name} · {ds.label}"
                    if diff and c.db and prim_main is not None:
                        y = y - np.interp(np.log(c.x), np.log(prim_main.x), prim_main.y)
                        name = f"Δ {c.name} · {ds.label} − primary"
                col = color if isinstance(color, str) else pk.series_color(color)
                p = pk.pen(color=col, width=width, style=style)
                key = self._trace_key(c.name, ds)
                if c.right and vb2 is not None:
                    item = pg.PlotDataItem(X(np.asarray(c.x)), y, pen=p, name=name)
                    vb2.addItem(item)
                    pi.legend.addItem(item, name)
                else:
                    kw = {}
                    if c.fill and ds.primary and not diff:
                        qc = QColor(col); qc.setAlpha(16)
                        kw = dict(fillLevel=float(np.nanmin(y)) - 40, brush=pg.mkBrush(qc))
                    item = pi.plot(np.asarray(c.x), y, pen=p, name=name, **kw)
                item._trace_key = key
                # a graph starts with its first curve (Total, or its one main curve) and compared runs; the
                # rest are listed in the legend, off until the user turns them on (then on every graph)
                off = key in hidden if (j == 0 or not ds.primary) else key not in self.session.shown
                if off:   # stays in the legend, greyed out
                    item.setVisible(False)
                    hidden_curves.append((Curve(name, np.asarray(c.x), y, col, db=c.db, main=c.main), c.right))
                    continue        # ...and out of the readouts and tools
                self._curves.append((Curve(name, np.asarray(c.x), y, col, db=c.db, main=c.main), c.right))
        ranging = self._curves or hidden_curves   # axes keep their range when every curve is hidden
        _keep, self._curves = self._curves, ranging
        # decorations
        showing = {c.name for c, _r in _keep}
        for h in spec.hlines:
            yv, lab, col = h[:3]
            if len(h) > 3 and h[3] and h[3] not in showing:
                continue          # belongs to a curve that is off
            pk.add_xmax_line(pi, yv, lab, col or t.text_dim)
        xunit = spec.xlabel[spec.xlabel.find("(") + 1:spec.xlabel.rfind(")")] if "(" in spec.xlabel else ""
        xs = [X(np.asarray(c.x, float)[np.isfinite(c.x)]) for c, _r in self._curves if len(c.x)]
        xs = [x for x in xs if len(x)]
        xmid = 0.5 * (min(float(x.min()) for x in xs) + max(float(x.max()) for x in xs)) if xs else None
        for k, (xv, lab, col) in enumerate(spec.vlines):
            val = pk.fmt_hz(xv) if xunit == "Hz" else f"{xv:.3g} {xunit}".strip()
            # labels in the right half sit to the left of their line, so they never run off the plot
            anc = [(1, 0.5), (1, 0.5)] if xmid is not None and X(xv) > xmid else [(0, 0.5), (0, 0.5)]
            ln = pg.InfiniteLine(pos=X(xv), angle=90, pen=pg.mkPen(col or t.text_dim, width=1, style=Qt.DotLine),
                                 label=f"{lab} {val}",
                                 labelOpts={"color": t.text, "position": 0.92 - 0.09 * k, "anchors": anc,
                                            "fill": pg.mkBrush(0, 0, 0, 55)})   # see-through: curves show
            pi.addItem(ln)
        for (x0, x1, lab, col) in spec.shade:
            qc = QColor(col or t.text_dim); qc.setAlpha(10)
            reg = pg.LinearRegionItem(values=(X(x0), X(x1)), movable=False, brush=pg.mkBrush(qc),
                                      pen=pg.mkPen(None))
            reg.setZValue(-20)
            pi.addItem(reg)
        if spec.yrange:
            pi.setYRange(*spec.yrange, padding=0.02)
        elif self.session.view.db_range and any(c.db for c, _ in self._curves):
            ymax = max(np.nanmax(c.y) for c, _ in self._curves)
            pi.setYRange(ymax - self.session.view.db_range, ymax + 3, padding=0)
        elif any(c.db for c, _ in self._curves):
            # Auto: fit the curves, but never more than 60 dB below the top; a filtered or fading line that dives
            # far down runs off the bottom instead of squashing the useful part into the top few pixels
            ys = [np.asarray(c.y, float) for c, right in self._curves if c.db and not right]
            ys = [y[np.isfinite(y)] for y in ys if np.isfinite(y).any()]
            if ys:
                ymax = max(float(y.max()) for y in ys)
                ymin = max(min(float(y.min()) for y in ys), ymax - 60.0)
                pi.setYRange(ymin - 2, ymax + 3, padding=0)
        if spec.equal_aspect:
            pi.getViewBox().setAspectLocked(True)
        self._install_tools(pi, X, prim_main)
        self._curves = _keep   # readouts and tools see only the visible curves
        if not _keep and ranging:   # every curve hidden: pyqtgraph's auto-range ignores hidden items
            xs = [np.asarray(c.x, float) for c, _ in ranging if len(c.x)]
            if xs:
                pi.setXRange(X(float(min(x.min() for x in xs))), X(float(max(x.max() for x in xs))), padding=0.02)
            ys = [np.asarray(c.y, float).ravel() for c, right in ranging if not right]
            ys = np.concatenate(ys) if ys else np.zeros(0)
            ys = ys[np.isfinite(ys)]
            if ys.size and not spec.yrange:
                pi.setYRange(float(ys.min()), float(ys.max()), padding=0.08)

    # ------------------------------------------------------------------ tools
    def _install_tools(self, pi, X, prim_main):
        t = theme.current()
        self._items = {}
        self._pi = pi
        self._X = X
        self._prim_main = prim_main
        # live crosshair (linked across graphs)
        cross = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen(QColor(255, 255, 255, 90), width=1))
        pi.addItem(cross, ignoreBounds=True)
        self._items["cross"] = cross
        self._proxy = pg.SignalProxy(pi.scene().sigMouseMoved, rateLimit=60, slot=self._mouse_moved)
        pi.scene().sigMouseClicked.connect(self._clicked)
        xs = [c.x for c, _ in self._curves if len(c.x)]
        if not xs:
            return
        lo, hi = float(min(x.min() for x in xs)), float(max(x.max() for x in xs))
        geo = lambda a: float(np.exp(np.log(lo) + a * (np.log(hi) - np.log(lo)))) if self._xlog else lo + a * (hi - lo)  # noqa: E731
        if self.b_ab.isChecked():
            for key, a, col in (("A", 0.3, t.accent), ("B", 0.7, "#f4f4f5")):
                ln = pg.InfiniteLine(pos=X(geo(a)), angle=90, movable=True, pen=pg.mkPen(col, width=1.6),
                                     label=key, labelOpts={"color": col, "position": 0.97,
                                                           "fill": pg.mkBrush(0, 0, 0, 160)})
                ln.sigPositionChanged.connect(self._update_readout)
                pi.addItem(ln)
                self._items[key] = ln
        if self.b_band.isChecked():
            reg = pg.LinearRegionItem(values=(X(geo(0.55)), X(geo(0.8))), movable=True,
                                      brush=pg.mkBrush(QColor(t.accent).red(), QColor(t.accent).green(), QColor(t.accent).blue(), 30),
                                      pen=pg.mkPen(t.accent, width=1))
            reg.sigRegionChanged.connect(self._update_readout)
            pi.addItem(reg)
            self._items["band"] = reg
        if self.b_target.isChecked() and prim_main is not None:
            yv = float(np.nanmedian(prim_main.y))
            ln = pg.InfiniteLine(pos=yv, angle=0, movable=True, pen=pg.mkPen(t.warn, width=1.4, style=Qt.DashLine),
                                 label="ref {value:.1f}", labelOpts={"color": t.warn, "position": 0.04,
                                                                    "fill": pg.mkBrush(0, 0, 0, 160)})
            ln.sigPositionChanged.connect(self._update_readout)
            pi.addItem(ln)
            self._items["target"] = ln
        if self.b_peaks.isChecked() and prim_main is not None and self._xlog and np.all(prim_main.x > 0):
            try:  # peak finding works on frequency axes only
                self._draw_peaks(pi, X, prim_main)
            except Exception as e:  # noqa: BLE001 - never let an annotation break the graph
                log.warning("peak finder skipped: %s", e)
        self._draw_markers()
        self._update_readout()

    def _draw_peaks(self, pi, X, c: Curve):
        t = theme.current()
        lin = 10 ** (c.y / 20) if c.db else np.maximum(np.abs(c.y), 1e-12)
        for kind, sym, col in (("max", "t1", t.accent), ("min", "t", "#9ad1ff")):
            for r in find_resonances(c.x, lin, kind, prominence=0.08 if c.db else 0.15)[:8]:
                yv = float(np.interp(np.log(r["f"]), np.log(c.x), c.y))
                pi.addItem(pg.ScatterPlotItem([X(r["f"])], [yv], symbol=sym, size=11,
                                              brush=pg.mkBrush(col), pen=pg.mkPen(None)))
                q = f" · Q {r['Q']:.1f}" if r["Q"] else ""
                ti = pg.TextItem(html=f'<span style="color:{col};font-size:8pt">{pk.fmt_hz(r["f"])}<br>'
                                      f'{self._fy(yv, c.right, "{:.1f}")}{q}</span>',
                                 anchor=(0.5, 1.15 if kind == "max" else -0.15))
                ti.setPos(X(r["f"]), yv)
                pi.addItem(ti)

    def _draw_markers(self):
        if self.pw is None or "cross" not in self._items:
            return
        pi = self._pi
        for it in self._items.pop("markers", []):
            pi.removeItem(it)
        items = []
        for m in self.session.markers:
            if m["graph"] != self.graph_id:
                continue
            sc = pg.ScatterPlotItem([self._X(m["x"])], [m["y"]], symbol="o", size=9,
                                    brush=pg.mkBrush("#ffffff"), pen=pg.mkPen(theme.BRAND_RED, width=2))
            ti = pg.TextItem(html=f'<div style="background:rgba(0,0,0,0.7);color:#fff;font-size:8pt;padding:2px">'
                                  f'<b>{m["label"]}</b> {self._fx(m["x"])}'
                                  f' · {self._fy(m["y"])}</div>', anchor=(0, 1.1))
            ti.setPos(self._X(m["x"]), m["y"])
            pi.addItem(sc); pi.addItem(ti)
            items += [sc, ti]
        self._items["markers"] = items

    def _x_from_view(self, xv):
        return 10 ** xv if self._xlog else xv

    def _mouse_moved(self, evt):
        if self.pw is None or "cross" not in self._items:
            return
        pos = evt[0]
        vb = self._pi.getViewBox()
        if not vb.sceneBoundingRect().contains(pos):
            return
        xv = vb.mapSceneToView(pos).x()
        self._items["cross"].setPos(xv)
        self._hover_x = self._x_from_view(xv)
        if self._xlog:
            self.session.cursorMoved.emit(self._hover_x)
        self._update_readout()

    def _external_cursor(self, f):
        if self.pw is None or "cross" not in self._items or not self._xlog:
            return
        if getattr(self, "_hover_x", None) == f:
            return
        self._items["cross"].setPos(np.log10(f))
        self._hover_x = f
        self._update_readout()

    def _clicked(self, ev):
        if not ev.double() or not self.b_marker.isChecked() or self.pw is None:
            return
        vb = self._pi.getViewBox()
        p = vb.mapSceneToView(ev.scenePos())
        x = self._x_from_view(p.x())
        best = None
        for c, right in self._curves:
            if right or not len(c.x):
                continue
            yv = self._interp(c, x)
            d = abs(yv - p.y())
            if best is None or d < best[0]:
                best = (d, c, yv)
        if best:
            self.session.add_marker(self.graph_id, x, best[2], best[1].name, getattr(self, "_yu", ""),
                                    "Hz" if self._xlog else getattr(self, "_xu", ""))

    def _interp(self, c, x):
        if self._xlog:
            return float(np.interp(np.log(x), np.log(c.x), c.y))
        order = np.argsort(c.x)
        return float(np.interp(x, c.x[order], c.y[order]))

    def _fx(self, x):
        """x value with its unit (Hz with k for kHz on frequency axes)."""
        return pk.fmt_hz(x) if self._xlog else _with_unit(x, getattr(self, "_xu", ""), "{:.4g}")

    def _fy(self, v, right=False, fmt="{:.2f}"):
        return _with_unit(v, getattr(self, "_yu_r" if right else "_yu", ""), fmt)

    # ------------------------------------------------------------------ hiding traces on all graphs
    def _trace_key(self, name, ds):
        """What a legend click hides everywhere: a compared run as a whole; else the source the curve belongs to
        (a driver or a port/line probe, which appears in SPL, impedance, excursion... under different curve
        names); else the curve's own name (e.g. 'Total')."""
        if not ds.primary:
            return f"run:{ds.label}"
        if self._tokens is None:
            toks = []
            doc = self.session.doc
            if doc is not None:
                toks += [d.label for d in doc.project.drivers]
                try:
                    from speakersim.project.pipeline import probes_for
                    toks += [pr.name for pr in probes_for(doc.project)]
                except Exception:  # noqa: BLE001
                    pass
            self._tokens = sorted({t for t in toks if t}, key=len, reverse=True)
        for tok in self._tokens:
            if tok in name:
                return f"src:{tok}"
        return f"curve:{name}"

    def _legend_clicked(self, item):
        key = getattr(item, "_trace_key", None)
        if key:   # pyqtgraph already toggled the item: apply the new state to every graph
            self.session.set_hidden(key, not item.isVisible())

    def _update_readout(self, *_):
        t = theme.current()
        parts = []
        fx = getattr(self, "_hover_x", None)
        if fx and self._curves:
            vals = " · ".join(f'<span style="color:{c.color}">{self._fy(self._interp(c, fx), r)}</span>'
                              for c, r in self._curves[:6])
            parts.append(f'<b>{self._fx(fx)}</b>  {vals}')
        if "A" in self._items and self._curves:
            fa, fb = self._x_from_view(self._items["A"].value()), self._x_from_view(self._items["B"].value())
            main = [c for c, r in self._curves if c.main and not r][:3] or [self._curves[0][0]]
            seg = []
            for c in main:
                ya, yb = self._interp(c, fa), self._interp(c, fb)
                seg.append(f'<span style="color:{c.color}">{self._fy(ya)} → {self._fy(yb)} '
                           f'(Δ {self._fy(yb - ya, fmt="{:+.2f}")})</span>')
            octs = f", {np.log2(fb / fa):+.2f} oct" if self._xlog and fa > 0 else ""
            dx = _with_unit(fb - fa, getattr(self, "_xu", ""), "{:+.3g}")
            parts.append(f'<span style="color:{t.accent}">A</span> {self._fx(fa)} '
                         f'· B {self._fx(fb)} (Δ {dx}{octs})  ' + "  ".join(seg))
        if "band" in self._items and self._prim_main is not None:
            a, b = (self._x_from_view(v) for v in self._items["band"].getRegion())
            c = self._prim_main
            m = (c.x >= min(a, b)) & (c.x <= max(a, b))
            if m.sum() >= 2:
                y = c.y[m]
                slope = np.polyfit(np.log2(c.x[m]), y, 1)[0] if self._xlog else np.polyfit(c.x[m], y, 1)[0]
                yu = getattr(self, "_yu", "")
                per = "oct" if self._xlog else (getattr(self, "_xu", "") or "unit")
                slope_u = f"{yu}/{per}" if yu else f"per {per}"
                parts.append(f'<b>Band</b> {self._fx(min(a, b))}–{self._fx(max(a, b))}: mean {self._fy(y.mean())}, '
                             f'min {self._fy(y.min())}, max {self._fy(y.max())}, ripple ±{self._fy(np.ptp(y) / 2)}, '
                             f'slope {slope:+.2f} {slope_u}, σ {self._fy(y.std())}')
        if "target" in self._items and self._prim_main is not None:
            yv = self._items["target"].value()
            c = self._prim_main
            above = c.x[c.y >= yv]
            if len(above):
                parts.append(f'<b>Ref {self._fy(yv)}</b>: main curve ≥ ref from {self._fx(above.min())} '
                             f'to {self._fx(above.max())}')
        self.readout.setText("<br>".join(parts))

    # ------------------------------------------------------------------ maps
    def _draw_map(self, gd, spec: Map):
        t = theme.current()
        X = np.log10(spec.x) if spec.xlog else np.asarray(spec.x, float)
        Y = np.asarray(spec.y, float)
        axis = pk.LogFreqAxis(orientation="bottom") if spec.xlog else pk.LinFreqAxis(orientation="bottom")
        pw = pg.PlotWidget(background=t.plot_bg, axisItems={"bottom": axis})
        pi = pw.getPlotItem()
        pk.style_plot(pi, None, "Frequency (Hz)", spec.ylabel)
        self._set_body(pw)
        img = pg.ImageItem(np.clip(spec.z, *spec.levels))
        dx = (X[-1] - X[0]) / max(len(X) - 1, 1)
        dy = (Y[-1] - Y[0]) / max(len(Y) - 1, 1)
        img.setRect(QRectF(X[0] - dx / 2, Y[0] - dy / 2, X[-1] - X[0] + dx, Y[-1] - Y[0] + dy))
        cmap = pk.colormap(spec.cmap)
        img.setLookupTable(cmap.getLookupTable(nPts=256))
        img.setLevels(spec.levels)
        pi.addItem(img)
        bar = pg.ColorBarItem(values=spec.levels, colorMap=cmap, label=spec.zlabel, interactive=True, width=14)
        bar.setImageItem(img, insert_in=pi)
        # contour lines: isocurve works in array-index space (axis 0 -> x); map sample centres to data coords
        from PySide6.QtGui import QTransform
        tr = QTransform()
        tr.translate(X[0], Y[0])
        tr.scale(dx, dy)
        for lv in spec.contours:
            iso = pg.IsocurveItem(data=np.asarray(spec.z, float).T, level=lv,
                                  pen=pg.mkPen(QColor(255, 255, 255, 120), width=1))
            iso.setTransform(tr)
            pi.addItem(iso)
        pi.setXRange(X[0], X[-1], padding=0)
        pi.setYRange(Y[0], Y[-1], padding=0)
        self._xlog = spec.xlog
        self._map = (X, Y, spec.z)
        cross_v = pg.InfiniteLine(angle=90, pen=pg.mkPen(QColor(255, 255, 255, 80)))
        cross_h = pg.InfiniteLine(angle=0, pen=pg.mkPen(QColor(255, 255, 255, 80)))
        pi.addItem(cross_v, ignoreBounds=True); pi.addItem(cross_h, ignoreBounds=True)

        def moved(evt):
            pos = evt[0]
            if not pi.vb.sceneBoundingRect().contains(pos):
                return
            p = pi.vb.mapSceneToView(pos)
            cross_v.setPos(p.x()); cross_h.setPos(p.y())
            i = int(np.clip(np.round((p.x() - X[0]) / dx), 0, len(X) - 1))
            j = int(np.clip(np.round((p.y() - Y[0]) / dy), 0, len(Y) - 1))
            fval = 10 ** X[i] if spec.xlog else X[i]
            xs = pk.fmt_hz(fval) if spec.xlog else _with_unit(fval, _unit_of(getattr(spec, "xlabel", "")), "{:.4g}")
            ys = _with_unit(Y[j], _unit_of(spec.ylabel), "{:.1f}")
            zu = _unit_of(spec.zlabel) or spec.zlabel
            self.readout.setText(f"<b>{xs}</b> · {spec.ylabel.split(' (')[0]} {ys} · "
                                 f"<span style='color:{t.accent}'>{_with_unit(spec.z[j, i], zu)}</span>")
        self._proxy = pg.SignalProxy(pi.scene().sigMouseMoved, rateLimit=60, slot=moved)
        self._items = {}
        self._curves = []

    # ------------------------------------------------------------------ polar
    def _draw_polar(self, gd, spec: Polar, dsets, o):
        t = theme.current()
        pw = pg.PlotWidget(background=t.plot_bg)
        pi = pw.getPlotItem()
        pi.hideAxis("left"); pi.hideAxis("bottom")
        pi.setAspectLocked(True)
        self._set_body(pw)
        R = spec.rng
        grid = pg.mkPen(t.plot_grid, width=1)
        th = np.linspace(0, 2 * np.pi, 361)
        for db in range(0, -int(R) - 1, -10):
            r = R + db
            pi.plot(r * np.sin(th), r * np.cos(th), pen=grid)
            lab = pg.TextItem(f"{db} dB", color=t.text_dim, anchor=(0, 1))
            lab.setFont(QFont(theme.SANS, 7)); lab.setPos(1, r)
            pi.addItem(lab)
        for a in range(0, 360, 30):
            ar = np.radians(a)
            pi.plot([0, R * np.sin(ar)], [0, R * np.cos(ar)], pen=grid)
            lab = pg.TextItem(f"{a if a <= 180 else a - 360}°", color=t.text_dim, anchor=(0.5, 0.5))
            lab.setFont(QFont(theme.SANS, 7)); lab.setPos(1.1 * R * np.sin(ar), 1.1 * R * np.cos(ar))
            pi.addItem(lab)
        pk.add_legend(pi)
        for ds in dsets:
            cs = spec.curves if ds.primary else gd.build(ds, o).curves
            for c in cs:
                a = np.radians(np.r_[c.x, c.x[:1]])
                r = np.clip(R + np.r_[c.y, c.y[:1]], 0, None)
                order = np.argsort(np.r_[c.x, c.x[:1] + 360])
                col = pk.series_color(c.color if ds.primary else ds.index)
                pi.plot(r[order] * np.sin(a[order]), r[order] * np.cos(a[order]),
                        pen=pk.pen(color=col, width=c.width, style=None if ds.primary else "dash"),
                        name=c.name if ds.primary else f"{c.name} · {ds.label}")
        pi.setRange(xRange=(-1.2 * R, 1.2 * R), yRange=(-1.2 * R, 1.2 * R), padding=0)
        self.readout.setText("0° is on-axis (top). Set frequencies in the field above (Enter to add, empty resets).")
        self._items = {}
        self._curves = []

    def _polar_freq_changed(self):
        v = self.freq_spin.value()
        if v not in self.polar_freqs:
            self.polar_freqs = (self.polar_freqs + [v])[-6:]
        self.redraw()

    # ------------------------------------------------------------------ waterfall
    def _draw_waterfall(self, gd, spec: Waterfall):
        t = theme.current()
        pw = pg.PlotWidget(background=t.plot_bg, axisItems={"bottom": pk.LogFreqAxis(orientation="bottom")})
        pi = pw.getPlotItem()
        pk.style_plot(pi, None, "Frequency (Hz)", "Level", "dB")
        self._set_body(pw)
        X = np.log10(spec.f)
        n = len(spec.t_ms)
        span = X[-1] - X[0]
        # oblique projection: time recedes up and to the right; back slices are drawn first and
        # each front slice's fill hides what lies behind it (painter's algorithm)
        dx, dy = span * 0.40 / n, 55.0 / n
        cmap = pk.colormap("brand")
        bg = QColor(t.plot_bg)
        for k in range(n - 1, -1, -1):  # back to front (painter's algorithm)
            z = np.maximum(spec.z[k], spec.floor)
            off_x, off_y = k * dx, k * dy
            col = cmap.map(1 - 0.75 * k / n, mode="qcolor")
            # fill (occluder) and ridge line drawn separately: the line is hidden where the
            # slice sits on the floor, so only real decay ridges are visible
            pi.plot(X + off_x, z + off_y, pen=None, fillLevel=spec.floor + off_y,
                    brush=pg.mkBrush(bg.lighter(100 + int(40 * (1 - k / n)))))
            zl = np.where(z > spec.floor + 0.05, z + off_y, np.nan)
            pi.plot(X + off_x, zl, pen=pg.mkPen(col, width=1.2 if k else 2.2), connect="finite")
            if k % max(1, n // 6) == 0:
                lab = pg.TextItem(f"{spec.t_ms[k]:.1f} ms", color=t.text_dim, anchor=(0, 0.5))
                lab.setFont(QFont(theme.SANS, 7))
                lab.setPos(X[-1] + off_x, spec.floor + off_y)
                pi.addItem(lab)
        top = max(float(np.max(np.maximum(spec.z[k], spec.floor) + k * dy)) for k in range(n))
        pi.setYRange(spec.floor, top + 4, padding=0.02)
        pi.setXRange(X[0], X[-1] + n * dx, padding=0.02)
        pi.getAxis("left").setLabel("Level (dB, front slice)", color=t.text_dim)
        self.note.setText("Cumulative spectral decay: front slice = full response, later slices = stored energy")
        self.readout.setText(f"{n} slices over {spec.t_ms[-1]:.1f} ms · floor {spec.floor:.0f} dB")
        self._items = {}
        self._curves = []

    # ------------------------------------------------------------------ dashboard
    def _draw_dashboard(self, spec: Dashboard, dsets):
        t = theme.current()
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        cards = []
        for title, value, unit, detail in spec.cards:
            card = QFrame(); card.setObjectName("metric")
            card.setStyleSheet(f"QFrame#metric {{ background: {t.raised}; border: none; border-left: 3px solid "
                               f"{t.accent}; border-radius: 4px; }}")
            v = QVBoxLayout(card); v.setContentsMargins(12, 8, 12, 8); v.setSpacing(1)
            a = QLabel(title.upper()); a.setObjectName("eyebrow"); a.setWordWrap(True)
            b = QLabel(f'<span style="font-family:{theme.SERIF};font-size:14pt;color:{t.text}">{value}</span>'
                       f'<span style="color:{t.text_dim};font-size:9pt"> {unit}</span>')
            b.setTextFormat(Qt.RichText)
            c = QLabel(detail); c.setObjectName("dim"); c.setWordWrap(True)
            v.addWidget(a); v.addWidget(b); v.addWidget(c)
            card.detail, card.detail_text = c, detail
            from ..explain import tag
            from ..explain_kb import topic_for_label
            tag(card, topic_for_label(title)); card.setFocusPolicy(Qt.ClickFocus)
            cards.append(card)
        host = _CardGrid(cards, min_width=160)
        sc.setWidget(host)
        self._set_body(sc)
        ds = dsets[0]
        self.note.setText(f"{ds.label}")
        self.readout.setText("")
        self._items = {}
        self._curves = []

    # ------------------------------------------------------------------ 3D
    def _draw_3d(self, spec):
        from .field_view import BalloonView, FieldView
        cls = FieldView if isinstance(spec, Field3D) else BalloonView
        cur = self.stack.currentWidget()
        if not isinstance(cur, cls):
            cur = cls(self.session)
            self._set_body(cur)
        self.readout.setText("")
        self._items, self._curves = {}, []
        cur.refresh()

    def _draw_movie(self, spec):
        from .field_view import MovieView
        cur = self.stack.currentWidget()
        if not isinstance(cur, MovieView):
            cur = MovieView(self.session)
            self._set_body(cur)
        self.readout.setText("")
        self._items, self._curves = {}, []
        cur.refresh()

    def _draw_modes(self, spec):
        from .field_view import ModeView
        cur = self.stack.currentWidget()
        if not isinstance(cur, ModeView):
            cur = ModeView(self.session)
            self._set_body(cur)
        self.readout.setText("")
        self._items, self._curves = {}, []
        cur.refresh()

    def _draw_surface(self, gd, spec):
        from .field_view import SurfaceView
        cur = self.stack.currentWidget()
        if not isinstance(cur, SurfaceView):
            cur = SurfaceView(self.session)
            self._set_body(cur)
        self.readout.setText("Drag to orbit, scroll to zoom, right-drag to pan. Range and Height adjust the "
                             "landscape; Reset view returns to the start.")
        self._items, self._curves = {}, []
        cur.set_spec(spec, gd.id)

    # ------------------------------------------------------------------ export
    def reset_zoom(self):
        if self.pw is not None:
            self.pw.getPlotItem().enableAutoRange()

    def _grab_target(self):
        return self.stack.currentWidget()

    def export_png(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export image", f"{self.graph_id}.png", "PNG image (*.png)")
        if not path:
            return
        if self.pw is not None:
            ex = pg.exporters.ImageExporter(self.pw.getPlotItem())
            ex.parameters()["width"] = 2400
            ex.export(path)
        else:
            self._grab_target().grab().save(path)

    def copy_image(self):
        w = self._grab_target()
        if w is not None:
            QGuiApplication.clipboard().setPixmap(w.grab())

    def export_csv(self):
        if not self._curves:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export data", f"{self.graph_id}.csv", "CSV (*.csv)")
        if not path:
            return
        x0 = self._curves[0][0].x
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["x"] + [c.name for c, _ in self._curves])
            for i, x in enumerate(x0):
                w.writerow([f"{x:.6g}"] + [f"{self._interp(c, x):.6g}" for c, _ in self._curves])

    # ------------------------------------------------------------------ measured curves
    def _add_references(self, gd, spec, ds):
        """The project's measured curves of this graph's kind, drawn over the simulation (within its range)."""
        doc = self.session.doc
        refs = [r for r in (doc.project.references if doc else []) if r["kind"] == REF_GRAPHS[gd.id]]
        if not refs:
            return
        t = theme.current()
        f_sim = ds.A["freqs"]
        lo, hi = float(f_sim[0]) / 1.05, float(f_sim[-1]) * 1.05
        for k, r in enumerate(refs):
            f, y = reference.curve(r)
            sel = (f >= lo) & (f <= hi)
            if sel.sum() < 2:
                continue
            col = t.text if k == 0 else 5 + k
            name = f"Measured: {r['name']}"
            if r["kind"] == "spl" and abs(r.get("offset_db") or 0.0) >= 0.05:
                name += f" ({r['offset_db']:+.1f} dB)"
            spec.curves.append(Curve(name, f[sel], y[sel], col, 1.8, "dashdot", db=r["kind"] == "spl", main=False))
            if r["kind"] == "z" and r.get("phase") and spec.ylabel_right:
                ph = np.asarray(r["phase"], float)[sel]
                spec.curves.append(Curve(f"Measured phase: {r['name']}", f[sel], ph, col, 1.2, "dot", main=False,
                                         right=True))

    def add_reference(self):
        doc = self.session.doc
        if not doc:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Add a measured curve", "",
                                              "Measurements (*.frd *.zma *.txt *.csv);;All files (*)")
        if not path:
            return
        try:
            rec = reference.load(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Add a measured curve", f"Couldn't read {path}: {e}")
            return
        doc.project.references.append(rec)
        self.session.references_edited()
        if rec["kind"] == "spl":
            self.align_references(quiet=True)

    def digitize_reference(self):
        """A measured curve from a picture of a datasheet graph."""
        doc = self.session.doc
        if not doc:
            return
        from .digitize_dialog import DigitizeDialog
        dlg = DigitizeDialog(self, REF_GRAPHS.get(self.graph_id, "spl"))
        if not dlg.exec():
            return
        doc.project.references.append(dlg.record)
        self.session.references_edited()
        if dlg.record["kind"] == "spl":
            self.align_references(quiet=True)

    def align_references(self, quiet: bool = False):
        """Offsets that put every measured SPL curve at the simulation's level over its reference band."""
        doc = self.session.doc
        dsets = self.session.datasets()
        refs = [r for r in (doc.project.references if doc else []) if r["kind"] == "spl"]
        if not refs or not dsets:
            if not quiet:
                QMessageBox.information(self, "Line up measured levels",
                                        "Add a measured SPL curve (FRD) and run a simulation first.")
            return
        A = dsets[0].A
        for r in refs:
            try:
                r["offset_db"] = round(reference.level_offset(r, A["freqs"], A["frequency"]["spl"],
                                                              A["metrics"]["ref_band"]), 2)
            except ValueError as e:
                if not quiet:
                    QMessageBox.warning(self, "Line up measured levels", f"{r['name']}: {e}")
        self.session.references_edited()

    def remove_references(self):
        doc = self.session.doc
        if doc and doc.project.references:
            doc.project.references.clear()
            self.session.references_edited()

    def export_frd(self, what):
        ds = self.session.primary_data()
        if ds is None:
            return
        f = ds.A["freqs"]
        if what == "spl":
            path, _ = QFileDialog.getSaveFileName(self, "Export FRD", "response.frd", "FRD (*.frd *.txt)")
            data = np.c_[f, ds.A["frequency"]["spl"], ds.A["frequency"]["phase_deg"]]
        else:
            lab, d = next(iter(ds.A["drivers"].items()))
            path, _ = QFileDialog.getSaveFileName(self, "Export ZMA", f"{lab}.zma", "ZMA (*.zma *.txt)")
            data = np.c_[f, d["Z_mag"], d["Z_phase_deg"]]
        if path:
            np.savetxt(path, data, fmt="%.6g", header=f"SimCaste export: {ds.label}", comments="* ")


def _smooth_lin(f, y, frac):
    """Fractional-octave smoothing of a linear quantity (impedance, excursion, delay...): plain average in log f."""
    lf = np.log2(f)
    out = np.empty_like(y)
    for i, x in enumerate(lf):
        m = (lf >= x - frac / 2) & (lf <= x + frac / 2) & np.isfinite(y)
        out[i] = np.mean(y[m]) if m.any() else y[i]
    return out
