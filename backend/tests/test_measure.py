"""MLS measurement: sequence properties, exact deconvolution, averaging, gating, room decay, files, storage and the
Measure workspace. No test plays or records audio."""
import os
import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.signal import butter, sosfilt, sosfreqz

APP = Path(__file__).resolve().parents[2] / "app"
sys.path.insert(0, str(APP))
FS = 48000


def _speaker(n=2 ** 16 - 1, start=300, refl_ms=None, refl_gain=0.45, rt=None, noise=1e-5, seed=3):
    """Band-limited 'speaker' impulse response, optionally with a reflection, a reverberant tail and noise."""
    rng = np.random.default_rng(seed)
    sos = np.vstack([butter(2, 60, "high", fs=FS, output="sos"), butter(2, 15000, "low", fs=FS, output="sos")])
    d = np.zeros(n); d[start] = 1.0
    h = sosfilt(sos, d)
    if refl_ms:
        h = h + refl_gain * np.roll(h, int(refl_ms * 1e-3 * FS))
    if rt:
        t = np.arange(n) / FS
        tail = rng.standard_normal(n) * np.exp(-6.9 * t / rt) * 0.03
        tail[:start + int(0.008 * FS)] = 0
        h = h + sosfilt(sos, tail)
    return h + noise * rng.standard_normal(n), sos


# ------------------------------------------------------------------ MLS maths
@pytest.mark.parametrize("order", range(10, 19))
def test_mls_is_maximal_with_spike_autocorrelation(order):
    from speakersim.measure import mls
    s = mls.sequence(order)
    L = len(s)
    assert L == 2 ** order - 1 and s.sum() == -1
    R = np.fft.irfft(np.abs(np.fft.rfft(s)) ** 2, L)
    assert np.isclose(R[0], L) and np.allclose(R[1:], -1.0)


def test_deconvolution_is_exact_with_latency_and_averaging():
    from speakersim.measure import mls
    rng = np.random.default_rng(1)
    n = 14
    h = np.zeros(400); h[37] = 1.0; h[38] = -0.4; h[120] = 0.25
    h[121:400] = 0.02 * rng.standard_normal(279) * np.exp(-np.arange(279) / 60)
    x = mls.stimulus(n, averages=8, preroll=1, level_dbfs=0).astype(float)
    y = np.convolve(x, h)[:len(x)]
    lat = 523
    y = np.concatenate([np.zeros(lat), y])[:len(x)]
    H, _ = mls.measure_from_recording(y, n, 1, 8)
    assert np.abs(np.roll(H, -lat)[:400] - h).max() < 1e-12
    assert np.abs(np.roll(H, -lat)[400:]).max() < 1e-12
    # averaging lowers uncorrelated noise by ~10 log10(A) dB, and the noise estimate tracks it
    yn = y + 0.05 * rng.standard_normal(len(y))
    H1, _ = mls.measure_from_recording(yn, n, 1, 1)
    H8, N8 = mls.measure_from_recording(yn, n, 1, 8)
    e1 = np.sqrt(np.mean(np.roll(H1, -lat)[1000:] ** 2))
    e8 = np.sqrt(np.mean(np.roll(H8, -lat)[1000:] ** 2))
    assert 6.0 < 20 * np.log10(e1 / e8) < 13.0
    est = np.sqrt(np.mean(N8[1000:] ** 2))
    assert abs(20 * np.log10(est / e8)) < 3.0


def test_stimulus_and_bad_arguments():
    from speakersim.measure import mls
    x = mls.stimulus(12, averages=3, preroll=1, level_dbfs=-6, fade_ms=10)
    assert len(x) == 5 * (2 ** 12 - 1) and np.isclose(np.abs(x).max(), 10 ** (-6 / 20), atol=1e-6)
    with pytest.raises(ValueError):
        mls.sequence(9)
    with pytest.raises(ValueError):
        mls.deconvolve(np.zeros(100), 10)
    with pytest.raises(ValueError):
        mls.split_periods(np.zeros(100), 10, 1, 4)


# ------------------------------------------------------------------ analysis
@pytest.mark.parametrize("refl_ms", [2.5, 4.2, 9.0])
def test_auto_gate_stops_before_the_reflection_and_recovers_the_speaker(refl_ms):
    from speakersim.measure.analysis import analyze_measurement
    h, sos = _speaker(refl_ms=refl_ms)
    A = analyze_measurement(h, FS)
    G = A["measure"]["gate"]
    assert G["reflection_found"] and 0.7 * refl_ms < G["length_ms"] < refl_ms
    f = A["freqs"]
    true = 20 * np.log10(np.abs(sosfreqz(sos, worN=f, fs=FS)[1]))
    band = (f > 1.5 * G["valid_lo"]) & (f < 12000)
    assert np.abs(A["frequency"]["spl"][band] - true[band]).max() < 1.0


def test_no_reflection_uses_a_20_ms_gate_and_manual_gate_works():
    from speakersim.measure.analysis import Gate, MeasureOptions, analyze_measurement
    h, _ = _speaker()
    G = analyze_measurement(h, FS)["measure"]["gate"]
    assert not G["reflection_found"] and abs(G["length_ms"] - 20.0) < 0.1
    G2 = analyze_measurement(h, FS, opts=MeasureOptions(gate=Gate(auto=False, length_ms=7.5)))["measure"]["gate"]
    assert abs(G2["length_ms"] - 7.5) < 0.05 and abs(G2["valid_lo"] - 1000 / 7.5) < 1


def test_reverberation_time_and_decay_range_rule():
    from speakersim.measure.analysis import analyze_measurement
    h, _ = _speaker(rt=0.35)
    M = analyze_measurement(h, FS)["measure"]
    assert abs(M["rt"]["T20"] - 0.35) < 0.04 and abs(M["rt"]["T30"] - 0.35) < 0.04
    mids = [M["rt_bands"][fc]["T20"] for fc in (500, 1000, 2000, 4000)]
    assert all(abs(x - 0.35) < 0.06 for x in mids)
    noisy, _ = _speaker(rt=0.35, noise=1e-3)
    Mn = analyze_measurement(noisy, FS)["measure"]
    assert Mn["rt"]["range_db"] < 35 and np.isnan(Mn["rt"]["T20"]) and np.isnan(Mn["rt"]["T30"])


def test_shared_layout_mic_cal_offset_and_sim_overlay():
    from speakersim.measure.analysis import MeasureOptions, analyze_measurement
    h, _ = _speaker(refl_ms=6.0)
    base = analyze_measurement(h, FS)
    for k in ("spl", "phase_deg", "phase_unwrapped_deg", "group_delay_ms", "excess_phase_deg"):
        assert base["frequency"][k].shape == base["freqs"].shape
    for k in ("t", "impulse", "step", "etc", "csd", "csd_f", "csd_t_ms"):
        assert k in base["time"]
    cal = [(20, 0.0), (1000, 0.0), (10000, 3.0), (20000, 3.0)]
    A = analyze_measurement(h, FS, opts=MeasureOptions(level_offset_db=94.0, mic_cal=cal),
                            sim_overlay=(base["freqs"], base["frequency"]["spl"] - 20, "sim"))
    f = A["freqs"]
    d = A["frequency"]["spl"] - base["frequency"]["spl"]
    assert np.allclose(d[f < 900], 94.0, atol=0.01) and np.allclose(d[(f > 10500) & (f < 19000)], 91.0, atol=0.01)
    assert abs(A["measure"]["sim"]["offset_db"] - 114.0) < 0.5


# ------------------------------------------------------------------ files and storage
def test_wav_frd_and_calibration_files(tmp_path):
    from speakersim.measure import fileio
    h, _ = _speaker(n=4800)
    fileio.save_wav_ir(tmp_path / "ir.wav", h, FS)
    ir, fs = fileio.load_wav_ir(tmp_path / "ir.wav")
    assert fs == FS and np.allclose(ir / np.abs(ir).max(), h / np.abs(h).max(), atol=1e-6)
    fileio.save_frd(tmp_path / "r.frd", [100, 1000], [80.0, 85.0], [10.0, -20.0], "t")
    rows = [ln.split() for ln in (tmp_path / "r.frd").read_text().splitlines() if not ln.startswith("*")]
    assert [[float(x) for x in r] for r in rows] == [[100.0, 80.0, 10.0], [1000.0, 85.0, -20.0]]
    (tmp_path / "mic.txt").write_text('"Sens Factor =-1.2dB, SERNO: 700"\n20 -1.5 0\n1000 0.0 0\n20000 2.1 0\n')
    assert fileio.parse_cal(tmp_path / "mic.txt") == [(20.0, -1.5), (1000.0, 0.0), (20000.0, 2.1)]
    (tmp_path / "silent.wav").write_bytes(b"")
    with pytest.raises(Exception):
        fileio.load_wav_ir(tmp_path / "silent.wav")


def test_measurements_save_load_and_delete(tmp_path):
    from speakersim.project import Project, ProjectDocument
    doc = ProjectDocument(Project(name="m"))
    h, _ = _speaker(n=2047)
    a = doc.project.new_measurement(fs=FS, meta={"peak_dbfs": -9.0}, gate={"auto": False, "length_ms": 5.0})
    b = doc.project.new_measurement(fs=FS)
    doc.save_measurement(a, h, h * 0.01)
    doc.save_measurement(b, h * 2, None)
    doc.delete_measurement(b.id)
    doc.save(tmp_path / "p.ssim")
    d2 = ProjectDocument.open(tmp_path / "p.ssim")
    assert [m.name for m in d2.project.measurements] == [a.name]
    m = d2.project.measurements[0]
    assert m.gate["length_ms"] == 5.0 and m.meta["peak_dbfs"] == -9.0
    ir, noise = d2.load_measurement(m.id)
    assert np.allclose(ir, h) and np.allclose(noise, h * 0.01)
    import zipfile
    assert not any(b.id in n for n in zipfile.ZipFile(tmp_path / "p.ssim").namelist())


def test_capture_settings_are_checked_without_audio():
    from speakersim.measure import capture
    s = capture.CaptureSettings(order=9)
    with pytest.raises(capture.CaptureError):
        capture.check(s)
    s = capture.CaptureSettings(level_dbfs=3.0)
    with pytest.raises(capture.CaptureError):
        capture.check(s)
    assert capture.duration_s(capture.CaptureSettings(order=16, averages=4, preroll=1)) == pytest.approx(
        6 * (2 ** 16 - 1) / 48000)


# ------------------------------------------------------------------ the workspace
def test_measure_workspace_draws_every_graph():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from speakersim.project import Project, ProjectDocument
    from speakersim_app.analysis.graph_panel import GraphPanel
    from speakersim_app.analysis.mgraphs import MEASURE_LAYOUT
    from speakersim_app.measure.workspace import MeasureWorkspace
    ws = MeasureWorkspace()
    doc = ProjectDocument(Project(name="m"))
    ws.set_document(doc)
    h, _ = _speaker(refl_ms=4.0, rt=0.3, noise=2e-4)
    ws._add("Woofer", h, h * 0.0 + 1e-5, FS, {"peak_dbfs": -9.0, "settings": {"order": 16, "averages": 4,
                                                                             "level_dbfs": -20}}, "capture")
    h2, _ = _speaker(refl_ms=5.5, seed=9)
    ws._add("Woofer 2", h2, None, FS, {"source": "import"}, "import")
    assert len(doc.project.measurements) == 2 and ws.session.primary == doc.project.measurements[-1].id
    ws.session.set_overlays([doc.project.measurements[0].id])
    bad = []
    for _, ids in MEASURE_LAYOUT:
        for gid in ids:
            p = GraphPanel(ws.session, gid, layout=MEASURE_LAYOUT)
            p.set_graph(gid)
            app.processEvents()
            if "failed" in (p.note.text() + p.readout.text()).lower():
                bad.append(gid)
            p.close()
    assert not bad, bad
    ws.g_auto.setChecked(False)
    ws.g_len.setValue(3.0)
    assert ws.session.record(ws.session.primary).gate["auto"] is False
    assert abs(ws.session.primary_analysis()["measure"]["gate"]["length_ms"] - 3.0) < 0.05


def test_microphone_library_and_per_measurement_calibration(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)   # noqa: F841
    QSettings.setDefaultFormat(QSettings.IniFormat)              # keep the test out of the user's real settings
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path))
    from speakersim.measure import fileio
    from speakersim.project import Project, ProjectDocument
    from speakersim_app.measure import mics
    from speakersim_app.measure.workspace import MeasureWorkspace
    (tmp_path / "umik.txt").write_text('"Sens Factor =-1.378dB, SERNO: 7001234"\n20 0 0\n1000 0 0\n10000 3 0\n20000 3 0\n')
    cal = fileio.read_cal_file(tmp_path / "umik.txt")
    assert cal["sens_db"] == -1.378 and cal["serial"] == "7001234"
    mics.add({"name": "UMIK-1 7001234", "cal": cal["points"], "file": "umik.txt", "sens_db": cal["sens_db"],
              "serial": cal["serial"]})
    assert [m["name"] for m in mics.load()] == ["UMIK-1 7001234"]
    ws = MeasureWorkspace()
    doc = ProjectDocument(Project(name="m"))
    ws.set_document(doc)
    h, _ = _speaker(refl_ms=8.0)
    ws._add("flat", h, None, FS, {}, "import")
    flat = ws.session.primary_analysis()["frequency"]["spl"].copy()
    ws.mic_combo.setCurrentIndex(ws.mic_combo.findData("UMIK-1 7001234"))
    rec = ws.session.record(ws.session.primary)
    assert rec.meta["mic"]["name"] == "UMIK-1 7001234" and mics.last() == "UMIK-1 7001234"
    A = ws.session.primary_analysis()
    f = A["freqs"]
    assert np.allclose((flat - A["frequency"]["spl"])[(f > 10500) & (f < 19000)], 3.0, atol=0.01)
    ws._add("second", h, None, FS, {}, "import")                 # new measurements use the last microphone
    assert ws.session.record(ws.session.primary).meta["mic"]["name"] == "UMIK-1 7001234"
    mics.remove("UMIK-1 7001234")                                # the measurement keeps its copy
    ws._fill_mics()
    assert "stored in this measurement" in ws.mic_combo.currentText()


def test_quality_checks_catch_common_measurement_problems():
    from speakersim.measure import mls
    from speakersim.measure.analysis import analyze_measurement
    n = 2 ** 14 - 1
    rng = np.random.default_rng(1)
    sos = np.vstack([butter(2, 60, "high", fs=FS, output="sos"), butter(2, 15000, "low", fs=FS, output="sos")])
    d = np.zeros(n); d[600] = 1
    clean = sosfilt(sos, d) + 1e-5 * rng.standard_normal(n)

    def checks(h, noise=None, meta=None):
        return " ".join(m for _, m in analyze_measurement(h, FS, noise, meta=meta or {})["measure"]["checks"])
    assert checks(clean) == "No problems found."
    t = np.arange(n) / FS
    assert "time aliasing" in checks(clean + rng.standard_normal(n) * np.exp(-6.9 * t / 0.9) * 0.02)
    assert "inverted polarity" in checks(-clean)
    assert "two clocks" in checks(clean, meta={"in_name": "A", "out_name": "B"})
    assert "clipped" in checks(clean, meta={"clipped": True, "peak_dbfs": 0.0})
    x = mls.stimulus(14, 2, 1, 0).astype(float)
    y = np.clip(sosfilt(sos, x) * 1.5, -0.6, 0.6)                    # an overdriven amplifier
    H, N = mls.measure_from_recording(np.roll(y, 600), 14, 1, 2)
    assert "distortion" in checks(H, N)


def test_spl_calibration_offsets_the_levels():
    from speakersim.measure import capture
    from speakersim.measure.analysis import analyze_measurement
    h, _ = _speaker(refl_ms=6.0)
    rel = analyze_measurement(h, FS, meta={"settings": {"level_dbfs": -20.0}})
    k = capture.spl_constant(94.0, -30.0)                           # the calibrator read -30 dBFS: K = 124 dB
    cal = analyze_measurement(h, FS, meta={"settings": {"level_dbfs": -20.0}, "spl_k": k})
    assert k == 124.0 and cal["measure"]["spl_calibrated"] and not rel["measure"]["spl_calibrated"]
    assert np.allclose(cal["frequency"]["spl"] - rel["frequency"]["spl"], 104.0)   # K + stimulus level


# ------------------------------------------------------------------ log sweep
def _sweep_capture(a2=0.0, a3=0.0, repeats=2, level=-6.0, T=3.0):
    from speakersim.measure import sweep as S
    x, block = S.stimulus(20, 20000, T, FS, repeats=repeats, gap_s=0.5, level_dbfs=level)
    x = x.astype(float)
    y = x + a2 * x ** 2 + a3 * x ** 3
    sos = np.vstack([butter(2, 50, "high", fs=FS, output="sos"), butter(2, 16000, "low", fs=FS, output="sos")])
    y = sosfilt(sos, y)
    y = np.r_[np.zeros(321), y][:len(y)] + 1e-6 * np.random.default_rng(0).standard_normal(len(y))
    return S.deconvolve(y, 20, 20000, T, FS, repeats, block, level, n_ir=int(0.5 * FS)), sos


def test_sweep_recovers_the_linear_response():
    r, sos = _sweep_capture()
    d = np.zeros(8000); d[0] = 1
    h = sosfilt(sos, d)
    fl = np.fft.rfftfreq(65536, 1 / FS)
    e = 20 * np.log10(np.abs(np.fft.rfft(r["ir"], 65536)) / np.abs(np.fft.rfft(h, 65536)))
    band = (fl > 60) & (fl < 12000)
    assert np.abs(e[band]).max() < 0.1
    assert abs(r["lat"] - 321) <= 1


def test_sweep_measures_harmonic_distortion():
    from speakersim.measure import sweep as S
    r, _ = _sweep_capture(a2=0.1, a3=0.05)
    f = np.geomspace(200, 4000, 40)
    D = S.harmonic_distortion(r["ir"], r["harm"], FS, f, r["pre"], r["harm_pre"], 20000)
    A = 10 ** (-6 / 20)
    assert abs(np.nanmedian(D["h"][2]) / (100 * 0.1 * A / 2) - 1) < 0.05        # theory: a2 A / 2
    assert abs(np.nanmedian(D["h"][3]) / (100 * 0.05 * A ** 2 / 4) - 1) < 0.08  # theory: a3 A^2 / 4
    clean, _ = _sweep_capture()
    Dc = S.harmonic_distortion(clean["ir"], clean["harm"], FS, f, clean["pre"], clean["harm_pre"], 20000)
    assert np.nanmax(Dc["thd_pct"]) < 0.05


def test_sweep_settings_are_checked():
    from speakersim.measure import capture
    for bad in (dict(sweep_s=0.1), dict(sweep_f1=500, sweep_f2=200), dict(sweep_f2=30000, fs=48000)):
        with pytest.raises(capture.CaptureError):
            capture.check(capture.CaptureSettings(method="sweep", **bad))
    s = capture.CaptureSettings(method="sweep", sweep_s=5, sweep_gap_s=1, averages=3)
    assert capture.duration_s(s) == pytest.approx(18.2)


# ------------------------------------------------------------------ combining
def test_minimum_phase_merge_and_averages():
    from speakersim.measure import combine as C
    from speakersim.measure.analysis import Gate, MeasureOptions, analyze_measurement
    f = np.geomspace(10, 20000, 400)
    target = 85 - 12 * np.log2(np.maximum(60 / f, 1)) * (f < 60) + 3 * np.exp(-((np.log2(f / 1000)) ** 2) / 0.2)
    A = analyze_measurement(C.minimum_phase_ir(f, target, FS), FS, opts=MeasureOptions(gate=Gate(False, length_ms=300)))
    band = (A["freqs"] > 25) & (A["freqs"] < 15000)
    assert np.abs(A["frequency"]["spl"][band] - np.interp(A["freqs"][band], f, target)).max() < 0.2
    merged, off = C.merge_near_far(f, 70 + 0 * f, 80 + 0 * f, 300)
    assert abs(off - 10) < 1e-9 and np.allclose(merged, 80)
    assert abs(C.rms_average_db([np.array([80.0]), np.array([86.0])])[0] - 83.97) < 0.01
    d = np.zeros(4800); d[100] = 1
    base = sosfilt(butter(2, [80, 8000], "band", fs=FS, output="sos"), d)
    av = C.vector_average([base, np.roll(base, 37), np.roll(base, 211)])
    ref = np.roll(base, C.LEAD - C.onset_index(base))
    assert np.allclose(av[:3000], ref[:3000], atol=1e-9)
    with pytest.raises(ValueError):
        C.vector_average([base])


def test_workspace_average_merge_and_distortion_graph(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from speakersim.project import Project, ProjectDocument
    from speakersim_app.analysis.graph_panel import GraphPanel
    from speakersim_app.analysis.mgraphs import MEASURE_LAYOUT
    from speakersim_app.measure import combine_dialog, workspace
    ws = workspace.MeasureWorkspace()
    doc = ProjectDocument(Project(name="m"))
    ws.set_document(doc)
    h1, _ = _speaker(refl_ms=4.0)
    h2, _ = _speaker(refl_ms=6.0, seed=7)
    ws._add("pos 1", h1, None, FS, {}, "import")
    ws._add("pos 2", h2 * 1.2, None, FS, {}, "import")
    ids = [m.id for m in doc.project.measurements]

    class _Avg:
        def __init__(self, *a, **k):
            self.ids, self.method, self.use_gated, self.name = ids, "rms", True, "Avg"

        def exec(self):
            return True
    monkeypatch.setattr(combine_dialog, "AverageDialog", _Avg)
    ws.average()
    avg = doc.project.measurements[-1]
    assert avg.name == "Avg" and avg.meta["derived"] and avg.meta["min_phase"]
    _Avg.__init__ = lambda self, *a, **k: setattr(self, "__dict__", {"ids": ids, "method": "vector",
                                                                     "use_gated": True, "name": "Vec"})
    ws.average()
    assert doc.project.measurements[-1].meta["method"] == "vector"

    class _Merge:
        def __init__(self, *a, **k):
            self.near_id, self.far_id, self.splice_hz, self.name = ids[0], ids[1], 400.0, "Merged"

        def exec(self):
            return True
    monkeypatch.setattr(combine_dialog, "MergeDialog", _Merge)
    ws.merge()
    mg = doc.project.measurements[-1]
    assert mg.meta["source"] == "merge" and abs(mg.meta["splice_hz"] - 400) < 1e-9
    # a sweep capture with distortion: the THD graph draws and the summary reports it
    r, _ = _sweep_capture(a2=0.05)
    meta = {"settings": {"method": "sweep", "sweep_s": 3.0, "sweep_f1": 20, "sweep_f2": 20000, "averages": 2,
                         "level_dbfs": -6.0},
            "sweep": {"pre": int(r["pre"]), "harm_pre": int(r["harm_pre"]), "f1": 20.0, "f2": 20000.0}}
    ws._add("sweep", r["ir"], r["noise"], FS, meta, "capture", {"harm": r["harm"]})
    A = ws.session.primary_analysis()
    assert "thd" in A["measure"] and np.nanmedian(A["measure"]["thd"]["thd_pct"]) > 0.5
    bad = []
    for _, gids in MEASURE_LAYOUT:
        for gid in gids:
            p = GraphPanel(ws.session, gid, layout=MEASURE_LAYOUT)
            p.set_graph(gid)
            app.processEvents()
            if "failed" in (p.note.text() + p.readout.text()).lower():
                bad.append(gid)
            p.close()
    assert not bad, bad
    import tempfile
    with tempfile.TemporaryDirectory() as td:            # harmonic responses survive saving
        doc.save(Path(td) / "p.ssim")
        d2 = ProjectDocument.open(Path(td) / "p.ssim")
        assert d2.load_measurement_extras(d2.project.measurements[-1].id)["harm"].shape == r["harm"].shape
