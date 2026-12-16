"""In-app quick-start guide and keyboard shortcuts."""
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QTextBrowser, QVBoxLayout

from . import theme

GUIDE = """
<h1 style="font-family:{serif}">Quick start</h1>
<p style="color:{dim}">SimCaste simulates the real acoustics of a loudspeaker: the air inside and around the
enclosure is solved in 3D, so box resonances, ports, folded lines, baffle diffraction and directivity are
all included.</p>

<h3 style="color:{accent}">1 · Create the enclosure</h3>
<ul>
<li><b>Design wizard</b> (File ▸ New design wizard): choose sealed, ported, transmission line or bandpass,
pick a driver, tune with live predictions, and SimCaste sizes everything.</li>
<li><b>Import CAD</b> (File ▸ Import): STEP or IGES (exact) or STL (repaired automatically). Set the units and rotate
the model until UP and FRONT are correct.</li>
</ul>

<h3 style="color:{accent}">2 · Set it up (Setup tab)</h3>
<ul>
<li><b>Add driver</b>, then click the panel it mounts on. Clicking inside an existing cut-out centres it on the hole.
Select a driver in the Project tree to move it, change the model or flip its direction.</li>
<li><b>Listening axis</b>: take it from a driver or pick a panel. It is the pink arrow, and all on-axis, polar and
spinorama results refer to it.</li>
<li><b>Ports & probes</b>: click a port or line mouth to measure its air speed and output; add interior probes to
record pressure inside.</li>

</ul>

<h3 style="color:{accent}">3 · Simulate</h3>
<p>Click <b>Simulation</b> at the top right. Set the frequency range and 3D FEM limit (or press <b>Suggested</b>), pick a
<b>Solver</b> (Fast is the everyday choice), check the estimated size and time, and press <b>Run simulation</b> (F5). The progress bar and the console show
what the solver is doing; when it finishes, the <b>Analysis</b> workspace opens on the new run. Its <b>Runs</b> list (top left) shows, compares,
renames and deletes runs. For
speakers with more than one driver, set up the crossover first: select <b>Filters &amp; crossover</b> in the project tree (Design).</p>

<h3 style="color:{accent}">4 · Analyse</h3>
<ul>
<li><b>Analysis</b> has more than 35 graph types: response, phase, group delay, spinorama, polar maps,
balloon, impedance, excursion, port air speed, maximum SPL, impulse, step, waterfall, 3D pressure field and more.</li>
<li>Tools on every graph: hover cursor (linked across graphs), <b>A|B</b> cursors with differences, <b>Peaks</b>
(with Q), <b>Band</b> statistics (mean, ripple, slope), <b>Ref</b> line, markers (double-click), zoom (drag a box).</li>
<li><b>Drive & crossover</b>: change levels, delay, polarity and filters, and every graph updates instantly with
no new solve.</li>
<li><b>Compare</b>: tick other runs under "Compare with"; switch on difference mode to see changes directly.</li>
<li>Export graphs (PNG, CSV, FRD/ZMA) or a full <b>design report</b> (File ▸ Export report).</li>
</ul>

<h3 style="color:{accent}">Not sure what something means?</h3>
<p>Click it (a field, a graph, a panel, a button) and press <b>F1</b>, or click the <b>ELI5</b> button in the top bar.
The button flashes when the thing you picked has an explanation.</p>

<h3 style="color:{accent}">Keyboard</h3>
<table cellspacing="6">
<tr><td><b>Ctrl+Shift+N</b></td><td>New design wizard</td><td><b>F5</b></td><td>Run simulation</td></tr>
<tr><td><b>Ctrl+I</b></td><td>Import CAD</td><td><b>D</b></td><td>Add driver</td></tr>
<tr><td><b>Ctrl+Z / Ctrl+Y</b></td><td>Undo / redo</td><td><b>M</b></td><td>Preview mesh</td></tr>
<tr><td><b>0 1 3 7</b></td><td>Iso / front / side / top view</td><td><b>X / C</b></td><td>X-ray / section</td></tr>
<tr><td><b>Ctrl+L</b></td><td>Driver library</td><td><b>Esc</b></td><td>Cancel picking</td></tr>
<tr><td><b>F1</b></td><td>ELI5: explain what you selected</td><td><b>Shift+F1</b></td><td>This guide</td></tr>
</table>
"""


class QuickStart(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Quick start")
        from . import theme as _th
        _th.fit_to_screen(self, 760, 820)
        t = theme.current()
        v = QVBoxLayout(self)
        tb = QTextBrowser()
        tb.setOpenExternalLinks(True)
        tb.setHtml(GUIDE.format(serif=theme.SERIF, dim=t.text_dim, accent=t.accent))
        v.addWidget(tb)
        row = QHBoxLayout(); row.addStretch(1)
        ok = QPushButton("Close"); ok.setObjectName("primary"); ok.clicked.connect(self.accept)
        row.addWidget(ok)
        v.addLayout(row)
