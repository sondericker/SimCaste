"""Exports for other tools (post/exchange.py): VituixCAD driver sets."""
import warnings

import numpy as np
import pytest

from speakersim.drivers import DriverLibrary
from speakersim.geometry import wizard_design as wd
from speakersim.post import exchange, reference
from speakersim.post.response import spl

LIB = DriverLibrary()


@pytest.fixture(scope="module")
def two_way(tmp_path_factory):
    """A 2-way passive-radiator box (woofer, tweeter, two radiators) run in the Instant engine, with an active
    crossover: every kind of source an export has to handle."""
    from speakersim.project import ProjectDocument, pipeline
    from speakersim.project.design_edit import wizard_crossover
    from speakersim.project.model import DriverInstance, EnclosureSpec, Project
    d, t = LIB.get("generic-12-woofer"), LIB.get("generic-1in-dome-tweeter")
    c = wd.recommended("passive", d)
    c.tweeter_id, c.xo_freq = t.id, wd.recommended_xo(d, t)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        params, insts, _ = wd.build(c, d, t)
    drivers = [DriverInstance(**i) for i in insts]
    p = Project(name="xchg", enclosure=EnclosureSpec(kind="wizard", params=params), drivers=drivers)
    p.crossover = wizard_crossover(c, drivers, LIB) or {}
    p.crossover["type"] = "active"
    for ch in p.crossover["channels"]:
        ch.pop("network", None)
    p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave = 20, 20000, 12
    p.sweep.engines = {**p.sweep.engines, "preset": "instant"}
    doc = ProjectDocument(p)
    rec = pipeline.run(doc, name="t", lib=LIB)
    return doc, rec.id, tmp_path_factory.mktemp("vcad")


def test_vituixcad_files_round_trip(two_way):
    doc, rid, out = two_way
    files = exchange.write_vituixcad(doc, rid, out, lib=LIB, step=10)
    names = {f.name for f in files}
    assert "README.txt" in names and "Woofer.zma" in names and "Tweeter.zma" in names
    assert not any(n.startswith("Radiator") for n in names)          # radiators are in the drivers' responses
    for lab in ("Woofer", "Tweeter"):
        for a in (-180, -90, -10, 0, 10, 90, 180):
            for plane in ("hor", "ver"):
                assert f"{lab} {plane} {a}.frd" in names
    resp = exchange.driver_responses(doc, rid, LIB)
    r = resp["Woofer"]
    k30 = int(np.argmin(np.abs(r["angles"] - 30)))
    for fname, p in (("Woofer hor 0.frd", r["on_axis"]), ("Woofer hor 30.frd", r["horizontal"][k30]),
                     ("Woofer ver 30.frd", r["vertical"][k30])):
        rec = reference.load(out / fname, kind="spl")
        assert rec["f"] == pytest.approx(r["freqs"], rel=1e-5)
        assert np.max(np.abs(np.asarray(rec["mag"]) - spl(p))) < 0.01
        dphi = (np.asarray(rec["phase"]) - np.degrees(np.angle(p)) + 180) % 360 - 180
        assert np.max(np.abs(dphi)) < 0.1
    z = reference.load(out / "Woofer.zma", kind="z")
    assert np.max(np.abs(np.asarray(z["mag"]) / np.abs(r["drivers"]["Woofer"]["impedance"]) - 1)) < 1e-4
    assert "set X, Y and Z to 0" in (out / "README.txt").read_text(encoding="utf-8")


def test_exported_drivers_sum_to_the_system_response(two_way):
    """Superposition: each driver alone at 2.83 V, through its crossover channel's voltage transfer, adds up to
    the whole speaker (radiators included) within 0.05 dB."""
    from speakersim.project.pipeline import crossover_setup, evaluate_run
    doc, rid, _ = two_way
    resp = exchange.driver_responses(doc, rid, LIB)
    system = evaluate_run(doc, rid, LIB)
    f = system["freqs"]
    rec = next(r for r in doc.project.runs if r.id == rid)
    from speakersim.project.model import Project
    insts = Project.from_dict({**rec.snapshot, "runs": []}).drivers
    drives, _ = crossover_setup(doc.project, insts)
    total = np.zeros(len(f), complex)
    for inst, dr in zip(insts, drives):
        if inst.label in resp:
            total += dr.to_drive().complex_voltage(f) / 2.83 * resp[inst.label]["on_axis"]
    ok = np.abs(system["on_axis"]) > 1e-3 * np.abs(system["on_axis"]).max()
    assert np.max(np.abs(spl(total[ok]) - spl(system["on_axis"][ok]))) < 0.05


def _balloon(h_db, v_db, f=np.array([100.0, 1000.0])):
    """A synthetic evaluated run: orbit levels per angle (dB), zero phase, every 5 degrees."""
    from speakersim.constants import P_REF
    ang = np.arange(-180.0, 180.0, 5.0)
    amp = lambda db: (10 ** (np.asarray(db, float) / 20) * P_REF)[:, None] * np.ones(len(f))  # noqa: E731
    H, V = amp([h_db(a) for a in ang]), amp([v_db(a) for a in ang])
    return {"freqs": f, "angles": ang, "horizontal": H, "vertical": V, "on_axis": H[list(ang).index(0.0)],
            "sphere": None}


def _pavg(levels):
    return 10 * np.log10(np.mean([10 ** (x / 10) for x in levels]))


def test_cea2034_definitions_on_a_synthetic_balloon():
    """Uniform balloon: every curve equals the level and both DIs are 0. A balloon with a level per angle: the
    Listening Window and Early Reflections match the CTA-2034-A position lists worked out by hand."""
    c = exchange.cea2034_curves(_balloon(lambda a: 80.0, lambda a: 80.0))
    for k in ("On Axis", "Listening Window", "Early Reflections", "Sound Power", "Estimated In-Room Response"):
        assert c[k] == pytest.approx(80.0, abs=1e-9), k
    assert c["Sound Power DI"] == pytest.approx(0.0, abs=1e-9) and c["Early Reflections DI"] == pytest.approx(0.0, abs=1e-9)
    hd = lambda a: 90.0 - abs(((a + 180) % 360) - 180) / 10        # noqa: E731  falls 1 dB per 10 degrees
    vd = lambda a: 90.0 - abs(a) / 5 if abs(a) <= 90 else 60.0      # noqa: E731
    c = exchange.cea2034_curves(_balloon(hd, vd))
    lw = _pavg([90, vd(10), vd(-10)] + [hd(a) for a in (10, -10, 20, -20, 30, -30)])
    groups = [_pavg([vd(-20), vd(-30), vd(-40)]), _pavg([vd(40), vd(50), vd(60)]),
              _pavg([90] + [hd(a) for a in (10, -10, 20, -20, 30, -30)]),
              _pavg([hd(a) for a in (40, 50, 60, 70, 80, -40, -50, -60, -70, -80)]),
              _pavg([hd(90), hd(-90), hd(180)])]
    assert c["Listening Window"] == pytest.approx(lw, abs=1e-9)
    assert c["Early Reflections"] == pytest.approx(_pavg(groups), abs=1e-9)
    assert c["Early Reflections DI"] == pytest.approx(lw - _pavg(groups), abs=1e-9)
    pir = 10 * np.log10(0.12 * 10 ** (lw / 10) + 0.44 * 10 ** (_pavg(groups) / 10)
                        + 0.44 * 10 ** (c["Sound Power"] / 10))
    assert c["Estimated In-Room Response"] == pytest.approx(pir, abs=1e-9)


def test_cea2034_csv_round_trip_and_missing_angles(tmp_path):
    res = _balloon(lambda a: 85.0 - abs(a) / 20, lambda a: 85.0 - abs(a) / 10)
    path = exchange.write_cea2034_csv(res, tmp_path / "spin.csv")
    back = exchange.read_cea2034_csv(path)
    c = exchange.cea2034_curves(res)
    assert set(back) == {"Frequency", *exchange.CEA_COLUMNS}
    for k in back:
        assert back[k] == pytest.approx(c[k], abs=1e-4), k
    coarse = dict(res, angles=np.arange(-180.0, 180.0, 15.0))
    assert "10 degrees" in exchange.cea2034_check(coarse)
    with pytest.raises(ValueError):
        exchange.cea2034_curves(coarse)


def test_wav_impulse_reproduces_the_transfer_function(two_way, tmp_path):
    """The FFT of the exported WAV (times its scale) equals the simulated on-axis response within 0.05 dB from the
    bottom of the run to 0.8 of the top (above that it is tapered on purpose)."""
    from scipy.io import wavfile
    from speakersim.project.pipeline import evaluate_run
    doc, rid, _ = two_way
    res = evaluate_run(doc, rid, LIB)
    files = exchange.write_wav_impulses(res, tmp_path, fs=48000, remove_delay=True, angles=(0, 30))
    assert {f.name for f in files} >= {"impulse on axis 48k.wav", "impulse hor 30 48k.wav", "impulses.txt"}
    fs, h = wavfile.read(tmp_path / "impulse on axis 48k.wav")
    assert fs == 48000 and h.dtype == np.float32 and np.max(np.abs(h)) == pytest.approx(0.5, rel=1e-6)
    _, scale, info = exchange.impulse_for_wav(res["freqs"], res["on_axis"], 48000, True)
    f = np.asarray(res["freqs"])
    band = (f >= f[0]) & (f <= 0.8 * min(f[-1], 0.45 * fs))
    n = np.arange(len(h)) - info["t0_samples"]
    H = (np.exp(-2j * np.pi * np.outer(f[band], n) / fs) @ (h.astype(float) * scale)) / fs
    want = res["on_axis"][band] * np.exp(2j * np.pi * f[band] * info["bulk_delay_s"])
    loud = spl(want) > spl(want).max() - 30          # not inside the radiator's notch, where dB means nothing
    assert np.max(np.abs(spl(H) - spl(want))[loud]) < 0.05
