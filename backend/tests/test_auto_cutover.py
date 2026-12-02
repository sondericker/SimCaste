"""Automatic 3D cut-over by box type, and projects saved without one."""
from speakersim.geometry import wizard
from speakersim.project import Project, estimate
from speakersim.project.model import EnclosureSpec


def _proj(params):
    return Project(enclosure=EnclosureSpec(kind="wizard", params=params))


def test_auto_cutover_by_box_type():
    assert estimate.auto_fem_fmax(Project()) == 250.0
    assert estimate.auto_fem_fmax(_proj(wizard.ported_sub_example()[0])) == 250.0
    assert estimate.auto_fem_fmax(_proj(wizard.tl_example()[0])) == 500.0
    assert estimate.suggested(_proj(wizard.tl_example()[0]))["fem_fmax"] == 500.0
    assert estimate.suggested(_proj(wizard.tl_example()[0]), fem_fmax=800.0)["fem_fmax"] == 800.0


def test_old_files_get_the_automatic_cutover_but_saved_values_stay():
    d = _proj(wizard.tl_example()[0]).to_dict()
    d["sweep"].pop("fem_fmax")
    assert Project.from_dict(d).sweep.fem_fmax == 500.0
    d["sweep"]["fem_fmax"] = 1000.0
    assert Project.from_dict(d).sweep.fem_fmax == 1000.0
