"""Exports for other tools: VituixCAD driver sets (polar FRD + ZMA), CTA-2034-A CSV, WAV impulse responses.

All curves come from a stored run, evaluated instantly (no new solve)."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from .response import spl

FRD_FMT = "%.6g"


def write_frd(path, f, p, header: str = ""):
    """FRD: frequency (Hz), SPL (dB re 20 uPa, rms), phase (degrees). `p` complex pressure (Pa rms at 1 m)."""
    data = np.c_[f, spl(p), np.degrees(np.angle(p))]
    np.savetxt(path, data, fmt=FRD_FMT, header=header, comments="* ")
    return Path(path)


def write_zma(path, f, Z, header: str = ""):
    """ZMA: frequency (Hz), |Z| (ohm), phase (degrees)."""
    Z = np.asarray(Z, complex)
    data = np.c_[f, np.abs(Z), np.degrees(np.angle(Z))]
    np.savetxt(path, data, fmt=FRD_FMT, header=header, comments="* ")
    return Path(path)


def _safe(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]+', "_", name).strip() or "driver"


def driver_responses(doc, run_id: str, lib=None, voltage: float = 2.83) -> dict:
    """Each electrically driven source on its own at `voltage` (no filters, no level trims), the other drivers
    connected but silent (coils shorted by the amplifier, cones free), so the acoustic coupling between them stays
    in the result; passive radiators move with whichever driver is playing.
    Returns {label: evaluate() output} plus the run's source labels in order under "_labels"."""
    from ..drivers import DriverLibrary
    from ..project.model import DriveSpec, Project
    from ..project.pipeline import eval_driver, evaluate_run
    lib = lib or DriverLibrary()
    rec = next(r for r in doc.project.runs if r.id == run_id)
    snap = Project.from_dict({**rec.snapshot, "runs": []}) if rec.snapshot else doc.project
    insts = snap.drivers
    current = {d.label: d for d in doc.project.drivers}
    kinds = [eval_driver(lib, i, current.get(i.label)).kind for i in insts]
    out = {}
    for k, inst in enumerate(insts):
        if kinds[k] == "passive":
            continue
        drives = [DriveSpec(voltage=voltage, enabled=(j == k)) for j in range(len(insts))]
        out[inst.label] = evaluate_run(doc, run_id, lib, drives=drives)
    out["_labels"] = [i.label for i in insts]
    return out


def _angle_name(a: float) -> str:
    a = float(a)
    return str(int(round(a))) if abs(a - round(a)) < 1e-6 else f"{a:g}"


def write_vituixcad(doc, run_id: str, out_dir, lib=None, step: float = 10.0, voltage: float = 2.83) -> list[Path]:
    """A VituixCAD driver set per driver: '<driver> hor <angle>.frd' and '<driver> ver <angle>.frd' for 0-180
    degrees each way, every `step` degrees (from the run's observation arcs), plus '<driver>.zma' (the in-box
    impedance) and a README.txt. Every file shares one acoustic reference point (the run's listening-axis
    reference, normalized to 1 m), so the offsets between drivers are already in the phase."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    resp = driver_responses(doc, run_id, lib, voltage)
    labels = [k for k in resp if k != "_labels"]
    if not labels:
        raise ValueError("this run has no electrically driven drivers")
    files = []
    first = resp[labels[0]]
    angles = np.asarray(first["angles"], float)
    want = np.arange(-180.0, 180.0 + 1e-9, step)
    pick = []
    for a in want:
        i = int(np.argmin(np.abs(((angles - a + 180.0) % 360.0) - 180.0)))
        if abs(((angles[i] - a + 180.0) % 360.0) - 180.0) < 1e-6:
            pick.append((a, i))
    if not pick:
        raise ValueError(f"the run's observation arcs have no points every {step:g} degrees")
    f = first["freqs"]
    for lab in labels:
        r = resp[lab]
        name = _safe(lab)
        head = f"SimCaste: {lab} alone at {voltage:g} V, 1 m, run '{doc.project.name}'"
        for plane in ("hor", "ver"):
            arc = r["horizontal" if plane == "hor" else "vertical"]
            for a, i in pick:
                p =r["on_axis"] if abs(a) < 1e-9 else arc[i]
                files.append(write_frd(out / f"{name} {plane} {_angle_name(a)}.frd", f, p, head))
        el = r["drivers"].get(lab)
        if el is not None:
            files.append(write_zma(out / f"{name}.zma", f, el["impedance"], f"SimCaste: {lab} in-box impedance"))
    readme = out / "README.txt"
    readme.write_text(_README.format(step=step, voltage=voltage, drivers=", ".join(labels)), encoding="utf-8")
    files.append(readme)
    return files


_README = """SimCaste driver responses for VituixCAD
=========================================

Drivers: {drivers}

What is here
- '<driver> hor <angle>.frd' and '<driver> ver <angle>.frd': each driver playing on its own at {voltage:g} V,
  1 m, every {step:g} degrees from -180 to +180. The other drivers are connected but silent, so the air
  coupling between them is included; passive radiators move with the driver that plays.
- '<driver>.zma': the driver's impedance in the box.

Angles
- Horizontal: positive angles turn toward the speaker's right (+X in SimCaste) as seen from the front.
- Vertical: positive angles turn upward (+Y in SimCaste).
  If VituixCAD shows a mirrored pattern for an off-center driver, flip the horizontal sign in its import
  options.

Phase and offsets (important)
- Every file has its phase measured from ONE common reference point: the point the listening axis starts from
  in SimCaste. The distance from each driver to that point is already in the phase.
- In VituixCAD's Drivers tab, set X, Y and Z to 0 for every driver. Entering the real positions would count the
  offsets twice.
- The files are not minimum-phase: do not run a minimum-phase extraction on them.
"""


# --------------------------------------------------------------------------- CTA-2034-A (spinorama)
CEA_COLUMNS = ("On Axis", "Listening Window", "Early Reflections", "Sound Power", "Early Reflections DI",
               "Sound Power DI", "Estimated In-Room Response")
CEA_ANGLES = tuple(range(-180, 181, 10))


def cea2034_check(res: dict) -> str | None:
    """None when the run's orbits have every 10-degree position CTA-2034-A uses; else what is missing, in words."""
    ang = np.asarray(res.get("angles", []), float)
    if not len(ang):
        return "This run has no horizontal and vertical orbits."
    miss = [a for a in CEA_ANGLES if np.min(np.abs(((ang - a + 180.0) % 360.0) - 180.0)) > 0.5]
    if miss:
        return (f"This run's orbits lack the angles {', '.join(str(a) for a in miss[:6])}"
                f"{'…' if len(miss) > 6 else ''}; CTA-2034-A needs every 10 degrees. Run again with 5- or 10-degree "
                "orbits.")
    return None


def cea2034_curves(res: dict) -> dict:
    """The seven CTA-2034-A curves (dB) from an evaluated run; see post.analysis.spinorama for the definitions."""
    from .analysis import spinorama
    why = cea2034_check(res)
    if why:
        raise ValueError(why)
    sp = spinorama(res)
    return {"Frequency": np.asarray(res["freqs"], float), "On Axis": sp["on_axis"],
            "Listening Window": sp["listening_window"], "Early Reflections": sp["early_reflections"],
            "Sound Power": sp["sound_power"], "Early Reflections DI": sp["er_di"], "Sound Power DI": sp["sp_di"],
            "Estimated In-Room Response": sp["pir"], "_sound_power_method": sp["sound_power_method"]}


def write_cea2034_csv(res: dict, path) -> Path:
    """CSV in the column layout spinorama tools read: Frequency, then the seven curves in dB."""
    c = cea2034_curves(res)
    cols = ("Frequency",) + CEA_COLUMNS
    data = np.column_stack([c[k] for k in cols])
    np.savetxt(path, data, fmt="%.6g", delimiter=",", header=",".join(cols), comments="")
    return Path(path)


def read_cea2034_csv(path) -> dict:
    """The curves of a CTA-2034-A CSV, keyed by column name."""
    raw = np.genfromtxt(path, delimiter=",", names=True, dtype=float, deletechars="", replace_space=" ")
    return {n: np.asarray(raw[n], float) for n in raw.dtype.names}


# --------------------------------------------------------------------------- WAV impulse responses
def impulse_for_wav(f, p, fs: int = 48000, remove_delay: bool = True):
    """(h, scale, info): the band-limited impulse response of p on a `fs` grid, normalized to a peak of 0.5 for a
    float WAV (h * scale is the true response: its FFT / fs is p, the pressure in Pa at 1 m).
    The response is used up to 0.45 fs (and the run's own top); it is tapered off above 0.8 of that top.
    remove_delay: the flight time (bulk delay) is taken out, so the pulse starts near the file's start."""
    from .response import bulk_delay, impulse_response
    f = np.asarray(f, float)
    p = np.asarray(p, complex)
    keep = f <= 0.45 * fs
    f, p = f[keep], p[keep]
    tau = bulk_delay(f, p) if remove_delay else 0.0
    p = p * np.exp(2j * np.pi * f * tau)
    t, h, _ = impulse_response(f, p, fs=fs)
    pre = int(round(-t[0] * fs))
    if remove_delay:   # drop the leading near-silence, but not the band-limiting pre-ring (it carries the bass)
        a = np.abs(h)
        first = int(np.argmax(a > 1e-6 * a.max()))
        cut = max(min(first, pre - int(0.001 * fs)), 0)
        h, pre = h[cut:], pre - cut
    peak = float(np.max(np.abs(h))) or 1.0
    scale = peak / 0.5
    return (h / scale).astype(np.float32), scale, {"t0_samples": pre, "bulk_delay_s": tau, "f_top": float(f[-1])}


def write_wav_impulses(res: dict, out_dir, fs: int = 48000, remove_delay: bool = True,
                       angles=(0,), planes=("hor",)) -> list[Path]:
    """32-bit float WAV impulse responses of the whole speaker: on axis plus any orbit angles, and a text file
    with each file's scale (to Pa at 1 m) and time origin."""
    from scipy.io import wavfile
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    f = res["freqs"]
    ang = np.asarray(res["angles"], float)
    jobs = []
    for plane in planes:
        arc = res["horizontal" if plane == "hor" else "vertical"]
        for a in angles:
            if abs(a) < 1e-9:
                if not any(n == "on axis" for n, _ in jobs):
                    jobs.append(("on axis", res["on_axis"]))
                continue
            i = int(np.argmin(np.abs(((ang - a + 180.0) % 360.0) - 180.0)))
            jobs.append((f"{plane} {_angle_name(ang[i])}", arc[i]))
    files, notes = [], []
    for name, p in jobs:
        h, scale, info = impulse_for_wav(f, p, fs, remove_delay)
        path = out / f"impulse {name} {fs // 1000}k.wav"
        wavfile.write(path, fs, h)
        files.append(path)
        notes.append(f"{path.name}: multiply by {scale:.6g} (then FFT / fs = pressure in Pa at 1 m); time zero at sample "
                     f"{info['t0_samples']}; bulk delay {'removed' if remove_delay else 'kept'} "
                     f"({info['bulk_delay_s'] * 1e3:.3f} ms); band to {info['f_top']:.0f} Hz")
    readme = out / "impulses.txt"
    readme.write_text("SimCaste impulse responses (32-bit float WAV)\n\n" + "\n".join(notes) + "\n", encoding="utf-8")
    return files + [readme]
