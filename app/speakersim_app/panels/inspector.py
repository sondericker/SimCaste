"""Inspector: properties of the selected project item.

Phase 0 shows values read-only (in display units); editable forms arrive with
the wizard, driver placement and settings panels in Phases 1-2.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from speakersim.drivers import DriverLibrary

from ..units import fmt_len, fmt_vec, fmt_vol


class Inspector(QScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        self._lib = DriverLibrary()
        self.show_empty()

    def _page(self, title, rows, note=None):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 10)
        h = QLabel(title); h.setObjectName("h2"); lay.addWidget(h)
        form = QFormLayout(); form.setLabelAlignment(Qt.AlignLeft); form.setHorizontalSpacing(16)
        for k, v in rows:
            lab = QLabel(k); lab.setObjectName("dim")
            val = QLabel(str(v)); val.setTextInteractionFlags(Qt.TextSelectableByMouse); val.setWordWrap(True)
            form.addRow(lab, val)
        lay.addLayout(form)
        if note:
            n = QLabel(note); n.setObjectName("dim"); n.setWordWrap(True); lay.addSpacing(8); lay.addWidget(n)
        lay.addStretch(1)
        self.setWidget(w)

    def show_empty(self):
        self._page("Nothing selected", [], "Select an item in the project tree.")

    def show_item(self, doc, kind, key):
        p = doc.project
        u = p.units
        if kind == "enclosure":
            enc = p.enclosure
            if enc.kind == "wizard" and enc.params:
                from speakersim.geometry.wizard import describe, frame
                pr = enc.params
                info = describe(pr)
                rows = [("Type", pr["type"].title()), ("Inner W × H × D", " × ".join(fmt_len(x, u) for x in pr["inner"])),
                        ("Outer", " × ".join(fmt_len(x, u) for x in frame(pr)["outer"])),
                        ("Wall", fmt_len(pr.get("wall"), u)), ("Gross volume", fmt_vol(info["gross_volume"], u)),
                        ("Net volume", fmt_vol(info["net_volume"], u))]
                if pr["type"] == "ported":
                    rows += [("Port diameter", fmt_len(2 * pr["port"]["radius"], u)),
                             ("Port length", fmt_len(info["port_length"], u)), ("Tuning (fb)", f"{info['fb']:.1f} Hz")]
                self._page("Enclosure", rows)
            else:
                self._page("Enclosure", [("Source", enc.kind.upper()), ("File", enc.asset or "—"), ("CAD units", enc.units)])
        elif kind == "driver":
            d = p.driver(key)
            rows = [("Model", d.driver_id), ("Position", fmt_vec(d.center, u)), ("Axis", str(np.round(d.axis, 3).tolist())),
                    ("Drive", f"{d.drive.voltage:g} V, polarity {'+' if d.drive.polarity > 0 else '−'}, "
                              f"gain {d.drive.gain_db:+g} dB, delay {d.drive.delay_s * 1e3:g} ms")]
            note = None
            try:
                drv = self._lib.get(d.driver_id)
                rows += [("Fs", f"{drv.Fs:.1f} Hz"), ("Qts", f"{drv.Qts:.3f}"), ("Vas", f"{drv.Vas * 1e3:.1f} L"),
                         ("Sd", f"{drv.Sd * 1e4:.0f} cm²"), ("Re", f"{drv.Re:.2f} Ω"),
                         ("Xmax", fmt_len(drv.Xmax, "mm") if drv.Xmax else "—")]
                if drv.generic:
                    note = "Placeholder driver: representative values, not a real product."
                if drv.warnings:
                    note = (note + "\n" if note else "") + "\n".join(drv.warnings)
            except KeyError:
                note = f"Driver '{d.driver_id}' is not in the library."
            self._page(d.label, rows, note)
        elif kind == "mesh":
            m = p.mesh
            self._page("Mesh", [("Resolve up to", f"{m.f_max:.0f} Hz"), ("Elements / wavelength", f"{m.elements_per_wavelength:g}"),
                                ("Max element size", fmt_len(m.h_max, u)), ("Min element size", fmt_len(m.h_min, u))])
        elif kind == "sweep":
            s = p.sweep
            self._page("Sweep", [("Range", f"{s.f_min:g} – {s.f_max:g} Hz"), ("Points / octave", s.points_per_octave),
                                 ("3D field frequencies", ", ".join(f"{f:g}" for f in s.snap_freqs) or "—"),
                                 ("Element order", f"P{s.order}")])
        elif kind == "run":
            r = next(x for x in p.runs if x.id == key)
            ms, tm = r.mesh_summary, r.timings
            self._page(r.name, [("Created", r.created.replace("T", " ")), ("Unknowns (DOFs)", f"{tm.get('ndofs', 0):,}"),
                                ("Mesh", f"{ms.get('nodes', 0):,} nodes · {ms.get('tets', 0):,} tets"),
                                ("Solve time", f"{tm.get('wall_s', 0):.0f} s on {tm.get('workers', '?')} threads")])
        else:
            self.show_empty()
