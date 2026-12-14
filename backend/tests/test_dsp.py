"""Active DSP blocks (crossover/dsp.py): every block against its analytic response, the export to digital biquads
(generic text and miniDSP layouts) re-imported against the analog prototype (within 0.05 dB below 0.4 fs), FIR
import, and the DSP chain inside the crossover evaluation and the 3D-run drives."""
import json

import numpy as np
import pytest
from scipy import signal

from speakersim.crossover import dsp

F = np.geomspace(10, 40000, 2000)


def _db(h):
    return 20 * np.log10(np.abs(h))


def _at(b, f):
    return dsp.block_tf(b, np.array([float(f)]))[0]


def test_eq_shelves_and_simple_filters_analytic():
    peq = dict(dsp.new_block("peq"), fc=1000.0, gain_db=-6.0, q=3.0)
    assert _db(_at(peq, 1000)) == pytest.approx(-6.0, abs=1e-9)
    assert abs(_db(_at(peq, 20))) < 0.01 and abs(_db(_at(peq, 40000))) < 0.01
    # bandwidth: the RBJ peaking EQ's gain is the geometric mean (in dB: half) at the band edges f0 (1 +- 1/2Q)
    lo = dict(dsp.new_block("low_shelf"), fc=200.0, gain_db=6.0, q=0.707)
    assert _db(_at(lo, 1.0)) == pytest.approx(6.0, abs=1e-3)
    assert _db(_at(lo, 200)) == pytest.approx(3.0, abs=1e-9)       # half the shelf gain at fc
    assert abs(_db(_at(lo, 20000))) < 1e-3
    hi = dict(dsp.new_block("high_shelf"), fc=4000.0, gain_db=-4.0, q=0.707)
    assert _db(_at(hi, 4000)) == pytest.approx(-2.0, abs=1e-9)
    assert _db(_at(hi, 1e6)) == pytest.approx(-4.0, abs=1e-3) and abs(_db(_at(hi, 10))) < 1e-3
    for t in ("lp1", "hp1"):
        assert _db(_at(dict(dsp.new_block(t), fc=500.0), 500)) == pytest.approx(-10 * np.log10(2), abs=1e-9)
    assert _db(_at(dict(dsp.new_block("lp2"), fc=500.0, q=1 / np.sqrt(2)), 500)) == pytest.approx(
        -10 * np.log10(2), abs=1e-9)
    assert abs(_at(dict(dsp.new_block("hp2"), fc=500.0, q=2.0), 500)) == pytest.approx(2.0, rel=1e-12)
    assert abs(_at(dict(dsp.new_block("notch"), fc=500.0, q=2.0), 500)) < 1e-12
    for t, ph in (("ap1", -90.0), ("ap2", -180.0)):
        b = dict(dsp.new_block(t), fc=800.0)
        h = dsp.block_tf(b, F)
        assert np.allclose(np.abs(h), 1.0)
        assert abs(np.degrees(np.angle(_at(b, 800))) % 360 - ph % 360) < 1e-6


def test_linkwitz_transform_moves_the_box_alignment():
    """A closed box is a 2nd-order high pass (f0, Q0); with the transform it becomes exactly (fp, Qp)."""
    f0, q0, fp, qp = 50.0, 0.9, 28.0, 0.6
    b = dict(dsp.new_block("lt"), f0=f0, q0=q0, fp=fp, qp=qp)
    box = dsp.block_tf(dict(dsp.new_block("hp2"), fc=f0, q=q0), F)
    target = dsp.block_tf(dict(dsp.new_block("hp2"), fc=fp, q=qp), F)
    assert np.allclose(box * dsp.block_tf(b, F), target, rtol=1e-10, atol=1e-14)
    assert _db(_at(b, 0.01)) == pytest.approx(40 * np.log10(f0 / fp), abs=1e-3)   # the low-frequency boost


@pytest.mark.parametrize("kind,order", [("bw", 1), ("bw", 2), ("bw", 3), ("bw", 5), ("bw", 8), ("lr", 2),
                                        ("lr", 4), ("lr", 8), ("bessel", 2), ("bessel", 3), ("bessel", 6)])
def test_crossover_blocks_match_reference_designs(kind, order):
    fc = 1800.0
    w = 2 * np.pi * fc
    for high in (False, True):
        h = dsp.block_tf(dict(dsp.new_block("xover"), fc=fc, kind=kind, order=order, high=high), F)
        btype = "high" if high else "low"
        if kind == "bessel":
            bb, aa = signal.bessel(order, w, btype, analog=True, norm="mag")
        elif kind == "bw":
            bb, aa = signal.butter(order, w, btype, analog=True)
        else:
            b1, a1 = signal.butter(order // 2, w, btype, analog=True)
            bb, aa = np.polymul(b1, b1), np.polymul(a1, a1)
        ref = signal.freqs(bb, aa, 2 * np.pi * F)[1]
        assert np.max(np.abs(h / ref - 1)) < 1e-9
        assert _db(_at(dict(dsp.new_block("xover"), fc=fc, kind=kind, order=order, high=high), fc)) == \
            pytest.approx(-6.0206 if kind == "lr" else -3.0103, abs=1e-3)
    if kind == "lr":        # Linkwitz-Riley: low + high sum flat (in phase for orders 4, 8; 2 needs a flip)
        lp = dsp.block_tf(dict(dsp.new_block("xover"), fc=fc, kind=kind, order=order, high=False), F)
        hp = dsp.block_tf(dict(dsp.new_block("xover"), fc=fc, kind=kind, order=order, high=True), F)
        s = lp + (-hp if order % 4 == 2 else hp)
        assert np.allclose(np.abs(s), 1.0, atol=1e-9)
    with pytest.raises(ValueError):
        dsp.analog_sections(dict(dsp.new_block("xover"), kind="lr", order=3))


def test_delay_gain_polarity_fir_and_bypass():
    f = np.array([100.0, 1000.0])
    assert np.allclose(dsp.block_tf(dict(dsp.new_block("delay"), delay_s=1e-3), f), np.exp(-2j * np.pi * f * 1e-3))
    assert np.allclose(dsp.block_tf(dict(dsp.new_block("gain"), gain_db=6.0), f), 10 ** 0.3)
    assert np.allclose(dsp.block_tf(dsp.new_block("polarity"), f), -1.0)
    # an FIR that is a pure 5-sample delay at 48 kHz
    fir = dict(dsp.new_block("fir"), taps=[0, 0, 0, 0, 0, 1.0], fs=48000.0)
    assert np.allclose(dsp.block_tf(fir, f), np.exp(-2j * np.pi * f * 5 / 48000.0))
    off = dict(dsp.new_block("peq"), gain_db=12.0, on=False)
    assert np.allclose(dsp.block_tf(off, F), 1.0)
    chain = [dict(dsp.new_block("gain"), gain_db=-3.0), dict(dsp.new_block("lp2"), fc=300.0)]
    assert np.allclose(dsp.chain_tf(chain, F), dsp.block_tf(chain[0], F) * dsp.block_tf(chain[1], F))
    assert dsp.edges([dict(dsp.new_block("xover"), fc=80.0, high=True), dict(dsp.new_block("lp2"), fc=2000.0),
                      dict(dsp.new_block("xover"), fc=2500.0, high=False)]) == (80.0, 2000.0)
    json.dumps(chain)


def _gate_blocks():
    out = []
    for fc in (30.0, 100.0, 1000.0, 3000.0, 8000.0, 15000.0):
        out += [dict(dsp.new_block("peq"), fc=fc, gain_db=6.0, q=2.0), dict(dsp.new_block("peq"), fc=fc,
                                                                            gain_db=-8.0, q=5.0),
                dict(dsp.new_block("low_shelf"), fc=fc), dict(dsp.new_block("high_shelf"), fc=fc),
                dict(dsp.new_block("lp1"), fc=fc), dict(dsp.new_block("hp1"), fc=fc),
                dict(dsp.new_block("lp2"), fc=fc, q=1.2), dict(dsp.new_block("hp2"), fc=fc, q=0.6),
                dict(dsp.new_block("notch"), fc=fc, q=2.0),
                dict(dsp.new_block("xover"), fc=fc, kind="lr", order=8, high=False),
                dict(dsp.new_block("xover"), fc=fc, kind="bw", order=5, high=True),
                dict(dsp.new_block("xover"), fc=fc, kind="bessel", order=4, high=False)]
    out.append(dict(dsp.new_block("lt"), f0=45.0, q0=1.0, fp=25.0, qp=0.707))
    return out


@pytest.mark.parametrize("fs", dsp.SAMPLE_RATES)
def test_exported_biquads_match_the_analog_prototype(fs):
    """The plan's gate: coefficients exported and read back equal the analog prototype within 0.05 dB below
    0.4 fs (in the tolerance band: 0.05 dB in the top 20 dB of the response, the same absolute band below)."""
    worst = 0.0
    for b in _gate_blocks():
        exp = dsp.export_biquads([b], fs)
        for text in (dsp.format_text(exp), dsp.format_minidsp(exp)):
            back = dsp.parse_biquads(text, fs)
            assert len(back["biquads"]) == len(exp["biquads"])
            c = dsp.biquad_check([b], back)
            worst = max(worst, c["max_db"])
            assert c["ok"], (b, c)
        for q in exp["biquads"]:            # stable
            assert np.all(np.abs(np.roots(q["a"])) < 1.0)
    assert worst < 0.05


def test_plain_bilinear_would_fail_the_gate():
    """Why the export refines the coefficients: the pre-warped bilinear transform alone misses by far more."""
    b = dict(dsp.new_block("hp2"), fc=10000.0, q=0.6)
    num, den = dsp.analog_sections(b)[0]
    bz, az = dsp._bilinear_prewarped(num, den, 48000.0, 10000.0)
    plain = {"fs": 48000.0, "biquads": [{"b": bz, "a": az}], "gain_db": 0.0, "invert": False, "delay_s": 0.0}
    assert dsp.biquad_check([b], plain)["max_db"] > 0.5
    assert dsp.biquad_check([b], dsp.export_biquads([b], 48000.0))["ok"]


def test_chain_export_with_trims_and_allpass():
    chain = [dict(dsp.new_block("xover"), fc=2200.0, kind="lr", order=4, high=True),
             dict(dsp.new_block("peq"), fc=6000.0, gain_db=-2.5, q=1.5), dict(dsp.new_block("ap2"), fc=1500.0),
             dict(dsp.new_block("gain"), gain_db=-4.0), dsp.new_block("polarity"),
             dict(dsp.new_block("delay"), delay_s=0.25e-3)]
    exp = dsp.export_biquads(chain, 96000)
    assert exp["gain_db"] == -4.0 and exp["invert"] and exp["delay_s"] == pytest.approx(0.25e-3)
    back = dsp.parse_biquads(dsp.format_text(exp, "Tweeter"), 96000)
    assert back["gain_db"] == pytest.approx(-4.0) and back["invert"]
    assert back["delay_s"] == pytest.approx(0.25e-3, rel=1e-6)
    c = dsp.biquad_check(chain, back)
    assert c["ok"] and c["max_phase_deg"] < 6.0       # minimum-phase match: ~5 deg at most in the audio band
    mini = dsp.format_minidsp(exp)
    assert mini.startswith("biquad1,\nb0=") and "a1=" in mini


def test_fir_import(tmp_path):
    from scipy.io import wavfile
    taps = np.zeros(64)
    taps[3] = 0.5
    taps[4] = 0.25
    wavfile.write(str(tmp_path / "f.wav"), 96000, taps.astype(np.float32))
    r = dsp.read_fir(tmp_path / "f.wav")
    assert r["fs"] == 96000 and np.allclose(r["taps"], taps)
    (tmp_path / "f.txt").write_text("# fs = 44100\n0.5\n0.25, 0.125\n")
    r = dsp.read_fir(tmp_path / "f.txt")
    assert r["fs"] == 44100 and r["taps"] == [0.5, 0.25, 0.125]


def test_dsp_in_the_crossover_and_the_3d_drives():
    from speakersim.crossover import system
    from speakersim.project import DriverInstance, Project
    from speakersim.project.io import ProjectDocument
    from speakersim.project.pipeline import crossover_setup
    f = np.geomspace(20, 20000, 300)
    blocks = [dict(dsp.new_block("xover"), fc=2000.0, kind="lr", order=4, high=False),
              dict(dsp.new_block("peq"), fc=900.0, gain_db=-3.0, q=2.0)]
    xo = {"enabled": True, "voltage": 2.83, "channels": [
        {"name": "Low", "drivers": ["a"], "hp": None, "lp": None, "gain_db": -1.0, "delay_s": 0.0, "polarity": 1,
         "dsp": blocks}]}
    src = {"Low": {"p": np.full(len(f), 0.02, complex), "Z": np.full(len(f), 6.0, complex)}}
    res = system.evaluate(xo, src, f)
    assert np.allclose(res["channels"]["Low"]["H"], dsp.chain_tf(blocks, f) * 10 ** (-1 / 20))
    z = dict(center=[0, 0, 0], axis=[0, 0, 1])
    p = Project(drivers=[DriverInstance(id="a", label="W", driver_id="x", **z)])
    p.crossover = xo
    drives, _ = crossover_setup(p, p.drivers)
    assert drives[0].dsp == blocks
    v = drives[0].to_drive().complex_voltage(f)
    assert np.allclose(v, 2.83 * 10 ** (-1 / 20) * dsp.chain_tf(blocks, f))
    # a passive crossover has one amplifier and no DSP per channel
    p.crossover = dict(xo, type="passive")
    assert crossover_setup(p, p.drivers)[0][0].dsp is None
    # stored in the project file
    p.crossover = xo
    back = Project.from_dict(json.loads(json.dumps(p.to_dict())))
    assert back.crossover["channels"][0]["dsp"] == blocks
    assert ProjectDocument   # (the .ssim stores project.to_dict())
