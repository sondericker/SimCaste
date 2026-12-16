"""File ▸ Import volume mesh: map the groups of a mesh made in another program (gmsh, VTK, NASTRAN, UNV) to
SimCaste roles, with the check in words before anything changes in the project."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from speakersim.geometry import mesh_import as mi

from .. import theme


def _dim(text):
    lab = QLabel(text)
    lab.setObjectName("dim")
    lab.setWordWrap(True)
    return lab


class MeshImportDialog(QDialog):
    """One row per group: its size, a role and (drivers) which driver, (porous zones) which material."""

    def __init__(self, path: str, lib, parent=None):
        super().__init__(parent)
        self.path, self.lib = path, lib
        self.setWindowTitle("Import volume mesh")
        self.resize(900, 560)
        v = QVBoxLayout(self)
        v.addWidget(_dim("A tetrahedral mesh of the air from another mesher goes straight to SimCaste's 3D FEM solver. "
                         "Tell SimCaste what each group is. The mesh must hold the air outside the cabinet up to a "
                         "sphere (the exterior boundary), and each driver as a solid plug whose faces touch the air."))
        top = QHBoxLayout()
        top.addWidget(QLabel("Units of the file"))
        self.units = QComboBox()
        for u in ("m", "mm", "cm", "in"):
            self.units.addItem(u)
        top.addWidget(self.units)
        top.addStretch(1)
        v.addLayout(top)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Group", "Kind", "Size", "Role", "Driver / material"])
        self.table.verticalHeader().setVisible(False)
        v.addWidget(self.table, 1)
        self.check = QLabel()
        self.check.setWordWrap(True)
        self.check.setTextFormat(Qt.RichText)
        v.addWidget(self.check)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.ok = bb.addButton("Import", QDialogButtonBox.AcceptRole)
        self.ok.clicked.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.units.currentIndexChanged.connect(self._load)
        from ..explain import tag
        tag(self, "act:import_mesh")
        self._drivers = sorted(((r["id"], f"{r.get('manufacturer', '')} {r.get('model', '')}".strip() or r["id"])
                                for r in lib.records()), key=lambda x: x[1].lower())
        self._load()

    # -------------------------------------------------------------- table
    def _load(self, *_):
        self.mf = mi.read(self.path, self.units.currentText())
        t = self.table
        t.setRowCount(len(self.mf.groups))
        self.rows = []
        for r, g in enumerate(self.mf.groups):
            t.setItem(r, 0, QTableWidgetItem(g.name))
            t.setItem(r, 1, QTableWidgetItem("volume" if g.dim == 3 else "surface"))
            size = f"{g.size * 1e3:.2f} L" if g.dim == 3 else f"{g.size * 1e4:.1f} cm²"
            t.setItem(r, 2, QTableWidgetItem(size))
            for c in range(3):
                t.item(r, c).setFlags(Qt.ItemIsEnabled)
            role = QComboBox()
            for key, (dim, label) in mi.ROLES.items():
                if dim in (0, g.dim):
                    role.addItem(label, key)
            role.setCurrentIndex(max(0, role.findData(g.role)))
            t.setCellWidget(r, 3, role)
            extra = QHBoxLayout()
            box = QComboBox()
            name = QLineEdit()
            name.setPlaceholderText("label")
            w = QLabel()
            w.setLayout(extra)
            extra.setContentsMargins(2, 0, 2, 0)
            extra.addWidget(name, 1)
            extra.addWidget(box, 3)
            t.setCellWidget(r, 4, w)
            self.rows.append((g, role, name, box))
            role.currentIndexChanged.connect(lambda _i, k=r: self._role_changed(k))
            name.textChanged.connect(self._validate)
            box.currentIndexChanged.connect(self._validate)
            self._role_changed(r, validate=False)
        t.resizeColumnsToContents()
        t.setColumnWidth(0, min(max(t.columnWidth(0), 140), 260))
        t.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self._validate()

    def _role_changed(self, k, validate=True):
        g, role, name, box = self.rows[k]
        r = role.currentData()
        box.blockSignals(True)
        box.clear()
        if r in ("driver_front", "driver_back"):
            for did, label in self._drivers:
                box.addItem(label, did)
            name.setVisible(True)
            if not name.text():
                name.setText("Driver 1")
        elif r == "porous":
            for key, label in mi.porous_choices():
                box.addItem(label, key)
            name.setVisible(False)
        else:
            name.setVisible(False)
        box.setVisible(box.count() > 0)
        box.blockSignals(False)
        if validate:
            self._validate()

    # -------------------------------------------------------------- mapping
    def mapping(self):
        roles, driver_of, porous = {}, {}, {}
        for g, role, name, box in self.rows:
            r = role.currentData()
            roles[g.name] = r
            if r in ("driver_front", "driver_back") and box.currentData():
                driver_of[g.name] = (name.text().strip() or "Driver 1", box.currentData())
            if r == "porous" and box.currentData():
                porous[g.name] = box.currentData()
        return roles, driver_of, porous

    def _validate(self, *_):
        t = theme.current()
        roles, driver_of, _porous = self.mapping()
        try:
            whole, twin = mi.mirror_symmetry(self.mf, roles)
            labels = sorted({lab for lab, _d in driver_of.values()})
            drivers = {g: labels.index(lab) for g, (lab, _d) in driver_of.items()}
            for g, tw in twin.items():
                if tw != g and g in drivers:
                    drivers[tw] = len(labels) + drivers[g]
            err, warn = mi.check(whole, roles, drivers)
        except ValueError as e:
            err, warn = [str(e)], []
        lines = [f"<span style='color:{t.error}'>{e}</span>" for e in err]
        lines += [f"<span style='color:{t.text_dim}'>{w}</span>" for w in warn]
        if not err:
            n = len(self.mf.tets)
            q = "quadratic (curved edges kept)" if self.mf.info.get("quadratic") else "linear (raised to P2)"
            lines.insert(0, f"<span style='color:{t.text}'>Ready: {n:,} tetrahedra, {q}"
                            + (", mirrored across the symmetry plane" if any(r == "symmetry" for r in roles.values())
                               else "") + ". The run uses the 3D FEM solver over the whole sweep.</span>")
        self.check.setText("<br>".join(lines))
        self.ok.setEnabled(not err)
