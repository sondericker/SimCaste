"""Every example definition builds valid geometry, mounts and probes (fast, no FEM)."""
import pytest

from speakersim.geometry import wizard
from speakersim.project import preflight
from speakersim.project.examples import EXAMPLES


@pytest.mark.parametrize("ex", EXAMPLES, ids=[e.id for e in EXAMPLES])
def test_example_definition(ex):
    p = ex.build(step_asset="model.step") if ex.import_route else ex.build()
    params = ex.params if ex.import_route else p.enclosure.params
    info = wizard.describe(params)
    if "port_fits" in info:
        assert info["port_fits"], f"{ex.id}: port does not fit"
    m = wizard.mounts(params)[0]
    from speakersim.drivers import DriverLibrary
    for d in p.drivers:
        # the cut-out (piston + 10 mm) must clear the panel edges, or netgen meets sliver faces
        assert m["max_radius"] >= DriverLibrary().get(d.driver_id).piston_radius + 0.012
    solid = wizard.build_solid(params)
    assert len(list(solid.solids)) >= 1
    assert not preflight.blocking(preflight.checks(p))
    if params["type"] == "paraflex":
        f_vent, f_res = info["fb"], info["f_quarter"]
        assert f_res > 1.5 * f_vent  # two distinct tunings, resonator above the vent
