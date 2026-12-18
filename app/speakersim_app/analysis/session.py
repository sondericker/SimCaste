"""Analysis session: which runs are shown, analysis options, cached results."""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass

from PySide6.QtCore import QObject, Signal

from speakersim.drivers import DriverLibrary
from speakersim.post.analysis import AnalysisOptions
from speakersim.project.pipeline import analyze_run

log = logging.getLogger("speakersim.app.analysis")


@dataclass
class Dataset:
    run_id: str
    label: str
    res: dict
    A: dict
    primary: bool
    index: int  # colour slot for overlays


@dataclass
class ViewOptions:
    """Display options shared by all graphs (tools panel)."""
    smoothing_oct: float = 1 / 12  # 0 = off, else 1/N octave (default 1/12)
    normalize: str = "none"  # none | on_axis | at_freq
    normalize_freq: float = 100.0
    difference: bool = False  # overlays drawn as (overlay - primary)
    show_contributions: bool = True
    db_range: float = 0.0  # 0 = auto, else fixed span below the max
    ref_distance: float = 1.0  # m: absolute levels at this distance (the run's far field scaled by 1/r)
    phase_ref: str = "tof"  # "tof": time of flight removed (phase at the reference point) | "raw"


class AnalysisSession(QObject):
    changed = Signal()  # data or options changed: graphs redraw
    cursorMoved = Signal(float)  # linked frequency cursor (Hz)
    markersChanged = Signal()
    projectEdited = Signal()  # the analysis changed the project itself (measured curves): it needs saving

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = None
        self.lib = DriverLibrary()
        self.primary: str | None = None
        self.overlays: list[str] = []
        self.opts = AnalysisOptions()
        self.view = ViewOptions()
        self.errors: dict[str, str] = {}   # run id -> why its analysis failed (shown instead of "No results yet")
        try:  # the smoothing the user picked in Preferences
            from ..panels.preferences import default_smoothing_oct
            self.view.smoothing_oct = default_smoothing_oct()
        except Exception:  # noqa: BLE001
            pass
        self.markers: list[dict] = []  # {graph, label, x, y, curve}
        self.hidden: set[str] = set()  # trace keys hidden on EVERY graph (see GraphPanel._trace_key)
        self.shown: set[str] = set()   # trace keys the user turned on (each graph starts with its first curve only)
        self._cache: dict = {}
        self._ls: dict = {}  # run id -> (stamp, stored large-signal results)
        self.cameras: dict = {}  # 3D analysis views: camera per kind of view, kept while the user is elsewhere

    # ------------------------------------------------------------------ setup
    def set_document(self, doc, run_id=None):
        same = doc is self.doc
        if not same:
            self.hidden.clear()      # hidden traces belong to one project
            self.shown.clear()
            self.cameras = {}        # remembered 3D view cameras too (another box)
            self._ls = {}
        self.doc = doc
        self._cache.clear()
        runs = [r.id for r in doc.project.runs] if doc else []
        if run_id in runs:
            self.primary = run_id
        elif same and self.primary in runs:      # the same project refreshed (e.g. a run renamed): keep the view
            pass
        else:
            self.primary = runs[-1] if runs else None
        self.overlays = [o for o in self.overlays if o in runs and o != self.primary]
        self.markers.clear()
        self.changed.emit()

    def set_primary(self, run_id):
        self.primary = run_id
        self.overlays = [o for o in self.overlays if o != run_id]
        self.changed.emit()

    def set_overlays(self, ids):
        self.overlays = [i for i in ids if i != self.primary]
        self.changed.emit()

    def references_edited(self):
        """Measured curves added, lined up or removed."""
        self.projectEdited.emit()
        self.changed.emit()

    def invalidate(self):
        """Drive settings or analysis options changed."""
        self._cache.clear()
        self.changed.emit()

    def set_hidden(self, key: str, hidden: bool):
        """Hide or show one trace (a source, a compared run, or a named curve) on all graphs at once."""
        if hidden:
            self.hidden.add(key)
            self.shown.discard(key)
        else:
            self.hidden.discard(key)
            self.shown.add(key)
        self.changed.emit()

    def set_view(self, **kw):
        for k, v in kw.items():
            setattr(self.view, k, v)
        if "smoothing_oct" in kw:
            self.opts.smoothing_oct = kw["smoothing_oct"]
        self.changed.emit()

    # ------------------------------------------------------------------ data
    def run_name(self, run_id):
        return next((r.name for r in self.doc.project.runs if r.id == run_id), run_id)

    def _key(self, run_id):
        drives = [asdict(d.drive) for d in self.doc.project.drivers]
        xo = json.dumps(self.doc.project.crossover or {}, sort_keys=True, default=str)
        role = (self.doc.project.role, json.dumps(self.doc.project.band))    # the role picks the reference band
        return (run_id, json.dumps(drives, sort_keys=True), xo, json.dumps(asdict(self.opts), sort_keys=True, default=str),
                role)

    def role(self) -> str:
        """The speaker's role (project/role.py) for choosing graphs and metrics; "full" with no project."""
        if not self.doc:
            return "full"
        from speakersim.project.role import effective_role
        return effective_role(self.doc.project, self.lib)

    def get(self, run_id):
        k = self._key(run_id)
        if k not in self._cache:
            try:
                self._cache[k] = analyze_run(self.doc, run_id, self.opts, self.lib)
                self.errors.pop(run_id, None)
            except Exception as e:  # noqa: BLE001
                log.exception("analysis of %s failed: %s", self.run_name(run_id), e)
                self.errors[run_id] = f"{type(e).__name__}: {e}"
                self._cache[k] = None
        return self._cache[k]

    def datasets(self) -> list[Dataset]:
        if not self.doc or not self.primary:
            return []
        out = []
        for i, rid in enumerate([self.primary] + self.overlays):
            got = self.get(rid)
            if got:
                try:
                    got[1]["has_movie"] = (self.doc.results_dir(rid) / "fdtd_movie.npz").exists()
                except Exception:  # noqa: BLE001
                    pass
                got[1]["large_signal"] = self._large_signal(rid)
                out.append(Dataset(rid, self.run_name(rid), got[0], got[1], i == 0, i))
        return out

    def _large_signal(self, rid) -> dict:
        """The run's stored stepped-sine results (distortion graph), re-read only when the files change."""
        try:
            folder = self.doc.results_dir(rid) / "large_signal"
            files = sorted(folder.glob("*.json")) if folder.is_dir() else []
            stamp = tuple((p.name, p.stat().st_mtime_ns) for p in files)
        except Exception:  # noqa: BLE001
            return {}
        got = self._ls.get(rid)
        if got is None or got[0] != stamp:
            from speakersim.post.large_signal import load_results
            res = {k: v for k, v in load_results(self.doc.results_dir(rid)).items()
                   if v.get("analysis") in ("sine", "levels")}
            got = self._ls[rid] = (stamp, res)
        return got[1]

    def primary_data(self) -> Dataset | None:
        ds = self.datasets()
        return ds[0] if ds else None

    # ------------------------------------------------------------------ markers
    def add_marker(self, graph, x, y, curve="", yunit="", xunit="Hz"):
        self.markers.append({"graph": graph, "x": float(x), "y": float(y), "curve": curve,
                             "label": f"M{len(self.markers) + 1}", "yunit": yunit, "xunit": xunit})
        self.markersChanged.emit()

    def clear_markers(self, graph=None):
        self.markers = [m for m in self.markers if graph is not None and m["graph"] != graph]
        self.markersChanged.emit()
