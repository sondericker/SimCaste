"""Measured reference curves (FRD / ZMA): parsing, kinds, thinning, level line-up, saved with the project."""
import numpy as np
import pytest

from speakersim.post import reference


FRD = """* Measured with REW
* Freq(Hz)  SPL(dB)  Phase(degrees)
Freq SPL Phase
20.0, 70.1, 10
40.0\t80.2\t5
40.0 80.3 4
80.0;85.0;-3
160 86 -10
"""


def test_parse_mixed_separators_headers_and_duplicates():
    f, mag, ph = reference.parse(FRD)
    assert list(f) == [20.0, 40.0, 80.0, 160.0]           # header lines skipped, duplicate 40 Hz dropped
    assert mag[1] == pytest.approx(80.2) and ph[2] == pytest.approx(-3.0)
    f2, m2, ph2 = reference.parse("10 5.1\n20 5.5\n30 6.0\n")
    assert ph2 is None and len(f2) == 3
    with pytest.raises(ValueError):
        reference.parse("hello\nworld\n")


def test_kind_thin_and_load(tmp_path):
    p = tmp_path / "woofer.zma"
    f = np.geomspace(10, 20000, 5000)
    p.write_text("\n".join(f"{x:.4f} {6 + 0 * x:.3f} {0.0:.2f}" for x in f))
    rec = reference.load(p)
    assert rec["kind"] == "z" and rec["name"] == "woofer" and rec["source"] == "woofer.zma"
    assert len(rec["f"]) <= reference.MAX_POINTS and rec["f"][0] == pytest.approx(10) and \
        rec["f"][-1] == pytest.approx(20000, rel=1e-6)
    q = tmp_path / "curve.txt"
    q.write_text("100 88\n200 89\n400 90\n")
    assert reference.load(q)["kind"] == "spl"                # dB-sized values: an SPL curve


def test_level_offset_and_curve():
    f_sim = np.geomspace(20, 20000, 200)
    spl = 90 + 0 * f_sim
    rec = {"name": "m", "kind": "spl", "f": list(np.geomspace(50, 10000, 50)), "mag": [84.0] * 50, "offset_db": 0.0}
    off = reference.level_offset(rec, f_sim, spl, (200, 2000))
    assert off == pytest.approx(6.0)
    rec["offset_db"] = off
    assert np.allclose(reference.curve(rec)[1], 90.0)
    rec2 = {"name": "far", "kind": "spl", "f": [30000, 40000, 50000], "mag": [1, 2, 3]}
    with pytest.raises(ValueError):
        reference.level_offset(rec2, f_sim, spl, (200, 2000))


def test_references_saved_with_the_project():
    from speakersim.project.model import Project
    p = Project()
    p.references = [{"name": "a", "kind": "spl", "f": [1, 2, 3], "mag": [80, 81, 82], "offset_db": 1.5},
                    {"kind": "nonsense"}, {"name": "z", "kind": "z", "f": [1, 2], "mag": [1, 2]}]
    q = Project.from_dict(p.to_dict())
    assert len(q.references) == 1 and q.references[0]["offset_db"] == 1.5     # bad records dropped, not fatal
    assert Project.from_dict({}).references == []


def test_measured_curve_on_the_graphs(tmp_path):
    """A measured FRD goes in the project from the graph menu, is lined up with the run's level, drawn on the SPL
    graph only (not on impedance), and removed again; each edit marks the project changed."""
    import os
    import shutil
    import sys
    from pathlib import Path
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim.project.io import ProjectDocument
    from speakersim_app.analysis.graph_panel import GraphPanel
    from speakersim_app.analysis.session import AnalysisSession
    ex = Path(__file__).resolve().parents[2] / "app" / "speakersim_app" / "examples" / "sealed_10" / "sealed_10.ssim"
    shutil.copy(ex, tmp_path / "s.ssim")
    s = AnalysisSession()
    s.set_document(ProjectDocument.open(tmp_path / "s.ssim"))
    edits = []
    s.projectEdited.connect(lambda: edits.append(1))
    A = s.datasets()[0].A
    frd = tmp_path / "meas.frd"
    f = np.geomspace(20, 400, 80)
    frd.write_text("\n".join(f"{x:.3f} {y - 4.0:.3f} 0" for x, y in
                             zip(f, np.interp(np.log(f), np.log(A["freqs"]), A["frequency"]["spl"]))))
    s.doc.project.references.append(reference.load(frd))
    p = GraphPanel(s, "spl")
    p.align_references(quiet=True)
    assert s.doc.project.references[0]["offset_db"] == pytest.approx(4.0, abs=0.1) and edits
    p.redraw()
    names = [c.name for c in p._spec.curves]
    assert any(n.startswith("Measured: meas") for n in names)
    p.set_graph("z")
    assert not any(c.name.startswith("Measured") for c in p._spec.curves)
    p.remove_references()
    assert s.doc.project.references == [] and len(edits) == 2
