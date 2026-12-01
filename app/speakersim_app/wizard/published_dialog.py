"""Pick a published design (a manufacturer's recommended enclosure or a kit) as the wizard's starting point."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView,
                               QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from speakersim.project import published as pb

from .. import theme


class PublishedDialog(QDialog):
    """.chosen: the PublishedDesign picked."""

    def __init__(self, lib, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Start from a published design")
        self.setProperty("eli5", "wiz:published")
        theme.fit_to_screen(self, 980, 640)
        self.lib = lib
        self.chosen = None
        v = QVBoxLayout(self); v.setContentsMargins(20, 16, 20, 14); v.setSpacing(10)
        h = QLabel("Start from a published design"); h.setObjectName("h1"); v.addWidget(h)
        sub = QLabel("Enclosures that driver makers recommend, and kits they publish. The wizard opens on the Tune "
                     "step with the published volume, tuning and drivers; change anything from there. Every design "
                     "links to its source.")
        sub.setObjectName("dim"); sub.setWordWrap(True); v.addWidget(sub)
        row = QHBoxLayout()
        self.use = QComboBox(); self.use.addItem("All uses", None)
        for u in sorted({d.use for d in pb.DESIGNS}):
            self.use.addItem(u, u)
        self.use.currentIndexChanged.connect(self._fill)
        row.addWidget(QLabel("Show")); row.addWidget(self.use); row.addStretch(1)
        v.addLayout(row)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Design", "Use", "Enclosure", "Maker"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self._show)
        self.table.itemDoubleClicked.connect(lambda *_: self._ok())
        v.addWidget(self.table, 1)
        self.detail = QLabel(""); self.detail.setWordWrap(True); self.detail.setTextFormat(Qt.RichText)
        self.detail.setOpenExternalLinks(False)
        self.detail.linkActivated.connect(lambda url: QDesktopServices.openUrl(QUrl(url)))
        self.detail.setMinimumHeight(120); self.detail.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        v.addWidget(self.detail)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = bb.button(QDialogButtonBox.Ok); self.ok.setText("Use this design"); self.ok.setEnabled(False)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        for b in bb.buttons():
            b.setAutoDefault(False)
        v.addWidget(bb)
        self._fill()

    def _fill(self, *_):
        use = self.use.currentData()
        rows = [d for d in pb.DESIGNS if use is None or d.use == use]
        self.table.setRowCount(len(rows))
        for r, d in enumerate(rows):
            for c, txt in enumerate((d.title, d.use, pb.describe(d), d.maker)):
                it = QTableWidgetItem(txt)
                it.setData(Qt.UserRole, d.id)
                self.table.setItem(r, c, it)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2, 3):
            self.table.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        if rows:
            self.table.selectRow(0)

    def _current(self):
        rows = self.table.selectionModel().selectedRows()
        return pb.BY_ID.get(self.table.item(rows[0].row(), 0).data(Qt.UserRole)) if rows else None

    def _show(self):
        d = self._current()
        self.ok.setEnabled(d is not None)
        if d is None:
            self.detail.setText("")
            return
        t = theme.current()

        def name(did):
            try:
                x = self.lib.get(did)
                return f"{x.manufacturer} {x.model}"
            except Exception:   # noqa: BLE001
                return did
        drivers = name(d.driver_id) + (f" + {name(d.tweeter_id)}" if d.tweeter_id else "")
        fb = d.tuning()
        tun = "" if d.kind == "sealed" or not fb else (
            f" · tuned to <b>{fb:.0f} Hz</b>" + ("" if d.fb else " (computed from the published port)"))
        self.detail.setText(
            f"<b>{d.title}</b><br>{drivers} · {pb.describe(d)}{tun}<br>"
            f"<span style='color:{t.text_dim}'>Published: {d.published}</span><br>"
            + (f"<span style='color:{t.text_dim}'>{d.notes}</span><br>" if d.notes else "")
            + f"<a href='{d.source}' style='color:{t.accent}'>Open the source</a>")

    def _ok(self):
        d = self._current()
        if d is None:
            return
        self.chosen = d
        self.accept()
