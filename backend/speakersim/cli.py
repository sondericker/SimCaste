"""Command line: python -m speakersim <command>

    example <out.ssim>                 write the validated ported-sub example project
    run <project.ssim> [--name N]      simulate (in a worker process) and save the run into the file
    info <project.ssim>                show project contents and stored runs
    export <project.ssim> <out_dir>    write on-axis SPL / impedance / excursion CSVs for the latest run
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
    from .project import ProjectDocument
    from .project.jobs import SimulationJob
    doc = ProjectDocument.open(a.project)

    def show(m):
        if m[0] == "progress":
            print(f"\r[{m[1]:>8}] {m[2] * 100:5.1f}%  {m[3]:<50}", end="", flush=True)
        elif m[0] == "log":
            print(f"\n{m[1]}: {m[2]}")
        elif m[0] == "error":
            print(f"\nERROR {m[1]}\n{m[2]}")

    rec = SimulationJob(doc, name=a.name, workers=a.workers)
    rec.start()
    r = rec.wait(on_message=show)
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
    print(f"exported run '{run.name}' to {out}")


def _cmd_report(a):
    from .post.report import write_report
    from .project import ProjectDocument
    doc = ProjectDocument.open(a.project)
    if not doc.project.runs:
        sys.exit("no runs in project")
    print("wrote", write_report(doc, doc.project.runs[-1].id, a.out))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="simcaste", description="SimCaste (Subcaste Sound) command line")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("example"); s.add_argument("out"); s.set_defaults(fn=_cmd_example)
    s = sub.add_parser("run"); s.add_argument("project"); s.add_argument("--name"); s.add_argument("--workers", type=int)
    s.set_defaults(fn=_cmd_run)
    s = sub.add_parser("info"); s.add_argument("project"); s.set_defaults(fn=_cmd_info)
    s = sub.add_parser("export"); s.add_argument("project"); s.add_argument("out_dir"); s.set_defaults(fn=_cmd_export)
    s = sub.add_parser("report"); s.add_argument("project"); s.add_argument("out"); s.set_defaults(fn=_cmd_report)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
