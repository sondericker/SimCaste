"""Project tree: Enclosure / Drivers / Mesh / Sweep / Runs."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem

from .. import theme
from ..theme.icons import icon

ROLE = Qt.UserRole


def _crossover_text(p):
    xo = p.crossover or {}
    if not xo.get("enabled"):
        return "Filters & crossover · none"
    if len(xo.get("channels", [])) > 1:
        return (f"Filters & crossover · {len(xo['channels'])}-way, "
                f"{'passive' if xo.get('type') == 'passive' else 'active'}")
    return "Filters & crossover · filters on"


class ProjectTree(QTreeWidget):
    selected = Signal(str, object)  # kind, key  (kind in enclosure|driver|axis|probes|probe|mesh|sweep|run|None)
    runAction = Signal(str, str)  # action (rename|delete|analyse|compare), run id

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setIndentation(14)
        self.setUniformRowHeights(True)
        self.itemSelectionChanged.connect(self._sel)

    def populate(self, doc):
        t = theme.current()
        p = doc.project
        prev = self._current_key()
        self.blockSignals(True)
        self.clear()
        root = QTreeWidgetItem([p.name])
        f = root.font(0); f.setBold(True); root.setFont(0, f)
        self.addTopLevelItem(root)
        first = (p.notes or "").strip().splitlines()[0] if (p.notes or "").strip() else ""
        nt = QTreeWidgetItem(root, [f"Design notes · {first[:40] + ('…' if len(first) > 40 else '')}" if first
                                    else "Design notes · none yet"])
        nt.setIcon(0, icon("new", t.text_dim))
        nt.setData(0, ROLE, ("notes", None))
        if first:
            nt.setToolTip(0, p.notes.strip()[:600])
        from speakersim.project import role as _role
        r = p.role if p.role in _role.ROLES else _role.infer_role(p)[0]
        ro = QTreeWidgetItem(root, [f"Speaker role · {_role.LABEL[r]}" + ("" if p.role in _role.ROLES else " (auto)")])
        ro.setIcon(0, icon("chart", t.text_dim))
        ro.setData(0, ROLE, ("role", None))
        enc = p.enclosure
        # the wizard's own kind (a ported box is built as a sealed box plus its ports, a passive one as a sealed box
        # plus radiators): what the user chose, not the build type
        wk = (getattr(enc, "wizard_choice", None) or {}).get("kind") or enc.params.get("type", "none")
        wk = {"passive": "passive radiator", "tl": "transmission line", "bandpass4": "4th-order bandpass",
              "paraflex": "para-flex"}.get(wk, wk)
        etxt = {"wizard": f"Enclosure · {wk} (wizard)",
                "step": f"Enclosure · {enc.asset} ({'IGES' if str(enc.asset).lower().endswith(('.iges', '.igs')) else 'STEP'})", "stl": f"Enclosure · {enc.asset} (STL)",
                "mesh": f"Enclosure · {enc.asset} (imported mesh)"}.get(enc.kind, "Enclosure")
        e = QTreeWidgetItem(root, [etxt]); e.setIcon(0, icon("box", t.text_dim)); e.setData(0, ROLE, ("enclosure", None))
        drv = QTreeWidgetItem(root, [f"Drivers ({len(p.drivers)})"]); drv.setIcon(0, icon("driver", t.text_dim))
        drv.setData(0, ROLE, ("drivers", None))
        from speakersim.drivers import DriverLibrary
        lib = DriverLibrary()
        for d in p.drivers:
            try:                    # the maker and model, as on the datasheet (the library id as a tooltip)
                rec = lib.get(d.driver_id)
                name = f"{rec.manufacturer} {rec.model}".strip() or d.driver_id
            except Exception:  # noqa: BLE001  (a driver missing from this library)
                name = d.driver_id
            parts = [w for w, rec_ in (("horn", d.horn), ("cover", d.cover), ("plug", d.device)) if rec_]
            extra = f" ({', '.join(parts)})" if parts else ""     # its loading parts, so twins can be told apart
            it = QTreeWidgetItem(drv, [f"{d.label}{extra}  ·  {name}"]); it.setData(0, ROLE, ("driver", d.id))
            tip = f"Library id: {d.driver_id}"
            if d.device:
                try:
                    from speakersim.geometry import device as _dev
                    q = _dev.from_record(d.device)
                    kind = "tweeter" if getattr(rec, "kind", "") == "tweeter" else "woofer"
                    key = _dev.plug_type_of(q, kind)
                    tip += "\nPhase plug: " + next((n for k, n, _w in _dev.plug_types(kind) if k == key), key or "")
                except Exception:  # noqa: BLE001 - the tooltip is extra
                    pass
            it.setToolTip(0, tip)
        from speakersim.materials import damping as _damp
        dm = QTreeWidgetItem(root, [f"Box damping · {_damp.full_summary(p)}"]); dm.setData(0, ROLE, ("damping", None))
        ax = QTreeWidgetItem(root, ["Listening axis"]); ax.setData(0, ROLE, ("axis", None))
        pr = QTreeWidgetItem(root, [f"Probes ({len(p.sweep.probes)} + automatic)" if p.enclosure.kind == "wizard"
                                    else f"Probes ({len(p.sweep.probes)})"])
        pr.setData(0, ROLE, ("probes", None))
        for k, x in enumerate(p.sweep.probes):
            it = QTreeWidgetItem(pr, [f"{x.get('name', 'Probe')}  ·  {x.get('kind')}"]); it.setData(0, ROLE, ("probe", k))
        xi = QTreeWidgetItem(root, [_crossover_text(p)]); xi.setData(0, ROLE, ("crossover", None))
        pl = (p.sweep.placement or {}).get("preset", "free")
        ptxt = {"free": "free space", "floor": "on the floor", "floor_back": "floor + back wall",
                "corner": "corner"}.get(pl, pl)
        pi_ = QTreeWidgetItem(root, [f"Room placement · {ptxt}"]); pi_.setData(0, ROLE, ("placement", None))
        runs = QTreeWidgetItem(root, [f"Results ({len(p.runs)})"]); runs.setIcon(0, icon("chart", t.text_dim))
        runs.setData(0, ROLE, ("runs", None))
        for r in p.runs:
            it = QTreeWidgetItem(runs, [f"{r.name}  ·  {r.created[:16].replace('T', ' ')}"]); it.setData(0, ROLE, ("run", r.id))
        runs.setHidden(True)   # runs live in Simulate (Runs list and Results) now
        self.expandAll()
        self.blockSignals(False)
        if prev:
            self.select(*prev)

    def refresh_crossover(self, doc):
        """Only the crossover row's text (a template or type change in the editor), keeping the selection."""
        for it in self._iter():
            if it.data(0, ROLE) == ("crossover", None):
                it.setText(0, _crossover_text(doc.project))

    def _current_key(self):
        it = self.currentItem()
        return it.data(0, ROLE) if it else None

    def select(self, kind, key=None):
        for it in self._iter():
            if it.data(0, ROLE) == (kind, key):
                self.setCurrentItem(it)
                return

    def _iter(self):
        stack = [self.topLevelItem(i) for i in range(self.topLevelItemCount())]
        while stack:
            it = stack.pop()
            yield it
            stack.extend(it.child(i) for i in range(it.childCount()))

    def _sel(self):
        k = self._current_key()
        kind = k[0] if k else None
        self.setProperty("eli5", {"enclosure": "item:enclosure", "driver": "item:driver", "drivers": "item:driver",
                                  "axis": "item:axis", "probes": "item:probes", "probe": "item:probes",
                                  "mesh": "item:mesh", "sweep": "item:sweep", "run": "item:run",
                                  "runs": "item:run", "damping": "damp:panel",
                                  "placement": "setup:placement", "role": "setup:role",
                                  "notes": "item:notes"}.get(kind, "panel:tree"))
        self.selected.emit(*(k if k else (None, None)))

    def contextMenuEvent(self, e):
        from PySide6.QtWidgets import QMenu
        it = self.itemAt(e.pos())
        if it is None:
            return
        kind, key = it.data(0, ROLE) or (None, None)
        if kind != "run":
            return
        m = QMenu(self)
        for act, txt in (("analyse", "Open in Analysis"), ("compare", "Compare with all other runs"),
                         ("rename", "Rename…"), ("delete", "Delete…")):
            m.addAction(txt, lambda a=act: self.runAction.emit(a, key))
        m.exec(e.globalPos())
