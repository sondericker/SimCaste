"""Parameter sweeps: the parameter list, variants that keep drivers attached, and a real 2-step sweep."""
import numpy as np
import pytest

from speakersim.geometry import wizard
from speakersim.project import ProjectDocument, example_ported_sub
from speakersim.project import param_sweep as ps
from speakersim.project.examples import paraflex_top


def test_sweepable_lists_paraflex_parameters():
    p = paraflex_top()
    paths = {x["path"]: x for x in ps.sweepable(p)}
    assert "enclosure.params.paraflex.htr_length" in paths
    assert paths["enclosure.params.inner.2"]["label"] == "Inside depth"
    assert paths["enclosure.params.paraflex.folds"]["kind"] == "count"
    assert "enclosure.params.type" not in paths


def test_variant_keeps_driver_on_its_panel_and_axis_on_the_front():
    p = paraflex_top()
    path = "enclosure.params.paraflex.htr_length"
    old = ps.get_value(p.to_dict(), path)
    v = ps.variant(p, path, old + 0.05)
    m = wizard.mounts(v.enclosure.params)[0]
    assert np.allclose(v.drivers[0].center, m["center"], atol=1e-9)  # the driver moved with its panel
    assert ps.get_value(p.to_dict(), path) == old  # the original project is untouched
    # a deeper box moves the front: the listening-axis reference follows it
    v2 = ps.variant(p, "enclosure.params.inner.2", p.enclosure.params["inner"][2] + 0.1)
    assert abs(v2.sweep.ref[2] - wizard.frame(v2.enclosure.params)["baffle_z_outer"]) < 1e-9
    assert v2.runs == []


def test_values_and_counts():
    assert ps.values(0.1, 0.3, 3) == pytest.approx([0.1, 0.2, 0.3])
    assert ps.values(1, 5, 9, "count") == [1.0, 2.0, 3.0, 4.0, 5.0]


@pytest.mark.slow
def test_sweep_job_runs_every_step():
    from speakersim.project.jobs import ParamSweepJob
    p = example_ported_sub()
    p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave = 25.0, 100.0, 3
    p.mesh.f_max = 120.0
    p.sweep.snap_freqs = [50.0]
    doc = ProjectDocument(p)
    path = "enclosure.params.port.fb"
    vals = [30.0, 40.0, 48.0]  # 30 Hz needs a port longer than the box: skipped, not fatal
    job = ParamSweepJob(doc, path, vals, [f"fb = {v:g}" for v in vals], workers=4)
    job.start()
    last = job.wait(timeout=900)
    assert [r.name for r in doc.project.runs] == ["fb = 40", "fb = 48"]
    assert last.name == "fb = 48"
    assert doc.project.runs[0].snapshot["enclosure"]["params"]["port"]["fb"] == 40.0
