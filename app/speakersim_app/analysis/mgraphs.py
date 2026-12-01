"""Graphs for acoustic measurements (MLS captures and imported impulse responses).

They read the "measure" section that speakersim.measure.analysis adds to the dataset; the shared frequency, phase and
time-domain graphs (phase, group delay, step, ETC, waterfalls) are reused unchanged from graphs.py.
"""
from __future__ import annotations

import numpy as np

from .graphs import XY, Curve, Dashboard, GraphDef, Map, Surface3D


def _M(ds):
    M = ds.A.get("measure")
    if M is None:
        raise LookupError("not a measurement")
    return M


def _fmt_ms(x):
    return f"{x:.2f} ms" if x < 10 else f"{x:.1f} ms"


# ------------------------------------------------------------------ summary
def g_m_dashboard(ds, o):
    M = _M(ds)
    meta = M["meta"]
    st = meta.get("settings", {})
    g = M["gate"]
    cards = []
    snr = M["snr_db"]
    cards.append(("Signal to noise", f"{snr:.1f}", "dB", "good" if snr >= 60 else ("usable" if snr >= 40 else
                                                                                    "low: raise the level or average more")))
    if "peak_dbfs" in meta:
        pk = meta["peak_dbfs"]
        cards.append(("Input peak", f"{pk:.1f}", "dBFS", "CLIPPED: lower the level or the mic gain" if meta.get("clipped")
                      else ("good" if -20 <= pk <= -3 else ("low: raise the gain" if pk < -20 else "close to clipping"))))
    cards.append(("Gate", f"{g['length_ms']:.2f}", "ms",
                  ("auto: ends at the first reflection" if g["reflection_found"] else "auto: no reflection found")
                  if g["auto"] else "manual"))
    cards.append(("Valid from", f"{g['valid_lo']:.0f}", "Hz", "the gated response is reliable above this"))
    if meta.get("reference"):
        tof = meta.get("tof_ms", M["onset_ms"])
        cards.append(("Time of flight", f"{tof:.2f}", "ms", f"≈ {tof * 0.343:.2f} m to the microphone"))
    else:
        cards.append(("Arrival delay", f"{M['onset_ms']:.1f}", "ms", "includes the sound card's latency"))
    rt = M["rt"]
    best = next(((k, rt[k]) for k in ("T30", "T20", "EDT") if np.isfinite(rt.get(k, np.nan))), None)
    if best:
        cards.append((f"Reverberation ({best[0]})", f"{best[1]:.2f}", "s", f"decay range {rt['range_db']:.0f} dB"))
    cards.append(("Noise floor", f"{M['noise_floor_db']:.0f}", "dB", "re the impulse peak, end of the period"))
    if st and st.get("method") == "sweep":
        cards.append(("Log sweep", f"{st.get('sweep_s', 0):.1f}", "s", f"{st.get('sweep_f1', 0):.0f} Hz – "
                      f"{st.get('sweep_f2', 0) / 1000:.1f} kHz × {st.get('averages')} at {st.get('level_dbfs', 0):.0f} dBFS"))
    elif st:
        L = (1 << int(st.get("order", 16))) - 1
        cards.append(("MLS", f"2^{st.get('order')}−1", "", f"{L / M['fs']:.2f} s × {st.get('averages')} averages at "
                                                            f"{st.get('level_dbfs', 0):.0f} dBFS"))
    if meta.get("derived"):
        how = {"average": f"{'RMS' if meta.get('method') == 'rms' else 'Vector'} average of {len(meta.get('from', []))}",
               "merge": f"near/far merge at {meta.get('splice_hz', 0):.0f} Hz"}.get(meta.get("source"), "derived")
        cards.append(("Combined", how, "", ", ".join(meta.get("from", []))
                      + (" · phase is minimum phase" if meta.get("min_phase") else "")))
    if "thd" in M:
        band = (M["thd"]["f"] >= 200) & (M["thd"]["f"] <= 5000)
        if band.any() and np.isfinite(M["thd"]["thd_pct"][band]).any():
            cards.append(("THD 200 Hz – 5 kHz", f"{np.nanmax(M['thd']['thd_pct'][band]):.2f}", "% max",
                          f"median {np.nanmedian(M['thd']['thd_pct'][band]):.2f} %"))
    cards.append(("Sample rate", f"{M['fs'] / 1000:.1f}", "kHz", meta.get("in_name", meta.get("file", ""))))
    cards.append(("Level", "SPL" if M.get("spl_calibrated") else "relative", "",
                  "calibrated with an acoustic calibrator" if M.get("spl_calibrated")
                  else "0 dB = full-scale transfer; calibrate SPL in Settings ▸ Audio"))
    for lvl, msg in M.get("checks", []):
        if lvl != "ok":
            cards.insert(0, ("⚠ Check" if lvl == "warn" else "✖ Problem", "", "", msg))
    return Dashboard(cards, note="Measurement quality at a glance")


# ------------------------------------------------------------------ frequency
def g_m_spl(ds, o):
    M = _M(ds)
    f = ds.A["freqs"]
    F = ds.A["frequency"]
    cs = [Curve("Gated (quasi-anechoic)", f, F["spl"], 0, 2.6, db=True, fill=True)]
    cs.append(Curve("In room (ungated)", f, M["spl_full"], 3, 1.2, "dash", db=True, main=False))
    if "noise_spl" in M:
        cs.append(Curve("Noise after averaging", f, M["noise_spl"], 6, 1.0, "dot", db=True, main=False))
    if "sim" in M:
        sm = M["sim"]
        cs.append(Curve(f"Simulated: {sm['label']} ({sm['offset_db']:+.1f} dB)", sm["f"], sm["spl"], 2, 1.6,
                        "dash", db=True, main=False))
    vlo = M["gate"]["valid_lo"]
    shade = [(f[0], vlo, "below the gate's frequency limit", None)] if vlo > f[0] else []
    ref = "SPL (calibrated)" if M.get("spl_calibrated") else "0 dB = full-scale transfer"
    return XY(cs, "SPL" if M.get("spl_calibrated") else "Level", "dB", shade=shade,
              note=f"Gate {_fmt_ms(M['gate']['length_ms'])} · valid above {vlo:.0f} Hz · {ref}")


def g_m_thd(ds, o):
    M = _M(ds)
    if "thd" not in M:
        raise LookupError("needs a log-sweep measurement")
    D = M["thd"]
    f = D["f"]
    cs = [Curve("THD", f, D["thd_pct"], 0, 2.6)]
    for i, (k, y) in enumerate(sorted(D["h"].items())):
        cs.append(Curve(f"H{k}", f, y, i + 2, 1.4, None if k <= 3 else "dash", main=False))
    hl = [(1.0, "1 %", None), (0.1, "0.1 %", None)]
    return XY(cs, "Distortion", "%", hlines=hl,
              note="Harmonic distortion vs the fundamental frequency, from the log sweep (at the measurement level)")


def g_m_snr(ds, o):
    M = _M(ds)
    f = ds.A["freqs"]
    if "noise_spl" not in M:
        raise LookupError("needs 2 or more averages")
    cs = [Curve("Response (in room)", f, M["spl_full"], 0, 2.2, db=True),
          Curve("Noise left after averaging", f, M["noise_spl"], 6, 1.6, db=True)]
    return XY(cs, "Level", "dB", note="The gap between the curves is the signal-to-noise ratio at each frequency")


# ------------------------------------------------------------------ time
def g_m_impulse(ds, o):
    M = _M(ds)
    T = ds.A["time"]
    t = T["t"] * 1e3
    g = M["gate"]
    xmax = max(3 * g["length_ms"], 8.0)
    keep = t <= xmax
    on, peak = M["onset"], M["peak"]
    n0 = on + int(round(t[0] * M["fs"] / 1e3))
    win = M["window"][n0:n0 + len(t)][keep]
    cs = [Curve("Impulse response", t[keep], T["impulse"][keep], 0, 1.8),
          Curve("Gate window", t[keep], win, 3, 1.2, "dash", main=False)]
    vl = [(0.0, "onset", None), (g["length_ms"], "gate end", None)]
    return XY(cs, "Amplitude", None, xlog=False, xlabel="Time (ms)", vlines=vl,
              note=f"Normalised to the peak; the dashed curve is the gate (peak at {(peak - on) / M['fs'] * 1e3:.2f} ms)")


def g_m_ir_db(ds, o):
    M = _M(ds)
    t = M["ir_t"] * 1e3
    keep = t >= -2.0
    cs = [Curve("Envelope (dB re peak)", t[keep], M["ir_db"][keep], 0, 1.2)]
    hl = [(M["noise_floor_db"], f"noise floor {M['noise_floor_db']:.0f} dB", None)]
    vl = [(M["gate"]["length_ms"], "gate end", None)]
    return XY(cs, "Level re peak", "dB", xlog=False, xlabel="Time (ms)", hlines=hl, vlines=vl, yrange=(-100, 3),
              note="The whole measured period: direct sound, reflections, room decay and the noise floor")


def g_m_schroeder(ds, o):
    M = _M(ds)
    t = M["schroeder_t"] * 1e3
    rt = M["rt"]
    txt = " · ".join(f"{k} {rt[k]:.2f} s" for k in ("EDT", "T20", "T30") if np.isfinite(rt.get(k, np.nan)))
    return XY([Curve("Schroeder decay", t, M["schroeder_db"], 0, 2.2)], "Decay", "dB", xlog=False,
              xlabel="Time (ms)", hlines=[(-5.0, "−5", None), (-25.0, "−25 (T20)", None), (-35.0, "−35 (T30)", None)],
              yrange=(max(-70.0, float(np.min(M["schroeder_db"])) - 3), 2),
              note=("Backward-integrated energy decay. " + txt) if txt else "Backward-integrated energy decay")


def g_m_rt60(ds, o):
    M = _M(ds)
    bands = M["rt_bands"]
    if not bands:
        raise LookupError("no octave bands within the sample rate")
    fc = np.array(sorted(bands), float)
    cs = []
    for i, k in enumerate(("T30", "T20", "EDT")):
        y = np.array([bands[int(c)][k] for c in fc])
        if np.isfinite(y).any():
            cs.append(Curve(k, fc, y, i, 2.2 if k == "T30" else 1.5, None if k == "T30" else "dash"))
    if not cs:
        raise LookupError("the decay is too short or too noisy for reverberation times")
    return XY(cs, "Reverberation time", "s", note="Octave bands (63 Hz – 8 kHz); gaps = not enough decay range")


def g_m_spectrogram(ds, o):
    M = _M(ds)
    if "spec_db" not in M:
        raise LookupError("response too short")
    return Map(M["spec_f"], M["spec_t_ms"], M["spec_db"], "Time (ms)", "dB re max", levels=(-50, 0),
               note="Short-time spectra (~6 ms windows): how each frequency starts and dies away")


def g_m_spec3d(ds, o):
    M = _M(ds)
    if "spec_db" not in M:
        raise LookupError("response too short")
    return Surface3D(M["spec_f"], M["spec_t_ms"], M["spec_db"], "Time (ms)", "dB re max", span=50.0,
                     contours=(-20.0, -40.0),
                     note="Spectrogram as a 3D landscape: ridges that run toward the back are resonances that keep "
                          "ringing")


MEASURE_CATALOG: list[GraphDef] = [
    GraphDef("m_dashboard", "Measurement summary", "Summary", g_m_dashboard, "dashboard",
             "SNR, level, gate, delay, reverberation", needs="measure"),
    GraphDef("m_spl", "Frequency response", "Frequency response", g_m_spl,
             blurb="Gated and in-room response, noise, simulation", needs="measure"),
    GraphDef("m_snr", "Signal vs noise", "Frequency response", g_m_snr, blurb="What the averaging left behind",
             needs="measure"),
    GraphDef("m_thd", "Harmonic distortion", "Distortion", g_m_thd, blurb="THD and H2-H5 (log sweep)",
             needs="measure"),
    GraphDef("m_impulse", "Impulse response (gated)", "Time domain", g_m_impulse, blurb="With the gate window",
             needs="measure"),
    GraphDef("m_ir_db", "Impulse envelope (dB)", "Time domain", g_m_ir_db, blurb="Reflections and the noise floor",
             needs="measure"),
    GraphDef("m_schroeder", "Energy decay (Schroeder)", "Room decay", g_m_schroeder, blurb="EDT, T20, T30",
             needs="measure"),
    GraphDef("m_rt60", "Reverberation time (RT60)", "Room decay", g_m_rt60, blurb="Per octave band", needs="measure"),
    GraphDef("m_spectrogram", "Spectrogram", "Time–frequency", g_m_spectrogram, "map", "Short-time spectra",
             needs="measure"),
    GraphDef("m_spec3d", "Spectrogram (3D)", "3D", g_m_spec3d, "surface3d", "Time–frequency landscape",
             needs="measure"),
]

# what the Measure workspace offers: its own graphs plus the shared frequency / time-domain ones
MEASURE_LAYOUT = [
    ("Summary", ["m_dashboard"]),
    ("Frequency response", ["m_spl", "phase", "phase_u", "gd", "m_snr"]),
    ("Distortion", ["m_thd"]),
    ("Time domain", ["m_impulse", "step", "etc", "m_ir_db"]),
    ("Decay", ["csd", "csd_map", "m_schroeder", "m_rt60"]),
    ("Time–frequency", ["m_spectrogram"]),
    ("3D", ["csd3d", "m_spec3d"]),
]
MEASURE_PRESETS = {
    "Overview": ["m_dashboard", "m_spl", "m_impulse", "csd"],
    "Frequency & phase": ["m_spl", "phase", "gd", "m_snr"],
    "Distortion (sweep)": ["m_dashboard", "m_spl", "m_thd", "m_impulse"],
    "Time domain": ["m_impulse", "step", "etc", "m_ir_db"],
    "Room acoustics": ["m_ir_db", "m_schroeder", "m_rt60", "m_spectrogram"],
    "3D": ["csd3d", "m_spec3d"],
}
