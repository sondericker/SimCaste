"""The microphone library: measurement microphones with their calibration, saved on this computer.

Each entry: {"name", "cal": [[f, dB], ...], "file", "sens_db" (or None), "serial" (or None)}. A measurement stores a
copy of the microphone it uses (record.meta["mic"]), so projects stay correct on other computers and if the library
changes.
"""
from __future__ import annotations

import json

from PySide6.QtCore import QSettings

from ..theme import COMPANY, PRODUCT

KEY, LAST = "measure/mics", "measure/last_mic"


def load() -> list[dict]:
    try:
        mics = json.loads(QSettings(COMPANY, PRODUCT).value(KEY, "[]") or "[]")
        return [m for m in mics if isinstance(m, dict) and m.get("name") and m.get("cal")]
    except (TypeError, ValueError):
        return []


def save(mics: list[dict]) -> None:
    QSettings(COMPANY, PRODUCT).setValue(KEY, json.dumps(mics))


def add(entry: dict) -> list[dict]:
    """Add or replace (by name) a microphone; returns the library."""
    mics = [m for m in load() if m["name"] != entry["name"]] + [entry]
    mics.sort(key=lambda m: m["name"].lower())
    save(mics)
    return mics


def remove(name: str) -> list[dict]:
    mics = [m for m in load() if m["name"] != name]
    save(mics)
    if last() == name:
        set_last(None)
    return mics


def get(name: str | None) -> dict | None:
    return next((m for m in load() if m["name"] == name), None) if name else None


def last() -> str | None:
    return QSettings(COMPANY, PRODUCT).value(LAST, "") or None


def set_last(name: str | None) -> None:
    QSettings(COMPANY, PRODUCT).setValue(LAST, name or "")


def for_record(entry: dict | None) -> dict | None:
    """The copy stored with a measurement."""
    if not entry:
        return None
    return {"name": entry["name"], "cal": entry["cal"], "sens_db": entry.get("sens_db"),
            "serial": entry.get("serial")}
