"""Analysis view options: reference distance, phase reference (time of flight) and the distortion graph."""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app"))

G = pytest.importorskip("speakersim_app.analysis.graphs")
from speakersim.constants import C0  # noqa: E402


def _o(d=1.0, ref="tof"):
    return SimpleNamespace(ref_distance=d, phase_ref=ref, show_contributions=False, polar_freqs=[])


def test_distance_scales_by_inverse_r():
    assert G._dist_db(_o(1.0)) == pytest.approx(0.0)
    assert G._dist_db(_o(2.0)) == pytest.approx(-6.0206, abs=1e-3)
    assert "far field" in G._dist_note(_o(2.0))


def test_phase_reference_shift():
    # the stored phase holds 1 m of flight time: 'tof' removes it, 'raw' adds the rest up to the shown distance
    assert G._shift_s(_o(1.0, "tof")) == pytest.approx(1.0 / C0)
    assert G._shift_s(_o(1.0, "raw")) == pytest.approx(0.0)
    assert G._shift_s(_o(2.0, "raw")) == pytest.approx(-1.0 / C0)
    assert "2.91 ms" in G._phase_note(_o(1.0, "raw"))


def _ds(results):
    return SimpleNamespace(A={"large_signal": results})


def _table(f, thd):
    f = np.asarray(f, float)
    return {"f": f.tolist(), "thd": list(thd), "harm_pct": [[None if t is None else t * 0.3, None if t is None else t * 0.9, 0.0, 0.0] for t in thd]}


def test_distortion_graph_needs_stored_results():
    gd = next(g for g in G.CATALOG if g.id == "thd")
    assert gd.needs == "distortion"
    assert not G.available(gd, _ds({}))
    with pytest.raises(LookupError):
        G.g_thd(_ds({}), _o())


def test_distortion_graph_curves():
    f = [20, 40, 80]
    res = {"sine_a": {"analysis": "sine", "spec": {"level": 20.0}, "sine": _table(f, [200.0, 5.0, None])},
           "levels_b": {"analysis": "levels",
                        "levels": [{"level": 5.0, "sine": _table(f, [3.0, 1.0, 0.5])},
                                   {"level": 40.0, "sine": _table(f, [80.0, 20.0, 2.0])}]}}
    ds = _ds(res)
    gd = next(g for g in G.CATALOG if g.id == "thd")
    assert G.available(gd, ds)
    xy = G.g_thd(ds, _o())
    names = [c.name for c in xy.curves]
    assert names[:3] == ["THD at 20 V", "H2 at 20 V", "H3 at 20 V"]
    assert "THD at 40 V (levels)" in names
    assert xy.yrange == (0, 50.0) and "Axis stops at 50 %" in xy.note   # 200 % far below tuning: axis capped
    assert np.isnan(xy.curves[0].y[2])                                   # missing values stay gaps


def test_waterfall_3d_is_in_time_domain():
    assert next(g for g in G.CATALOG if g.id == "csd3d").category == "Time domain"
