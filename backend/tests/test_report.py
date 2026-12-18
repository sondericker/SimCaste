"""The PDF design report: it renders from a stored run and says how that run was simulated."""
import shutil
from pathlib import Path

from speakersim.post.report import simulation_facts, write_report
from speakersim.project.io import ProjectDocument
from speakersim.project.model import RunRecord

EXAMPLE = Path(__file__).resolve().parents[2] / "app" / "speakersim_app" / "examples" / "tl_10" / "tl_10.ssim"


def test_report_renders_from_an_example_run(tmp_path):
    src = tmp_path / "tl.ssim"
    shutil.copy(EXAMPLE, src)
    doc = ProjectDocument.open(src)
    out = write_report(doc, doc.project.runs[-1].id, str(tmp_path / "r.pdf"))
    data = Path(out).read_bytes()
    assert data.startswith(b"%PDF") and len(data) > 20_000


def test_simulation_facts_describe_a_transient_run():
    doc = ProjectDocument.open(EXAMPLE)
    snap = doc.project
    snap.sweep.engines = {"preset": "fdtd"}
    snap.sweep.f_min, snap.sweep.f_max = 40.0, 18000.0
    rec = RunRecord("x", "x", "now", {"h_max": 0.1, "tets": 1000},
                    {"hybrid": True, "fem_fmax": 400.0, "engines": ["fem", "fdtd"], "fdtd": True, "fdtd_top": 18000.0,
                     "fdtd_h": 0.002, "fdtd_cells": 1.8e7, "fdtd_gpu": True, "fdtd_window": 0.015, "fdtd_s": 250,
                     "seam_f": 379.0, "seam_db": 0.24, "overlap_db": 0.27, "overlap_lo": 239, "overlap_hi": 425,
                     "exterior": "dtn", "ndofs": 25000, "wall_s": 280})
    facts = simulation_facts(rec, snap, 107)
    rows = dict(facts["rows"])
    assert rows["Solver"].startswith("Transient")
    assert "379 Hz" in rows["Smart seam"] and "0.24 dB" in rows["Smart seam"]
    assert "NVIDIA GPU" in rows["Transient solver"]
    assert "Exact boundary" in rows["Outside air"]
    assert [b[0] for b in facts["bands"]] == ["fem", "fdtd"] and facts["cut"] == 379.0


def test_design_notes_get_their_own_page(tmp_path):
    from pypdf import PdfReader
    src = tmp_path / "tl.ssim"
    shutil.copy(EXAMPLE, src)
    doc = ProjectDocument.open(src)
    rid = doc.project.runs[-1].id
    doc.project.notes = ""
    n0 = len(PdfReader(write_report(doc, rid, str(tmp_path / "a.pdf"))).pages)
    doc.project.notes = "Bookshelf TL for a small office\n\nGoal: flat to 45 Hz, under 30 lb."
    r = PdfReader(write_report(doc, rid, str(tmp_path / "b.pdf")))
    assert len(r.pages) == n0 + 1
    text = r.pages[1].extract_text()
    assert "About this design" in text and "flat to 45 Hz" in text
