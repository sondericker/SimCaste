"""SOFA (AES69 FreeFieldDirectivityTF) and CLF2 text exports: structure against the conventions, round trips, and
synthetic monopole / dipole balloons whose DI and beamwidths are known in closed form."""
import numpy as np
import pytest

from speakersim.post import directivity as dv


def synth_run(kind="monopole", n_sphere=1500, f=None):
    """A fake evaluate() result for an ideal source at the origin (pressure at 1 m, 1 Pa on axis)."""
    f = np.geomspace(20, 20000, 300) if f is None else f
    ang = np.arange(-180, 180, 5.0)
    a = np.radians(ang)
    hor = np.c_[np.cos(a), np.sin(a), 0 * a]
    ver = np.c_[np.cos(a), 0 * a, np.sin(a)]
    sph = dv.fibonacci_local(n_sphere)

    def pat(d):
        g = np.ones(len(d)) if kind == "monopole" else d[:, 0]
        return g[:, None] * np.exp(-1j * 2 * np.pi * f / 343.2)[None, :] * np.ones((1, len(f)))
    return {"freqs": f, "angles": ang, "on_axis": pat(np.array([[1.0, 0, 0]]))[0], "horizontal": pat(hor),
            "vertical": pat(ver), "sphere": pat(sph), "planes": [], "solid_angle": 4 * np.pi}


@pytest.mark.parametrize("kind,di,width", [("monopole", 0.0, 360.0), ("dipole", 10 * np.log10(3), 120.0)])
def test_clf_round_trip_di_and_beamwidth(tmp_path, kind, di, width):
    res = synth_run(kind)
    out = dv.clf_from_res(res, tmp_path / "s.txt", model=f"Synthetic {kind}")
    raw = (tmp_path / "s.txt").read_bytes()
    assert raw.startswith(b"<CLF2>") and b"\r\n" in raw and raw.rstrip().endswith(b"<CLF2END>")
    back = dv.read_clf_text(out["path"])
    assert back["bands"][0] == 50 and back["bands"][-1] == 16000      # run ends at 20 kHz: top full band 16 kHz
    assert back["balloon"].shape == (len(back["bands"]), 72, 37)
    assert back["phase"].shape == back["balloon"].shape
    f = back["fields"]
    assert f["MINBAND"] == ["50"] and f["RADIATION"] == ["<fullsphere>"]
    assert len(f["SENSITIVITY"]) == len(back["bands"]) and len(f["AXIAL-SPECTRUM"]) == 30
    # 1 Pa on axis at 2.83 V (the run's default) = 93.98 dB
    assert float(f["SENSITIVITY"][10]) == pytest.approx(93.98, abs=0.05)
    assert np.allclose([float(v) for v in f["SENSITIVITY-PHASE"]], 0, atol=0.5)    # 1 m flight time removed
    for b in (0, 12, len(back["bands"]) - 1):
        m = dv.balloon_metrics(back["balloon"][b])
        assert m["di"] == pytest.approx(di, abs=0.1)
        assert m["hor"] == pytest.approx(width, abs=2.0)
        assert m["ver"] == pytest.approx(width, abs=2.0)


def test_clf_grid_orientation():
    g = dv.clf_grid()
    assert np.allclose(g[0, 0], [1, 0, 0]) and np.allclose(g[0, -1], [-1, 0, 0])
    assert np.allclose(g[0, 18], [0, 0, 1])          # arc 0 = top
    assert np.allclose(g[18, 18], [0, 1, 0])         # arc 90 = the speaker's left (+y)
    assert np.allclose(g[36, 18], [0, 0, -1])        # arc 180 = bottom


def test_clf_balloon_follows_asymmetry(tmp_path):
    """A source beaming to its left (+y) must show its louder side on arc 90, not 270."""
    res = synth_run("monopole")
    f = res["freqs"]
    a = np.radians(res["angles"])

    def gain(d):
        return (1.0 + 0.5 * d[:, 1])[:, None] * np.ones((1, len(f)))
    res["horizontal"] = gain(np.c_[np.cos(a), np.sin(a), 0 * a])
    res["vertical"] = gain(np.c_[np.cos(a), 0 * a, np.sin(a)])
    res["sphere"] = gain(dv.fibonacci_local(1500))
    res["on_axis"] = np.ones(len(f))
    fc, nom, mag, ph, _, _ = dv.clf_balloon(res, phase=False)
    assert mag[5, 18, 18] == pytest.approx(20 * np.log10(1.5), abs=0.1)
    assert mag[5, 54, 18] == pytest.approx(20 * np.log10(0.5), abs=0.2)


def test_clf_check_explains_missing_sphere():
    res = synth_run(n_sphere=0)
    res["sphere"] = np.zeros((0, len(res["freqs"])))
    msgs = dv.clf_check(res)
    assert any("full-sphere" in m for m in msgs)
    assert any("1000" in m for m in dv.clf_check(synth_run(n_sphere=256)))
    assert dv.clf_check(synth_run(n_sphere=1500)) == []


def test_sofa_structure_and_round_trip(tmp_path):
    res = synth_run("dipole", n_sphere=200, f=np.geomspace(50, 5000, 40))
    dirs, P, _ = dv.observation_set(res)
    path = dv.write_sofa(tmp_path / "d.sofa", res["freqs"], dirs, P, title="Synthetic dipole",
                         descriptions=["whole speaker"])
    assert dv.sofa_check(path) == []
    f, d2, P2 = dv.sofa_data(path)
    assert np.allclose(f, res["freqs"])
    assert np.allclose(d2, dirs, atol=1e-9)
    assert np.allclose(P2[0], P)
    s = dv.read_sofa(path)
    assert s["attrs"]["SOFAConventions"] == "FreeFieldDirectivityTF"
    assert s["dims"]["R"] == len(dirs) and s["dims"]["N"] == 40


def test_sofa_checker_catches_problems(tmp_path):
    import h5netcdf
    res = synth_run(n_sphere=50, f=np.geomspace(100, 1000, 5))
    dirs, P, _ = dv.observation_set(res)
    path = dv.write_sofa(tmp_path / "x.sofa", res["freqs"], dirs, P, title="t")
    with h5netcdf.File(str(path), "a") as h:
        h.attrs["DataType"] = "FIR"
        del h.attrs["License"]
        h.variables["ReceiverPosition"].attrs["Type"] = "cartesian"
    bad = dv.sofa_check(path)
    assert any("DataType" in b for b in bad) and any("License" in b for b in bad)
    assert any("ReceiverPosition:Type" in b for b in bad)


def test_sofa_verified_by_reference_api(tmp_path):
    sofar = pytest.importorskip("sofar")
    res = synth_run(n_sphere=100, f=np.geomspace(100, 1000, 8))
    dirs, P, _ = dv.observation_set(res)
    path = dv.write_sofa(tmp_path / "r.sofa", res["freqs"], dirs, P, title="t", descriptions=["x"])
    s = sofar.read_sofa(str(path), verify=True)
    assert s.GLOBAL_SOFAConventions == "FreeFieldDirectivityTF"
    assert np.allclose(np.asarray(s.Data_Real)[0], P.real)


def test_room_runs_refused():
    res = synth_run(n_sphere=10)
    res["planes"] = [{"normal": [0, 0, 1]}]
    with pytest.raises(ValueError):
        dv.observation_set(res)


@pytest.fixture(scope="module")
def two_way():
    """The 2-way active test box of test_exchange (Instant engine: quick), with a denser sphere."""
    import warnings
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry import wizard_design as wd
    from speakersim.project import ProjectDocument, pipeline
    from speakersim.project.design_edit import wizard_crossover
    from speakersim.project.model import DriverInstance, EnclosureSpec, Project
    lib = DriverLibrary()
    d, t = lib.get("generic-12-woofer"), lib.get("generic-1in-dome-tweeter")
    c = wd.recommended("passive", d)
    c.tweeter_id, c.xo_freq = t.id, wd.recommended_xo(d, t)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        params, insts, _ = wd.build(c, d, t)
    drivers = [DriverInstance(**i) for i in insts]
    p = Project(name="dir", enclosure=EnclosureSpec(kind="wizard", params=params), drivers=drivers)
    p.crossover = wizard_crossover(c, drivers, lib) or {}
    p.crossover["type"] = "active"
    for ch in p.crossover["channels"]:
        ch.pop("network", None)
    p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave = 20, 20000, 6
    p.sweep.engines = {**p.sweep.engines, "preset": "instant"}
    p.sweep.sphere_points = 600
    doc = ProjectDocument(p)
    rec = pipeline.run(doc, name="t", lib=lib)
    return doc, rec.id, lib


def test_project_exports(two_way, tmp_path):
    doc, rid, lib = two_way
    path = dv.write_sofa_run(doc, rid, tmp_path / "p.sofa", lib=lib, per_driver=True)
    assert dv.sofa_check(path) == []
    f, dirs, P = dv.sofa_data(path)
    assert P.shape[0] == 3 and P.shape[1] == len(dirs) > 600     # whole speaker, woofer alone, tweeter alone
    assert np.allclose(dirs[0], [1, 0, 0])
    out = dv.write_clf_run(doc, rid, tmp_path / "p.txt", lib=lib)
    back = dv.read_clf_text(out["path"])
    assert back["fields"]["TYPE"][0] == "<active>"
    assert back["balloon"].shape[1:] == (72, 37)
    assert np.all(np.isfinite(back["balloon"]))
    lo = dv.balloon_metrics(back["balloon"][0])           # 50 Hz: nearly omnidirectional
    hi = dv.balloon_metrics(back["balloon"][-1])          # top band: the tweeter beams
    assert lo["di"] < 2.0 and hi["di"] > lo["di"] + 3
