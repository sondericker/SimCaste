"""Export STL… / Export STEP… for the device designers (phase plug, slotted cover).

The buttons are connected to the dialog's own bound methods, never to lambdas that hold the dialog: Qt keeps a
lambda slot inside the C++ connection, where Python's cyclic collector can't see it, so a closed dialog would never
be freed."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton

FILTERS = {"stl": ("STL for 3D printing (*.stl)", ".stl"), "step": ("STEP solid (*.step *.stp)", ".step")}


def export_buttons(part: str, on_stl, on_step):
    """[STL button, STEP button]; on_stl / on_step: the dialog's bound methods; part names it in the tooltips."""
    out = []
    for label, tip, slot in (("Export STL…", f"{part} for a 3D printer (mm)", on_stl),
                             ("Export STEP…", f"{part} as a CAD solid (mm)", on_step)):
        b = QPushButton(label)
        b.setAutoDefault(False)
        b.setToolTip(tip)
        b.clicked.connect(slot)
        out.append(b)
    return out


def export_file(dialog, kind: str, what: str, name: str, write, status, note: str):
    """Ask for a file name and write it: write(kind, path); what names the part in messages ("the phase plug");
    note follows "Saved <path>" in the status line."""
    flt, ext = FILTERS[kind]
    path, _ = QFileDialog.getSaveFileName(dialog, f"Export {what}", name + ext, flt)
    if not path:
        return
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        write(kind, path)
    except Exception as e:  # noqa: BLE001
        QApplication.restoreOverrideCursor()
        QMessageBox.warning(dialog, f"Export {what}", f"Could not write the file: {e}")
        return
    QApplication.restoreOverrideCursor()
    status.setText(f"Saved {path} ({note}).")
