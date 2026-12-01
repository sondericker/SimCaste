"""Playing the MLS and recording the response through the sound card (PortAudio via `sounddevice`).

Playback and recording run on one full-duplex stream, so they share a sample clock: the recorded periods line up
exactly with the stimulus (any fixed latency only delays the impulse response, it never smears it). An optional
loopback reference input (the output wired straight back into a second input) measures that latency so it can be
removed, which makes the time of flight, and so the microphone distance, meaningful.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field

import numpy as np

from . import mls, sweep


class CaptureError(RuntimeError):
    """A measurement could not be made (no device, silent input, ...). The message is meant for the user."""


@dataclass
class CaptureSettings:
    method: str = "mls"             # "mls" | "sweep" (logarithmic sine sweep, with harmonic distortion)
    fs: int = 48000
    order: int = 16                 # 2^16 - 1 = 65535 samples = 1.37 s per period at 48 kHz
    averages: int = 4
    preroll: int = 1
    level_dbfs: float = -12.0
    fade_ms: float = 30.0
    out_device: int | None = None   # PortAudio device index (None = system default)
    in_device: int | None = None
    out_channel: int = 1            # 1-based
    in_channel: int = 1
    ref_channel: int | None = None  # loopback reference input (1-based), or None
    sweep_s: float = 5.0            # sweep length
    sweep_f1: float = 20.0
    sweep_f2: float = 20000.0
    sweep_gap_s: float = 1.0        # silence after each sweep, for the room's decay

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CaptureResult:
    ir: np.ndarray
    noise: np.ndarray
    fs: int
    meta: dict = field(default_factory=dict)
    extras: dict = field(default_factory=dict)      # e.g. {"harm": (K, n) harmonic impulse responses}


def _sd():
    try:
        import sounddevice as sd
    except Exception as e:  # noqa: BLE001 - PortAudio missing or failed to load
        raise CaptureError(f"Audio input/output is not available on this computer ({e}).") from e
    return sd


def list_devices() -> dict:
    """{"inputs": [...], "outputs": [...], "default_in": i, "default_out": j}; each device a dict with index, name,
    channels and default sample rate."""
    sd = _sd()
    devs = sd.query_devices()
    ins, outs = [], []
    for i, d in enumerate(devs):
        base = {"index": i, "name": d["name"], "fs": float(d["default_samplerate"]),
                "hostapi": sd.query_hostapis(d["hostapi"])["name"]}
        if d["max_input_channels"] > 0:
            ins.append({**base, "channels": int(d["max_input_channels"])})
        if d["max_output_channels"] > 0:
            outs.append({**base, "channels": int(d["max_output_channels"])})
    di, do = sd.default.device
    return {"inputs": ins, "outputs": outs, "default_in": di if di is not None and di >= 0 else None,
            "default_out": do if do is not None and do >= 0 else None}


def duration_s(s: CaptureSettings) -> float:
    if s.method == "sweep":
        return s.averages * (s.sweep_s + s.sweep_gap_s) + 0.2
    return (s.preroll + s.averages + 1) * mls.period_seconds(s.order, s.fs)


def ir_length(s: CaptureSettings) -> int:
    """Samples kept of a sweep impulse response: the silence after the sweep, at least 0.5 s."""
    return int(max(s.sweep_gap_s, 0.5) * s.fs)


def check(s: CaptureSettings) -> None:
    """Raise CaptureError if the settings can't work with the chosen devices."""
    sd = _sd()
    if s.method not in ("mls", "sweep"):
        raise CaptureError("Unknown measurement method.")
    if s.method == "mls" and s.order not in mls.TAPS:
        raise CaptureError(f"MLS length must be order {mls.MIN_ORDER}-{mls.MAX_ORDER}.")
    if s.method == "sweep":
        if not (0.5 <= s.sweep_s <= 60):
            raise CaptureError("The sweep must last 0.5 to 60 s.")
        if not (1 <= s.sweep_f1 < s.sweep_f2 <= 0.5 * s.fs):
            raise CaptureError(f"The sweep range must lie between 1 Hz and {0.5 * s.fs:.0f} Hz (half the sample "
                               "rate), with the start below the end.")
    if s.level_dbfs > 0:
        raise CaptureError("The level must be at or below 0 dBFS.")
    try:
        din = sd.query_devices(s.in_device, "input")
        dout = sd.query_devices(s.out_device, "output")
    except Exception as e:  # noqa: BLE001
        raise CaptureError(f"Audio device not found ({e}).") from e
    need_in = max(s.in_channel, s.ref_channel or 0)
    if need_in > din["max_input_channels"]:
        raise CaptureError(f"'{din['name']}' has {din['max_input_channels']} input channel(s); channel {need_in} "
                           "was chosen.")
    if s.out_channel > dout["max_output_channels"]:
        raise CaptureError(f"'{dout['name']}' has {dout['max_output_channels']} output channel(s); channel "
                           f"{s.out_channel} was chosen.")
    try:
        sd.check_input_settings(device=s.in_device, channels=need_in, samplerate=s.fs, dtype="float32")
        sd.check_output_settings(device=s.out_device, channels=s.out_channel, samplerate=s.fs, dtype="float32")
    except Exception as e:  # noqa: BLE001
        raise CaptureError(f"The sound card doesn't support {s.fs} Hz with these channels ({e}).") from e


def record_level(device: int | None, channel: int, fs: int, seconds: float = 3.0) -> dict:
    """Record only (nothing is played): {"rms_dbfs", "peak_dbfs", "freq_hz"} of the input, for SPL calibration with an
    acoustic calibrator (a steady tone of known level, usually 94 or 114 dB SPL at 1 kHz)."""
    sd = _sd()
    try:
        sd.check_input_settings(device=device, channels=channel, samplerate=fs, dtype="float32")
        rec = sd.rec(int(seconds * fs), samplerate=fs, channels=channel, device=device, dtype="float32",
                     blocking=True)
    except Exception as e:  # noqa: BLE001
        raise CaptureError(f"Could not record from the input: {e}") from e
    x = np.asarray(rec, np.float64)[:, channel - 1]
    x = x[int(0.3 * fs):]                                           # skip the start-up transient
    x = x - x.mean()
    rms = float(np.sqrt(np.mean(x ** 2)))
    if rms < 1e-6:
        raise CaptureError("No signal was recorded. Check the input, the gain, and the microphone permission.")
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    f = np.fft.rfftfreq(len(x), 1 / fs)
    return {"rms_dbfs": 20 * np.log10(rms), "peak_dbfs": 20 * np.log10(float(np.max(np.abs(x))) + 1e-12),
            "freq_hz": float(f[int(np.argmax(spec[1:])) + 1])}


def spl_constant(cal_spl_db: float, rms_dbfs: float) -> float:
    """K such that SPL = input level (dBFS rms) + K for this input, gain and microphone."""
    return float(cal_spl_db - rms_dbfs)


def capture(s: CaptureSettings, progress=None, should_abort=None) -> CaptureResult:
    """Play the MLS and record; returns the averaged impulse response and its noise estimate.

    progress(fraction, text) is called while recording; should_abort() -> True stops early (CaptureError)."""
    sd = _sd()
    check(s)
    if s.method == "sweep":
        x, block = sweep.stimulus(s.sweep_f1, s.sweep_f2, s.sweep_s, s.fs, s.averages, s.sweep_gap_s, s.level_dbfs)
    else:
        x = mls.stimulus(s.order, s.averages, s.preroll, s.level_dbfs, s.fade_ms, s.fs)
    in_map = [s.in_channel] + ([s.ref_channel] if s.ref_channel else [])
    total = duration_s(s)
    if progress:
        progress(0.0, "playing the MLS")
    try:
        rec = sd.playrec(x.reshape(-1, 1), samplerate=s.fs, device=(s.in_device, s.out_device),
                         input_mapping=in_map, output_mapping=[s.out_channel], dtype="float32", blocking=False)
        t0 = time.monotonic()
        while sd.get_stream().active:
            if should_abort and should_abort():
                sd.stop()
                raise CaptureError("Measurement cancelled.")
            el = time.monotonic() - t0
            if progress:
                if s.method == "sweep":
                    k = min(int(el / (s.sweep_s + s.sweep_gap_s)) + 1, s.averages)
                    progress(min(el / total, 0.99), f"playing the sweep · {k} of {s.averages}")
                else:
                    k = min(int(el / mls.period_seconds(s.order, s.fs)), s.preroll + s.averages + 1)
                    stage = ("settling" if k < s.preroll else f"period {min(k - s.preroll + 1, s.averages)} of "
                             f"{s.averages}")
                    progress(min(el / total, 0.99), f"playing the MLS · {stage}")
            time.sleep(0.05)
        sd.wait()
    except CaptureError:
        raise
    except Exception as e:  # noqa: BLE001
        raise CaptureError(f"The sound card stopped with an error: {e}") from e
    rec = np.asarray(rec, np.float64)
    mic = rec[:, 0]
    peak = float(np.max(np.abs(mic)))
    meta = {"settings": s.to_dict(), "peak_dbfs": 20 * np.log10(peak + 1e-12), "clipped": peak >= 0.999,
            "in_name": sd.query_devices(s.in_device, "input")["name"],
            "out_name": sd.query_devices(s.out_device, "output")["name"], "source": "capture"}
    if peak < 1e-5:
        raise CaptureError("No signal was recorded. Check the input device and channel, the microphone gain, and "
                           "that SimCaste may use the microphone (System Settings ▸ Privacy & Security ▸ Microphone).")
    if progress:
        progress(0.995, "computing the impulse response")
    extras = {}
    if s.method == "sweep":
        r = sweep.deconvolve(mic, s.sweep_f1, s.sweep_f2, s.sweep_s, s.fs, s.averages, block, s.level_dbfs,
                             ir_length(s))
        ir, noise = r["ir"], r["noise"]
        extras = {"harm": r["harm"]}
        meta["sweep"] = {"pre": int(r["pre"]), "harm_pre": int(r["harm_pre"]), "f1": s.sweep_f1, "f2": s.sweep_f2}
        if s.ref_channel:
            rr = sweep.deconvolve(rec[:, 1], s.sweep_f1, s.sweep_f2, s.sweep_s, s.fs, s.averages, block,
                                  s.level_dbfs, ir_length(s))
            meta["latency_ms"] = rr["lat"] / s.fs * 1e3
            meta["reference"] = True
            meta["tof_ms"] = (r["lat"] - rr["lat"]) / s.fs * 1e3
        else:
            meta["reference"] = False
        return CaptureResult(ir, noise, s.fs, meta, extras)
    ir, noise = mls.measure_from_recording(mic, s.order, s.preroll, s.averages)
    amp = 10 ** (s.level_dbfs / 20.0)               # the stimulus level: the response describes the system only
    ir, noise = ir / amp, noise / amp
    if s.ref_channel:
        ref = rec[:, 1]
        if np.max(np.abs(ref)) < 1e-5:
            raise CaptureError(f"The reference channel {s.ref_channel} is silent: wire the output back into it, or "
                               "turn the loopback reference off.")
        ir_ref, _ = mls.measure_from_recording(ref, s.order, s.preroll, s.averages)
        lat = int(np.argmax(np.abs(ir_ref)))                       # sound-card round trip
        ir, noise = np.roll(ir, -lat), np.roll(noise, -lat)          # time zero = when the sound left the card
        meta["latency_ms"] = lat / s.fs * 1e3
        meta["reference"] = True
    else:
        meta["reference"] = False
    return CaptureResult(ir, noise, s.fs, meta)
