"""Measurement files: impulse responses as WAV, responses as FRD / CSV, microphone calibration files."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from scipy.io import wavfile


def load_wav_ir(path: str | Path, channel: int = 1) -> tuple[np.ndarray, int]:
    """(impulse response float64, sample rate) from a WAV file (integer or float, any channel count)."""
    fs, data = wavfile.read(str(path))
    data = np.asarray(data)
    if data.ndim == 2:
        if channel > data.shape[1]:
            raise ValueError(f"the file has {data.shape[1]} channel(s); channel {channel} was requested")
        data = data[:, channel - 1]
    if data.dtype.kind == "i":
        data = data.astype(np.float64) / float(np.iinfo(data.dtype).max)
    elif data.dtype.kind == "u":
        data = (data.astype(np.float64) - 128.0) / 128.0
    else:
        data = data.astype(np.float64)
    if not len(data) or not np.isfinite(data).all() or np.max(np.abs(data)) == 0:
        raise ValueError("the file holds no usable impulse response (empty, silent or not finite)")
    return data, int(fs)


def save_wav_ir(path: str | Path, ir: np.ndarray, fs: int, normalize: bool = True) -> None:
    x = np.asarray(ir, np.float64)
    if normalize:
        x = x / (np.max(np.abs(x)) + 1e-30) * 0.9
    wavfile.write(str(path), int(fs), x.astype(np.float32))


def save_frd(path: str | Path, f, spl_db, phase_deg, title: str = "") -> None:
    """FRD text: frequency, dB, phase in degrees (the format crossover tools such as VituixCAD and XSim read)."""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"* {title}\n* Exported by SimCaste (MLS measurement)\n* Freq(Hz)  SPL(dB)  Phase(deg)\n")
        for a, b, c in zip(f, spl_db, phase_deg):
            fh.write(f"{a:.4f} {b:.4f} {c:.4f}\n")


def save_csv(path: str | Path, columns: dict) -> None:
    keys = list(columns)
    n = len(next(iter(columns.values())))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(",".join(keys) + "\n")
        for i in range(n):
            fh.write(",".join(f"{float(columns[k][i]):.6g}" for k in keys) + "\n")


_NUM = re.compile(r"^\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)[\s,;]+([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)")


_SENS = re.compile(r"sens(?:itivity)?\s*factor\s*[=:]?\s*([-+]?\d*\.?\d+)\s*dB", re.I)
_SERIAL = re.compile(r"(?:SERNO|serial(?:\s*(?:no|number))?)\s*[:=]?\s*([A-Za-z0-9-]+)", re.I)


def read_cal_file(path: str | Path) -> dict:
    """{"points": [(f, dB)], "sens_db": float | None, "serial": str | None} from a microphone calibration file.
    miniDSP UMIK files carry the sensitivity ("Sens Factor") and serial number in their first line."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    head = "\n".join(text.splitlines()[:5])
    m, n = _SENS.search(head), _SERIAL.search(head)
    return {"points": parse_cal(path), "sens_db": float(m.group(1)) if m else None,
            "serial": n.group(1) if n else None}


def parse_cal(path: str | Path) -> list[tuple[float, float]]:
    """Microphone calibration: lines of "frequency dB [phase]" (miniDSP UMIK, Dayton, Sonarworks, CSV ...).
    Header and comment lines (including a "Sens Factor" line) are skipped."""
    out = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip() or line.lstrip().startswith(("*", "#", "\"", "'")):
            continue
        m = _NUM.match(line)
        if m:
            f, db = float(m.group(1)), float(m.group(2))
            if f > 0:
                out.append((f, db))
    if len(out) < 3:
        raise ValueError("no calibration data found (expected lines of 'frequency dB')")
    return sorted(out)
