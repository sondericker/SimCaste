import json
import zipfile

import numpy as np
import pytest

from speakersim.geometry import wizard
from speakersim.project import DriveSpec, Project, ProjectDocument, example_ported_sub


def test_roundtrip(tmp_path):
    p = example_ported_sub()
    p.drivers[0].drive = DriveSpec(voltage=5.0, polarity=-1, hp=["lr", 4, 25.0])
    p.sweep.snap_freqs = [40.0, 80.0]
    doc = ProjectDocument(p)
    doc.save(tmp_path / "a.ssim")
    doc2 = ProjectDocument.open(tmp_path / "a.ssim")
    assert doc2.project.to_dict() == p.to_dict()
    assert doc2.project.drivers[0].drive.to_drive().hp == ("lr", 4, 25.0)


def test_unknown_keys_ignored_and_newer_version_rejected():
    d = example_ported_sub().to_dict()
    d["future_field"] = 1
    d["sweep"]["future_sweep_option"] = True
    assert Project.from_dict(d).sweep.f_max == d["sweep"]["f_max"]
    d["version"] = 999
    with pytest.raises(ValueError):
        Project.from_dict(d)


def test_assets_are_copied_in(tmp_path):
    cad = tmp_path / "box.stl"
    cad.write_text("solid x\nendsolid x\n")
    doc = ProjectDocument()
    name = doc.add_asset(cad)
    doc.save(tmp_path / "b.ssim")
    cad.unlink()  # project must not depend on the original file
    doc2 = ProjectDocument.open(tmp_path / "b.ssim")
    assert doc2.asset_path(name).read_text().startswith("solid")


def test_zip_slip_rejected(tmp_path):
    bad = tmp_path / "bad.ssim"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("project.json", json.dumps(Project().to_dict()))
        z.writestr("../evil.txt", "x")
    with pytest.raises(ValueError):
        ProjectDocument.open(bad)


def test_wizard_port_tuning():
    params, _ = wizard.ported_sub_example()
    info = wizard.describe(params)
    assert info["fb"] == pytest.approx(38.0, rel=1e-3)
    assert info["port_fits"]
    assert 0.055 < info["net_volume"] < 0.061
