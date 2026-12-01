"""Audio-interface preferences shared by Settings ▸ Audio and the New measurement dialog (stored per computer)."""
from __future__ import annotations

import json
from datetime import date

from PySide6.QtCore import QSettings

from ..theme import COMPANY, PRODUCT


def _qs():
    return QSettings(COMPANY, PRODUCT)


def get(key, default=None):
    return _qs().value(f"measure/{key}", default)


def put(key, value):
    _qs().setValue(f"measure/{key}", value)


def _cal_key(in_name: str, channel: int) -> str:
    return f"measure/spl_cal/{(in_name or '').replace('/', '_')}#{int(channel)}"


def spl_cal(in_name: str, channel: int) -> dict | None:
    """{"k", "ref_db", "rms_dbfs", "freq_hz", "date"} for this input and channel, or None."""
    raw = _qs().value(_cal_key(in_name, channel), "")
    try:
        d = json.loads(raw) if raw else None
        return d if isinstance(d, dict) and "k" in d else None
    except (TypeError, ValueError):
        return None


def set_spl_cal(in_name: str, channel: int, k: float, ref_db: float, rms_dbfs: float, freq_hz: float) -> None:
    _qs().setValue(_cal_key(in_name, channel), json.dumps({"k": k, "ref_db": ref_db, "rms_dbfs": rms_dbfs,
                                                           "freq_hz": freq_hz, "date": date.today().isoformat()}))


def clear_spl_cal(in_name: str, channel: int) -> None:
    _qs().remove(_cal_key(in_name, channel))


def describe(cal: dict | None) -> str:
    if not cal:
        return "Not calibrated: levels are relative (0 dB = full-scale transfer)."
    return (f"Calibrated {cal['date']}: {cal['ref_db']:.0f} dB SPL read {cal['rms_dbfs']:.1f} dBFS "
            f"({cal['freq_hz']:.0f} Hz tone). Keep the input gain unchanged.")
