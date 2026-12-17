"""Benchmark harness: fixed cases, timed, with their key results, so speed work can be measured and checked.

    .venv/Scripts/python tools/bench.py [--cases a,b,...] [--repeat N] [--out docs/benchmarks] [--label text]
    .venv/Scripts/python tools/bench.py --compare old.json new.json

Every case runs in its own child process (a clean start: peak memory and time are its own; a crash is reported,
not fatal). Recorded per case: wall time, the run's own timings, peak working set (Windows) / max RSS, problem
size (unknowns, tetrahedra), and key results (impedance peak / minimum frequencies, SPL at fixed frequencies), so
a speed change that also changes the answer is caught. Results go to <out>/<date>-<machine>[-label].json plus a
text summary, and the time of a fixed calibration workload (machine speed drifts between sessions; --compare
scales by it). Compare before / after runs made back to back where possible. --repeat N runs each case N times and reports the spread (the harness's own repeatability check).

Cases (all built from the shipped examples / published designs, so they are reproducible):
  sealed     sealed 10" woofer, 3D FEM 20-400 Hz                       (fc from the impedance peak)
  ported     ported 12" sub (the validation case), 3D FEM 15-250 Hz    (fb from the impedance minimum)
  paraflex   para-flex top 10", 3D FEM 30-500 Hz, 16 points/octave    (line resonances)
  twoway_bem SB Tifa 6 2-way, 3D FEM + duct network + BEM ("Full detail")
  twoway_td  SB Tifa 6 2-way, 3D FEM + transient solver to 18 kHz ("Transient"; GPU if present)
  horn2d     2D preview of a cone mid horn (conical, 400 Hz) on a 6.5" mid
  cd2d       2D compression driver designer two-port (default design, 500 Hz-16 kHz)
Not part of CI (the full set takes minutes to tens of minutes)."""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPOT_F = (30.0, 50.0, 100.0, 200.0, 400.0, 1000.0, 3000.0, 8000.0, 15000.0)
CASES = ("sealed", "ported", "paraflex", "twoway_bem", "twoway_td", "horn2d", "cd2d")


# ----------------------------------------------------------------------------------------------- in the child
def _peak_memory_mb() -> float:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        c = PMC()
        c.cb = ctypes.sizeof(PMC)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
        return c.PeakWorkingSetSize / 2 ** 20
    import resource
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r / 2 ** 20 if sys.platform == "darwin" else r / 1024


def _spots(f, y) -> dict:
    import numpy as np
    out = {}
    for s in SPOT_F:
        if f[0] <= s <= f[-1]:
            out[f"{s:g}"] = round(float(np.interp(np.log(s), np.log(f), y)), 3)
    return out


def _project_case(name: str) -> dict:
    import numpy as np
    from speakersim.drivers import DriverLibrary
    from speakersim.post.response import spl
    from speakersim.project import ProjectDocument
    from speakersim.project import examples as ex
    from speakersim.project import pipeline, published
    lib = DriverLibrary()
    if name == "sealed":
        p = ex.sealed_bookshelf()
    elif name == "ported":
        p = ex.ported_sub()
    elif name == "paraflex":
        p = ex.paraflex_top()
    else:
        p = published.project_for(published.BY_ID["sb-tifa6"], lib)
        p.sweep.f_min, p.sweep.f_max = 30.0, 18000.0
        p.sweep.engines = {**p.sweep.engines, "preset": "detail" if name == "twoway_bem" else "fdtd"}
    p.sweep.snap_freqs = []
    doc = ProjectDocument(p)
    t0 = time.perf_counter()
    rec = pipeline.run(doc, name="bench", lib=lib)
    t_run = time.perf_counter() - t0
    out = pipeline.evaluate_run(doc, rec.id, lib)
    f = np.asarray(out["freqs"], float)
    res = {}
    from scipy.signal import argrelextrema
    for label, el in out["drivers"].items():          # per driver: the impedance peak and (vented) the minimum
        z = np.abs(np.asarray(el["impedance"]))
        lo = f < min(f[-1], 300.0)
        zl, fl = z[lo], f[lo]
        ipk = int(np.argmax(zl))
        r = {"peak_hz": round(float(fl[ipk]), 2), "peak_ohm": round(float(zl[ipk]), 3)}
        mins = argrelextrema(zl, np.less)[0]
        if len(mins):
            r["min_hz"] = round(float(fl[mins[0]]), 2)
        res[f"z[{label}]"] = r
    res["spl_on_axis_db"] = _spots(f, spl(np.asarray(out["on_axis"])))
    tm = rec.timings or {}
    ms = rec.mesh_summary or {}
    size = {**{k: tm[k] for k in ("ndofs", "fem_freqs", "analytic_freqs") if k in tm},
            **{k: ms[k] for k in ("tets", "nodes") if k in ms}}
    return {"run_s": round(t_run, 2), "results": res, "size": size,
            "timings": {k: v for k, v in tm.items() if isinstance(v, (int, float, str))}}


def _horn2d() -> dict:
    import numpy as np
    from speakersim.drivers.library import DriverLibrary
    from speakersim.geometry import horn as hm
    from speakersim.project.model import DriverInstance
    from speakersim_app.devices.horn_dialog import preview, throat_of
    from speakersim_app.devices.plug_dialog import driver_cone
    drv = DriverLibrary().get("generic-6.5-mid")
    g = driver_cone(drv, DriverInstance(label="M", driver_id=drv.id, center=[0, 0, 0], axis=[0, 0, 1]))
    h = hm.mid_horn("conical", throat_of(drv, g), 400.0)
    t0 = time.perf_counter()
    f, _hb, hh = preview(h, g, drv.piston_radius, None, f_min=200.0)
    t = time.perf_counter() - t0
    return {"run_s": round(t, 2), "size": {"freqs": int(len(f))},
            "results": {"horn_db_on_axis": _spots(f, 20 * np.log10(np.abs(hh[:, 0])))}}


def _cd2d() -> dict:
    import numpy as np
    from speakersim.geometry import cd_design as cd
    d = cd.CDDesign()
    f = np.geomspace(500.0, 16000.0, 40)
    t0 = time.perf_counter()
    _tp, r = cd.twoport(d, f, with_result=True)
    t = time.perf_counter() - t0
    out = {"run_s": round(t, 2), "size": {"freqs": int(len(f))}, "results": {}}
    out["results"]["throat_db"] = _spots(r.f, 20 * np.log10(np.abs(r.Pt)))
    out["results"]["load_db"] = _spots(r.f, 20 * np.log10(np.abs(r.Za)))
    return out


def child(name: str) -> None:
    import logging
    logging.basicConfig(level=logging.WARNING)
    t0 = time.perf_counter()
    if name == "horn2d":
        out = _horn2d()
    elif name == "cd2d":
        out = _cd2d()
    else:
        out = _project_case(name)
    out["wall_s"] = round(time.perf_counter() - t0, 2)
    out["peak_mb"] = round(_peak_memory_mb(), 1)
    print("BENCH " + json.dumps(out), flush=True)


# ---------------------------------------------------------------------------------------------- the parent
def machine() -> dict:
    import warnings
    warnings.filterwarnings("ignore")
    info = {"node": platform.node(), "cpu": platform.processor(), "cores": os.cpu_count(),
            "python": platform.python_version(), "os": platform.platform()}
    try:
        from speakersim.fdtd import plan as fplan  # noqa: F401
        import cupy  # noqa: F401
        info["gpu"] = cupy.cuda.runtime.getDeviceProperties(0)["name"].decode()
    except Exception:
        info["gpu"] = None
    try:
        info["commit"] = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                                        text=True).stdout.strip()
    except Exception:
        info["commit"] = None
    return info


def _calibration_workload() -> None:
    import numpy as np
    import scipy.sparse as sp
    import scipy.sparse.linalg as spla
    n = 18
    eye = sp.identity(n)
    T = sp.diags([-1, 2.05, -1], [-1, 0, 1], (n, n))
    A = (sp.kron(sp.kron(T, eye), eye) + sp.kron(sp.kron(eye, T), eye) + sp.kron(sp.kron(eye, eye), T))
    A = (A + 0.1j * sp.identity(A.shape[0])).tocsc()
    x = np.random.default_rng(0).random((900, 900))
    best = 1e9
    for _ in range(3):
        t = time.perf_counter()
        lu = spla.splu(A, permc_spec="MMD_AT_PLUS_A")
        lu.solve(np.ones(A.shape[0], complex))
        x @ x
        best = min(best, time.perf_counter() - t)
    print(best)


def calibrate() -> float:
    """Seconds for a fixed workload (sparse LU of a 3D Laplacian, single and multi-threaded parts), run in a child
    so it sees the machine as the cases do. Machine speed drifts between sessions (turbo, heat, background work)
    by up to ~2x here; --compare scales by the ratio of the two files' calibrations."""
    p = subprocess.run([sys.executable, __file__, "--calibrate"], capture_output=True, text=True, cwd=ROOT)
    try:
        return round(float(p.stdout.strip().splitlines()[-1]), 3)
    except Exception:
        return None


def run_case(name: str) -> dict:
    p = subprocess.run([sys.executable, __file__, "--child", name], capture_output=True, text=True, cwd=ROOT)
    line = [ln for ln in p.stdout.splitlines() if ln.startswith("BENCH ")]
    if p.returncode != 0 or not line:
        return {"error": f"exit {p.returncode}", "stderr": (p.stderr or "").strip().splitlines()[-8:]}
    return json.loads(line[-1][6:])


def _flat(d, pre=""):
    for k, v in d.items():
        if isinstance(v, dict):
            yield from _flat(v, f"{pre}{k}.")
        else:
            yield f"{pre}{k}", v


def summary(data: dict) -> str:
    m = data["machine"]
    lines = [f"SimCaste benchmark {data['date']}  commit {m.get('commit')}  {data.get('label') or ''}",
             f"{m['node']}  {m['cores']} cores  GPU: {m.get('gpu') or 'none'}  Python {m['python']}  "
             f"calibration workload {data.get('calibration_s')} s", "",
             f"{'case':12s} {'wall s':>9s} {'spread':>8s} {'peak MB':>9s}  size / key results"]
    for name, runs in data["cases"].items():
        ok = [r for r in runs if "error" not in r]
        if not ok:
            lines.append(f"{name:12s} FAILED: {runs[0].get('error')}  {' | '.join(runs[0].get('stderr', []))}")
            continue
        w = [r["wall_s"] for r in ok]
        mean = sum(w) / len(w)
        spread = (max(w) - min(w)) / mean * 100 if len(w) > 1 else 0.0
        r = ok[0]
        res = r.get("results", {})
        key = ", ".join(f"{k}={v}" for k, v in _flat(res) if not k.startswith(("spl_on_axis_db", "horn_db", "throat_db", "load_db"))
                        or k.endswith((".100", ".1000")))
        size = ", ".join(f"{k}={v}" for k, v in r.get("size", {}).items())
        lines.append(f"{name:12s} {mean:9.1f} {spread:7.1f}% {max(x['peak_mb'] for x in ok):9.0f}  {size}")
        if spread > 5.0:
            lines.append(f"{'':42s}  runs: {', '.join(f'{x:.1f}' for x in w)} s (spread over 5 %: was the machine busy?)")
        lines.append(f"{'':12s} {'':9s} {'':8s} {'':9s}  {key}")
        if len(ok) > 1:
            same = all(o.get("results") == r.get("results") for o in ok[1:])
            lines.append(f"{'':42s}  repeat results identical: {'yes' if same else 'NO'}")
    return "\n".join(lines)


def compare(a: dict, b: dict) -> str:
    ca, cb = a.get("calibration_s"), b.get("calibration_s")
    k = (ca / cb) if ca and cb else 1.0
    lines = [f"calibration workload: old {ca} s, new {cb} s -> new times scaled by {k:.2f} to the old machine speed"
             if ca and cb else "(no calibration in one of the files: times compared as measured)",
             f"{'case':12s} {'old s':>9s} {'new s':>9s} {'speed-up':>9s}  result changes"]
    for name in b["cases"]:
        ra = [r for r in a["cases"].get(name, []) if "error" not in r]
        rb = [r for r in b["cases"][name] if "error" not in r]
        if not ra or not rb:
            lines.append(f"{name:12s} (missing or failed in one of the files)")
            continue
        ta = sum(r["wall_s"] for r in ra) / len(ra)
        tb = sum(r["wall_s"] for r in rb) / len(rb) * k
        fa, fb = dict(_flat(ra[0]["results"])), dict(_flat(rb[0]["results"]))
        diff = []
        for key in sorted(set(fa) | set(fb)):
            va, vb = fa.get(key), fb.get(key)
            if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
                if abs(va - vb) > 1e-9:
                    diff.append(f"{key} {va:g}->{vb:g}")
            elif va != vb:
                diff.append(f"{key} {va}->{vb}")
        lines.append(f"{name:12s} {ta:9.1f} {tb:9.1f} {ta / tb:8.2f}x  {'; '.join(diff) or 'identical'}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=",".join(CASES))
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--out", default=str(ROOT / "docs" / "benchmarks"))
    ap.add_argument("--label", default="")
    ap.add_argument("--compare", nargs=2)
    a = ap.parse_args()
    if a.compare:
        print(compare(*(json.loads(Path(x).read_text()) for x in a.compare)))
        return 0
    names = [c.strip() for c in a.cases.split(",") if c.strip()]
    bad = [c for c in names if c not in CASES]
    if bad:
        sys.exit(f"unknown case(s) {bad}; known: {', '.join(CASES)}")
    data = {"date": date.today().isoformat(), "label": a.label, "machine": machine(), "cases": {}}
    data["calibration_s"] = calibrate()
    print(f"calibration workload: {data['calibration_s']} s", flush=True)
    for name in names:
        data["cases"][name] = []
        for i in range(a.repeat):
            print(f"{name} ({i + 1}/{a.repeat})...", flush=True)
            r = run_case(name)
            data["cases"][name].append(r)
            print("   " + (f"{r['wall_s']} s, {r['peak_mb']} MB" if "error" not in r else f"FAILED {r}"), flush=True)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{data['date']}-{data['machine']['node']}" + (f"-{a.label}" if a.label else "")
    (out / f"{stem}.json").write_text(json.dumps(data, indent=1))
    txt = summary(data)
    (out / f"{stem}.txt").write_text(txt + "\n")
    print("\n" + txt + f"\n\nwrote {out / (stem + '.json')}")
    return 0 if all("error" not in r for runs in data["cases"].values() for r in runs) else 1


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--child":
        child(sys.argv[2])
    elif len(sys.argv) > 1 and sys.argv[1] == "--calibrate":
        _calibration_workload()
    else:
        sys.exit(main())
