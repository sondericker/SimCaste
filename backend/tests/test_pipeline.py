"""End to end: project -> worker process -> stored run -> reopen -> instant re-evaluation."""
import numpy as np
import pytest

from speakersim.post.response import spl
from speakersim.project import ProjectDocument, example_ported_sub
from speakersim.project.jobs import SimulationJob
from speakersim.project.pipeline import evaluate_run


@pytest.mark.slow
def test_job_runs_saves_and_reevaluates(tmp_path):
    p = example_ported_sub()
    p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave = 20.0, 120.0, 3
    p.mesh.f_max = 150.0
    p.sweep.snap_freqs = [50.0]
    doc = ProjectDocument(p)
    stages = set()
    job = SimulationJob(doc, name="smoke", workers=4)
    job.start()
    rec = job.wait(timeout=600, on_message=lambda m: stages.add(m[1]) if m[0] == "progress" else None)
    assert {"mesh", "solve", "save"} <= stages
    assert rec.name == "smoke" and rec.timings["ndofs"] > 0
    doc.save(tmp_path / "s.ssim")

    doc2 = ProjectDocument.open(tmp_path / "s.ssim")
    assert [r.id for r in doc2.project.runs] == [rec.id]
    sw = doc2.load_run(rec.id)
    assert sw.snap_fields.shape[0] == 1
    base = evaluate_run(doc2, rec.id)
    # change the drive level: curves update without a new FEM solve
    doc2.project.drivers[0].drive.gain_db = -6.0
    quieter = evaluate_run(doc2, rec.id)
    d = spl(base["on_axis"]) - spl(quieter["on_axis"])
    assert np.allclose(d, 6.0, atol=1e-6)


def test_job_reports_errors():
    p = example_ported_sub()
    p.drivers[0].driver_id = "no-such-driver"
    job = SimulationJob(ProjectDocument(p), workers=1)
    job.start()
    with pytest.raises(RuntimeError, match="KeyError"):
        job.wait(timeout=120)
