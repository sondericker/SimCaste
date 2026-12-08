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


def test_old_measurements_survive_open_and_save(tmp_path):
    """Measurement was removed after 0.3; a project that has measurements must not lose them on open and save."""
    d = example_ported_sub().to_dict()
    d["measurements"] = [{"id": "m1", "name": "Measurement 1", "created": "2026-12-01T10:00:00+00:00", "fs": 48000}]
    d["measure_settings"] = {"level_offset_db": 3.0}
    old = tmp_path / "old.ssim"
    with zipfile.ZipFile(old, "w") as z:
        z.writestr("project.json", json.dumps(d))
        z.writestr("measurements/m1/ir.npz", b"data")
    doc = ProjectDocument.open(old)
    doc.save(tmp_path / "resaved.ssim")
    with zipfile.ZipFile(tmp_path / "resaved.ssim") as z:
        assert z.read("measurements/m1/ir.npz") == b"data"
        saved = json.loads(z.read("project.json"))
    assert saved["legacy"]["measurements"] == d["measurements"]
    assert saved["legacy"]["measure_settings"] == d["measure_settings"]
    assert Project.from_dict(saved).legacy == saved["legacy"]   # stays put on later saves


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
