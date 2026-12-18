"""Command line: python -m speakersim <command>

    example <out.ssim>                 write the validated ported-sub example project
    run <project.ssim> [--name N]      simulate (in a worker process) and save the run into the file
    info <project.ssim>                show project contents and stored runs
    export <project.ssim> <out_dir>    write on-axis SPL / impedance / excursion CSVs for the latest run
                                       [--vituixcad [--step 5]] [--cta2034] [--wav [96000]]
    report <project.ssim> <out.pdf>    PDF design report of the latest run
    largesignal <project.ssim> [--analysis sine|levels|maxspl|twotone|multitone|noise|wav] [--level V]
                                       large-signal analysis of the latest run (stored with it; prints a
                                       summary). --levels 1,2.83,8 --band 20 200 --estimate --port-k 0.8
                                       --off Bl,thermal --wav-file clip.wav
    sweep <project.ssim> [PARAM FROM TO STEPS]
                                       parameter sweep (SI units: m, Hz); without PARAM it lists the
                                       sweepable parameters, e.g.
                                       sweep x.ssim enclosure.params.paraflex.htr_length 0.2 0.3 3
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np


def _cmd_example(a):
    from .project import ProjectDocument, example_ported_sub
    doc = ProjectDocument(example_ported_sub())
    doc.save(a.out)
    print(f"wrote {doc.path}")


def _cmd_run(a):
    from .project import ProjectDocument, preflight
    from .project.jobs import SimulationJob
    doc = ProjectDocument.open(a.project)
    # the design check the app runs before Simulate: its warnings, and no run while it reports an error
    items = preflight.checks(doc.project)
    for lvl, msg, _act in items:
        if lvl in ("warn", "error"):
            print(f"{'check' if lvl == 'warn' else 'NOT READY'}: {msg}")
    sys.stdout.flush()
    if preflight.blocking(items) and not a.force:
        sys.exit("not simulated: fix the items marked NOT READY first (or pass --force to run anyway)")

    def show(m):
        if m[0] == "progress":
            print(f"\r[{m[1]:>8}] {m[2] * 100:5.1f}%  {m[3]:<50}", end="", flush=True)
        elif m[0] == "log":
            print(f"\n{m[1]}: {m[2]}")
        elif m[0] == "error" and a.verbose:
            print(f"\n{m[2]}")

    rec = SimulationJob(doc, name=a.name, workers=a.workers)
    rec.start()
    try:
        r = rec.wait(on_message=show)
    except RuntimeError as e:          # the job's own message, once (the traceback with --verbose)
        msg = str(e)
        for pre in ("ValueError: ", "RuntimeError: "):
            msg = msg[len(pre):] if msg.startswith(pre) else msg
        sys.exit(f"\nrun failed: {msg}")
    doc.save()
    print(f"\nsaved run '{r.name}' ({r.id}) to {doc.path}; timings {r.timings}")


def _cmd_info(a):
    from .project import ProjectDocument
    doc = ProjectDocument.open(a.project)
    p = doc.project
    print(f"{p.name}  (units: {p.units})")
    print(f"enclosure: {p.enclosure.kind} {p.enclosure.params.get('type', p.enclosure.asset)}")
    for d in p.drivers:
        print(f"  driver {d.label}: {d.driver_id} at {np.round(d.center, 4).tolist()} axis {d.axis}")
    print(f"sweep: {p.sweep.f_min}-{p.sweep.f_max} Hz, {p.sweep.points_per_octave}/oct; mesh f_max {p.mesh.f_max}")
    for r in p.runs:
        print(f"  run {r.id} '{r.name}' {r.created}  dofs={r.timings.get('ndofs')}  wall={r.timings.get('wall_s', 0):.0f}s")


def _cmd_export(a):
    from .post.response import spl
    from .project import ProjectDocument
    from .project.pipeline import evaluate_run
    doc = ProjectDocument.open(a.project)
    if not doc.project.runs:
        sys.exit("no runs in project")
    run = doc.project.runs[-1]
    res = evaluate_run(doc, run.id)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    f = res["freqs"]
    np.savetxt(out / "spl_on_axis.csv", np.c_[f, spl(res["on_axis"]), np.degrees(np.angle(res["on_axis"]))],
               delimiter=",", header="freq_Hz,SPL_dB,phase_deg", comments="")
    for label, d in res["drivers"].items():
        np.savetxt(out / f"impedance_{label}.csv", np.c_[f, np.abs(d["impedance"]), np.degrees(np.angle(d["impedance"]))],
                   delimiter=",", header="freq_Hz,Z_ohm,phase_deg", comments="")
        np.savetxt(out / f"excursion_{label}.csv", np.c_[f, np.abs(d["excursion"]) * 1e3 * np.sqrt(2)],
                   delimiter=",", header="freq_Hz,excursion_peak_mm", comments="")
    if res.get("amp_impedance") is not None:    # passive crossover: what the amplifier sees (all ways in parallel)
        Z = np.asarray(res["amp_impedance"])
        np.savetxt(out / "impedance_amplifier.csv", np.c_[f, np.abs(Z), np.degrees(np.angle(Z))],
                   delimiter=",", header="freq_Hz,Z_ohm,phase_deg", comments="")
    from .post import exchange
    if a.vituixcad:
        exchange.write_vituixcad(doc, run.id, out / "VituixCAD", step=float(a.step))
    if a.cea2034:
        why = exchange.cea2034_check(res)
        if why:
            print("CTA-2034-A:", why)
        else:
            exchange.write_cea2034_csv(res, out / "CTA-2034-A.csv")
    if a.sofa or a.clf:
        from .post import directivity
        if a.sofa:
            directivity.write_sofa_run(doc, run.id, out / f"{exchange._safe(doc.project.name)}.sofa",
                                       per_driver=True)
        if a.clf:
            why = [m for m in directivity.clf_check(res) if "full-sphere" in m or "room" in m]
            if why:
                print("CLF:", " ".join(why))
            else:
                r = directivity.write_clf_run(doc, run.id, out / f"{exchange._safe(doc.project.name)} CLF2.txt")
                for m in r["notes"]:
                    print("CLF note:", m)
    if a.wav:
        exchange.write_wav_impulses(res, out / "impulses", fs=int(a.wav), angles=(0, 30, -30, 60, -60),
                                    planes=("hor", "ver"))
    print(f"exported run '{run.name}' to {out}")


def _cmd_report(a):
    from .post.report import write_report
    from .project import ProjectDocument
    doc = ProjectDocument.open(a.project)
    if not doc.project.runs:
        sys.exit("no runs in project")
    print("wrote", write_report(doc, doc.project.runs[-1].id, a.out))


def _cmd_plans(a):
    from .post.plans import write_plans
    from .project import ProjectDocument
    doc = ProjectDocument.open(a.project)
    try:
        print("wrote", write_plans(doc, a.out, units=a.units))
    except ValueError as e:
        sys.exit(str(e))


def _cmd_sweep(a):
    from .project import ProjectDocument
    from .project import param_sweep as ps
    from .project.jobs import ParamSweepJob
    doc = ProjectDocument.open(a.project)
    params = {x["path"]: x for x in ps.sweepable(doc.project)}
    if not a.param:
        for x in params.values():
            print(f"{x['path']:45s} {x['label']:34s} now {ps.format_value(x['value'], x['kind'], 'm')}")
        return
    if a.param not in params:
        sys.exit(f"unknown parameter {a.param}; run without PARAM to list them")
    x = params[a.param]
    vals = ps.values(a.lo, a.hi, a.steps, x["kind"])
    names = [f"{x['label']} = {ps.format_value(v, x['kind'], doc.project.units)}" for v in vals]

    def show(m):
        if m[0] == "progress":
            print(f"\r[{m[1]:>8}] {m[2] * 100:5.1f}%  {m[3]:<60}", end="", flush=True)
        elif m[0] in ("log", "step"):
            print(f"\n{m[1:]}")
        elif m[0] == "error":
            print(f"\nERROR {m[1]}\n{m[2]}")

    job = ParamSweepJob(doc, a.param, vals, names, workers=a.workers)
    job.start()
    job.wait(on_message=show)
    doc.save()
    print(f"\nsaved {len(job.results)} runs to {doc.path}: " + ", ".join(r.name for r in job.results))


def _cmd_largesignal(a):
    from .post import large_signal as ls
    from .project import ProjectDocument
    doc = ProjectDocument.open(a.project)
    if not doc.project.runs:
        sys.exit("the project has no runs: simulate it first")
    rid = doc.project.runs[-1].id
    off = {k.strip() for k in (a.off or "").split(",") if k.strip()}
    spec = ls.LSSpec(analysis=a.analysis, level=a.level, nonlin={k: k not in off for k in ls.NONLIN},
                     estimate_missing=a.estimate, wav_path=a.wav_file or "", heating=a.heating)
    if a.levels:
        spec.levels = [float(x) for x in a.levels.split(",")]
    if a.band:
        spec.f_lo, spec.f_hi = a.band
    if a.port_k is not None:
        spec.port_k = {"Port": a.port_k}

    def prog(x, msg=None):
        print(f"\r{100 * x:5.1f} %  {(msg or '')[:90]:<90}", end="", flush=True)
    try:
        res, path = ls.run(doc, rid, spec, progress=prog)
    except ValueError as e:
        sys.exit(f"\nlargesignal: {e}")
    doc.save()          # the result lives in the run's folder inside the project: keep it
    print(f"\nstored {Path(path).name} with run '{doc.project.runs[-1].name}' in {doc.path}")
    for w in dict.fromkeys(res.get("warnings") or []):
        print(f"  note: {w}")
    if a.analysis == "sine" and res.get("sine"):
        s = res["sine"]
        print(f"{'f (Hz)':>8} {'SPL':>7} {'linear':>7} {'THD %':>7} {'x peak mm':>10} {'x dc mm':>8}")
        for q in range(len(s["f"])):
            print(f"{s['f'][q]:8.1f} {s['spl'][q]:7.1f} {s['spl_lin'][q]:7.1f} {s['thd'][q]:7.2f} "
                  f"{np.max(s['x_peak'][q]):10.2f} {s['x_dc'][q][0]:8.2f}")
    elif a.analysis == "levels":
        vl = res["vs_level"]
        for n, fq in enumerate(vl["f"]):
            comp = ls.compression_db(vl, n)
            print(f"{fq:.0f} Hz compression (dB) at " + ", ".join(f"{L:g} V: {c:.2f}" for L, c in
                                                                 zip(vl["level"], comp)))
    elif a.analysis == "maxspl":
        m = res["maxspl"]
        for f_, s_, v_ in zip(m["f"], m["spl"], m["v"]):
            print(f"{f_:8.1f} Hz  {s_:6.1f} dB at {v_:6.1f} V")
    elif a.analysis == "twotone" and res.get("twotone"):
        t = res["twotone"]
        print(f"f1 {t['f1']:.0f} Hz, f2 swept; worst IMD2 {np.nanmax(t['imd2']):.2f} %, "
              f"worst IMD3 {np.nanmax(t['imd3']):.2f} %")
    elif a.analysis == "multitone" and res.get("multitone"):
        m = res["multitone"]
        print(f"{m['n_tones']} tones; distortion below the tones per band (dB): "
              + ", ".join(f"{f_:.0f} Hz {d_:.1f}" for f_, d_ in zip(m["band_f"], m["mtnd_db"])))
    elif a.analysis == "noise" and res.get("noise"):
        n = res["noise"]
        if n.get("Tv"):
            rise = np.asarray(n["Tv"], float)[-1]
            parts = [f"{lab} {r:.0f} K" for lab, k, r in zip(res["labels"], res["kinds"], rise)
                     if k not in ("plug", "passive")]
            print(f"coil temperature rise after {n['t'][-1]:.0f} s of use: " + ", ".join(parts)
                  + ("  (0 K: no thermal data for the driver)" if not np.any(rise > 0) else ""))
        if n.get("compression_db"):
            print("power compression per band (dB): " + ", ".join(
                f"{f_:.0f} Hz {c_:.2f}" for f_, c_ in zip(n["band_f"], n["compression_db"])))
    elif a.analysis == "wav" and res.get("wav"):
        print(f"WAV files (linear, all nonlinearities, each alone) in {Path(path).parent}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="simcaste", description="SimCaste (Subcaste Sound) command line")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("example"); s.add_argument("out"); s.set_defaults(fn=_cmd_example)
    s = sub.add_parser("run"); s.add_argument("project"); s.add_argument("--name"); s.add_argument("--workers", type=int)
    s.add_argument("--force", action="store_true", help="run even when the design check reports an error")
    s.add_argument("--verbose", action="store_true", help="print the full traceback when the run fails")
    s.set_defaults(fn=_cmd_run)
    s = sub.add_parser("info"); s.add_argument("project"); s.set_defaults(fn=_cmd_info)
    s = sub.add_parser("export"); s.add_argument("project"); s.add_argument("out_dir")
    s.add_argument("--vituixcad", action="store_true", help="polar FRD + ZMA per driver for VituixCAD")
    s.add_argument("--step", default="10", help="VituixCAD angle step in degrees (5 or 10)")
    s.add_argument("--cta2034", "--cea2034", dest="cea2034", action="store_true", help="CTA-2034-A spinorama curves as CSV")
    s.add_argument("--wav", metavar="RATE", nargs="?", const="48000", help="impulse responses as WAV (48000 or 96000)")
    s.add_argument("--sofa", action="store_true", help="directivity as AES69 SOFA (FreeFieldDirectivityTF)")
    s.add_argument("--clf", action="store_true", help="CLF2 v2 text balloon (needs full-sphere points)")
    s.set_defaults(fn=_cmd_export)
    s = sub.add_parser("report"); s.add_argument("project"); s.add_argument("out"); s.set_defaults(fn=_cmd_report)
    s = sub.add_parser("plans", help="build plans PDF: dimensioned drawings and a cut list (wizard designs) + horn templates")
    s.add_argument("project"); s.add_argument("out"); s.add_argument("--units", choices=["in", "mm", "cm"], default="mm")
    s.set_defaults(fn=_cmd_plans)
    s = sub.add_parser("largesignal", help="large-signal analysis of the latest run (distortion, compression)")
    s.add_argument("project")
    s.add_argument("--analysis", default="sine", choices=["sine", "levels", "maxspl", "twotone", "multitone",
                                                          "noise", "wav"])
    s.add_argument("--level", type=float, default=2.83, help="amplifier voltage (V rms)")
    s.add_argument("--levels", help="comma-separated voltages for --analysis levels")
    s.add_argument("--band", type=float, nargs=2, metavar=("LO", "HI"))
    s.add_argument("--estimate", action="store_true", help="ESTIMATED curves for drivers without data")
    s.add_argument("--port-k", type=float, help="port end loss coefficient K (1.5 sharp ... 0.3 flared)")
    s.add_argument("--off", help="nonlinearities to switch off: Bl,Kms,Le,thermal,port")
    s.add_argument("--heating", action="store_true", help="let the coil heat up (sine analyses)")
    s.add_argument("--wav-file", help="music clip for --analysis wav")
    s.set_defaults(fn=_cmd_largesignal)
    s = sub.add_parser("sweep"); s.add_argument("project"); s.add_argument("param", nargs="?")
    s.add_argument("lo", nargs="?", type=float); s.add_argument("hi", nargs="?", type=float)
    s.add_argument("steps", nargs="?", type=int, default=3); s.add_argument("--workers", type=int)
    s.set_defaults(fn=_cmd_sweep)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
